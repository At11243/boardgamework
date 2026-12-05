"""Campaign transactions for the reviewed Rule 18 strategic map."""
from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.air_transfer import AirMission
from game.naval_task_groups import NavalTaskGroups
from game.rail_work import RailNetwork, RailWork, rail_influence_issue
from game.resource_logistics import qm_freight_issue
from game.supply_profiles import port_class
from game.turn_handoff import airborne_before_return
from rules.foundations import to_fraction
from rules.movement import MOVEMENT_MODE_MULTIPLIERS, classify_campaign_movement
from rules.naval_combat import SURFACE_SHIPS
from rules.opening_setup import opening_movement_restriction
from rules.rail_capacity import CapacityLedger, capacity_load, charged_networks, compact_networks
from rules.soviet_rail import factory_engineer_assignment_issue
from rules.supply import ground_supply_effects
from rules.strategic_map import (STRATEGIC_RAIL_MOVE, STRATEGIC_REVIEW, STRATEGIC_SOURCE, STRATEGIC_SWITCH,
                                 at_base, docked_switch_survivors, rail_spending, rail_transfer_result, state, strategic_rail_quote,
                                 strategic_rate)
from rules.turn_sequence import phasing_side, unit_stacking_points


class StrategicMap:
    def __init__(self, view):
        self.view = view

    def entries(self):
        history = self.view.action_history
        return history["entries"][:history["cursor"]]

    def reviewed(self):
        return state(self.entries())

    def context(self, ruling):
        view = self.view
        if not view.board_records or view.history_blocked() or not ruling.strip():
            raise ValueError("Load the campaign, finish active tools, and enter the strategic map evidence.")
        return {"window": view.movement_window(), "side": phasing_side(view.turn_state), "ruling": ruling.strip()}

    def register_base(self, key, name, zone, services, *, reference, page, ruling, tactical=True,
                      off_map_id="", xy=None, naval_exit=""):
        context = self.context(ruling)
        view = self.view
        site = view.selected_hex_key if tactical else None
        kind = "holding" if "ground" in services else "airbase" if "air" in services else "port"
        if tactical:
            if site is None or not AirMission(view).friendly_owned(site, context["side"]):
                raise ValueError("Select the corresponding friendly tactical hex.")
            if "air" in services and site not in AirMission(view).airbases():
                raise ValueError("Review the corresponding tactical airbase first.")
            if "naval" in services and not port_class(view, site):
                raise ValueError("Review the corresponding tactical port first.")
            props = view.map_definitions.get(site, {})
            if "ground" in services and (
                    "Verified" not in (props.get("details_review_status"), props.get("review_status"))
                    or (props.get("settlement") or {}).get("type") not in (
                        "Small City", "Major City", "Great City", "Point of Interest") and not port_class(view, site)):
                raise ValueError("Confirm the printed city, point of interest, or port at the tactical rail base.")
        ident = ("strategic-tactical:" + ":".join(map(str, site))) if site else off_map_id.strip() or f"holding:{key.strip()}"
        existing = next((record for unit in view.units.values()
                         if (record := unit.get("off_map_location")) and record["id"] == ident), None)
        location = existing or {"id": ident, "kind": kind, "name": name.strip(), "reference": reference.strip(),
                                "hex_key": list(site) if site else None,
                                "source": {"file": "TSWW_PRODUCTON_RULES_V1_6a.pdf", "edition": "1.6a",
                                           "printed_page": 169, "pdf_page": 171}}
        base = {"id": key.strip(), "zone": zone.strip(), "services": list(services), "location": location,
                "owner": context["side"], "xy": list(xy) if xy else None, "naval_exit": naval_exit.strip().upper(),
                "map_source": {**STRATEGIC_SOURCE, "segment": page}, "printed_reference": reference.strip()}
        self.commit(STRATEGIC_REVIEW, {**context, "operation": "base", "base": base, "counter_changes": []},
                    f"Reviewed strategic base · {name.strip()}")

    def register_port_approach(self, base_id, *, ruling):
        context = self.context(ruling)
        base = self.reviewed()[0].get(base_id)
        if not base or "naval" not in base["services"] or base["location"]["hex_key"] is None:
            raise ValueError("Select a registered tactical naval port.")
        if base.get("navigation_hazard"):
            raise ValueError("This port already has a reviewed approach hazard.")
        self.commit(STRATEGIC_REVIEW, {**context, "operation": "approach", "base_id": base_id, "counter_changes": []},
                    f"Reviewed strategic approach hazard · {base['location']['name']}")

    def register_rail(self, origin, destination, gauge, network, high, low, *, ruling):
        self.commit(STRATEGIC_REVIEW, {**self.context(ruling), "operation": "rail", "origin": origin,
                                      "destination": destination, "gauge": gauge, "network": network.strip(),
                                      "high_hexes": high, "low_hexes": low, "counter_changes": []},
                    f"Reviewed strategic rail · {origin} to {destination}")

    def usable_base(self, base, side):
        site = base["location"]["hex_key"]
        return (AirMission(self.view).friendly_owned(tuple(site), side) if site is not None
                else base["owner"] == side)

    def base_for(self, unit, bases):
        return next((base for base in bases.values() if at_base(unit, base)), None)

    def switch(self, uid, *, to_strategic, notified, ruling):
        context = self.context(ruling)
        view = self.view
        before = view.units.get(uid)
        definition = view.load_unit_definitions_lookup().get((before or {}).get("type_id"), {})
        if not before or definition.get("review_status") != "Verified":
            raise ValueError("Select a verified counter at a reviewed corresponding base.")
        side = view.campaign_unit_side(definition)
        base = self.base_for(before, self.reviewed()[0])
        service = {"Air unit": "air", "Naval unit": "naval"}.get(definition.get("counter_category"))
        group = before.get("naval_task_group")
        groups = NavalTaskGroups(view)
        docked = groups.states().get(group) if group else None
        if (not base or base["location"]["hex_key"] is None or side not in ("axis", "allied")
                or service not in base["services"] or not self.usable_base(base, side)
                or before.get("mission") or before.get("naval_cargo")
                or group and not (docked or {}).get("port")
                or service == "air" and (uid in airborne_before_return(view)
                                         or tuple((before.get("air_base") or {}).get("hex_key") or ()) != before["hex_key"])):
            raise ValueError("Switch a based aircraft or in-port ship with a reviewed tactical counterpart and no active mission.")
        showing = before.get("strategic_display") == base["id"]
        if showing == to_strategic or type(notified) is not bool:
            raise ValueError("Select the other map and confirm the opponent notification.")
        group_loss = {}
        if not notified and group:
            rating = definition.get("naval", {}).get(view.effective_unit_face(before), {})
            if (service != "naval" or rating.get("ship_type") not in SURFACE_SHIPS
                    or "flotilla" in (definition.get("unit_type") or "").casefold()
                    or groups.group_side(group) != side or group in groups.engagements()
                    or before.get("naval_port_work")
                    or any(uid in (unit.get("naval_air_home"), unit.get("deck_partner")) for unit in view.units.values())):
                raise ValueError("Resolve vessel work, embarked aircraft, or specialist group membership before recording the loss.")
            group_loss["naval_group_loss"] = {"group_id": group, "before": docked,
                                             "after": docked_switch_survivors(docked, uid, before["hex_key"])}
        after = dict(before) if notified else None
        if after is not None:
            if to_strategic:
                after["strategic_display"] = base["id"]
            else:
                del after["strategic_display"]
        self.commit(STRATEGIC_SWITCH, {**context, "side": side, "base_id": base["id"], "notified": notified,
                                      "to_strategic": to_strategic, **group_loss,
                                      "counter_changes": [{"unit_id": uid, "before": before, "after": after}]},
                    f"{before['name']} · {'switched display' if notified else 'unnotified transfer loss'}")

    def rail_move(self, uid, destination, gauge, *, ruling):
        context = self.context(ruling)
        view = self.view
        window, side = context["window"], context["side"]
        definitions = view.load_unit_definitions_lookup()
        before = view.units.get(uid)
        definition = definitions.get((before or {}).get("type_id"), {})
        if (window[2] != "movement_ground_and_air" or not before or definition.get("review_status") != "Verified"
                or definition.get("counter_category") != "Ground unit" or view.campaign_unit_side(definition) != side
                or before.get("entrained") or view.counter_housed(before) or view.overrun_movement_ended(before)
                or before.get("terminal_transit") or definition.get("unit_type") == "Supply Terminal"):
            raise ValueError("Select an available friendly ground counter in its owning Ground Movement phase.")
        if issue := opening_movement_restriction(before, view.turn_state, by_rail=True):
            raise ValueError(issue)
        if issue := qm_freight_issue(view, before, "Rail") or factory_engineer_assignment_issue(view, uid):
            raise ValueError(issue)
        bases, corridors = self.reviewed()
        origin = self.base_for(before, bases)
        if not origin or destination not in bases:
            raise ValueError("Select a ground counter at a reviewed origin and a distinct receiving base.")

        start_owners, _ = RailNetwork(view).start_owners()
        allowance, mode = view.counter_movement_allowance(before)
        occupants = {}
        for unit in view.units.values():
            occupants.setdefault(unit["hex_key"], []).append(unit)

        def allowed(key):
            base = bases[key]
            if "ground" not in base["services"] or not self.usable_base(base, side):
                return False
            if base["location"]["hex_key"] is None:
                return True
            site = tuple(base["location"]["hex_key"])
            return (start_owners.get(site, side) == side
                    and (mode != "Administrative" or not view.administrative_site_issue(site, side))
                    and not rail_influence_issue(view, site, side, definitions, occupants, moving_id=uid))

        face = view.effective_unit_face(before)
        movement = classify_campaign_movement(definition, before, active_face=face)
        stacking = unit_stacking_points(definition, active_face=face, for_transport=True, unit=before)
        if movement["status"] != "allowed" or stacking["status"] != "allowed":
            raise ValueError("Verify the counter's rail movement and transport size.")
        info = movement["value"]
        rail_only = info["is_rail_only"]
        rate = strategic_rate(info["printed_ma"], rail_only=rail_only)
        if rail_only:
            allowance, mode = 6 * ground_supply_effects(view.ground_supply_status(before))[0], "Tactical"
        if not allowed(origin["id"]):
            raise ValueError("The unit's strategic departure base is unavailable in this movement mode.")
        prior = view.movement_points_spent(before)
        multiplier = MOVEMENT_MODE_MULTIPLIERS[mode]
        available = (allowance - prior) / multiplier
        points_limit = available * rate / 6 if rail_only else (available // 1) * rate
        path, networks, points = strategic_rail_quote(corridors, origin["id"], destination, gauge, points_limit,
                                                      allowed=allowed)
        cost, _ = rail_spending(sum(points), rate, rail_only, multiplier)
        size = stacking["value"]
        load = capacity_load(size["sp"] if isinstance(size, dict) else size,
                             exempt=rail_only or definition.get("unit_type") == "Railway Engineer",
                             cavalry=info.get("is_cavalry"), semi_motorised=info.get("is_semi_motorised"),
                             motorised=info.get("is_motorised"))
        nation = RailWork(view).roster_id(definition.get("nationality"))
        row = {**context, "path": list(path), "gauge": gauge, "rate": rate,
               "mode": mode, "rail_only": rail_only, "printed_ma": info["printed_ma"],
               "points": sum(points), "mode_mp": str(cost), "capacity_sp": str(load),
               "capacity_nation": nation, "capacity_networks": list(networks),
               "capacity_charges": charged_networks(networks) if load else []}
        CapacityLedger(self.entries()).book(row)
        destination_key = bases[destination]["location"]["hex_key"]
        target = tuple(destination_key) if destination_key is not None else None
        order = max((unit["stack_order"] for unit in view.units.values() if unit["hex_key"] == target), default=-1) + 1
        after = rail_transfer_result(before, window=window, base=bases[destination], gauge=gauge, order=order,
                                     mode=mode, spent=prior + cost, load=load, networks=compact_networks(networks))
        self.commit(STRATEGIC_RAIL_MOVE, {**row, "counter_changes": [{"unit_id": uid, "before": before, "after": after}]},
                    f"{before['name']} · strategic rail to {bases[destination]['location']['name']} · {cost} MP")
        return row

    def commit(self, kind, payload, title):
        view = self.view
        changes = payload["counter_changes"]
        pixmaps = {row["unit_id"]: face_pixmap(row["after"], view.counter_project_dir) for row in changes
                   if row["after"] is not None and row["after"]["hex_key"] is not None}
        append_event(view.action_history, kind, payload, title)
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.movement_range_signature = None
        view.stack_changed.emit()
        view.history_changed.emit()
