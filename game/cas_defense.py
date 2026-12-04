"""Resolve target interception and AA for a bombing mission."""
from counters.counter_faces import flipped_instance
from game.air_defense import AirDefense
from game.soviet_recovery import soviet_food_effects
from game.target_aa import land_fire
from rules.air_defense import FIGHTER_CODES, air_to_air_result, antiaircraft_result
from rules.air_engagement import NIGHT_RANGES, AirEngagement, night_bombing_accuracy, validate_formation
from rules.air_operations import aircraft_wing_size, printed_air_range, supplied_bombing_factor
from rules.air_transport import extended_airlift_available
from rules.antiaircraft import bombing_aa_payload, target_aa
from rules.close_air_support import cas_after_defense, cas_ceiling
from rules.foundations import floor_whole, to_fraction
from rules.strategic_strike import strategic_after_defense
from rules.sides import nationality_key


def damaged_aircraft(view, definition, unit, loss):
    if not loss:
        return unit
    size = aircraft_wing_size(definition, view.effective_unit_face(unit))
    if loss >= size * 2:
        return None
    reduced, _ = flipped_instance(unit, view.counter_project_dir)
    if aircraft_wing_size(definition, reduced["active_face"]) != size - loss / 2:
        raise ValueError("Review a reduced-strength face before resolving this aircraft loss.")
    return reduced


def ready_escort(mission, target, side, uid):
    unit, allegiance, definition, face = mission.ready_aircraft(uid, mission_role="escort")
    rating = definition["aircraft"][face]
    reach = printed_air_range(rating)
    origin = unit["hex_key"]
    limit = reach * 2
    distance = 0 if origin == target else mission.flight_distances(origin, [target], limit, (unit,)).get(target)
    if (allegiance != side or distance is None
            or (rating.get("aircraft_type_code") or "").strip().upper() not in FIGHTER_CODES):
        raise ValueError("Choose ready friendly fighters within legal escort range of the target.")
    return unit, distance


def air_acev(view, definition):
    nation = nationality_key(definition.get("nationality") or "")
    service = (definition.get("service") or "").upper()
    year = view.turn_state["year"]
    if nation in ("soviet union", "ussr", "soviet"):
        value = 1 if "PVO" in service or "GUARD" in service else -1 if year == 1941 else 0
        return soviet_food_effects(view).acev(value), True, False
    if nation in ("british commonwealth", "united kingdom", "great britain", "britain", "canada",
                  "australia", "new zealand", "south africa", "india", "british india"):
        return 2, False, False
    if nation in ("united states", "united states of america", "usa", "u.s.a."):
        return (1 if year == 1941 else 2), False, False
    ratings = {"germany": (2 if year < 1943 else 1, True), "finland": (2, True), "italy": (0, True),
               "romania": (0, False), "hungary": (0, False), "bulgaria": (-1, False)}
    value, versus_soviet = ratings.get(nation, (-2 if year == 1941 else -1, True))
    return value, False, versus_soviet

def assigned_losses(result):
    return int(result[0]) if result[0].isdigit() else 0


class CASDefense:
    def __init__(self, mission, target, side, units, loads, plan, *, reduced_payload=None, label="CAS", strategic=False,
                 attack=None, aa_evidence=None, naval_profiles=None):
        self.mission, self.view, self.target = mission, mission.view, target
        self.units = dict(zip((unit["unit_id"] for unit in units), units))
        self.side = side
        self.loads = loads
        self.reduced_payload = reduced_payload
        self.label = label
        self.strategic = strategic
        self.definitions = self.view.load_unit_definitions_lookup()
        self.interceptors = {}
        self.escorts = {}
        self.formation = plan.get("formation")
        self.naval_profiles = naval_profiles or {}
        enemy = "allied" if side == "axis" else "axis"
        eligible = {row[0]: row for row in AirDefense(self.view, target).interceptors(
            enemy, include_ids=True, require_target_control=self.formation is not None and label != "Sea-zone BAI",
            airbase_attack=label == "Airbase attack",
            night=isinstance(self.formation, dict) and self.formation.get("night", False))}
        bases = {}
        for bomber, uid in plan.get("interceptions", {}).items():
            if bomber not in self.units or uid not in eligible or uid in self.interceptors.values():
                raise ValueError("Pair eligible enemy fighters with distinct CAS aircraft.")
            self.interceptors[bomber] = uid
            bases.setdefault(self.view.units[uid]["hex_key"], []).append(uid)
        for origin, ids in bases.items():
            mission.check_launch_capacity(origin, enemy, ids)
        self.aa = plan.get("aa", 0)
        self.modifiers = {kind: plan.get(key, 0) for kind, key in (
            ("interception", "intercept_drm"), ("return_fire", "return_drm"), ("aa", "aa_drm"))}
        if (type(self.aa) is not int or self.aa < 0 or any(type(value) is not int for value in self.modifiers.values())
                or type(plan.get("return_fire", False)) is not bool):
            raise ValueError("Confirm whole-number CAS defenses and modifiers.")
        self.return_fire = plan.get("return_fire", False)
        calculated = plan.get("calculate_aa", False)
        determined = plan.get("determined", False)
        if type(calculated) is not bool or type(determined) is not bool or determined and not (calculated or aa_evidence):
            raise ValueError("Declare a determined bombing attack with calculated target AA before flight.")
        self.aa_evidence = aa_evidence
        if calculated and aa_evidence is None:
            self.aa_evidence = land_fire(self.view, target, side, label, attack=attack,
                                         night=bool(self.formation and self.formation.get("night")),
                                         determined=determined, extra_drm=self.modifiers["aa"])
        self.profiles = {}
        if self.formation is not None:
            self.prepare_formation(side, eligible)

    def participants(self):
        if self.formation is None:
            return list(self.interceptors.values())
        return [*self.escorts, *self.formation.get("superiority", []), *self.formation.get("destroyers", [])]

    def mission_kind(self, uid, mission):
        if uid in self.escorts or self.formation and uid in self.formation.get("jettison", ()):
            return "escort"
        return mission if uid in self.units else "interception"

    def prepare_formation(self, side, eligible):
        plan = self.formation
        groups = validate_formation(plan, self.units)
        if self.interceptors or groups["withheld"] or plan.get("night") and self.label not in (
                "CAS", "Airbase attack", "Operational bombing", "Port bombing", "BAI", "Sea-zone BAI"):
            raise ValueError("Use one target formation and a supported night mission.")
        night_limit = None
        if plan.get("night"):
            if plan.get("night_region") not in NIGHT_RANGES:
                raise ValueError("Review the C16 night range region for this mission.")
            night_limit = NIGHT_RANGES[plan["night_region"]][self.view.turn_state["month"] - 1]
        distances = {}
        bases = {}
        for uid in plan.get("escorts", []):
            if uid in self.naval_profiles:
                unit, distance = self.view.units[uid], self.naval_profiles[uid]["distance"]
            else:
                unit, distance = ready_escort(self.mission, self.target, side, uid)
            distances[uid] = distance
            self.escorts[uid] = unit
        extra = self.participants()
        for uid in extra[len(self.escorts):]:
            if uid not in eligible and uid not in self.naval_profiles:
                raise ValueError("Choose ready opposing interceptors within range of the target.")
            if uid in eligible:
                distances[uid] = eligible[uid][3]
        for uid in [*self.units, *extra]:
            unit = self.view.units[uid]
            definition = self.definitions[unit["type_id"]]
            face = self.view.effective_unit_face(unit)
            rating = definition["aircraft"][face]
            reach = printed_air_range(rating)
            distance = distances.get(uid)
            origin = unit["hex_key"]
            if naval := self.naval_profiles.get(uid):
                distance = naval["distance"]
            if distance is None:
                distance = 0 if origin == self.target else self.mission.flight_distances(origin, [self.target], 2 * reach, (unit,)).get(self.target)
            if distance is None:
                raise ValueError("Record the formation aircraft's route to the contact.")
            if night_limit is not None and (night_limit == 0 or distance > night_limit):
                raise ValueError("This flight is outside the C16 night range limit for the reviewed region and month.")
            size = aircraft_wing_size(definition, face)
            if size is None:
                raise ValueError("Review the participating aircraft's size.")
            alternate = "back" if face == "front" else "front"
            reduced = definition["aircraft"].get(alternate) if size == 1 and aircraft_wing_size(definition, alternate) == 1 / 2 else None
            acev, soviet, versus_soviet = air_acev(self.view, definition)
            combat_face = self.combat_rating(rating)
            reduced_face = self.combat_rating(reduced) if reduced else None
            if naval:
                combat_face["kind"] = naval["type"]
                if reduced_face:
                    reduced_face["kind"] = naval["type"]
                if naval["nem"] is not None:
                    acev, soviet, versus_soviet = naval["nem"], False, False
            self.profiles[uid] = {"steps": int(size * 2), "distance": distance, "range": str(reach),
                                  "face": combat_face, "reduced": reduced_face,
                                  "acev": acev, "soviet": soviet, "versus_soviet": versus_soviet,
                                  "bombs": uid in self.units, "extended": extended_airlift_available(definition),
                                  "u3": self.view.ground_supply_status(unit) == "U3"}
            if plan.get("night") and uid in self.units:
                accuracy = night_bombing_accuracy(
                    definition.get("nationality") or "", definition.get("service") or "",
                    self.profiles[uid]["face"]["kind"], self.view.turn_state["year"], cas=self.label == "CAS")
                self.profiles[uid]["night_accuracy"] = str(accuracy)
            if origin is not None:
                allegiance = self.view.campaign_unit_side(definition)
                bases.setdefault((origin, allegiance), []).append(uid)
        for (origin, allegiance), ids in bases.items():
            self.mission.check_launch_capacity(origin, allegiance, ids)
        AirEngagement(self.units, plan, self.profiles, None)

    @staticmethod
    def combat_rating(rating):
        return {"kind": (rating.get("aircraft_type_code") or "").strip().upper(),
                "code": (rating.get("capacity_code") or "").strip().upper().replace("N/A", "").replace("UNKNOWN", ""),
                "attack": rating.get("attack_factor"), "defense": rating.get("air_defense")}

    def rating(self, unit):
        return self.definitions[unit["type_id"]]["aircraft"][self.view.effective_unit_face(unit)]

    def damaged(self, unit, result):
        loss = assigned_losses(result)
        return damaged_aircraft(self.view, self.definitions[unit["type_id"]], unit, loss)

    def resolve(self, manual_faces):
        view = self.view
        current = self.units.copy()
        current.update((uid, view.units[uid]) for uid in self.participants())
        shots, payloads, air_results, aa_results, replies = [], {}, {}, {}, {}
        aa_inputs = {}
        faces = iter(manual_faces) if manual_faces is not None else None

        def roll(kind, roll_type="1D10"):
            count = 2 if roll_type == "percentile" else 1
            return view.dice_service.roll(roll_type, purpose=f"{self.label} {kind}",
                                         manual_faces=None if faces is None else [next(faces, None) for _ in range(count)])

        def fire(kind, target, shooter=None, battery=None):
            modifier = self.modifiers[kind]
            if kind == "aa":
                strength = self.aa
                if battery is not None:
                    strength, modifier = battery["strength"], battery["modifier"]
            else:
                attack = to_fraction(self.rating(current[shooter]).get("attack_factor"))
                defence = to_fraction(self.rating(current[target]).get("air_defense"))
                strength = floor_whole(attack - defence)
                if view.ground_supply_status(current[shooter]) == "U3":
                    modifier -= 2
            die = roll(kind)
            chart = antiaircraft_result if kind == "aa" else air_to_air_result
            result = chart(strength, die["value"], modifier)["result"]
            shots.append({"kind": kind, "source": shooter, "target": target, "strength": strength,
                          "modifier": modifier, "roll": die, "result": result})
            return result

        def select_return(pool, kind):
            if len(pool) > 100:
                raise ValueError("Review secondary allocations manually for a pool over 100 aircraft counters.")
            rolls = []
            selected = 100
            while selected >= 100 - 100 % len(pool):
                die = roll(kind, "percentile")
                rolls.append(die)
                selected = die["value"] - 1
            return {"target": pool[selected % len(pool)], "rolls": rolls}

        formation = None
        if self.formation is not None:
            fire_settings = {"return_fire": self.return_fire, "attack_drm": self.modifiers["interception"],
                             "reply_drm": self.modifiers["return_fire"]}

            def combat_roll(kind, purpose):
                count = 2 if kind == "percentile" else 1
                return view.dice_service.roll(kind, purpose=purpose,
                                             manual_faces=None if faces is None else [next(faces, None) for _ in range(count)])

            result = AirEngagement(self.units, self.formation, self.profiles, combat_roll, **fire_settings).resolve()
            occupation, _ = view.assess_hex_occupation(self.target)
            owner = view.hexes.get(self.target, {}).get("owner_side")
            territory = None if self.label == "Sea-zone BAI" else occupation or owner
            enemy = "allied" if self.side == "axis" else "axis"
            formation = {"plan": self.formation, "profiles": self.profiles, "fire": fire_settings, "result": result,
                         "territory": territory if territory in ("axis", "allied") else None,
                         "sides": {uid: self.side if uid in self.units or uid in self.escorts else enemy for uid in current}}
            for uid, outcome in result["outcomes"].items():
                loss = self.profiles[uid]["steps"] - outcome["steps"]
                if loss:
                    current[uid] = self.damaged(current[uid], str(loss))

        types = {uid: self.rating(view.units[uid])["aircraft_type_code"] for uid in current}
        for row in self.loads:
            uid = row["unit_id"]
            payloads[uid] = to_fraction(row["delivered"])
            air = "-"
            if formation is not None:
                outcome = formation["result"]["outcomes"][uid]
                loss = self.profiles[uid]["steps"] - outcome["steps"]
                air = outcome["return"] or ("2" if current[uid] is None else str(loss) if loss else "-")
                if not outcome["delivery"]:
                    payloads[uid] = 0
            elif interceptor := self.interceptors.get(uid):
                air = fire("interception", uid, interceptor)
                reply = fire("return_fire", interceptor, uid) if self.return_fire else "-"
                replies[interceptor] = reply
                current[interceptor] = self.damaged(current[interceptor], reply)
                current[uid] = self.damaged(current[uid], air)
            if payloads[uid] and current[uid] is not None and (assigned_losses(air) or formation is not None and current[uid] != self.units[uid]):
                if self.reduced_payload:
                    max_payload = self.reduced_payload(current[uid], row)
                else:
                    reduced = supplied_bombing_factor(self.rating(current[uid]).get("close_air_support"),
                                                      view.ground_supply_status(current[uid]))
                    max_payload = cas_ceiling(reduced, row["distance"], to_fraction(row["range"]), row["extended"], row["code_t"]) if reduced else 0
                payloads[uid] = min(payloads[uid], max_payload)
            if formation is not None and self.formation.get("night"):
                payloads[uid] *= to_fraction(self.profiles[uid]["night_accuracy"])
            air_results[uid] = air
        extra_atac, atac_returns = [], set()
        for results in (air_results, replies):
            for uid, result in tuple(results.items()):
                if result != "2R":
                    continue
                pool = [candidate for candidate, outcome in results.items() if current[candidate] is not None and candidate not in atac_returns
                        and outcome not in ("R", "R*") and types[candidate] == types[uid]]
                if pool:
                    allocation = select_return(pool, "secondary interception return")
                    extra_atac.append({"cause": uid, **allocation})
                    atac_returns.add(allocation["target"])
        for uid in self.units:
            air, aa = ("R" if uid in atac_returns else air_results[uid]), "-"
            if current[uid] is not None and (formation is None or formation["result"]["outcomes"][uid]["delivery"]):
                battery = None
                if self.aa_evidence is not None:
                    rating = self.combat_rating(self.rating(current[uid]))
                    steps = aircraft_wing_size(self.definitions[current[uid]["type_id"]], view.effective_unit_face(current[uid]))
                    if steps is None:
                        raise ValueError("Review the strength of the aircraft facing AA.")
                    aircraft = {"type": rating["kind"], "codes": rating["code"], "steps": int(2 * steps)}
                    battery = target_aa(self.aa_evidence, aircraft)
                    aa_inputs[uid] = {**aircraft, **battery}
                strength = battery["strength"] if battery is not None else self.aa
                if strength:
                    aa = fire("aa", uid, battery=battery)
                if air not in ("R", "R*"):
                    loss = assigned_losses(aa) + int(battery is not None and battery["automatic_loss"])
                    if loss:
                        if battery is not None and battery["automatic_loss"] and aa_inputs[uid]["steps"] == 1:
                            aa_inputs[uid]["auto_eliminated"] = True
                        current[uid] = self.damaged(current[uid], str(loss))
            aa_results[uid] = aa
        extra_returns, allocations = set(), []
        for damaged, result in aa_results.items():
            if result != "1R" or air_results[damaged] in ("R", "R*") or damaged in atac_returns:
                continue
            pool = [uid for uid in self.units if current[uid] is not None and aa_results[uid] == "-"
                    and air_results[uid] == "-" and uid not in extra_returns | atac_returns
                    and (formation is None or formation["result"]["outcomes"][uid]["delivery"])]
            if not pool:
                continue
            allocation = select_return(pool, "secondary AA return")
            uid = allocation["target"]
            extra_returns.add(uid)
            allocations.append(allocation)
        if faces is not None and next(faces, None) is not None:
            raise ValueError("Supply one die digit per recorded CAS defense roll.")
        for row in self.loads:
            uid = row["unit_id"]
            row["sent"] = row["delivered"]
            row["after_interception"] = str(payloads[uid])
            air = "R" if uid in atac_returns else air_results[uid]
            if self.aa_evidence is not None:
                aa_result = "2" if aa_inputs.get(uid, {}).get("auto_eliminated") else aa_results[uid]
                targeted, dispersed = bombing_aa_payload(payloads[uid], air, aa_result, extra_return=uid in extra_returns,
                                                         determined=self.aa_evidence["determined"],
                                                         naval=self.aa_evidence["mission"].startswith("naval_"))
                row["delivered"] = str(targeted)
                if self.strategic:
                    row["dispersed"] = str(dispersed)
            elif self.strategic:
                targeted, dispersed = strategic_after_defense(payloads[uid], air, aa_results[uid], extra_return=uid in extra_returns)
                row.update(delivered=str(targeted), dispersed=str(dispersed))
            else:
                row["delivered"] = str(cas_after_defense(payloads[uid], air, aa_results[uid], extra_return=uid in extra_returns))
        evidence = {"shots": shots, "secondary_returns": allocations, "interception_returns": extra_atac,
                    "aircraft_types": types}
        if formation is not None:
            evidence["formation"] = formation
        if self.aa_evidence is not None:
            firing_heavy = ([source["id"] for source in self.aa_evidence["sources"] if source["class"] == "heavy_mobile"]
                            if any(item["strength"] for item in aa_inputs.values()) else [])
            evidence["aa_fire"] = {**self.aa_evidence, "aircraft": aa_inputs, "firing_heavy": firing_heavy}
        return current, evidence
