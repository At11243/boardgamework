"""Spot deployed enemy groups using a committed land-based aircraft."""
from game.action_history import append_event
from game.air_readiness import AirReadiness
from game.airbases import airbase_access_issue, floatplane_base
from game.air_transfer import winter_air_issue
from game.initial_phase import naval_air_assignments
from game.movement_sequence import orders, record_order, reviewed_launches
from game.naval_routes import naval_route_state
from game.naval_task_groups import NavalTaskGroups
from rules.air_operations import aircraft_wing_size, dedicated_interceptor, printed_air_range
from rules.foundations import to_fraction
from rules.movement_sequence import NAVAL_ORDER_WINDOWS, ORDER, SPOTTING
from rules.naval_air_spotting import AIR_SPOTTING, require_attempt, validate_air_spotting


def contacts(entries, turn, side):
    spotted = {}
    for entry in entries:
        if entry["kind"] not in (AIR_SPOTTING, "naval_task_group"):
            continue
        row = entry["payload"]
        if row["window"][:2] != turn:
            continue
        if entry["kind"] == AIR_SPOTTING:
            if row["side"] == side and row["spotted"]:
                for target in row["groups"]:
                    spotted.setdefault(target, []).append(set(row["coverage"]))
        elif row["group_id"] in spotted:
            group = row["group_id"]
            after = row["after_group"]
            travelled = set(row["zones"])
            if after.get("zone"):
                travelled.add(after["zone"])
            spotted[group] = [zones for zones in spotted[group] if travelled <= zones and after["members"]]
    return {group for group, zones in spotted.items() if zones}


def spotting_orders(view, uid):
    from game.air_transfer import AirMission
    from rules.air_transport import extended_airlift_available

    assignments = naval_air_assignments(view)
    assignment = assignments.get(uid, {})
    window = view.movement_window()
    state = orders(view)
    side = assignment.get("side")
    if (state is None or state.current is None or assignment.get("role") != "area_spotting"
            or window[2] == SPOTTING and state.current != side
            or window[2] in NAVAL_ORDER_WINDOWS and not state.can_cooperate(side)
            or window[2] not in (SPOTTING, *NAVAL_ORDER_WINDOWS) or view.history_blocked()):
        raise ValueError("Use the active spotting side or a side eligible for Naval Cooperation, and choose a committed spotter.")
    unit = view.units.get(uid)
    if not unit:
        raise ValueError("The aircraft is no longer on the map.")
    origin = unit["hex_key"]
    definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
    face = view.effective_unit_face(unit)
    ratings = definition.get("aircraft", {}).get(face, {})
    if dedicated_interceptor(ratings):
        raise ValueError("Code I aircraft may fly only Interception and Transfer (R16a 5.B.4.h).")
    size = aircraft_wing_size(definition, face)
    band = assignment["range_band"].lower()
    readiness = AirReadiness(view, origin).saved(side) if origin is not None else None
    issue, water = floatplane_base(view, origin, ratings) if origin else ("No home airbase.", False)
    if (not readiness or definition.get("review_status") != "Verified"
            or (unit.get("air_base") or {}).get("kind") != "airbase"
            or unit.get("mission") or (unit.get("last_air_mission") or {}).get("player_turn") == window[:2]
            or not AirMission(view).friendly_owned(origin, side)
            or airbase_access_issue(view, origin, side, facility=unit["air_base"].get("facility"), water=water)
            or issue
            or not any(row["unit_id"] == uid and to_fraction(row["wings"]) == size for row in readiness["aircraft"])):
        raise ValueError("The spotter needs an accessible home base and matching aircraft readiness.")
    if issue := winter_air_issue(view, origin, definition, face):
        raise ValueError(issue)
    if band == "extended" and not extended_airlift_available(definition):
        raise ValueError("This nationality is ineligible for Extended range (R16a 8.B.6.d).")
    if uid in reviewed_launches(view):
        raise ValueError("This aircraft has already flown an incompatible reviewed sortie.")
    AirMission(view).check_launch_capacity(origin, side, [uid])
    return unit, side, band, size, printed_air_range(ratings)


def active_patrol(view, uid):
    history = view.action_history
    turn = view.movement_window()[:2]
    return next((entry["payload"] for entry in history["entries"][:history["cursor"]]
                 if entry["kind"] == ORDER and entry["payload"]["operation"] == "patrol"
                 and entry["payload"]["aircraft"] == uid and entry["payload"]["window"][:2] == turn), None)


def establish_patrol(view, uid, center, distances, *, ruling):
    if view.movement_window()[2] != SPOTTING:
        raise ValueError("Establish patrols during Pre-Movement Naval Spotting.")
    _, side, band, _, reach = spotting_orders(view, uid)
    if center not in distances:
        raise ValueError("Enter the reviewed distance to the patrol center.")
    history = view.action_history
    turn = view.movement_window()[:2]
    if any(entry["kind"] == AIR_SPOTTING and entry["payload"]["aircraft"] == uid
           and entry["payload"]["window"][:2] == turn for entry in history["entries"][:history["cursor"]]):
        raise ValueError("Choose the patrol method before attempting Naval Area Spotting.")
    _, edges = naval_route_state(view)
    zones = {other for edge, open_for_play in edges.items() if open_for_play and center in edge for other in edge}
    return record_order(view, "patrol", side, aircraft=uid, band=band, range=str(reach),
                        center=center, zones=sorted({center} | zones), distance=distances[center], ruling=ruling)


def record_spotting(view, uid, group, distances, *, ruling, defense=0, patrol_center=None, cleared=True, manual_faces=None):
    unit, side, band, size, reach = spotting_orders(view, uid)
    window = view.movement_window()
    groups = NavalTaskGroups(view)
    known = groups.states()
    target = known.get(group)
    if not target or not target["members"] or groups.group_side(group) in (None, side):
        raise ValueError("Select a currently deployed enemy naval group.")
    site = tuple(target["site"])
    definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
    if issue := winter_air_issue(view, site, definition, view.effective_unit_face(unit)):
        raise ValueError(issue)
    anchors, _ = naval_route_state(view)
    zone = target["zone"] or anchors.get(site)
    if not zone:
        raise ValueError("Review the target's printed sea-zone anchor before attempting spotting.")
    port = target["port"]
    patrol = None
    station = active_patrol(view, uid)
    if patrol_center and (station is None or station["center"] != patrol_center):
        raise ValueError("Establish the reviewed patrol center before attempting to spot.")
    if station:
        patrol = {"center": station["center"], "zones": station["zones"], "cleared": cleared}
        distances = {**distances, station["center"]: station["distance"]}
    history = view.action_history
    entries = history["entries"][:history["cursor"]]
    prior = [entry["payload"] for entry in entries if entry["kind"] == AIR_SPOTTING
             and entry["payload"]["window"][:2] == window[:2]]
    targets = [item for item, other in known.items() if other["port"] and other["site"] == target["site"]
               and other["members"] and groups.group_side(item) == groups.group_side(group)] if port else [group]
    row = {"window": window, "side": side, "site": list(site), "aircraft": uid, "groups": targets,
           "target": str(site) if port else group, "zone": zone, "port": port, "ruling": ruling.strip(),
           "band": band, "range": str(reach), "size": str(size),
           "distances": distances, "patrol": patrol, "defense": defense}
    require_attempt(prior, row)
    # Confirm the mission without consuming any dice on an invalid target.
    from rules.dice import DiceService

    stop = patrol and not cleared
    rehearsal = None if stop else DiceService().roll("1D10", purpose="Naval spotting", manual_faces=[1])
    validate_air_spotting({**row, "roll": rehearsal}, view.canonical_hex_key, view.hexes)
    roll = None if stop else view.dice_service.roll("1D10", purpose="Naval spotting", manual_faces=manual_faces)
    row = validate_air_spotting({**row, "roll": roll}, view.canonical_hex_key, view.hexes)
    append_event(history, AIR_SPOTTING, row, f"{unit['name']} · {target['name']} · {'spotted' if row['spotted'] else 'no contact'}")
    view.history_changed.emit()
    return row
