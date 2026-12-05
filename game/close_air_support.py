"""Reviewed target CAS missions and recorded ground-combat support."""
from game.air_transfer import AirMission
from game.air_weather import ground_bombing_weather
from game.action_history import append_event
from counters.counter_faces import face_pixmap
from game.cas_defense import CASDefense
from game.combat_sequence import authorize_air_result
from rules.air_operations import printed_air_range, supplied_bombing_factor, unbracketed_code_t
from rules.air_engagement import night_formation
from rules.air_transport import extended_airlift_available
from rules.air_weather import reviewed_ground_bombing_scale
from rules.close_air_support import CAS_PHASE, JU88C6_CONFIGURABLE_T, cas_ceiling, cas_factors, cas_total
from rules.foundations import floor_whole, to_fraction
from rules.turn_sequence import pending_ground_attacks, phasing_side


def recorded_cas(view, attack_id):
    history = view.action_history
    return [entry["payload"] for entry in history["entries"][:history["cursor"]]
            if entry["kind"] == "close_air_support" and entry["payload"]["attack_id"] == attack_id
            and entry["payload"]["window"][:2] == view.movement_window()[:2]]


class CloseAirSupport(AirMission):
    opening_mission = "bombing"
    def available(self):
        return bool(self.view.board_records) and not self.view.history_blocked() and self.view.movement_window()[2] == CAS_PHASE

    def rating(self, uid, target):
        unit, side, definition, face = self.ready_aircraft(uid, target=target)
        ratings = definition.get("aircraft", {}).get(face, {})
        kind = (ratings.get("aircraft_type_code") or "").strip().upper()
        if not kind or kind in ("HB", "NHB", "G", "N/A", "UNKNOWN"):
            raise ValueError("Select an aircraft eligible for operational bombing CAS.")
        code = (ratings.get("capacity_code") or "").strip().upper()
        if not code or code == "UNKNOWN":
            raise ValueError("Review the aircraft's code before assigning CAS.")
        code_t = unbracketed_code_t(code) and unit["type_id"] != JU88C6_CONFIGURABLE_T
        printed = supplied_bombing_factor(ratings.get("close_air_support"), self.view.ground_supply_status(unit))
        reach = printed_air_range(ratings)
        distance = self.flight_distances(unit["hex_key"], [target], 2 * reach, (unit,)).get(target, 0)
        if not distance:
            raise ValueError("Review the CAS route’s range and neutral overflight permissions.")
        extended = extended_airlift_available(definition)
        ceiling = cas_ceiling(printed, distance, reach, extended, code_t)
        return unit, side, {"unit_id": uid, "printed": str(printed), "range": str(reach), "distance": distance,
                            "extended": extended, "code_t": code_t, "dive": kind == "D", "ceiling": str(ceiling)}

    def winter_cas_issue(self, target, defense):
        formation = (defense or {}).get("formation") or {}
        return self.winter_order_issue(target, formation.get("night_region") if night_formation(defense) else None)

    def record(self, attack_id, side, delivered, *, terrain_multiplier, ruling, manual_faces=None, defense=None, defense_faces=None, mission_id=None):
        view = self.view
        attack = next((row for row in pending_ground_attacks(view.turn_state) if row["attack_id"] == attack_id), None)
        if not self.available() or not attack or not delivered or not ruling.strip():
            raise ValueError("Choose a declared attack and review the aircraft's delivered factors during the CAS substep.")
        target = tuple(attack["target_hex"])
        if issue := self.winter_cas_issue(target, defense):
            raise ValueError(issue)
        prior = recorded_cas(view, attack_id)
        phasing = phasing_side(view.turn_state)
        night = night_formation(defense)
        if (any(row["side"] == side and night_formation(row.get("defense"), resolved=True) == night for row in prior)
                or mission_id is None and side == phasing and any(row["side"] != phasing for row in prior)):
            raise ValueError("Pool each side's daylight and night CAS separately, with phasing CAS first.")
        terrain = to_fraction(terrain_multiplier) if side == phasing else 1
        if terrain < 0:
            raise ValueError("The reviewed terrain multiplier cannot be negative.")
        timing = authorize_air_result(view, mission_id, attack_id, side, delivered, defense, terrain)
        before, loads, bases = [], [], {}
        for uid, amount in delivered.items():
            unit, allegiance, ratings = self.rating(uid, target)
            value = to_fraction(amount)
            if side != allegiance or not 0 <= value <= to_fraction(ratings["ceiling"]):
                raise ValueError("Delivered bombing factors must match this side's eligible aircraft and range ceiling.")
            before.append(unit)
            loads.append({**ratings, "delivered": str(value)})
            bases.setdefault(unit["hex_key"], []).append(uid)
        for site, ids in bases.items():
            self.check_launch_capacity(site, side, ids)
        evidence = {}
        survivors = {unit["unit_id"]: unit for unit in before}
        if defense is not None:
            plan = CASDefense(self, target, side, before, loads, defense, attack=attack)
            survivors, record = plan.resolve(defense_faces)
            before.extend(view.units[uid] for uid in plan.participants())
            evidence["defense"] = record
        weather = ground_bombing_weather(view, target, side)
        scale = reviewed_ground_bombing_scale(weather)
        total = cas_total(loads, weather_scale=scale)
        roll = (view.dice_service.roll("1D10", purpose="CAS fractional rounding", manual_faces=manual_faces)
                if total != floor_whole(total) else None)
        factors = cas_factors(loads, roll["value"] if roll else None, weather_scale=scale)
        window = view.movement_window()
        changes = []
        for unit in before:
            uid = unit["unit_id"]
            after = survivors[uid]
            kind = plan.mission_kind(uid, "cas") if defense is not None else "cas"
            mission = {"kind": kind, "player_turn": window[:2]}
            changes.append({"unit_id": uid, "before": unit, "after": {**after, "last_air_mission": mission} if after else None})
        row = {"window": window, "attack_id": attack_id, "site": list(target), "side": side, "phasing": phasing,
               "terrain_multiplier": str(terrain), "loads": loads, "roll": roll, "factors": factors,
               "weather_adjustment": weather,
               "ruling": ruling.strip(), "counter_changes": changes, **evidence, **timing}
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir) for change in changes if change["after"]}
        append_event(view.action_history, "close_air_support", row, f"{side.title()} · {factors} CAS factors")
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
