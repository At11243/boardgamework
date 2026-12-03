"""Schedule and complete individual ship work at a verified friendly port."""
from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.naval_task_groups import NavalTaskGroups
from game.soviet_naval_maintenance import SovietNavalMaintenance
from rules.foundations import to_fraction
from rules.naval_combat import HIT_POINTS, SURFACE_SHIPS
from rules.naval_service import (DOCKYARD_INITIAL, GAME_TURN_SERVICE, MAJOR_DOCKYARD_OWNERS, SERVICE_FACILITIES, SERVICE_KINDS,
                                 complete_service, dockyard_capacity_check, dockyard_repair_hits, needs_emergency_service,
                                 service_mature, service_port_allowed, service_ready)
from rules.naval_task_groups import naval_segment
from rules.turn_sequence import phasing_side


class NavalPortService:
    def __init__(self, view):
        self.view = view
        self.groups = NavalTaskGroups(view)

    def candidates(self, site):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        groups = self.groups.states()
        for uid, unit in view.units.items():
            if unit["hex_key"] != site:
                continue
            definition = definitions.get(unit["type_id"], {})
            face = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
            code = (face.get("ship_type") or "").strip().upper()
            if (definition.get("counter_category") != "Naval unit" or definition.get("review_status") != "Verified"
                    or code not in SURFACE_SHIPS or "flotilla" in (definition.get("unit_type") or "").casefold()
                    or unit.get("naval_readiness")):
                continue
            side = view.campaign_unit_side(definition)
            if side not in ("axis", "allied") or not self.groups.verified_port(site, side):
                continue
            if group := unit.get("naval_task_group"):
                state = groups.get(group)
                if not state or not state["port"] or tuple(state["site"]) != site or uid not in state["members"]:
                    continue
            yield uid, unit, side, face

    def record(self, uid, operation, *, facility, supplied, ruling, major_owner="", fp_confirmed=False, manual_faces=None):
        view = self.view
        site = view.selected_hex_key
        candidates = {key: (unit, side, face) for key, unit, side, face in self.candidates(site)}
        if uid not in candidates or not ruling.strip():
            raise ValueError("Select an eligible ship in a verified friendly port and record the source evidence.")
        before, side, face = candidates[uid]
        if SovietNavalMaintenance(view).ledger.ships.get(uid, {}).get("refit"):
            raise ValueError("Complete the ship's Soviet gun-lining refit before starting other port work.")
        props = view.map_definitions[site]["port"]
        port_type = props["type"]
        if facility not in SERVICE_FACILITIES or facility != "None" and props.get("facilities") != "Present":
            raise ValueError("Confirm the facility type at a port with a verified naval facility symbol.")
        code = face["ship_type"].strip().upper()
        protection = to_fraction(face.get("protection"))
        if protection.denominator != 1 or not 1 <= protection <= len(HIT_POINTS):
            raise ValueError("Review the ship's printed protection before committing port work.")
        protection = int(protection)
        hits = before.get("naval_hits", 0)
        if hits >= HIT_POINTS[protection - 1]:
            raise ValueError("Review the ship's remaining hull points before committing port work.")
        work = before.get("naval_port_work")
        kind = work["kind"] if operation == "complete" and work else operation
        if kind == "emergency_dockyard":
            window = view.movement_window()
            if (view.history_blocked() or view.turn_state["at_game_turn_start"] or phasing_side(view.turn_state) != side
                    or window[2] != DOCKYARD_INITIAL):
                raise ValueError("Start or release emergency dockyard repairs in the owning Initial Phase administration substep.")
        else:
            window = self.groups.require_window()
            self.groups.check_side_order(side, window)
        support = work.get("support") if operation == "complete" and work else None
        if kind == "seaworthy" and (support or not service_port_allowed(kind, code, port_type, facility)):
            available = self.groups.emergency_support(site, side)
            if support:
                if available.get(support["unit_id"]) != support["code"]:
                    raise ValueError("The tender supporting these repairs must remain in port.")
            elif available and operation != "complete":
                support_id = next(iter(available))
                support = {"unit_id": support_id, "code": available[support_id]}
        if not service_port_allowed(kind, code, port_type, facility, support):
            raise ValueError("This port or naval facility cannot perform the selected work.")
        if kind != "seaworthy" and supplied is not True:
            raise ValueError("Confirm the port's replenishment or repair supply.")
        temporary = before.get("naval_emergency_repair")
        if kind == "dockyard" and temporary and facility != "Naval dockyard":
            raise ValueError("The ship must return to a Naval Dockyard for its full emergency follow-up repairs.")
        emergency_cost = {}
        if operation == "emergency_dockyard":
            if not hits or temporary or major_owner not in MAJOR_DOCKYARD_OWNERS or fp_confirmed is not True:
                raise ValueError("Select a damaged ship, confirm the dockyard's major-power owner, and confirm spending 1 FP.")
            emergency_cost = {"major_owner": major_owner, "fp_spent": 1}
        history = view.action_history
        dockyard_capacity_check(history["entries"][:history["cursor"]], {
            "operation": operation, "window": window, "site": list(site),
            "counter_changes": [{"before": before}], **emergency_cost,
        })
        roll = None
        arrived_now = False
        if operation == "complete":
            if not work or not service_mature(work, window):
                raise ValueError("The ship's port work has not finished.")
            after = complete_service(before)
            label = "Completed"
        else:
            if work or kind not in SERVICE_KINDS:
                raise ValueError("Complete the ship's current port work before starting another job.")
            if kind == "seaworthy" and not needs_emergency_service(before, code, protection):
                raise ValueError("Emergency seaworthiness work applies to a capital ship or major combatant down to one hull point.")
            if kind == "rearm" and not (before.get("naval_ammo_spent") or before.get("naval_torpedo_spent")):
                raise ValueError("This ship has no gunnery or torpedo ammunition to replenish.")
            if kind == "dockyard" and not dockyard_repair_hits(before):
                raise ValueError("Select a ship with combat damage for dockyard repair.")
            if kind == "fuel_damage" and not before.get("naval_fuel_repair_turns"):
                raise ValueError("Select a ship with recorded damage from fuel-depleted sailing.")
            if kind == "dockyard":
                roll = view.dice_service.roll("2D10", manual_faces=manual_faces, purpose="Dockyard repair duration")
            group = self.groups.states().get(before.get("naval_task_group"), {})
            arrived_now = kind not in GAME_TURN_SERVICE and group.get("segment") == naval_segment(window)
            ready = service_ready(kind, window, roll["value"] if roll else None, dockyard_repair_hits(before), arrived_now,
                                  fuel_damage=before.get("naval_fuel_repair_turns", 0))
            after = {**before, "naval_port_work": {"kind": kind, "start": window, "ready": ready}}
            if support:
                after["naval_port_work"]["support"] = support
            label = "Started"
        snapshot = {"unit_id": uid, "before": before, "after": after}
        row = {"window": window, "site": list(site), "side": side, "operation": operation, "ship_code": code,
               "protection": protection, "port_type": port_type, "facility": facility, "supplied": supplied,
               "roll": roll, "arrived_now": arrived_now, "ruling": ruling.strip(), "counter_changes": [snapshot], **emergency_cost}
        if support:
            row["support"] = support
        pixmap = face_pixmap(after, view.counter_project_dir)
        append_event(view.action_history, "naval_port_service", row, f"{label} {kind} work for {before['name']}")
        view.apply_combat_counter_snapshots([snapshot], "after", {uid: pixmap})
        view.stack_changed.emit()
        view.history_changed.emit()
        return after.get("naval_port_work")
