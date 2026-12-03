"""Reviewed target CAS missions and recorded ground-combat support."""
from game.air_transfer import AirMission
from game.action_history import append_event
from counters.counter_faces import face_pixmap
from game.cas_defense import CASDefense
from rules.air_operations import printed_air_range
from rules.air_transport import extended_airlift_available
from rules.close_air_support import CAS_PHASE, cas_ceiling, cas_factors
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
        unit, side, definition, face = self.ready_aircraft(uid)
        ratings = definition.get("aircraft", {}).get(face, {})
        kind = (ratings.get("aircraft_type_code") or "").strip().upper()
        if not kind or kind in ("HB", "NHB", "G", "N/A", "UNKNOWN"):
            raise ValueError("Select an aircraft eligible for operational bombing CAS.")
        code = (ratings.get("capacity_code") or "").strip().upper()
        if not code or code == "UNKNOWN":
            raise ValueError("Review the aircraft's code before assigning CAS.")
        code_t = "T" in code
        printed, reach = to_fraction(ratings.get("close_air_support")), printed_air_range(ratings)
        distance = self.distances(unit["hex_key"], [target], 2 * reach).get(target, 0)
        extended = extended_airlift_available(definition)
        ceiling = cas_ceiling(printed, distance, reach, extended, code_t)
        return unit, side, {"unit_id": uid, "printed": str(printed), "range": str(reach), "distance": distance,
                            "extended": extended, "code_t": code_t, "ceiling": str(ceiling)}

    def record(self, attack_id, side, delivered, *, terrain_multiplier, ruling, manual_faces=None, defense=None, defense_faces=None):
        view = self.view
        attack = next((row for row in pending_ground_attacks(view.turn_state) if row["attack_id"] == attack_id), None)
        if not self.available() or not attack or not delivered or not ruling.strip():
            raise ValueError("Choose a declared attack and review the aircraft's delivered factors during the CAS substep.")
        prior = recorded_cas(view, attack_id)
        phasing = phasing_side(view.turn_state)
        if side in {row["side"] for row in prior} or side == phasing and prior:
            raise ValueError("Pool each side's CAS once per attack, with phasing CAS first.")
        terrain = to_fraction(terrain_multiplier) if side == phasing else 1
        if terrain < 0:
            raise ValueError("The reviewed terrain multiplier cannot be negative.")
        target = tuple(attack["target_hex"])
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
            plan = CASDefense(self, target, side, before, loads, defense)
            survivors, record = plan.resolve(defense_faces)
            before.extend(view.units[uid] for uid in plan.interceptors.values())
            evidence["defense"] = record
        total = sum(to_fraction(row["delivered"]) / (1 if row["code_t"] else 4) for row in loads)
        roll = (view.dice_service.roll("1D10", purpose="CAS fractional rounding", manual_faces=manual_faces)
                if total != floor_whole(total) else None)
        factors = cas_factors(loads, roll["value"] if roll else None)
        window = view.movement_window()
        changes = []
        cas_ids = {load["unit_id"] for load in loads}
        for unit in before:
            uid = unit["unit_id"]
            after = survivors[uid]
            mission = {"kind": "cas" if uid in cas_ids else "interception", "player_turn": window[:2]}
            changes.append({"unit_id": uid, "before": unit, "after": {**after, "last_air_mission": mission} if after else None})
        row = {"window": window, "attack_id": attack_id, "site": list(target), "side": side, "phasing": phasing,
               "terrain_multiplier": str(terrain), "loads": loads, "roll": roll, "factors": factors,
               "ruling": ruling.strip(), "counter_changes": changes, **evidence}
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir) for change in changes if change["after"]}
        append_event(view.action_history, "close_air_support", row, f"{side.title()} · {factors} CAS factors")
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
