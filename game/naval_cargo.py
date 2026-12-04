"""Move ground counters and LP/GSP into and out of an NSP convoy's manifest."""
from copy import deepcopy
from uuid import uuid4
from counters.counter_faces import face_pixmap, flipped_instance
from game.action_history import append_event
from game.naval_task_groups import NavalTaskGroups
from game.pursuit import active_entries, present_at_segment_start, reserve_for
from rules.foundations import to_fraction
from rules.coastal_artillery import emplacement_movement_reason
from rules.movement import MOVEMENT_MODE_MULTIPLIERS, classify_ground_unit_movement
from rules.naval_cargo import convoy_booking, surviving_srp
from rules.movement_sequence import PURSUIT
from rules.replacements import BRANCHES, chart_cost
from rules.sides import nationality_key
from rules.artillery_effects import ARTILLERY_HQ_TYPES, ground_face_type
from rules.turn_sequence import phasing_side, unit_stacking_points


def reduced_embarked_unit(view, unit, item):
    definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
    face = view.effective_unit_face(unit)
    other = "back" if face == "front" else "front"
    faces = definition.get("faces", {})
    current_status = faces.get(face, {}).get("status")
    other_status = faces.get(other, {}).get("status")
    new_unit, reduced = None, None
    if (definition.get("back_appearance") == "Printed image" and current_status != "Reduced"
            and other_status in (None, "", "Unknown")):
        raise ValueError(f"Review the alternate face of {unit['name']} before allocating shipping losses.")
    if current_status == "Full strength" and other_status == "Reduced":
        points = view.combat_stacking_points(definition, other, unit["name"])
        if 0 < points < to_fraction(item["sp"]):
            new_unit, _ = flipped_instance(unit, view.counter_project_dir)
            reduced = {**item, "sp": str(points)}
    retained = to_fraction(reduced["sp"]) if reduced else 0
    if to_fraction(item["sp"]) - retained <= 1:
        return new_unit, reduced
    full = next((name for name, data in faces.items() if data.get("status") == "Full strength"), face)
    full_sp = view.combat_stacking_points(definition, full, unit["name"])
    cost = chart_cost(definition, full, full_sp)
    service = nationality_key(definition.get("service") or "")
    label = nationality_key(definition.get("nationality") or "")
    nation = next((nationality_key(row["name"]) for row in view.player_setup["nations"]
                   if any(nationality_key(name) == label for name in (row["name"], *row.get("aliases", ())))), "")
    if not cost or not service or not nation or not sum(cost.values()):
        raise ValueError(f"Review {unit['name']}'s national service and replacement chart classification before splitting it.")
    shares = {branch: str(cost[branch] / sum(cost.values())) for branch in BRANCHES}
    survivor = surviving_srp(item, nation, service, shares, retained)
    return (new_unit, {**reduced, "companion_srp": survivor}) if reduced else (None, survivor)


class NavalCargo:
    def __init__(self, view):
        self.view = view
        self.groups = NavalTaskGroups(view)

    def capacity(self, state):
        total = sum(self.shipping_lift(state).values())
        if total < 1:
            raise ValueError("Convoy cargo requires at least one reviewed NSP.")
        return total

    def land_beach_supply(self, group, cargo_id, site, quantity, *, craft_kind, ruling, sea=None):
        """Embarked convoy supplies land through a reviewed engineer-supported beach."""
        from game.engineer_support import live_engineer_support, reviewed_beach
        from game.naval_routes import naval_weather
        from rules.engineer_support import beach_delivery_limit

        view, window = self.view, self.groups.require_window()
        entries = active_entries(view)
        side = phasing_side(view.turn_state)
        state = self.groups.states().get(group)
        definitions = view.load_unit_definitions_lookup()
        if (not ruling.strip() or not state or state["port"] or self.groups.group_side(group) != side
                or not reviewed_beach(view, site, side) or site in view.enemy_ground_hexes(side, definitions)
                or tuple(state["site"]) not in {end for end, _ in view.movement_neighbors(site, {})}
                or group in self.groups.engagements()):
            raise ValueError("Choose a friendly convoy anchored beside an uncontested, reviewed beach.")
        self.groups.check_side_order(side, window)
        support = live_engineer_support(view)
        by_role = {row["operation"]: key for key, row in support.items() if row["side"] == side and tuple(row["site"]) == site}
        supply = by_role.get("support_beach_supply")
        if not supply:
            raise ValueError("Assign an Offensive Supply engineer to this beach for the Player Turn.")
        if craft_kind not in ("LC", "LB"):
            raise ValueError("Select landing craft or landing barges for the transhipment.")
        anchor = tuple(state["site"])
        sea = naval_weather(view, anchor, zone=state["zone"]).get("sea_condition") or sea
        if sea == "Stormy" and craft_kind == "LB":
            raise ValueError("Landing barges at sea are lost in Stormy conditions (R16a 3.A.5.d.iv.3.e).")
        craft = {}
        lift = self.shipping_lift(state)
        for uid in state["members"]:
            unit = view.units[uid]
            definition = definitions[unit["type_id"]]
            ratings = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
            if ratings.get("ship_type") != craft_kind:
                continue
            if definition.get("review_status") != "Verified":
                raise ValueError("Review each assigned landing craft.")
            capacity = to_fraction((ratings.get("capacity_code") or "").removesuffix("D")) - unit.get("nsp_losses", 0)
            if capacity > 0:
                craft[uid] = str(capacity)
        if not craft or not lift:
            raise ValueError("Use a supply convoy with reviewed NSPs and eligible landing craft or barges.")
        basing = by_role.get("base_beach_craft")
        if not basing and len(lift) * 4 < len(craft):
            raise ValueError("Provide one NSP per four landing craft or assign permanent beach engineers.")
        if any(entry["kind"] == "naval_task_group" and entry["payload"].get("zones")
               and not entry["payload"].get("hold")
               and entry["payload"]["window"][:2] == window[:2]
               and set(entry["payload"]["after_group"]["members"]) & craft.keys() for entry in entries):
            raise ValueError("Landing craft must be in the sea zone for the entire owning Player Turn.")
        if type(quantity) is not int or quantity <= 0 or quantity > beach_delivery_limit(
                entries, supply, support[supply]["capacity"], window, craft, sea=sea):
            raise ValueError("These GSPs exceed the remaining engineer or landing-craft allowance.")
        original = state.get("cargo", {}).get(cargo_id, {})
        if original.get("kind") != "stock":
            raise ValueError("Select surveyed GSPs already aboard the convoy.")
        cargo = {**original, "lp_thirds": 0, "gsp": str(quantity), "heavy": False}
        capacity = self.capacity(state)
        after, load, smp = convoy_booking(state, window, None, "unload", cargo_id, cargo, capacity, beach=craft_kind)
        beach = {"support_id": supply, "basing_id": basing, "anchor": list(anchor), "craft_kind": craft_kind,
                 "craft": craft, "nsp": sorted(lift)}
        if sea is not None:
            beach["sea"] = sea
        row = {"window": window, "side": side, "site": list(site), "group_id": group, "operation": "unload",
               "cargo_id": cargo_id, "cargo": cargo, "capacity": capacity, "smp": smp, "port_load": str(load),
               "before_group": state, "after_group": after, "beach_support": beach, "counter_changes": [],
               "ruling": ruling.strip()}
        append_event(view.action_history, "naval_cargo", row, f"{quantity} GSP landed · {view.mapped_hex_reference(site)}")
        view.history_changed.emit()
        view.stack_changed.emit()
        return row

    def shipping_lift(self, state):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        lift = {}
        for uid in state["members"]:
            unit = view.units.get(uid)
            if not unit or unit["hex_key"] != tuple(state["site"]):
                raise ValueError("The convoy's manifest has changed.")
            definition = definitions.get(unit["type_id"], {})
            ratings = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
            if ratings.get("ship_type") != "NSP":
                continue
            capacity = to_fraction((ratings.get("capacity_code") or "").removesuffix("D"))
            if definition.get("review_status") != "Verified" or capacity.denominator != 1 or capacity <= 0:
                raise ValueError("Review the NSP's printed shipping capacity.")
            remaining = int(capacity) - unit.get("nsp_losses", 0)
            if remaining <= 0:
                raise ValueError("Remove exhausted NSP counters from the convoy manifest.")
            lift[uid] = remaining
        return lift

    def tanker_tenders(self, state):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        return {uid: view.units[uid] for uid in state.get("members", ()) if uid in view.units
                and (definition := definitions.get(view.units[uid]["type_id"], {})).get("review_status") == "Verified"
                and definition.get("naval", {}).get(view.effective_unit_face(view.units[uid]), {}).get("ship_type") == "ST"}

    def manifest(self, state):
        manifest = dict(state.get("cargo", {}))
        for uid in state.get("members", ()):
            if load := self.view.units.get(uid, {}).get("tanker_fuel"):
                manifest[load["cargo_id"]] = load["cargo"]
        return manifest

    def ground_cargo(self, uid, side):
        view = self.view
        unit = view.units.get(uid)
        from game.resource_logistics import qm_freight_issue

        if reason := qm_freight_issue(view, unit, "Naval"):
            raise ValueError(reason)
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {}) if unit else {}
        if (not unit or definition.get("counter_category") != "Ground unit" or definition.get("review_status") != "Verified"
                or view.campaign_unit_side(definition) != side or unit.get("entrained") or view.overrun_movement_ended(unit)):
            raise ValueError("Select an available reviewed friendly ground unit off the train.")
        if reason := emplacement_movement_reason(unit):
            raise ValueError(reason)
        face = view.effective_unit_face(unit)
        movement = classify_ground_unit_movement(definition, active_face=face)
        stacking = unit_stacking_points(definition, active_face=face, for_transport=True)
        if movement["status"] != "allowed" or stacking["status"] != "allowed" or movement["value"].get("is_rail_only"):
            raise ValueError("Review the ground unit's movement and stacking strength.")
        info = movement["value"]
        sp = stacking["value"]
        raw_sp = to_fraction(sp["sp"] if isinstance(sp, dict) else sp)
        multiplier = 3 if info.get("is_motorised") else 2 if info.get("is_semi_motorised") or info.get("is_cavalry") else 1
        descriptors = definition.get("faces", {}).get(face, {}).get("descriptors", [])
        heavy = (ground_face_type(definition, face) in ARTILLERY_HQ_TYPES or multiplier == 3
                 or bool(info.get("is_semi_motorised")) or any(tag in descriptors for tag in ("Heavy Equipment", "Heavy")))
        return unit, {"kind": "unit", "unit_id": uid, "sp": str(raw_sp), "multiplier": multiplier, "heavy": heavy}, info

    def record(self, group, *, operation, ruling, unit_id=None, cargo_id=None, nation="", lp_thirds=0, gsp="0", theatre="",
               convert=False, fuel_points=None, base_nsp=None, tender_id=None):
        from game.resource_logistics import port_delivery
        from game.supply_profiles import emplaced_terminal

        view, window = self.view, self.groups.require_window()
        key = view.selected_hex_key
        before = self.groups.states().get(group)
        side = self.groups.group_side(group)
        out_of_phase = side != phasing_side(view.turn_state)
        if (not before or not before["port"] or tuple(before["site"]) != key
                or out_of_phase and window[2] != PURSUIT
                or not self.groups.verified_port(key, side) or not ruling.strip()):
            raise ValueError("Use a convoy in the moving side's verified friendly port and record the handling evidence.")
        control, _ = view.assess_hex_occupation(key)
        if (control and control != side) or key in view.enemy_ground_hexes(side, view.load_unit_definitions_lookup()):
            raise ValueError("Use an uncontested friendly port for ordinary convoy cargo.")
        self.groups.check_side_order(side, window)
        if operation == "unload":
            cargo = self.manifest(before).get(cargo_id)
            if cargo is None:
                raise ValueError("Choose a consignment aboard this convoy.")
            if cargo.get("evacuation"):
                raise ValueError("Discharge evacuation SRPs through Amphibious Evacuation during the second naval segment.")
            unit_id = cargo.get("unit_id")
        elif operation == "load":
            cargo_id = uuid4().hex
            if unit_id:
                _, cargo, _ = self.ground_cargo(unit_id, side)
            else:
                nation = nationality_key(nation)
                if not any(nation == nationality_key(item["name"]) for item in view.campaign_identity().nations_on(side)):
                    raise ValueError("Choose a campaign nation supplying these stockpiles.")
                if fuel_points is not None:
                    cargo = {"kind": "fuel", "nation": nation, "fuel_points": str(to_fraction(fuel_points)), "heavy": False}
                    if tender_id:
                        cargo["tender"] = tender_id
                elif base_nsp is not None:
                    cargo = {"kind": "base_stores", "nation": nation, "nsp": base_nsp, "origin": list(key), "heavy": False}
                else:
                    cargo = {"kind": "stock", "nation": nation, "lp_thirds": lp_thirds, "gsp": str(to_fraction(gsp)),
                             "heavy": lp_thirds > 0}
                    if lp_thirds and emplaced_terminal(view, nation, key):
                        cargo["from_terminal"] = True
        else:
            raise ValueError("Choose loading or unloading.")
        changes = []
        handling = {}
        tender = cargo.get("tender")
        if tender:
            unit = self.tanker_tenders(before).get(tender)
            if not unit or unit["hex_key"] != key:
                raise ValueError("Choose the verified type ST tanker at this port.")
            load = {"cargo_id": cargo_id, "cargo": cargo}
            updated = dict(unit)
            if operation == "load" and not unit.get("tanker_fuel"):
                updated["tanker_fuel"] = load
            elif operation == "unload" and unit.get("tanker_fuel") == load:
                updated.pop("tanker_fuel")
            else:
                raise ValueError("Unload the tender's current fuel consignment before loading another.")
            changes = [{"unit_id": tender, "before": unit, "after": updated}]
        elif operation == "load" and any(item.get("tender") for item in self.manifest(before).values()):
            raise ValueError("Unload the type ST tanker before taking on other group cargo.")
        if unit_id:
            unit, _, _ = self.ground_cargo(unit_id, side)
            if operation == "load" and unit["hex_key"] != key or operation == "unload" and unit.get("naval_cargo") != group:
                raise ValueError("The ground unit must be at the departure port or aboard this convoy.")
            if operation == "load" and not present_at_segment_start(view, side, unit_id, key):
                raise ValueError("The unit must already be in this port at the start of its naval segment (R16a 9.J).")
            if out_of_phase:
                reserve, remaining = reserve_for(active_entries(view), side, unit_id)
                if remaining is None or remaining < 1:
                    raise ValueError("This counter needs one recorded unused MP from its last owning Pursuit (R16a 9.J.5).")
                handling = {"out_of_phase": {"source": reserve, "remaining_before": str(remaining), "cost": 1}}
                updated = dict(unit)
            else:
                updated = self.charge_owning_unit(unit, window, key, side)
            if operation == "load":
                updated.update(hex_key=None, naval_cargo=group)
            else:
                updated.pop("naval_cargo")
                order = max((other["stack_order"] for other in view.units.values() if other["hex_key"] == key), default=-1) + 1
                updated.update(hex_key=key, stack_order=order)
            changes = [{"unit_id": unit_id, "before": unit, "after": updated}]
        port = view.map_definitions[key]["port"]["type"]
        capacity = 1 if tender else self.capacity(before)
        after, port_load, smp = convoy_booking(before, window, port, operation, cargo_id, cargo, capacity)
        row = {"window": window, "side": side, "site": list(key), "group_id": group, "operation": operation,
               "cargo_id": cargo_id, "cargo": cargo, "port_type": port, "capacity": capacity, "smp": smp,
               "port_load": str(port_load), "before_group": before, "after_group": after,
               "counter_changes": deepcopy(changes), "ruling": ruling.strip(), **handling}
        if cargo["kind"] == "base_stores":
            row["month"] = [view.turn_state["year"], view.turn_state["month"]]
        if cargo["kind"] == "srp":
            if not any(nationality_key(item["name"]) == cargo["nation"]
                       for item in view.campaign_identity().nations_on(side)):
                raise ValueError("The receiving convoy must belong to the SRP shipment's side.")
            row["theatre"] = nationality_key(theatre)
        if operation == "unload" and cargo["kind"] == "stock":
            row.update(port_delivery(view, cargo["nation"], key, cargo["lp_thirds"],
                                     from_terminal=cargo.get("from_terminal"), convert=convert))
        pictures = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                    for change in changes if change["after"]["hex_key"] is not None}
        append_event(view.action_history, "naval_cargo", row, f"{before['name']} · {operation} convoy cargo")
        view.apply_combat_counter_snapshots(changes, "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row

    def charge_owning_unit(self, unit, window, site, side):
        view = self.view
        pursuit = window[2] == PURSUIT
        ground_window = window if pursuit else [*window[:2], "movement_ground_and_air"]
        prior = view.committed_movement(unit, window=ground_window) or {}
        spent = view.movement_points_spent(unit, window=ground_window)
        if pursuit:
            mode = prior.get("mode", "Pursuit")
            finding = view.pursuit_allowance_for_unit(unit)
            allowance = finding["value"]["movement_points"] if finding["status"] == "allowed" else 0
            debit = 1
        else:
            allowance, mode = view.counter_movement_allowance(unit, window=ground_window)
            if mode == "Administrative" and (issue := view.administrative_site_issue(site, side)):
                raise ValueError(issue)
            debit = MOVEMENT_MODE_MULTIPLIERS[mode]
        if spent + debit > allowance:
            raise ValueError("The ground counter needs one tactical movement point for handling at a port.")
        return {**unit, "ground_movement": {"window": ground_window, "mode": mode, "spent": str(spent + debit)}}
