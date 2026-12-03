"""Soviet partisan identities and R16a 14.G.12.c raid outcomes."""

from rules.soviet_special_units import verified_soviet_ground
from rules.foundations import to_fraction
from rules.naval_service import HIT_POINTS, transit_counter_result


PARTISAN_ACTION = "partisan_action"
PARTISAN_ALLOCATION = "partisan_allocation"
# Audited Soviet partisan counter run, source sheets 8–9 and associated reviewed catalog records.
SOVIET_PARTISAN_IDS = frozenset(f"vassal:133:{number}" for number in range(241215, 241253))
RAID_TABLE = {
    "rail": ("rout", "rail_hit", "rail_hit", "rail_hit", "no_effect", "no_effect", "no_effect", "no_effect", "no_effect", "recruit"),
    "airbase": ("rout",) * 4 + ("no_effect",) * 4 + ("air_loss",) * 2,
    "st": ("rout",) * 2 + ("no_effect",) * 5 + ("st_supply",) * 3,
    "qm": ("rout",) * 4 + ("reroll",) * 2 + ("no_effect",) * 3 + ("qm_destroyed",),
    "port": ("rout",) * 6 + ("reroll",) * 3 + ("shipping_hits",),
    "hq": ("rout",) * 7 + ("defection", "no_effect", "hq_cev"),
}


def is_soviet_partisan(type_id, definition, face):
    if not verified_soviet_ground(definition):
        return False
    metadata = (definition.get("faces") or {}).get(face, {})
    labels = [metadata.get("unit_type_override") or definition.get("unit_type"), *(metadata.get("descriptors") or ())]
    return type_id in SOVIET_PARTISAN_IDS or any(
        (label or "").strip().casefold() in ("partisan", "partisans", "partisan band") for label in labels
    )


def raid_outcome(target, value, *, pool_available=True, modifier=0):
    if target not in RAID_TABLE or type(value) is not int or not 1 <= value <= 10 or modifier not in (0, -1):
        raise ValueError("A partisan raid requires its chart and a D10.")
    adjusted = max(1, value + modifier)
    outcome = RAID_TABLE[target][adjusted - 1]
    return "reroll" if outcome == "recruit" and not pool_available else outcome


def player_period(window):
    return 2 * window[0] + window[1]


def partisan_shipping_damage(unit, profile, damage):
    """Carry a fractional hit without rounding away printed damage."""
    amount = to_fraction(damage) + to_fraction(unit.get("partisan_half_hit", 0))
    whole = int(amount)
    remainder = amount - whole
    code, rating = profile.get("code"), profile.get("rating")
    if amount <= 0 or remainder not in (0, to_fraction("1/2")) or type(rating) is not int or rating < 1:
        raise ValueError("Review the shipping type, rating, and whole or half hits.")
    if code == "NSP":
        lost = unit.get("nsp_losses", 0) + whole
        if lost >= rating:
            return None
        after = {**unit, "nsp_losses": lost} if lost else unit.copy()
    elif code in ("LC", "SL") and rating <= len(HIT_POINTS):
        after = transit_counter_result(unit, {"code": code, "protection": rating}, hits=whole)
    else:
        raise ValueError("Select a verified NSP, LC or SL.")
    if after is None:
        return None
    if remainder:
        after["partisan_half_hit"] = str(remainder)
    else:
        after.pop("partisan_half_hit", None)
    return after
