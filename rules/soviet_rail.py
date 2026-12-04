"""R16a 17.C.10.g.iv and 17.C.10.l.i.1.b. Soviet strategic and industrial rail."""

import re

from rules.foundations import to_fraction
from rules.rail import RAIL_POINTS, rail_trip_cost
from rules.rail_capacity import extend_journey
from rules.soviet_factory_reconstruction import reconstructed_engineers


SOVIET_RAIL_MOVEMENT = "movement_ground_and_air"
SOVIET_FACTORY_COMMISSION = "soviet_factory_commission"
FACTORY_COMMISSION_PHASE = "initial_administration"
SOVIET_NETWORKS = ("ussr_on_map", "ussr_off_map")
SOVIET_FACTORY_TYPES = ("Armour Factory", "Aircraft Factory")
FACTORY_RAIL_BUDGET = RAIL_POINTS[0]
SOVIET_INTERIOR = {
    "id": "soviet-interior-rail",
    "name": "Soviet interior rail holding area",
    "reference": "Soviet interior",
    "kind": "holding",
    "hex_key": None,
    "source": {"file": "TSWW_PRODUCTON_RULES_V1_6a.pdf", "edition": "1.6a", "printed_page": 161, "pdf_page": 163},
}


def transfer_rail_quote(before, window, rate, points, load):
    inbound = before["hex_key"] is None
    networks = list(reversed(SOVIET_NETWORKS)) if inbound else list(SOVIET_NETWORKS)
    travel = before.get("rail_travel", {})
    continuing = bool(before.get("entrained") and travel.get("window") == window)
    previous = travel.get("networks", []) if continuing else []
    if continuing and (travel.get("gauge") != "broad" or not previous or previous[-1] != networks[0]
                       or to_fraction(travel.get("load_sp")) != load):
        raise ValueError("Continue the same reviewed Soviet broad-gauge train or detrain before transferring.")
    journey, charges = extend_journey(previous, networks)
    mp, bank = rail_trip_cost(points, rate, travel["bank"] if continuing else 0, False)
    return networks, journey, charges if load else [], mp, bank


def transfer_counter_result(before, *, window, site, order, mode, load, journey, bank, mp):
    prior = before.get("ground_movement") or {}
    spending = to_fraction(prior["spent"]) if prior.get("window") == window else 0
    after = {**before, "hex_key": site, "stack_order": order,
             "ground_movement": {"window": window, "mode": mode, "spent": str(spending + mp)}}
    if site is None:
        after.pop("entrained", None)
        after.pop("rail_travel", None)
        after["off_map_location"] = SOVIET_INTERIOR.copy()
    else:
        after.pop("off_map_location", None)
        after["entrained"] = True
        after["rail_travel"] = {"gauge": "broad", "window": window, "bank": bank,
                                "networks": journey, "load_sp": str(load)}
    return after


def interior_factory_location(city):
    slug = re.sub("[^a-z0-9]+", "-", city.casefold()).strip("-")
    if not slug:
        raise ValueError("Enter the reviewed off-map factory city.")
    return {**SOVIET_INTERIOR, "id": f"soviet-factory-{slug}", "name": city, "reference": city,
            "source": {**SOVIET_INTERIOR["source"], "printed_page": 158, "pdf_page": 160}}


def factory_work_result(before, *, operation, turn, goal, site, order, cost=0, interior=None, interior_cost=0):
    state = before.get("soviet_factory_evacuation")
    if operation == "entrain":
        if state and state.get("stage") == "in_transit":
            raise ValueError("The factory is already entraining or in transit.")
        project = {"stage": "in_transit", "started": turn, "goal": list(goal), "spent_turn": turn, "spent": 0}
        if interior:
            project["interior"] = interior
        return {**before, "soviet_factory_evacuation": project}
    if not state or state.get("stage") != "in_transit" or tuple(state.get("goal", ())) != tuple(goal):
        raise ValueError("Select the recorded factory evacuation.")
    if operation == "cancel":
        after = {**before}
        after.pop("soviet_factory_evacuation")
        return after
    if turn <= state["started"]:
        raise ValueError("A factory needs one full Game Turn to entrain.")
    spent = state["spent"] if state["spent_turn"] == turn else 0
    if cost <= 0 or cost + spent > FACTORY_RAIL_BUDGET:
        raise ValueError("The factory's rail movement exceeds its remaining Game Turn allowance.")
    interior = state.get("interior")
    remaining = interior["remaining"] if interior else 0
    if interior_cost and (site != tuple(goal) or not 0 < interior_cost <= remaining):
        raise ValueError("Off-map rail spending must follow the recorded handoff and remaining distance.")
    remaining -= interior_cost
    after = {**before, "hex_key": site, "stack_order": order}
    arrived = site == tuple(goal) and not remaining
    if operation == "arrive" and arrived:
        after["soviet_factory_evacuation"] = {"stage": "awaiting_commissioning", "arrival": turn}
        if interior:
            after.update(hex_key=None, off_map_location=interior["location"])
    elif operation == "move" and not arrived:
        project = {**state, "spent_turn": turn, "spent": spent + cost}
        if interior:
            project["interior"] = {**interior, "remaining": remaining}
            if interior_cost:
                after.update(hex_key=None, off_map_location=SOVIET_INTERIOR.copy())
        after["soviet_factory_evacuation"] = project
    else:
        raise ValueError("Factory arrival must occur at the approved destination city.")
    return after


def commission_duration(factory_type, host):
    if factory_type == "Armour Factory" and host:
        return 6
    if factory_type == "Aircraft Factory":
        return 2 if host else 9
    raise ValueError("An Armour Factory needs an existing, unmoved Armour Factory at its destination.")


def commission_start_result(before, *, factory_type, host, engineers, turn):
    state = before.get("soviet_factory_evacuation") or {}
    if state.get("stage") != "awaiting_commissioning" or state["arrival"] > turn:
        raise ValueError("The factory must reach its destination before commissioning.")
    duration = commission_duration(factory_type, host)
    return {**before, "soviet_factory_evacuation": {
        **state, "stage": "commissioning", "ready": turn + duration, "host": host, "engineers": engineers,
    }}


def commission_finish_result(before, *, factory_type, turn, reduced_sp=None):
    state = before.get("soviet_factory_evacuation") or {}
    if state.get("stage") != "commissioning" or state["ready"] > turn:
        raise ValueError("This factory's commissioning time has not elapsed.")
    if factory_type == "Armour Factory":
        if reduced_sp is None or to_fraction(reduced_sp) < 0:
            raise ValueError("Enter the reviewed reduced Armour SRP output for the arriving factory.")
        output = str(to_fraction(reduced_sp))
    elif reduced_sp is not None:
        raise ValueError("An aircraft factory uses its printed capacity face.")
    else:
        output = None
    result = {**before, "soviet_factory_evacuation": {
        "stage": "operational", "arrival": state["arrival"], "commissioned": turn,
        "host": state["host"],
    }}
    if output is not None:
        result["soviet_factory_evacuation"]["reduced_armour_srp"] = output
    return result


def interrupt_commission_result(before):
    state = before.get("soviet_factory_evacuation") or {}
    if state.get("stage") != "commissioning":
        raise ValueError("Only an active factory commissioning project can be interrupted.")
    return {**before, "soviet_factory_evacuation": {"stage": "awaiting_commissioning", "arrival": state["arrival"]}}


def factory_capture_result(before, *, owner, turn, isolated):
    prior = before.get("soviet_factory_capture") or {}
    current = prior.get("owner", "allied")
    if (before["hex_key"] is None or owner not in ("axis", "allied") or owner == current or turn < prior.get("turn", 0)
            or type(isolated) is not bool):
        raise ValueError("Confirm a change of ownership of the on-map factory and its isolation at capture.")
    project = before.get("soviet_factory_evacuation") or {}
    stage = project.get("stage")
    if before.get("entrained") or (stage == "in_transit" and turn > project["started"]):
        return None
    after = interrupt_commission_result(before) if stage == "commissioning" else before.copy()
    if stage == "in_transit":
        after.pop("soviet_factory_evacuation")
    after["soviet_factory_capture"] = {"owner": owner, "turn": turn, "ready": turn + (18 if isolated else 12)}
    return after


def assigned_factory_engineers(units):
    return {
        uid for unit in units.values()
        if (state := unit.get("soviet_factory_evacuation") or {}).get("stage") == "commissioning"
        for uid in state["engineers"]
    }


def factory_engineer_assignment_issue(view, uid):
    if uid in assigned_factory_engineers(view.units):
        return "This engineer is assigned to Soviet factory commissioning."
    if uid in reconstructed_engineers(view, view.turn_state["game_turn"]):
        return "This engineer is assigned to Soviet factory reconstruction this Game Turn."
    if hasattr(view, "action_history"):
        from game.engineer_support import engineer_support_issue
        from game.river_engineer_hq import river_hq_assignment_issue
        return engineer_support_issue(view, uid) or river_hq_assignment_issue(view, uid)
    return ""
