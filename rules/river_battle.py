"""River craft ground-combat ratings and flotilla hull changes (R16a 14.H.9–11)."""

from fractions import Fraction


RIVER_DAMAGE = "river_hull_damage"
RIVER_REPAIR = "river_hull_repair"
RIVER_REPAIR_PHASE = "initial_administration"
RIVER_GROUND_HITS = {"Q": 1, "H": 2, "QR": 3, "DE": 4}


def river_defence(ship, hits):
    return max(Fraction(), 2 - Fraction(hits, 2)) if ship == "River Flotilla" else Fraction(1)


def flotilla_capacity(hits):
    return max(0, 3 - hits)


def flotilla_after_hits(unit, hits):
    if hits >= 4:
        return None
    after = dict(unit)
    if hits:
        after["naval_hits"] = hits
    else:
        after.pop("naval_hits", None)
    return after
