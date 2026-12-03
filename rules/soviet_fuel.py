"""Baku fuel production effects, R16a 17.C.10.k.ii.1 (printed p161)."""

from rules.dice import validate_roll


BAKU = ("Map 12", "FB-RE", 17, 41)  # RE:2929
BAKU_LOSS = "soviet_baku_loss"
BAKU_AIR_REVIEW = "soviet_baku_air_review"
BAKU_EVENTS = (BAKU_LOSS, BAKU_AIR_REVIEW)
FUEL_DURATION = 12


def baku_fuel_state(entries, game_turn):
    """Return the most recent applicable capture and each aircraft's result this Game Turn."""
    loss, rolls = None, {}
    for entry in entries:
        kind = entry["kind"]
        if kind == BAKU_LOSS:
            candidate = entry["payload"]["window"][0]
            if candidate <= game_turn:
                loss = candidate
        elif kind == BAKU_AIR_REVIEW and entry["payload"]["window"][0] == game_turn:
            row = entry["payload"]
            rolls[row["unit_id"]] = row["roll"]["value"]
    return loss, rolls


def baku_fuel_active(capture, game_turn):
    return capture is not None and 1 <= game_turn - capture <= FUEL_DURATION


def validate_baku_event(kind, row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
        raise ValueError("Record the reviewed Baku fuel conditions.")
    window = row.get("window")
    if (not isinstance(window, list) or len(window) != 3 or type(window[0]) is not int or window[0] < 1
            or type(window[1]) is not int or window[1] not in (0, 1) or not isinstance(window[2], str) or not window[2]):
        raise ValueError("Record the current campaign window for the Baku fuel rule.")
    if kind == BAKU_LOSS:
        if row.get("site") != list(BAKU) or hexes is not None and canonical_key(BAKU) not in hexes:
            raise ValueError("Baku's oil-loss rule applies at Baku, RE:2929.")
        return row
    roll = validate_roll(row.get("roll"))
    if (not isinstance(row.get("unit_id"), str) or not row["unit_id"] or roll["roll_type"] != "1D10"
            or type(row.get("can_fly")) is not bool or row["can_fly"] != bool(roll["value"] % 2)):
        raise ValueError("The Baku aircraft check requires a single D10. An odd roll permits flight.")
    return {**row, "roll": roll}


def validate_baku_history(entries):
    capture, reviewed = None, set()
    for entry in entries:
        kind = entry["kind"]
        if kind == BAKU_LOSS:
            if capture is not None:
                raise ValueError("The campaign already has a recorded loss of Baku.")
            capture = entry["payload"]["window"][0]
        elif kind == BAKU_AIR_REVIEW:
            row = entry["payload"]
            key = row["window"][0], row["unit_id"]
            if not baku_fuel_active(capture, key[0]) or key in reviewed:
                raise ValueError("Review each Soviet aircraft once per Game Turn during the twelve-turn Baku fuel restriction.")
            reviewed.add(key)
