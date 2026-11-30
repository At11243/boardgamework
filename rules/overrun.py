"""Ground overrun odds and costs, R16a 7.E (printed pp39–40 / PDF pp41–42)."""
from fractions import Fraction

from .foundations import ceil_whole, floor_whole, to_fraction

OVERRUN_WINDOWS = ("movement_ground_and_air", "combat_resolution", "pursuit_movement")
OVERRUN_LOSS_TABLE = (
    (15, 97, Fraction(1, 20), False),
    (12, 90, Fraction(3, 40), False),
    (10, 87, Fraction(1, 10), True),
    (7, 80, Fraction(3, 20), True),
    (5, 70, Fraction(1, 5), True),
    (4, 60, Fraction(1, 4), True),
    (3, 45, Fraction(7, 20), True),
    (2, 15, Fraction(3, 4), True),
)


def overrun_odds(attack, defence, *, operational=False):
    attack, defence = to_fraction(attack), to_fraction(defence)
    if attack <= 0 or defence < 0:
        raise ValueError("An overrun needs positive attack strength and a known nonnegative defence.")
    return attack / defence if defence else Fraction(12 if operational else 15)


def overrun_surcharge(odds, *, special=False):
    """C16 printed/PDF p11. The listed thresholds include exactly 10:1 and 15:1."""
    return (2 if odds >= 15 else 4 if odds > 10 else 6) - (2 if special else 0)


def overrun_roll_type(odds, *, weak_defence=False):
    if odds < 1:
        raise ValueError("An overrun requires odds of at least 1:1.")
    if odds >= 20 or (weak_defence and odds >= 12):
        return None
    return "2D10" if odds < 2 else "percentile"


def overrun_loss(odds, stacking_points, roll=None, *, weak_defence=False):
    """Return the required attacker SP loss and whether that loss is DA."""
    points = to_fraction(stacking_points)
    kind = overrun_roll_type(odds, weak_defence=weak_defence)
    if points < 0 or (kind is None and roll is not None) or (
        kind is not None and (not isinstance(roll, dict) or roll.get("roll_type") != kind
                              or type(roll.get("value")) is not int)
    ):
        raise ValueError("Overrun dice or stacking points do not match the odds band.")
    if kind is None:
        return Fraction(0), False
    if kind == "2D10":
        return min(Fraction(roll["value"]), points), True
    for minimum, threshold, fraction, round_up in OVERRUN_LOSS_TABLE:
        if odds >= minimum:
            da = minimum <= 7
            if roll["value"] < threshold:
                return Fraction(0), da
            round_points = ceil_whole if round_up else floor_whole
            return min(Fraction(round_points(points * fraction)), points), da
    raise ValueError("Missing overrun loss band.")
