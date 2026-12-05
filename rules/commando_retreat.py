"""R16a 10.L.11.d, printed p78 / PDF p80, and C16 p11."""

from rules.dice import validate_roll
from rules.foundations import to_fraction


ESCORT_EFFECTS = ("escorted retreat", "escort reduction", "escort partial elimination", "escort failure")
ESCORT_ELIMINATIONS = ESCORT_EFFECTS[2:]


def escort_effect(roll, commando_sp, can_reduce):
    roll = validate_roll(roll)
    points = to_fraction(commando_sp)
    if roll["roll_type"] != "1D10" or points <= 0 or type(can_reduce) is not bool:
        raise ValueError("Record each escorted counter's 1D10 and the commando's stacking points.")
    adjusted = roll["value"] + int(points * 2)
    if adjusted > 6:
        return "escorted retreat"
    if adjusted < 4:
        return "escort failure"
    return "escort reduction" if can_reduce else "escort partial elimination"


def escort_disposition(effects):
    if "escort failure" in effects:
        return "annihilated"
    if "escort reduction" in effects or "escort partial elimination" in effects:
        return "escort_partial"
    return None
