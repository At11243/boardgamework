"""Record verified winter-line geography and icebreaker readiness."""

from game.action_history import append_event
from game.naval_routes import naval_route_state
from rules.naval_ice import NAVAL_ICE_REVIEW, icebreaker_review, icebreaker_use
from rules.naval_task_groups import TASK_GROUP_WINDOWS


def naval_ice_state(view):
    history = view.action_history
    zones, breakers = {}, {}
    for entry in history["entries"][:history["cursor"]]:
        row = entry.get("payload", {})
        if entry["kind"] == NAVAL_ICE_REVIEW:
            if row["operation"] == "winter_line" and row["window"][0] == view.turn_state["game_turn"]:
                zones[row["zone"]] = tuple(row["site"])
            if row["operation"] in ("station", "replenish"):
                icebreaker_review(breakers, row)
        elif entry["kind"] == "naval_task_group":
            icebreaker_use(breakers, row)
    return zones, breakers


def iced_port_aa(view, site, side, ships, *, full_supply=None):
    """Return the NEM override and any confirmed icebreaker exception."""
    from game.sea_ice import sea_ice_conditions
    from rules.naval_service import require_full_departure_ammunition

    if sea_ice_conditions(view).get(site) != "coastal":
        return None, None
    zones, breakers = naval_ice_state(view)
    ready = sorted(marker for marker, row in breakers.items()
                   if row["site"] == list(site) and row["side"] == side and not row.get("depleted"))
    nearby = view.hex_distances({site}, 4) if ready else {}
    access = sorted((nearby[anchor], zone, anchor) for zone, anchor in zones.items() if anchor in nearby)
    if ready and not access and full_supply is not False:
        raise ValueError("Review the ready icebreaker's access to a W-line within four hexes before assigning port NEM.")
    if not access or full_supply is False:
        return 0, None
    if full_supply is not True:
        raise ValueError("Review whether the ships are fully replenished and can use the icebreaker before assigning their port NEM.")
    require_full_departure_ammunition(ships)
    if any(any(ship.get(field) for field in ("naval_port_work", "naval_readiness", "naval_fuel_repair_turns",
                                           "naval_emergency_required")) for ship in ships):
        raise ValueError("Resolve ship repairs or port work before confirming icebreaker access.")
    distance, zone, anchor = access[0]
    return None, {"marker": ready[0], "zone": zone, "anchor": list(anchor), "distance": distance, "full_supply": True}


def review_naval_ice(view, operation, *, evidence, marker="", supplied=False):
    from game.naval_task_groups import NavalTaskGroups
    from rules.turn_sequence import phasing_side

    site, window = view.selected_hex_key, view.movement_window()
    if site not in view.hexes or view.history_blocked() or not evidence.strip():
        raise ValueError("Select a reviewed sea-zone anchor or friendly port and record the evidence.")
    row = {"site": list(site), "window": window, "operation": operation, "ruling": evidence.strip()}
    zones, breakers = naval_ice_state(view)
    if operation == "winter_line":
        anchors, _ = naval_route_state(view)
        zone = anchors.get(site)
        if not zone or zone in zones:
            raise ValueError("Review an active W-line sea zone once per Game Turn at its recorded anchor.")
        row["zone"] = zone
    else:
        side = phasing_side(view.turn_state)
        if (operation not in ("station", "replenish") or not marker.strip() or not supplied
                or not NavalTaskGroups(view).verified_port(site, side)
                or operation == "replenish" and window[2] not in TASK_GROUP_WINDOWS):
            raise ValueError("Confirm the named marker is in a friendly supplied port and fully replenished.")
        row.update(marker=marker.strip().casefold(), side=side, supplied=True)
        icebreaker_review(breakers, row)
    append_event(view.action_history, NAVAL_ICE_REVIEW, row, f"Naval ice · {view.mapped_hex_reference(site)}")
    view.history_changed.emit()
    return row
