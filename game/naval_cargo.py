"""Move ground counters and LP/GSP into and out of an NSP convoy's manifest."""
from copy import deepcopy
from uuid import uuid4
from counters.counter_faces import face_pixmap, flipped_instance
from counters.counter_state import stack_ids
from game.action_history import append_event
from game.naval_task_groups import NavalTaskGroups
from game.pursuit import active_entries, present_at_segment_start, reserve_for
from rules.convoy_scatter import lose_lift_step
from rules.foundations import to_fraction
from rules.coastal_artillery import emplacement_movement_reason
from rules.movement import MOVEMENT_MODE_MULTIPLIERS, classify_ground_unit_movement
from rules.naval_cargo import (barge_beach_booking, barge_load, barge_shipment, barge_transhipment, convoy_booking, embarked_points,
                              lc_beach_booking, nsp_capacity, surviving_srp)
from rules.movement_sequence import PURSUIT
from rules.replacements import BRANCHES, chart_cost
from rules.sides import nationality_key
from rules.artillery_effects import ARTILLERY_HQ_TYPES, ground_face_type
from rules.terminal_supply import quartermaster_movement_issue, terminal_faces
from rules.turn_sequence import phasing_side, unit_stacking_points


def reduced_embarked_unit(view, unit, item):
    if item.get("terminal"):
        raise ValueError("Review the disposition of the packed supply terminal after this partial loss of lift.")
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


def roll_convoy_lift_losses(view, group_id, cargo, capacity, lost, roll):
    remaining = dict(cargo)
    changes, rolls, ground = {}, [], []

    def digit():
        die = roll()
        rolls.append(die)
        return die["faces"][0]

    def ground_loss(item):
        uid = item["unit_id"]
        before = view.units[uid]
        current = changes.get(uid, {}).get("after", before)
        if current.get("naval_cargo") != group_id or current["hex_key"] is not None:
            raise ValueError("The embarked counter must match the naval convoy manifest.")
        after, surviving = (None, None) if lost == capacity else reduced_embarked_unit(view, current, item)
        changes[uid] = {"unit_id": uid, "before": before, "after": after}
        ground.append({"unit_id": uid, "cargo": surviving, "counter": after,
                       "sp": str(to_fraction(item["sp"]) - embarked_points(surviving))})
        return surviving

    for step in range(lost):
        lose_lift_step(remaining, capacity - step, digit, ground_loss)
    return remaining, rolls, ground, list(changes.values())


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
        if sea not in ("Calm", "Rough", "Stormy"):
            raise ValueError("Review the sea condition before landing supplies at this beach.")
        if sea == "Stormy" and craft_kind == "LB":
            raise ValueError("Landing barges at sea are lost in Stormy conditions (R16a 3.A.5.d.iv.3.e).")
        craft = {}
        used_for_landing = {landing["lc"] for entry in entries if entry["kind"] == "naval_cargo"
                            and (row := entry["payload"])["window"][:2] == window[:2]
                            and (landing := row.get("beach_landing", {})).get("lc")}
        lift = self.shipping_lift(state)
        for uid in state["members"]:
            if uid in used_for_landing:
                continue
            unit = view.units[uid]
            definition = definitions[unit["type_id"]]
            ratings = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
            if ratings.get("ship_type") != craft_kind:
                continue
            if definition.get("review_status") != "Verified":
                raise ValueError("Review each assigned landing craft.")
            capacity = to_fraction((ratings.get("capacity_code") or "").removesuffix("D")) - unit.get("nsp_losses", 0)
            if craft_kind == "LB" and (consignment := unit.get("landing_barge_cargo")):
                if consignment["cargo"]["kind"] == "unit":
                    continue
                capacity -= barge_load(consignment["cargo"], uid)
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
                 "craft": craft, "nsp": sorted(lift), "sea": sea}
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
            if definition.get("review_status") != "Verified":
                raise ValueError("Review the NSP's printed shipping capacity.")
            remaining = nsp_capacity(ratings) - unit.get("nsp_losses", 0)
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

    def barge_lift(self, state):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        lift = {}
        for uid in self.groups.landing_barges(state):
            unit = view.units[uid]
            ratings = definitions[unit["type_id"]]["naval"][view.effective_unit_face(unit)]
            try:
                points = to_fraction((ratings.get("capacity_code") or "").removesuffix("D")) - unit.get("nsp_losses", 0)
            except ValueError:
                continue
            if points > 0:
                lift[uid] = points
        return lift

    def manifest(self, state):
        manifest = dict(state.get("cargo", {}))
        for uid in state.get("members", ()):
            unit = self.view.units.get(uid, {})
            for field in ("tanker_fuel", "landing_barge_cargo"):
                if load := unit.get(field):
                    manifest[load["cargo_id"]] = load["cargo"]
        return manifest

    def landing_cargo(self, state):
        return {reference: cargo for reference, cargo in self.manifest(state).items()
                if cargo.get("landing_barge") and cargo["kind"] == "unit"}

    def lc_lift(self, state):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        lift = {}
        for uid in state["members"]:
            unit = view.units.get(uid, {})
            definition = definitions.get(unit.get("type_id"), {})
            ratings = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
            if (definition.get("review_status") != "Verified" or ratings.get("ship_type") != "LC"
                    or unit.get("hex_key") != tuple(state["site"]) or unit.get("naval_port_work")
                    or unit.get("naval_readiness")):
                continue
            try:
                points = to_fraction((ratings.get("capacity_code") or "").removesuffix("D")) - unit.get("nsp_losses", 0)
            except ValueError:
                continue
            if points > 0:
                lift[uid] = points
        return lift

    def landing_beaches(self, state, side):
        from game.engineer_support import reviewed_beach
        from maps.mapping_fields import terrain_component_verified

        anchor = tuple(state["site"])
        water = self.view.map_definitions.get(anchor, {})
        if state["port"] or water.get("surface") != "Water" or not terrain_component_verified(water):
            return {}
        return {site: direction for site, direction in self.view.movement_neighbors(anchor, {})
                if reviewed_beach(self.view, site, side)}

    def offshore_ground_handling(self, group, ruling, sea, *, landing_craft=False):
        from game.submarine_patrol import mandatory_convoy_checks
        from game.naval_routes import naval_weather

        view, window = self.view, self.groups.require_window()
        before = self.groups.states().get(group)
        side = self.groups.group_side(group)
        if (not before or before["port"] or side != phasing_side(view.turn_state)
                or not ruling.strip() or group in self.groups.engagements()):
            raise ValueError("Choose an available friendly offshore convoy during its own naval segment.")
        if (mandatory_convoy_checks(view, group)
                or any(row["scattering"]["convoy"] == group for row in self.groups.pending_convoy_screens().values())):
            raise ValueError("Resolve pending submarine or screened convoy contacts before unloading.")
        self.groups.check_side_order(side, window)
        anchor = tuple(before["site"])
        sea = naval_weather(view, anchor, zone=before["zone"]).get("sea_condition") or sea
        if sea not in ("Calm", "Rough", "Stormy"):
            raise ValueError("Review the sea condition before handling ground cargo offshore.")
        if sea == "Stormy":
            if landing_craft:
                raise ValueError("Stormy conditions prohibit beach landings (R16a 3.A.5.d.iv.3.d).")
            raise ValueError("Landing barges at sea are lost in Stormy conditions (R16a 3.A.5.d.iv.3.e).")
        return before, window, side, anchor, sea

    def require_uncommitted_craft(self, uid, window):
        if any(entry["kind"] == "naval_cargo" and (beach := entry["payload"].get("beach_support"))
               and entry["payload"]["window"][:2] == window[:2] and uid in beach["craft"]
               for entry in active_entries(self.view)):
            raise ValueError("This craft is committed to landing supplies this Player Turn.")

    def land_ground(self, group, cargo_id, site, *, ruling, sea=None, cliff=None, landing_craft=None):
        from maps.mapping_fields import details_component_verified, reconcile_hexsides

        view = self.view
        before, window, side, anchor, sea = self.offshore_ground_handling(group, ruling, sea, landing_craft=landing_craft is not None)
        site = view.canonical_hex_key(site) if site is not None else None
        beaches = self.landing_beaches(before, side)
        definitions = view.load_unit_definitions_lookup()
        if site not in beaches or site in view.enemy_ground_hexes(side, definitions):
            raise ValueError("Choose an uncontested, reviewed adjacent friendly beach.")
        banks = view.hexside_records(anchor, site, beaches[site])
        a, b = (record if details_component_verified(view.map_definitions.get(bank, {})) else {}
                for bank, record in zip((anchor, site), banks))
        crossing, conflicts = reconcile_hexsides(a, b, ("coastal_cliff",))
        if "coastal_cliff" in conflicts:
            raise ValueError("Resolve conflicting coastal cliff evidence before landing.")
        if crossing.get("coastal_cliff") in ("Present", "None", "Absent", "N/A"):
            cliff = crossing["coastal_cliff"] == "Present"
        if type(cliff) is not bool:
            raise ValueError("Review whether the selected shoreline has a coastal cliff.")
        landing = {"anchor": list(anchor), "sea": sea, "cliff": cliff}
        changes = []
        if landing_craft is None:
            cargo = self.landing_cargo(before).get(cargo_id)
            if not cargo:
                raise ValueError("Choose an eligible ground counter already aboard a landing barge.")
            barge = cargo["landing_barge"]
            self.require_uncommitted_craft(barge, window)
            capacity = str(self.barge_lift(before).get(barge, 0))
            after, smp, mp = barge_beach_booking(before, window, cargo, capacity, landing)
            shipment = barge_shipment(barge)
            craft = view.units[barge]
            unloaded = dict(craft)
            unloaded.pop("landing_barge_cargo")
            changes.append({"unit_id": barge, "before": craft, "after": unloaded})
        else:
            cargo = self.tranship_cargo(before).get(cargo_id)
            lift = self.lc_lift(before)
            if not cargo or not self.shipping_lift(before) or landing_craft not in lift:
                raise ValueError("Choose a reviewed landing craft and light ground cargo aboard NSPs in this convoy.")
            self.require_uncommitted_craft(landing_craft, window)
            capacity = str(lift[landing_craft])
            landing["lc"] = landing_craft
            after, smp, mp = lc_beach_booking(before, window, cargo_id, cargo, capacity, landing)
            shipment = group
        uid = cargo["unit_id"]
        unit, _, _ = self.ground_cargo(uid, side)
        if unit.get("naval_cargo") != shipment:
            raise ValueError("Confirm the ground counter's recorded boarding assignment.")
        occupants = stack_ids(view.units, site)
        stacking = view.evaluate_stacking_at(site, [*occupants, uid], definitions)
        if stacking["status"] != "allowed":
            raise ValueError(stacking["explanation"])
        ashore = self.charge_owning_unit(unit, window, site, side, tactical_cost=mp)
        ashore.pop("naval_cargo")
        ashore.update(hex_key=site, stack_order=max((view.units[resident]["stack_order"] for resident in occupants), default=-1) + 1)
        changes.append({"unit_id": uid, "before": unit, "after": ashore})
        row = {"window": window, "side": side, "site": list(site), "group_id": group, "operation": "unload",
               "cargo_id": cargo_id, "cargo": cargo, "capacity": capacity, "smp": smp, "port_load": "0",
               "before_group": before, "after_group": after, "beach_landing": landing,
               "counter_changes": changes, "ruling": ruling.strip()}
        return self.commit_cargo(row, f"{before['name']} · disembark ground cargo at a friendly beach")

    def tranship_cargo(self, state):
        return {reference: cargo for reference, cargo in state.get("cargo", {}).items()
                if cargo["kind"] == "unit" and not cargo.get("terminal")}

    def empty_barges(self, state):
        return {uid: points for uid, points in self.barge_lift(state).items()
                if not self.view.units[uid].get("landing_barge_cargo")}

    def tranship_ground(self, group, cargo_id, barge, *, ruling, sea=None):
        view = self.view
        before, window, side, anchor, sea = self.offshore_ground_handling(group, ruling, sea)
        if not (original := self.tranship_cargo(before).get(cargo_id)) or not self.shipping_lift(before):
            raise ValueError("Choose an eligible ground counter aboard NSPs in this convoy.")
        if (capacity := self.empty_barges(before).get(barge)) is None:
            raise ValueError("Choose a reviewed empty landing barge in this convoy.")
        self.require_uncommitted_craft(barge, window)
        cargo = {**original, "landing_barge": barge}
        after, smp = barge_transhipment(before, window, cargo_id, cargo, capacity, sea)
        uid = cargo["unit_id"]
        unit, _, _ = self.ground_cargo(uid, side)
        if unit.get("naval_cargo") != group:
            raise ValueError("Confirm the ground counter's recorded NSP consignment.")
        transferred = self.charge_owning_unit(unit, window, anchor, side, tactical_cost=4)
        transferred["naval_cargo"] = barge_shipment(barge)
        craft = view.units[barge]
        load = {"cargo_id": cargo_id, "cargo": cargo}
        changes = [{"unit_id": barge, "before": craft, "after": {**craft, "landing_barge_cargo": load}},
                   {"unit_id": uid, "before": unit, "after": transferred}]
        row = {"window": window, "side": side, "site": list(anchor), "group_id": group, "operation": "tranship",
               "cargo_id": cargo_id, "cargo": cargo, "capacity": str(capacity), "smp": smp, "sea": sea,
               "before_group": before, "after_group": after, "counter_changes": changes, "ruling": ruling.strip()}
        return self.commit_cargo(row, f"{before['name']} · transfer ground cargo from NSPs into a landing barge")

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
        if reason := quartermaster_movement_issue(unit, definition, face):
            raise ValueError(reason)
        if definition.get("unit_type") == "Supply Terminal":
            if terminal_faces(definition).get("ST") != face or unit.get("terminal_transit") or unit.get("terminal_emplacement"):
                raise ValueError("Pack the supply terminal and finish any pending relocation before shipping it (R16a 15.K.1).")
            return unit, {"kind": "unit", "unit_id": uid, "sp": "10", "multiplier": 1,
                          "terminal": True, "heavy": False}, {}
        movement = classify_ground_unit_movement(definition, active_face=face)
        stacking = unit_stacking_points(definition, active_face=face, for_transport=True, unit=unit)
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
               convert=False, fuel_points=None, base_nsp=None, tender_id=None, terminal_heavy=None, barge_id=None):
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
                if cargo.get("terminal"):
                    if type(terminal_heavy) is not bool:
                        raise ValueError("Review which port handling rate applies to the packed terminal.")
                    cargo["heavy"] = terminal_heavy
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
        if operation == "load" and barge_id is not None:
            cargo["landing_barge"] = barge_id
            barge_load(cargo, barge_id)
        tender = cargo.get("tender")
        barge = cargo.get("landing_barge")
        if operation == "load" and (barge is not None or tender or cargo.get("kind") == "base_stores"):
            manifest = self.manifest(before)
            if (any(item["kind"] == "base_stores" or item.get("tender") for item in manifest.values())
                    or manifest and (tender or cargo.get("kind") == "base_stores")):
                raise ValueError("Unload the convoy's current consignments before mixing them with dedicated stores or tanker fuel.")
        if barge is not None:
            if barge not in self.barge_lift(before):
                raise ValueError("Select a reviewed landing barge in this convoy.")
            unit = view.units[barge]
            updated = dict(unit)
            load = {"cargo_id": cargo_id, "cargo": cargo}
            if operation == "load" and not unit.get("landing_barge_cargo"):
                updated["landing_barge_cargo"] = load
            elif operation == "unload" and unit.get("landing_barge_cargo") == load:
                updated.pop("landing_barge_cargo")
            else:
                raise ValueError("Unload the barge's current consignment before loading another.")
            changes = [{"unit_id": barge, "before": unit, "after": updated}]
        elif tender:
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
            shipment = barge_shipment(barge) if barge is not None else group
            if operation == "load" and unit["hex_key"] != key or operation == "unload" and unit.get("naval_cargo") != shipment:
                raise ValueError("The ground unit must be at the departure port or aboard this convoy.")
            if operation == "load" and not present_at_segment_start(view, side, unit_id, key):
                raise ValueError("The unit must already be in this port at the start of its naval segment (R16a 9.J).")
            if cargo.get("terminal"):
                if out_of_phase:
                    raise ValueError("Review terminal handling in its owner's naval segment.")
                updated = dict(unit)
            elif out_of_phase:
                reserve, remaining = reserve_for(active_entries(view), side, unit_id)
                if remaining is None or remaining < 1:
                    raise ValueError("This counter needs one recorded unused MP from its last owning Pursuit (R16a 9.J.5).")
                handling = {"out_of_phase": {"source": reserve, "remaining_before": str(remaining), "cost": 1}}
                updated = dict(unit)
            else:
                updated = self.charge_owning_unit(unit, window, key, side)
            if operation == "load":
                updated.update(hex_key=None, naval_cargo=shipment)
            else:
                updated.pop("naval_cargo")
                order = max((other["stack_order"] for other in view.units.values() if other["hex_key"] == key), default=-1) + 1
                updated.update(hex_key=key, stack_order=order)
            changes.append({"unit_id": unit_id, "before": unit, "after": updated})
        port = view.map_definitions[key]["port"]["type"]
        capacity = str(self.barge_lift(before)[barge]) if barge is not None else 1 if tender else self.capacity(before)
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
        return self.commit_cargo(row, f"{before['name']} · {operation} convoy cargo")

    def commit_cargo(self, row, description):
        view, changes = self.view, row["counter_changes"]
        pictures = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                    for change in changes if change["after"]["hex_key"] is not None}
        append_event(view.action_history, "naval_cargo", row, description)
        view.apply_combat_counter_snapshots(changes, "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row

    def charge_owning_unit(self, unit, window, site, side, *, tactical_cost=1):
        view = self.view
        pursuit = window[2] == PURSUIT
        ground_window = window if pursuit else [*window[:2], "movement_ground_and_air"]
        prior = view.committed_movement(unit, window=ground_window) or {}
        spent = view.movement_points_spent(unit, window=ground_window)
        if pursuit:
            mode = prior.get("mode", "Pursuit")
            finding = view.pursuit_allowance_for_unit(unit)
            allowance = finding["value"]["movement_points"] if finding["status"] == "allowed" else 0
            debit = tactical_cost
        else:
            allowance, mode = view.counter_movement_allowance(unit, window=ground_window)
            if mode == "Administrative" and (issue := view.administrative_site_issue(site, side)):
                raise ValueError(issue)
            debit = tactical_cost * MOVEMENT_MODE_MULTIPLIERS[mode]
        if spent + debit > allowance:
            if tactical_cost == 1:
                raise ValueError("The ground counter needs one tactical movement point for handling at a port.")
            raise ValueError(f"The ground counter needs {tactical_cost} tactical movement points for this cargo operation.")
        return {**unit, "ground_movement": {"window": ground_window, "mode": mode, "spent": str(spent + debit)}}
