"""Pursuit movement points and naval embarkation timing, R16a 7.C.2.b and 9.B/9.J."""
from game.action_history import counter_changes
from rules.foundations import to_fraction
from rules.movement_sequence import ORDER, PURSUIT
from rules.turn_sequence import current_substep, phasing_side


def active_entries(view):
    history = view.action_history
    return history["entries"][:history["cursor"]]


def carpet_entry_stops(view, unit, site, *, projected_entry=False):
    from game.combat_sequence import carpet_results

    window = view.movement_window()
    if window[2] != PURSUIT or site is None or not any(tuple(row["site"]) == site for row in carpet_results(view)):
        return False
    definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
    if view.campaign_unit_side(definition) != "allied":
        return False
    if projected_entry:
        return True

    uid = unit["unit_id"]
    for entry in reversed(active_entries(view)):
        kind, row = entry["kind"], entry.get("payload") or {}
        turn = row.get("before_turn")
        if turn and [turn["game_turn"], turn["player_turn_index"]] != window[:2]:
            break
        if turn and current_substep(turn)["substep_id"] == "combat_resolution":
            changes = counter_changes(entry) if kind == "ground_overrun" and uid in row["attackers"] else row.get("advances", ())
        elif kind == "move" or row.get("window") == window:
            changes = counter_changes(entry)
        else:
            continue
        for change in changes:
            after = change["after"]
            if (change["unit_id"] != uid or not after or tuple(after["hex_key"] or ()) != site
                    or tuple((change["before"] or {}).get("hex_key") or ()) == site):
                continue
            if kind != "move" or after.get("ground_movement", {}).get("window") == window:
                return True
    return False


def ground_reserve(view):
    """Bank unused ordinary Pursuit MPs for later out-of-phase convoy handling."""
    definitions = view.load_unit_definitions_lookup()
    side = phasing_side(view.turn_state)
    balances = {}
    for uid, unit in view.units.items():
        definition = definitions.get(unit["type_id"], {})
        if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit"
                or view.campaign_unit_side(definition) != side or unit["hex_key"] is None and not unit.get("naval_cargo")):
            continue
        finding = view.pursuit_allowance_for_unit(unit, definition)
        if finding["status"] == "insufficient_information":
            continue
        value = finding["value"]["movement_points"] if finding["status"] == "allowed" else 0
        remaining = 0 if view.overrun_movement_ended(unit) else max(0, value - view.movement_points_spent(unit))
        balances[uid] = str(remaining)
    return balances


def reserve_for(entries, side, uid):
    """Return the applicable owning phase and balance after previous handling."""
    used = 0
    for entry in reversed(entries):
        row = entry.get("payload") or {}
        if entry["kind"] == "naval_cargo" and row.get("out_of_phase") and row.get("cargo", {}).get("unit_id") == uid:
            used += 1
        if entry["kind"] == "turn_advance" and "pursuit_reserve" in row and phasing_side(row["before_turn"]) == side:
            turn = row["before_turn"]
            balance = row["pursuit_reserve"].get(uid)
            return [turn["game_turn"], turn["player_turn_index"], PURSUIT], None if balance is None else to_fraction(balance) - used
    return None, None


def present_at_segment_start(view, side, uid, site):
    """An unload or ferry arrival during this segment cannot turn into a new embarkation."""
    from game.movement_sequence import orders

    state = orders(view)
    if state is None or state.phase != PURSUIT:
        return True
    location = view.units[uid]["hex_key"]
    for entry in reversed(active_entries(view)):
        row = entry.get("payload") or {}
        if entry["kind"] == "turn_advance" and row.get("pursuit_orders") is True:
            return location == site
        if (side != state.phasing and entry["kind"] == ORDER and row["window"] == view.movement_window()
                and row["side"] == state.phasing and row["operation"] == "finish"):
            return location == site
        for change in counter_changes(entry):
            if change["unit_id"] == uid:
                location = (change["before"] or {}).get("hex_key")
    return False
