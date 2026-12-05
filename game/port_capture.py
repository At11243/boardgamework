"""Apply captured-port gates to existing cargo and naval facility workflows."""

from uuid import uuid4

from counters.counter_faces import face_pixmap
from game.action_history import append_event, counter_changes
from maps.mapping_fields import terrain_component_verified
from rules.foundations import to_fraction
from rules.infrastructure_strike import port_damage_history
from rules.naval_combat import HIT_POINTS
from rules.naval_task_groups import surface_group_type
from rules.opening_setup import PORT_BASING_CAPACITY, opening_port_basing, port_basing_entry
from rules.port_capture import (PORT_RESTORATION, PORT_SHIPPING, TRANSPORT_TYPES, captured_port_delivery, demolition_result, port_capture,
                                released_shipping, shipping_outcomes)
from rules.rail import RailState
from rules.turn_sequence import phasing_side


def port_entries(view):
    history = view.action_history
    return history["entries"][:history["cursor"]]


def port_capture_commandos(view, capture, site, entries):
    """R16a 4.C.7.f allows a signed demolition adjustment when commandos accompany the capture."""
    from game.soviet_special_operations import special_forces

    source = next((entry for entry in entries if entry["action_id"] == capture[0]), None)
    if not source:
        return []
    definitions = view.load_unit_definitions_lookup()
    return sorted(change["unit_id"] for change in counter_changes(source)
                  if change["before"] and tuple(change["before"].get("hex_key") or ()) != site
                  and (unit := change["after"]) and tuple(unit.get("hex_key") or ()) == site
                  and (definition := definitions.get(unit["type_id"], {})).get("review_status") == "Verified"
                  and definition.get("counter_category") == "Ground unit"
                  and view.campaign_unit_side(definition, unit) == capture[1] and special_forces(view, unit, definition))


def port_ship_candidates(view, site, owner):
    from game.naval_task_groups import NavalTaskGroups

    definitions = view.load_unit_definitions_lookup()
    groups = NavalTaskGroups(view).states()
    for uid, unit in view.units.items():
        if unit["hex_key"] != site:
            continue
        definition = definitions.get(unit["type_id"], {})
        if definition.get("counter_category") != "Naval unit" or view.campaign_unit_side(definition, unit) == owner:
            continue
        manifest = groups.get(unit.get("naval_task_group"))
        if manifest is None or manifest["port"]:
            yield uid, unit, definition


def resolve_port_shipping(view, *, ruling, anchor=None, escape_fuel=0, cargo_nation=None, barge_sea=None, manual_faces=None):
    from rules.captured_convoy_cargo import (allocate_captured_convoy_cargo, captured_cargo_quantities,
                                             dedicated_tanker_load, loaded_port_barge)
    from rules.naval_cargo import barge_shipment
    from rules.sides import nationality_key

    from game.naval_routes import naval_route_state, naval_weather
    from game.naval_task_groups import NavalTaskGroups

    site, window = view.selected_hex_key, view.movement_window()
    entries = port_entries(view)
    capture = port_capture(entries, site)
    mapped = view.map_definitions.get(site, {})
    if (view.history_blocked() or view.turn_state["at_game_turn_start"] or not ruling.strip()
            or not capture or view.hexes.get(site, {}).get("owner_side") != capture[1]
            or (mapped.get("port") or {}).get("type") not in PORT_BASING_CAPACITY
            or not mapped.get("port_component_verification_source")):
        raise ValueError("Select a verified port captured in play.")
    if any(entry["kind"] == PORT_SHIPPING and entry["payload"]["capture_id"] == capture[0]
           and tuple(entry["payload"]["site"]) == site for entry in entries):
        raise ValueError("The shipping at this capture has already been resolved.")
    side = capture[1]
    anchors, _ = naval_route_state(view)
    zone = anchors.get(site)
    if type(escape_fuel) is not int or escape_fuel < 0:
        raise ValueError("Enter the reviewed remaining fuel for ships escaping independently.")
    if anchor is not None:
        water = view.map_definitions.get(anchor, {})
        if (anchor == site or not zone or anchors.get(anchor) != zone
                or anchor not in view.hexes or water.get("surface") != "Water" or not terrain_component_verified(water)):
            raise ValueError("Review the port and an open-water anchor in its same printed sea zone.")
    groups = NavalTaskGroups(view)
    states, engagements = groups.states(), groups.engagements()
    before_groups, fleet = {}, []
    for uid, unit, definition in sorted(port_ship_candidates(view, site, side), key=lambda item: (item[1]["stack_order"], item[0])):
        if (definition.get("review_status") != "Verified"
                or view.campaign_unit_side(definition, unit) not in ("axis", "allied")):
            raise ValueError(f"Review the identity and naval face of {unit['name']} before rolling.")
        if unit.get("tanker_fuel") and not unit.get("naval_task_group"):
            raise ValueError("A loaded tanker must match a reviewed docked task group.")
        if gid := unit.get("naval_task_group"):
            group = states.get(gid)
            if (not group or not group["port"] or uid not in group["members"] or groups.group_side(gid) == side
                    or gid in engagements):
                raise ValueError("Resolve transit combat and review the affected docked manifests before rolling.")
            before_groups[gid] = group
        face = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
        code = (face.get("ship_type") or "").strip().upper()
        if not code or code == "UNKNOWN":
            raise ValueError(f"Review the printed ship type for {unit['name']}.")
        row = {"unit": unit, "code": code}
        if code == "NSP":
            total = to_fraction((face.get("capacity_code") or "").removesuffix("D"))
            capacity = total - unit.get("nsp_losses", 0)
            if capacity.denominator != 1 or capacity < 1:
                raise ValueError("Review the remaining whole NSPs on the transport counter.")
            row.update(capacity=int(capacity), prize_id=uuid4().hex)
        elif code == "LC":
            row.update(capacity=1, prize_id=uuid4().hex)
        else:
            protection = to_fraction(face.get("protection"))
            if protection.denominator != 1 or not 1 <= protection <= len(HIT_POINTS):
                raise ValueError(f"Review the printed protection for {unit['name']}.")
            row["protection"] = int(protection)
        if code not in ("SSF", "FAS", "RSP", "RF", "SUB"):
            speed = to_fraction(face.get("tactical_speed"))
            surface_group_type([(code, speed)])
            row.update(speed=str(speed), escape_group=uuid4().hex)
        if unit.get("landing_barge_cargo"):
            row["barge_lift"] = str(to_fraction((face.get("capacity_code") or "").removesuffix("D")) - unit.get("nsp_losses", 0))
        fleet.append(row)
    if not fleet:
        raise ValueError("There are no enemy ships in port to resolve.")
    if anchor is None:
        raise ValueError("Review an open-water anchor in the port's sea zone before rolling for escape.")
    if any(ship["code"] == "LB" for ship in fleet):
        barge_sea = naval_weather(view, anchor, zone=zone).get("sea_condition") or barge_sea
        if barge_sea not in ("Calm", "Rough", "Stormy"):
            raise ValueError("Review the escape anchorage's sea conditions before rolling for landing barges.")
    else:
        barge_sea = None
    cargo_passengers = {}
    has_stock = False
    fleet_ids = {ship["unit"]["unit_id"] for ship in fleet}
    for ship in fleet:
        if not (load := loaded_port_barge(ship)):
            continue
        _, cargo = load
        unit = ship["unit"]
        group = before_groups[unit["naval_task_group"]]
        if not set(group["members"]) <= fleet_ids or load[0] in group.get("cargo", {}):
            raise ValueError("Resolve the entire docked manifest carrying the loaded landing barge.")
        if cargo["kind"] == "stock":
            has_stock = True
        else:
            uid = cargo["unit_id"]
            passenger = view.units.get(uid)
            if (not passenger or uid in cargo_passengers or passenger["hex_key"] is not None
                    or passenger.get("naval_cargo") != barge_shipment(unit["unit_id"])):
                raise ValueError("Review the live ground passenger aboard the landing barge.")
            cargo_passengers[uid] = passenger
    for gid, group in before_groups.items():
        ships_here = [ship for ship in fleet if ship["unit"].get("naval_task_group") == gid]
        if group.get("refueling") and {ship["unit"]["unit_id"] for ship in ships_here} != set(group["members"]):
            raise ValueError("Resolve every ship in a refueling group together before rolling.")
        if dedicated_tanker_load(group, ships_here):
            has_stock = True
            continue
        manifest = group.get("cargo", {})
        if not manifest:
            continue
        if {ship["unit"]["unit_id"] for ship in ships_here} != set(group["members"]):
            raise ValueError("Resolve every member of the loaded convoy in the captured port together.")
        capacity = sum(ship["capacity"] for ship in ships_here if ship["code"] == "NSP")
        if not capacity or allocate_captured_convoy_cargo(manifest, capacity)[1]:
            raise ValueError("Review the original NSP lift and ordinary cargo before resolving the capture.")
        for item in manifest.values():
            if item["kind"] in ("stock", "fuel"):
                has_stock = True
            if item["kind"] == "unit":
                uid = item.get("unit_id")
                unit = view.units.get(uid)
                if not unit or uid in cargo_passengers or unit.get("naval_cargo") != gid or unit["hex_key"] is not None:
                    raise ValueError("Review each live ground counter aboard the recorded convoy.")
                cargo_passengers[uid] = unit
    if has_stock:
        nations = {nationality_key(item["name"]) for item in view.campaign_identity().nations_on(side)}
        cargo_nation = nationality_key(cargo_nation) if cargo_nation else next(iter(nations)) if len(nations) == 1 else None
        if cargo_nation not in nations:
            raise ValueError("Choose the capturing nation that will receive any recovered supplies and fuel.")
    types = [code for code in TRANSPORT_TYPES if any(ship["code"] == code for ship in fleet)]
    combatants = [ship for ship in fleet if ship["code"] not in TRANSPORT_TYPES]
    if manual_faces is not None and len(manual_faces) != len(types) + len(combatants):
        raise ValueError("Supply one D10 digit per transport type and per combatant.")
    digits = iter(manual_faces) if manual_faces is not None else None

    def roll(label):
        return view.dice_service.roll("1D10", manual_faces=[next(digits)] if digits is not None else None, purpose=label)

    transport_rolls = {code: roll(f"Port capture · {code}") for code in types}
    for ship in combatants:
        ship["roll"] = roll(f"Port capture · {ship['unit']['name']}")
    order = max((unit["stack_order"] for unit in view.units.values() if unit["hex_key"] == anchor), default=-1) + 1
    row = {"operation": "resolve", "site": list(site), "window": window, "side": side, "capture_id": capture[0],
           "ruling": ruling.strip(), "fleet": fleet, "transport_rolls": transport_rolls, "before_groups": before_groups,
           "anchor": list(anchor), "zone": zone, "escape_order": order, "escape_fuel": escape_fuel}
    if interrupted := sorted(gid for gid, group in before_groups.items() if group.get("refueling")):
        row["interrupted_refueling"] = interrupted
    if barge_sea:
        row["barge_sea"] = barge_sea
    if cargo_passengers:
        row["cargo_passengers"] = cargo_passengers
    changes, after_groups, _, results, losses = shipping_outcomes(row)
    if losses:
        row["captured_cargo"] = losses
        quantities = captured_cargo_quantities(losses)
        if quantities["lp_thirds"] or to_fraction(quantities["gsp"]) or to_fraction(quantities["fuel_points"]):
            ready = window[0] + int(side == phasing_side(view.turn_state) or window[1] == 1)
            row["cargo_recovery"] = {**quantities, "nation": cargo_nation, "ready_turn": ready}
    row.update(counter_changes=changes, after_groups=after_groups, results=results)
    return commit_shipping(view, row, f"Captured shipping · {view.mapped_hex_reference(site)}")


def release_port_shipping(view, source_id, *, ruling):
    from game.naval_task_groups import NavalTaskGroups

    entries = port_entries(view)
    site, window = view.selected_hex_key, view.movement_window()
    side = phasing_side(view.turn_state)
    source = next((entry["payload"] for entry in entries if entry["action_id"] == source_id
                   and entry["kind"] == PORT_SHIPPING and entry["payload"]["operation"] == "resolve"), None)
    if (view.history_blocked() or not ruling.strip() or not source or side != source["side"]
            or window[2] != "initial_administration" or not NavalTaskGroups(view).verified_port(site, side)):
        raise ValueError("Select the nearest verified friendly port and review the prize during Initial Administration.")
    _, _, prizes, _, _ = shipping_outcomes(source)
    if not prizes:
        raise ValueError("This capture yielded no transport prizes.")
    if any(uid in view.units for uid in prizes):
        raise ValueError("These prizes have already entered play.")
    props = view.map_definitions[site]
    port_type = props["port"]["type"]
    capacity = port_damage_history(entries).military_capacity(site, window[0], PORT_BASING_CAPACITY[port_type])
    definitions = view.load_unit_definitions_lookup()
    residents = [unit for unit in view.units.values() if unit["hex_key"] == site]
    counted = []
    for unit in [*residents, *prizes.values()]:
        definition, face = definitions.get(unit["type_id"], {}), view.effective_unit_face(unit)
        if definition.get("naval", {}).get(face, {}).get("ship_type") != "NSP":
            counted.append(port_basing_entry(definition, face, unit))
    status, reason = opening_port_basing(props, counted, capacity_override=capacity)
    if status != "Ready":
        raise ValueError(reason)
    first = max((unit["stack_order"] for unit in view.units.values() if unit["hex_key"] == site), default=-1) + 1
    changes = [{"unit_id": uid, "before": None, "after": released_shipping(prize, site, first + i)}
               for i, (uid, prize) in enumerate(prizes.items())]
    return commit_shipping(view, {"operation": "release", "site": source["site"], "destination": list(site),
                                 "window": window, "side": side, "capture_id": source["capture_id"],
                                 "source_id": source_id, "ruling": ruling.strip(), "counter_changes": changes},
                           f"Released captured shipping · {view.mapped_hex_reference(site)}")


def commit_shipping(view, row, description):
    changes = row["counter_changes"]
    pictures = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                for change in changes if change["after"] and change["after"]["hex_key"] is not None}
    append_event(view.action_history, PORT_SHIPPING, row, description)
    view.apply_combat_counter_snapshots(changes, "after", pictures)
    view.stack_changed.emit()
    view.history_changed.emit()
    return row


def port_access_issue(view, site, side):
    entries = port_entries(view)
    capture = port_capture(entries, site)
    if capture and capture[1] == side and RailState(entries, view.turn_state).turn_starts.get(side, (0, 0)) <= capture[2]:
        return "The captured port opens during the new owner's next Initial Phase (R16a 4.C.7.a)."
    return ""


def captured_port_rail_route(view, source, site, side):
    """Trace an operating high-capacity railway from the marked supply source."""
    from game.rail_work import RailNetwork, rail_influence_issue
    from rules.rail import RAIL_TYPES, rail_paths

    if source is None or source == site or view.hexes.get(source, {}).get("owner_side") != side:
        return ()
    rail = RailNetwork(view)
    definitions = view.load_unit_definitions_lookup()
    enemies = view.enemy_ground_hexes(side, definitions)
    occupants, allowed_sites = {}, {}
    for unit in view.units.values():
        occupants.setdefault(unit["hex_key"], []).append(unit)

    def allowed(key):
        if key not in allowed_sites:
            allowed_sites[key] = (key not in enemies and view.hexes.get(key, {}).get("owner_side") == side
                                  and not rail_influence_issue(view, key, side, definitions, occupants))
        return allowed_sites[key]

    def edges(origin, gauge):
        if not allowed(origin):
            return
        for end, kind in rail.links.get(origin, ()):
            if RAIL_TYPES[kind][0] or not rail.reviewed(origin, end) or not allowed(end):
                continue
            use = rail.use(origin, end, kind)
            if use.gauge == gauge and not use.movement and use.movement_cost == 1:
                yield end, kind, 1

    # Trace each gauge separately so a change of gauge cannot silently join two railways.
    for gauge in ("standard", "broad"):
        finding = rail_paths(source, lambda origin: edges(origin, gauge), len(rail.links), destination=site).get(site)
        if finding:
            return finding[0]
    return ()


def captured_port_service_issue(view, site, side):
    entries = port_entries(view)
    capture = port_capture(entries, site)
    if not capture or capture[1] != side:
        return ""
    if view.movement_window()[0] <= capture[2][0] + 1:
        return "The captured port's naval facilities cannot rearm or refuel warships for one full Game Turn."
    review = next((entry["payload"] for entry in reversed(entries) if entry["kind"] == PORT_RESTORATION
                   and entry["payload"]["capture_id"] == capture[0] and tuple(entry["payload"]["site"]) == site
                   and entry["payload"]["operation"] == "supply"), None)
    if review is None or not review["method"]:
        return "Review high-capacity rail supply or delivered GSPs/FPs for the captured port."
    if path := review.get("rail_path"):
        if not captured_port_rail_route(view, tuple(path[0]), site, side):
            return "The captured port no longer has a working high-capacity railway from its reviewed supply source."
    return ""


def review_port_restoration(view, *, operation, ruling, method=None, manual_faces=None, national_drm=0, approach_drm=0,
                            demolition_eligible=False, approach_eligible=False, damage_faces=None):
    site, window = view.selected_hex_key, view.movement_window()
    side = phasing_side(view.turn_state)
    entries = port_entries(view)
    capture = port_capture(entries, site)
    port = (view.map_definitions.get(site, {}).get("port") or {}).get("type")
    if (view.history_blocked() or window[2] != "initial_administration" or not ruling.strip()
            or not capture or capture[1] != side or view.hexes.get(site, {}).get("owner_side") != side
            or port not in PORT_BASING_CAPACITY or not view.map_definitions[site].get("port_component_verification_source")
            or port_access_issue(view, site, side)):
        raise ValueError("Select a verified captured port during the new owner's Initial Administration.")
    row = {"site": list(site), "window": window, "side": side, "operation": operation, "capture_id": capture[0],
           "ruling": ruling.strip(), "counter_changes": []}
    if operation == "repair_roll":
        if any(entry["kind"] == PORT_RESTORATION and entry["payload"]["capture_id"] == capture[0]
               and tuple(entry["payload"]["site"]) == site and entry["payload"]["operation"] == operation for entry in entries):
            raise ValueError("The repair restoration roll for this port capture is already recorded.")
        row["roll"] = view.dice_service.roll("1D10", purpose="Captured port repair recovery", manual_faces=manual_faces)
    elif operation == "supply":
        row["method"] = method
        if method == "high_capacity_rail":
            source = view.national_supply_origin
            if source is None:
                raise ValueError("Mark the reviewed friendly supply source before checking the railway to the port.")
            path = captured_port_rail_route(view, source, site, side)
            if not path:
                raise ValueError("Trace a working high-capacity railway from the marked supply source to the port.")
            row["rail_path"] = [list(key) for key in path]
        elif method in ("delivered_gsp", "delivered_fp"):
            source = captured_port_delivery(entries, capture[0], site, side, method)
            if source is None:
                raise ValueError("Record a qualifying delivery to this port after its capture before opening naval service.")
            row["delivery_id"] = source
    elif operation == "demolition":
        commandos = port_capture_commandos(view, capture, site, entries) if approach_drm else []
        approach_eligible = approach_eligible or bool(commandos)
        if demolition_eligible is not True or approach_drm and approach_eligible is not True:
            raise ValueError("Confirm the captured port qualifies and verify any optional approach adjustment.")
        if any(entry["kind"] == PORT_RESTORATION and entry["payload"]["capture_id"] == capture[0]
               and tuple(entry["payload"]["site"]) == site and entry["payload"]["operation"] == operation for entry in entries):
            raise ValueError("Port demolition has already been rolled for this capture.")
        roll = view.dice_service.roll("1D10", purpose="Captured port demolition", manual_faces=manual_faces)
        damage_roll = (view.dice_service.roll("1D10", purpose="Captured port demolition hits", manual_faces=damage_faces)
                       if roll["value"] + national_drm + approach_drm != 8 else None)
        outcome, hits = demolition_result(roll["value"], national_drm, approach_drm, (damage_roll or {}).get("value"))
        row.update(port_type=port, roll=roll, damage_roll=damage_roll, national_drm=national_drm,
                   approach_drm=approach_drm, approach_eligible=approach_eligible, outcome=outcome, hits=hits)
        if commandos:
            row["commando_support"] = commandos
    elif operation == "allocate_demolition":
        demolition = next((entry["payload"] for entry in reversed(entries) if entry["kind"] == PORT_RESTORATION
                           and entry["payload"]["capture_id"] == capture[0] and tuple(entry["payload"]["site"]) == site
                           and entry["payload"]["operation"] == "demolition"), None)
        if demolition is None or demolition["outcome"] not in ("hits", "destroyed") or not isinstance(method, dict):
            raise ValueError("Allocate this port's recorded demolition damage.")
        row["allocations"] = method
        if demolition["outcome"] == "destroyed" and demolition["hits"] is not None:
            raise ValueError("The Destroyed roll already assigns its repair hits to the port.")
        if demolition["outcome"] == "destroyed":
            row["reviewed_destroyed"] = True
    else:
        raise ValueError("Choose a captured-port review.")
    append_event(view.action_history, PORT_RESTORATION, row, f"Captured port restoration · {view.mapped_hex_reference(site)}")
    view.history_changed.emit()
    return row
