"""Schedule and complete individual ship work at a verified friendly port."""
from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.naval_task_groups import NavalTaskGroups
from game.soviet_naval_maintenance import SovietNavalMaintenance
from rules.foundations import to_fraction
from rules.naval_combat import HIT_POINTS, SURFACE_SHIPS
from rules.naval_service import (CAPITAL_SHIPS, MAJOR_COMBATANTS, DOCKYARD_INITIAL, GAME_TURN_SERVICE, MAJOR_DOCKYARD_OWNERS,
                                 NRP_EVENT, REPAIR_FACILITIES, SERVICE_FACILITIES, SERVICE_KINDS, naval_repair_accounts,
                                 complete_service, dockyard_capacity_check, dockyard_repair_hits, needs_emergency_service,
                                 paid_dockyard_turns, service_mature, service_port_allowed, service_ready)
from rules.naval_task_groups import naval_segment
from rules.turn_sequence import phasing_side


class NavalPortService:
    def __init__(self, view):
        self.view = view
        self.groups = NavalTaskGroups(view)

    def nrp_accounts(self):
        history = self.view.action_history
        return naval_repair_accounts(history["entries"][:history["cursor"]])

    def record_nrp(self, operation, nation, *, ruling, facility=None, reference="", points=None, loss=None):
        from rules.sides import nationality_key

        view, site = self.view, self.view.selected_hex_key
        side, window = phasing_side(view.turn_state), view.movement_window()
        nation = nationality_key(nation)
        if (not view.board_records or view.history_blocked() or window[2] != DOCKYARD_INITIAL or not ruling.strip()
                or side not in ("axis", "allied") or view.campaign_unit_side({"nationality": nation}) != side):
            raise ValueError("Choose the sponsoring nation and review NRP administration in its Initial Phase.")
        row = {"operation": operation, "side": side, "nation": nation, "window": window, "ruling": ruling.strip(),
               "month": [view.turn_state["year"], view.turn_state["month"]]}
        if operation == "receipt":
            row.update(reference=nationality_key(reference), points=str(to_fraction(points)))
            description = "Naval repair point receipt"
        elif operation == "activate":
            port = view.map_definitions.get(site, {}).get("port") or {}
            if (not self.groups.verified_port(site, side) or port.get("facilities") != "Present"
                    or facility not in REPAIR_FACILITIES):
                raise ValueError("Select a verified friendly port with the reviewed repair facility.")
            row.update(site=list(site), facility=facility)
            description = f"Activated {facility} for naval repairs"
        elif operation == "restore_barge":
            outstanding = self.nrp_accounts()[2]
            if loss not in outstanding or outstanding[loss]["nation"] != nation:
                raise ValueError("Choose an unpaid civilian barge loss from the sponsoring nation's ledger.")
            choice = outstanding[loss]
            row.update(loss_action=loss[0], barge=loss[1], points=choice["points"])
            description = f"Restored civilian capacity for {choice['name']}"
        else:
            raise ValueError("Choose an NRP receipt, monthly repair activation, or civilian barge restoration.")
        append_event(view.action_history, NRP_EVENT, row, description)
        view.history_changed.emit()
        return row

    def repair_activation(self, site, side, facility):
        view = self.view
        balances, activated, _ = self.nrp_accounts()
        if side != "axis" or not any(pool[0] == side for pool in balances):
            return {}
        month = view.turn_state["year"], view.turn_state["month"]
        reference = activated.get((side, site, facility, month))
        if not reference:
            raise ValueError("Activate this repair facility for the current month before booking full dockyard repairs.")
        return {"nrp_month": list(month), "nrp_activation": reference}

    def calendar_date(self):
        return [self.view.turn_state[field] for field in ("year", "month", "half")]

    def paid_repair_progress(self, unit, *, ledger=None):
        from game.resource_logistics import ResourceLogistics
        from rules.resources import interrupted_port_turns

        history = self.view.action_history
        work, site = unit["naval_port_work"], unit["hex_key"]
        turn = self.view.turn_state["game_turn"]
        ledger = ResourceLogistics(self.view).stock() if ledger is None else ledger
        outages = interrupted_port_turns(ledger.naval_review_timeline.get(("axis", site), ()), work["start"][0], turn)
        done = paid_dockyard_turns(history["entries"][:history["cursor"]], work, site, "axis", turn,
                                   self.calendar_date(), outages=outages)
        return done, work["ready"] - work["start"][0]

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
                    or code not in SURFACE_SHIPS and not (unit.get("naval_aa_spent") and code in CAPITAL_SHIPS | MAJOR_COMBATANTS)
                    or "flotilla" in (definition.get("unit_type") or "").casefold()
                    or unit.get("naval_readiness")):
                continue
            side = view.campaign_unit_side(definition, unit)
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
        if code not in SURFACE_SHIPS and kind != "rearm_aa":
            raise ValueError("Only AA-only work is available for this ship type here.")
        if kind in ("rearm", "rearm_aa"):
            from game.port_capture import captured_port_service_issue

            if issue := captured_port_service_issue(view, site, side):
                raise ValueError(issue)
        from game.resource_logistics import ResourceLogistics

        logistics = ResourceLogistics(view)
        ledger = logistics.stock()
        review = ledger.naval_reviews.get((side, site))
        if kind != "seaworthy":
            logistics.check_naval_route_supply(site, review)
        stores = {}
        if review and not review["supplied"] and kind == "rearm":
            segment = naval_segment(view.movement_window())
            group = self.groups.states().get(before.get("naval_task_group"), {})
            booked_segment = work["ready"] - 1 if operation == "complete" else segment + int(group.get("segment") == segment)
            service_turn = booked_segment // 4 + 1
            if ledger.continental_rearm_available(side, site, service_turn):
                stores["continental_reserve"] = True
            else:
                stores["base_stores_month"] = [view.turn_state["year"], view.turn_state["month"]]
                port_type = "Small Port" if port_type == "Small Port" else "General Port"
            supplied = True
        if review and not review["supplied"] and kind not in ("seaworthy", "rearm"):
            raise ValueError("Dedicated naval base stores only permit munitioning and seaworthiness work.")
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
        if kind not in ("seaworthy", "rearm_aa") and facility != "None" and operation != "complete" and not stores:
            from game.supply_profiles import profile_at, require_profile_funding
            from rules.sides import nationality_key

            definition = view.load_unit_definitions_lookup().get(before["type_id"], {})
            nation = nationality_key(definition.get("nationality") or "")
            if (profile := profile_at(view, nation, site)) and profile["payload"]["system"] != "continental":
                require_profile_funding(view, nation, site, "naval")
        temporary = before.get("naval_emergency_repair")
        if kind == "dockyard" and temporary and facility != "Naval dockyard":
            raise ValueError("The ship must return to a Naval Dockyard for its full emergency follow-up repairs.")
        emergency_cost = {}
        if operation == "emergency_dockyard":
            if not hits or temporary or major_owner not in MAJOR_DOCKYARD_OWNERS or fp_confirmed is not True:
                raise ValueError("Select a damaged ship, confirm the dockyard's major-power owner, and confirm spending 1 FP.")
            emergency_cost = {"major_owner": major_owner, "fp_spent": 1}
            from game.resource_logistics import ResourceLogistics
            from rules.sides import nationality_key

            nation = nationality_key(major_owner)
            if (side, nation, site) in ResourceLogistics(view).stock().fuel:
                emergency_cost["emergency_fuel_nation"] = nation
        history = view.action_history
        dockyard_capacity_check(history["entries"][:history["cursor"]], {
            "operation": operation, "window": window, "site": list(site),
            "facility": facility, "ship_code": code, "side": side, "counter_changes": [{"before": before}], **emergency_cost,
        })
        roll = None
        activation = {}
        arrived_now = False
        if operation == "complete":
            if not work or not service_mature(work, window):
                raise ValueError("The ship's port work has not finished.")
            if calendar := work.get("paid_calendar"):
                if facility != calendar["facility"]:
                    raise ValueError("Complete the paid repair at its originally booked facility.")
                done, needed = self.paid_repair_progress(before, ledger=ledger)
                if done < needed:
                    raise ValueError(f"Paid dockyard work has completed {done} of {needed} repair turns with supply.")
                activation = {"nrp_completion_date": self.calendar_date(), "nrp_paid_turns": done}
            after = complete_service(before)
            label = "Completed"
        else:
            if work or kind not in SERVICE_KINDS:
                raise ValueError("Complete the ship's current port work before starting another job.")
            if kind == "seaworthy" and not needs_emergency_service(before, code, protection):
                raise ValueError("Emergency seaworthiness work applies to a capital ship or major combatant down to one hull point.")
            if kind == "rearm" and not (before.get("naval_ammo_spent") or before.get("naval_torpedo_spent")
                                        or before.get("naval_asw_spent") or before.get("naval_aa_spent")):
                raise ValueError("This ship has no expended naval ammunition to replenish.")
            if kind == "rearm_aa" and not before.get("naval_aa_spent"):
                raise ValueError("This ship has no expended AA ammunition to replenish.")
            if kind == "dockyard" and not dockyard_repair_hits(before):
                raise ValueError("Select a ship with combat damage for dockyard repair.")
            if kind == "fuel_damage" and not before.get("naval_fuel_repair_turns"):
                raise ValueError("Select a ship with recorded damage from fuel-depleted sailing.")
            if kind == "dockyard":
                activation = self.repair_activation(site, side, facility)
                roll = view.dice_service.roll("2D10", manual_faces=manual_faces, purpose="Dockyard repair duration")
            group = self.groups.states().get(before.get("naval_task_group"), {})
            arrived_now = kind not in GAME_TURN_SERVICE and group.get("segment") == naval_segment(window)
            recovery_until = group.get("recovery_until", 0) if kind == "rearm_aa" else 0
            ready = service_ready(kind, window, roll["value"] if roll else None, dockyard_repair_hits(before), arrived_now,
                                  fuel_damage=before.get("naval_fuel_repair_turns", 0), recovery_until=recovery_until)
            after = {**before, "naval_port_work": {"kind": kind, "start": window, "ready": ready}}
            if activation:
                activation["nrp_start_date"] = self.calendar_date()
                after["naval_port_work"]["paid_calendar"] = {"start_date": activation["nrp_start_date"], "facility": facility}
            if support:
                after["naval_port_work"]["support"] = support
            label = "Started"
        snapshot = {"unit_id": uid, "before": before, "after": after}
        row = {"window": window, "site": list(site), "side": side, "operation": operation, "ship_code": code,
               "protection": protection, "port_type": port_type, "facility": facility, "supplied": supplied,
               "roll": roll, "arrived_now": arrived_now, "ruling": ruling.strip(), "counter_changes": [snapshot],
               "phasing_side": phasing_side(view.turn_state), **emergency_cost, **stores, **activation}
        if support:
            row["support"] = support
        if operation == "rearm_aa" and recovery_until:
            row["recovery_until"] = recovery_until
        pixmap = face_pixmap(after, view.counter_project_dir)
        append_event(view.action_history, "naval_port_service", row, f"{label} {kind} work for {before['name']}")
        view.apply_combat_counter_snapshots([snapshot], "after", {uid: pixmap})
        view.stack_changed.emit()
        view.history_changed.emit()
        return after.get("naval_port_work")
