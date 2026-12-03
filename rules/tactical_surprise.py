"""Ground tactical surprise under R16a 10.M and Charts v1.6 p11."""
from rules.foundations import to_fraction


def commando_modifier(points, *, alone):
    points = to_fraction(points)
    if points < to_fraction("1/2") or type(alone) is not bool:
        raise ValueError("A commando surprise attempt requires at least half a stacking point.")
    return int(2 * points) + (4 if alone else 0)


def ground_surprise_drm(die, modifier, *, commando):
    if type(die) is not int or not 1 <= die <= 10 or type(modifier) is not int or type(commando) is not bool:
        raise ValueError("Record a valid D10 and tactical surprise modifier.")
    if die + modifier > 6:
        return 2
    return 0 if commando else -4
