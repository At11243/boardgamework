"""Airbase raids, defenses, capacity damage, and randomly assigned based aircraft losses."""
from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.air_transfer import AirMission
from game.airbases import recorded_airbase
from game.cas_defense import CASDefense
from game.soviet_opening_air import SovietOpeningAir
from rules.airbase_strike import AIRBASE_ATTACK_PHASE, strike_factors, strike_hits
from rules.air_operations import aircraft_wing_size, printed_air_range
from rules.air_transport import extended_airlift_available
from rules.close_air_support import cas_ceiling
from rules.foundations import to_fraction


class AirbaseStrike(AirMission):
    opening_mission = "bombing"
    opening_airbase_attack = True

    def available(self):
        return (bool(self.view.board_records) and not self.view.history_blocked()
                and self.view.movement_window()[2] == AIRBASE_ATTACK_PHASE)

    def target_bases(self):
        return {key: state for key in self.airbases() if (state := recorded_airbase(self.view, key))
                and self.view.hexes.get(key, {}).get("owner_side") == state["side"]}

    def operational(self, unit, definition, ratings):
        kind = (ratings.get("aircraft_type_code") or "").strip().upper()
        raw = ratings.get("close_air_support")
        if raw in (None, ""):
            raise ValueError("Review the aircraft's operational bombing rating.")
        value = to_fraction(raw) if raw != "N/A" else 0
        if not value and kind in ("F", "HF", "NF", "NHF", "JF", "RF", "FD", "HFR", "F/D", "F/A", "F/R"):
            value = aircraft_wing_size(definition, self.view.effective_unit_face(unit))
        return value

    def rating(self, uid, target):
        base = recorded_airbase(self.view, target)
        unit, side, definition, face = self.ready_aircraft(uid)
        if not base or base["side"] == side:
            raise ValueError("Choose an opposing registered airbase.")
        return unit, side, self.bombing_load(unit, target, definition, face)

    def bombing_load(self, unit, target, definition, face):
        ratings = definition["aircraft"][face]
        printed, shock = self.bombing_rating(unit, target, definition, ratings)
        reach = printed_air_range(ratings)
        distance = self.distances(unit["hex_key"], [target], 2 * reach).get(target)
        if distance is None:
            raise ValueError("The strike needs a reviewed target inside the aircraft's bombing range.")
        extended = extended_airlift_available(definition)
        ceiling = cas_ceiling(printed, distance, reach, extended, False)
        kind = (ratings.get("aircraft_type_code") or "").strip().upper()
        return {"unit_id": unit["unit_id"], "printed": str(printed), "range": str(reach), "distance": distance,
                "extended": extended, "code_t": False, "dive": kind == "D", "ceiling": str(ceiling),
                **({"opening_shock": shock} if shock else {})}

    def bombing_rating(self, unit, target, definition, ratings):
        operational = self.operational(unit, definition, ratings)
        opening = SovietOpeningAir(self.view)
        if not self.opening_airbase_attack or opening.turn != 1 or self.view.campaign_unit_side(definition) != "axis":
            return operational, None
        roster = opening.based_roster(target)
        if not any(roster) or not opening.frontline(target):
            return operational, None
        if not all(roster):
            raise ValueError("Resolve the opening bombing bonus manually when Soviet and other aircraft share the base.")
        strategic = ratings.get("strategic_bombing")
        strategic = 0 if strategic == "N/A" else to_fraction(strategic)
        return 2 * max(operational, strategic), {"operational": str(operational), "strategic": str(strategic),
                                                  "distance": opening.front[target]}

    def record(self, target, side, committed, *, ruling, defense=None, defense_faces=None, hit_faces=None, ground_faces=None):
        view, window = self.view, self.view.movement_window()
        base = recorded_airbase(view, target)
        if not self.available() or target not in self.target_bases() or not base or base["side"] == side or not committed or not ruling.strip():
            raise ValueError("Select an enemy registered airbase and a ready mission during the airbase attack substep.")
        loads, defense_result, air_changes, plan = self.resolve_flight(
            target, side, committed, defense, defense_faces, mission_kind="airbase_attack",
        )
        points = strike_factors(loads)
        roll = view.dice_service.roll("percentile", purpose="Airbase attack fractional hit", manual_faces=hit_faces) if 0 < points < 3 else None
        scored = strike_hits(loads, roll["value"] if roll else None)
        hits = min(scored, base["capacity"] + 1 - base["hits"])
        after_base = {**base, "hits": base["hits"] + hits}
        return self.finish_strike(target, side, base, after_base, loads, defense_result, air_changes, plan, roll,
                                  hits, points, ruling, ground_faces)

    def resolve_flight(self, target, side, committed, defense, defense_faces, *, mission_kind):
        view, window = self.view, self.view.movement_window()
        before, loads, bases = [], [], {}
        for uid, raw in committed.items():
            unit, allegiance, rating = self.rating(uid, target)
            amount = to_fraction(raw)
            if allegiance != side or not 0 < amount <= to_fraction(rating["ceiling"]):
                raise ValueError("Commit operational factors within the aircraft's envelope.")
            before.append(unit)
            loads.append({**rating, "delivered": str(amount)})
            bases.setdefault(unit["hex_key"], []).append(uid)
        for site, ids in bases.items():
            self.check_launch_capacity(site, side, ids)

        def reduced(unit, row):
            definition = view.load_unit_definitions_lookup()[unit["type_id"]]
            data = definition["aircraft"][view.effective_unit_face(unit)]
            printed, _ = self.bombing_rating(unit, target, definition, data)
            return cas_ceiling(printed, row["distance"], to_fraction(row["range"]), row["extended"], False) if printed else 0

        labels = {"airbase_attack": "Airbase attack", "strategic_bombing": "Daylight oil bombing"}
        plan = CASDefense(self, target, side, before, loads, defense or {}, reduced_payload=reduced,
                          label=labels.get(mission_kind, "Operational bombing"), strategic=mission_kind == "strategic_bombing")
        survivors, defense_result = plan.resolve(defense_faces)
        air_changes = {}
        attackers = {unit["unit_id"] for unit in before}
        for unit in [*before, *(view.units[uid] for uid in plan.interceptors.values())]:
            uid = unit["unit_id"]
            after = survivors[uid]
            mission = {"kind": mission_kind if uid in attackers else "interception", "player_turn": window[:2]}
            air_changes[uid] = {"unit_id": uid, "before": unit, "after": {**after, "last_air_mission": mission} if after else None}
        return loads, defense_result, air_changes, plan

    def finish_strike(self, target, side, base, after_base, loads, defense_result, air_changes, plan, roll,
                      hits, points, ruling, ground_faces):
        view, window = self.view, self.view.movement_window()
        available = {}
        if hits:
            definitions = view.load_unit_definitions_lookup()
            for uid, original in view.units.items():
                unit = air_changes.get(uid, {}).get("after", original)
                if (not unit or unit["hex_key"] != target or (unit.get("air_base") or {}).get("kind") != "airbase"
                        or view.campaign_unit_side(definitions.get(unit["type_id"], {})) != base["side"]):
                    continue
                if aircraft_wing_size(definitions.get(unit["type_id"], {}), view.effective_unit_face(unit)) is None:
                    raise ValueError("Review the sizes of all based enemy aircraft before allocating airbase losses.")
                available[uid] = unit
        candidates = list(available)
        ground = []
        digits = iter(ground_faces) if ground_faces is not None else None
        for _ in range(hits):
            if not available:
                break
            if len(available) > 100:
                raise ValueError("A based-aircraft pool above 100 counters needs manual assignment.")
            pool = list(available)
            dice, index = [], 100
            while index >= 100 - 100 % len(pool):
                die = view.dice_service.roll("percentile", purpose="Airbase aircraft loss",
                                            manual_faces=None if digits is None else [next(digits, None), next(digits, None)])
                dice.append(die)
                index = die["value"] - 1
            uid = pool[index % len(pool)]
            old = available[uid]
            new = plan.damaged(old, "1")
            ground.append({"unit_id": uid, "before": old, "after": new, "rolls": dice})
            if new is None:
                del available[uid]
            else:
                available[uid] = new
        changes = dict(air_changes)
        for row in ground:
            uid = row["unit_id"]
            changes[uid] = {"unit_id": uid, "before": changes.get(uid, row)["before"], "after": row["after"]}
        rows = list(changes.values())
        images = {item["unit_id"]: face_pixmap(item["after"], view.counter_project_dir) for item in rows if item["after"]}
        payload = {"site": list(target), "window": window, "side": side, "before_base": base, "after_base": after_base,
                   "loads": loads, "defense": defense_result, "roll": roll, "hits": hits, "points": str(points),
                   "air_changes": list(air_changes.values()), "ground_changes": ground, "ground_candidates": candidates,
                   "ruling": ruling.strip(), "counter_changes": rows}
        append_event(view.action_history, "airbase_strike", payload, f"{view.mapped_hex_reference(target)} · {hits} airbase hits")
        view.apply_combat_counter_snapshots(rows, "after", images)
        view.stack_changed.emit()
        view.history_changed.emit()
        return payload
