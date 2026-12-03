"""Resolve one-on-one target interception pairings and AA for a CAS pool."""
from counters.counter_faces import flipped_instance
from game.air_defense import AirDefense
from rules.air_defense import air_to_air_result, antiaircraft_result
from rules.air_operations import aircraft_wing_size
from rules.close_air_support import cas_after_defense, cas_ceiling
from rules.foundations import floor_whole, to_fraction
from rules.strategic_strike import strategic_after_defense


def assigned_losses(result):
    return int(result[0]) if result[0].isdigit() else 0


class CASDefense:
    def __init__(self, mission, target, side, units, loads, plan, *, reduced_payload=None, label="CAS", strategic=False):
        self.mission, self.view, self.target = mission, mission.view, target
        self.units = dict(zip((unit["unit_id"] for unit in units), units))
        self.loads = loads
        self.reduced_payload = reduced_payload
        self.label = label
        self.strategic = strategic
        self.definitions = self.view.load_unit_definitions_lookup()
        self.interceptors = {}
        enemy = "allied" if side == "axis" else "axis"
        eligible = {row[0] for row in AirDefense(self.view, target).interceptors(
            enemy, include_ids=True, require_target_control=False)}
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

    def rating(self, unit):
        return self.definitions[unit["type_id"]]["aircraft"][self.view.effective_unit_face(unit)]

    def damaged(self, unit, result):
        loss = assigned_losses(result)
        if not loss:
            return unit
        definition = self.definitions[unit["type_id"]]
        size = aircraft_wing_size(definition, self.view.effective_unit_face(unit))
        if loss >= size * 2:
            return None
        reduced, _ = flipped_instance(unit, self.view.counter_project_dir)
        if aircraft_wing_size(definition, reduced["active_face"]) != size - loss / 2:
            raise ValueError("Review a reduced-strength face before resolving this CAS loss.")
        return reduced

    def resolve(self, manual_faces):
        view = self.view
        current = self.units.copy()
        current.update((uid, view.units[uid]) for uid in self.interceptors.values())
        shots, payloads, air_results, aa_results, replies = [], {}, {}, {}, {}
        faces = iter(manual_faces) if manual_faces is not None else None

        def roll(kind, roll_type="1D10"):
            count = 2 if roll_type == "percentile" else 1
            return view.dice_service.roll(roll_type, purpose=f"{self.label} {kind}",
                                         manual_faces=None if faces is None else [next(faces, None) for _ in range(count)])

        def fire(kind, target, shooter=None):
            if kind == "aa":
                strength = self.aa
            else:
                attack = to_fraction(self.rating(current[shooter]).get("attack_factor"))
                defence = to_fraction(self.rating(current[target]).get("air_defense"))
                strength = floor_whole(attack - defence)
            die = roll(kind)
            chart = antiaircraft_result if kind == "aa" else air_to_air_result
            result = chart(strength, die["value"], self.modifiers[kind])["result"]
            shots.append({"kind": kind, "source": shooter, "target": target, "strength": strength,
                          "modifier": self.modifiers[kind], "roll": die, "result": result})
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

        types = {uid: self.rating(unit)["aircraft_type_code"] for uid, unit in current.items()}
        for row in self.loads:
            uid = row["unit_id"]
            payloads[uid] = to_fraction(row["delivered"])
            air = "-"
            if interceptor := self.interceptors.get(uid):
                air = fire("interception", uid, interceptor)
                reply = fire("return_fire", interceptor, uid) if self.return_fire else "-"
                replies[interceptor] = reply
                current[interceptor] = self.damaged(current[interceptor], reply)
                current[uid] = self.damaged(current[uid], air)
                if current[uid] is not None and assigned_losses(air):
                    if self.reduced_payload:
                        max_payload = self.reduced_payload(current[uid], row)
                    else:
                        reduced = to_fraction(self.rating(current[uid]).get("close_air_support"))
                        max_payload = cas_ceiling(reduced, row["distance"], to_fraction(row["range"]), row["extended"], row["code_t"]) if reduced else 0
                    payloads[uid] = min(payloads[uid], max_payload)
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
            if current[uid] is not None and self.aa:
                aa = fire("aa", uid)
                if air not in ("R", "R*"):
                    current[uid] = self.damaged(current[uid], aa)
            aa_results[uid] = aa
        extra_returns, allocations = set(), []
        for damaged, result in aa_results.items():
            if result != "1R" or air_results[damaged] in ("R", "R*") or damaged in atac_returns:
                continue
            pool = [uid for uid in self.units if current[uid] is not None and aa_results[uid] == "-"
                    and air_results[uid] == "-" and uid not in extra_returns | atac_returns]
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
            if self.strategic:
                targeted, dispersed = strategic_after_defense(payloads[uid], air, aa_results[uid], extra_return=uid in extra_returns)
                row.update(delivered=str(targeted), dispersed=str(dispersed))
            else:
                row["delivered"] = str(cas_after_defense(payloads[uid], air, aa_results[uid], extra_return=uid in extra_returns))
        return current, {"shots": shots, "secondary_returns": allocations, "interception_returns": extra_atac,
                         "aircraft_types": types}
