"""Operational bombing weather factors under R16a 3.A.5 and 8.B.9."""
from fractions import Fraction

from rules.foundations import to_fraction
from rules.naval_combat import sea_torpedo_factors


def ground_bombing_scale(review):
    if review is None:
        return Fraction(1)
    if not isinstance(review, dict):
        raise ValueError("Record the weather and nearby friendly forces at the ground target.")
    weather, distance, naval = (review.get(field) for field in ("weather", "friendly_distance", "coastal_ntg"))
    if (weather not in ("G", "P", "S") or distance is not None and (type(distance) is not int or not 0 <= distance <= 4)
            or type(naval) is not bool):
        raise ValueError("Review target weather, the nearest friendly ground force within four hexes, and any coastal NTG.")
    if distance is not None and distance <= 2:
        return Fraction(9, 10) if weather == "S" else Fraction(1)
    loss = {"G": Fraction(), "P": Fraction(1, 10), "S": Fraction(1, 2)}[weather]
    return 1 - (loss / 2 if naval or distance is not None else loss)


def reviewed_ground_bombing_scale(review):
    scale = ground_bombing_scale(review)
    if review is not None and to_fraction(review.get("scale")) != scale:
        raise ValueError("Bombing weather must match the recorded weather and proximity to friendly forces.")
    return scale


def sea_bombing_points(points, sea, nearby, *, torpedo=False):
    if sea not in ("Calm", "Rough", "Stormy") or type(nearby) is not bool:
        raise ValueError("Review the target's sea condition and nearby friendly forces.")
    points = to_fraction(points)
    if torpedo:
        return sea_torpedo_factors(points, sea)
    levels = ("Calm", "Rough", "Stormy")
    factors = (Fraction(1), Fraction(9, 10), Fraction(3, 4))
    return points * factors[max(0, levels.index(sea) - int(nearby))]


def reviewed_sea_bombing_scale(review):
    if review is None:
        return Fraction(1)
    if not isinstance(review, dict):
        raise ValueError("Record the sea condition and nearby friendly forces.")
    scale = sea_bombing_points(1, review.get("sea"), review.get("nearby"))
    if to_fraction(review.get("scale")) != scale:
        raise ValueError("Bombing factors must match the recorded sea condition and support.")
    return scale
