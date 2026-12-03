"""Campaign review and launch checks for the recorded loss of Baku."""

from fractions import Fraction

from game.action_history import append_event
from rules.foundations import to_fraction
from rules.sides import nationality_key
from rules.soviet_fuel import BAKU, BAKU_AIR_REVIEW, BAKU_LOSS, FUEL_DURATION, baku_fuel_active, baku_fuel_state


def soviet_asset(definition):
    return nationality_key(definition.get("nationality") or "") in ("soviet union", "ussr", "soviet", "the soviet union")


def fuel_state(view):
    history = view.action_history
    turn = view.turn_state["game_turn"]
    capture, rolls = baku_fuel_state(history["entries"][:history["cursor"]], turn)
    return turn, capture, rolls


def soviet_fuel_status(view):
    turn, capture, _ = fuel_state(view)
    if capture is None:
        return "Baku oil loss has not been recorded"
    if turn > capture + FUEL_DURATION:
        return "Baku fuel restriction ended"
    return f"Baku fuel restriction · Game Turns {capture + 1}–{capture + FUEL_DURATION}"


def record_baku_loss(view, *, confirmed, ruling):
    if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
            or confirmed is not True or not ruling.strip()):
        raise ValueError("Confirm the loss of Baku and record the capture during the current Game Turn.")
    if view.hexes.get(view.canonical_hex_key(BAKU), {}).get("owner_side") != "axis":
        raise ValueError("Baku (RE:2929) must be Axis-owned.")
    row = {"window": view.movement_window(), "site": list(BAKU), "ruling": ruling.strip()}
    append_event(view.action_history, BAKU_LOSS, row, "Baku lost · twelve Game Turns of Soviet fuel restrictions begin next turn")
    view.history_changed.emit()
    view.stack_changed.emit()
    return row


def fuel_movement_rating(view, definition, info):
    rating = info["effective_base_ma"]
    if not soviet_asset(definition) or not (info.get("is_motorised") or info.get("is_semi_motorised")) or info.get("is_rail_only"):
        return rating
    turn, capture, _ = fuel_state(view)
    if not baku_fuel_active(capture, turn):
        return rating
    return min(to_fraction(rating), to_fraction(info["printed_ma"]) * Fraction(1, 2))


def fuel_air_candidates(view):
    turn, capture, rolls = fuel_state(view)
    if not baku_fuel_active(capture, turn):
        return {}
    definitions = view.load_unit_definitions_lookup()
    return {
        uid: unit for uid, unit in view.units.items()
        if uid not in rolls and unit["hex_key"] is not None and (unit.get("air_base") or {}).get("kind") == "airbase"
        and not unit.get("mission") and soviet_asset(definition := definitions.get(unit["type_id"], {}))
        and definition.get("review_status") == "Verified" and definition.get("counter_category") == "Air unit"
    }


def record_baku_air_review(view, uid, *, ruling, manual_faces=None):
    if not view.board_records or view.history_blocked() or not ruling.strip() or uid not in fuel_air_candidates(view):
        raise ValueError("Select a basing-verified Soviet aircraft that has not had a Baku fuel roll this Game Turn.")
    roll = view.dice_service.roll("1D10", manual_faces=manual_faces, purpose="Baku fuel · Soviet aircraft availability")
    can_fly = bool(roll["value"] % 2)
    row = {"window": view.movement_window(), "unit_id": uid, "roll": roll, "can_fly": can_fly, "ruling": ruling.strip()}
    append_event(view.action_history, BAKU_AIR_REVIEW, row,
                 f"Baku fuel · {view.units[uid]['name']} · D10 {roll['value']} · {'May fly' if can_fly else 'Grounded'}")
    view.history_changed.emit()
    view.stack_changed.emit()
    return row


def check_fuel_launches(view, ids):
    turn, capture, rolls = fuel_state(view)
    if not baku_fuel_active(capture, turn):
        return
    definitions = view.load_unit_definitions_lookup()
    for uid in ids:
        unit = view.units[uid]
        if not soviet_asset(definitions.get(unit["type_id"], {})):
            continue
        if uid not in rolls:
            raise ValueError(f"{unit['name']} needs a Baku fuel flight review in Soviet Political Orders.")
        if rolls[uid] % 2 == 0:
            raise ValueError(f"{unit['name']} is grounded this Game Turn by its Baku fuel roll.")
