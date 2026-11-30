"""Supported ground-combat TEC factors (R16a 10.B/I, C16 pp7–8)."""

from fractions import Fraction
from dataclasses import dataclass


# Percent multipliers by weather and TEC movement class (Motorised/Cavalry/Others).
TERRAIN_FACTORS = {
    "Clear": ((125, 75, 100), (100, 100, 100), (100, 125, 100)),
    "Steppe": ((150, 75, 100), (125, 100, 100), (100, 125, 100)),
    "Hills/Desert Hills": ((125, 100, 100), (100, 100, 100), (100, 125, 100)),
    "Woods": ((100, 125, 100), (100, 135, 100), (75, 135, 100)),
    "Wooded Hills": ((100, 125, 75), (75, 100, 50), (50, 100, 50)),
}
TERRAIN_DRMS = {"Clear": 0, "Steppe": 0, "Hills/Desert Hills": -1, "Woods": -1, "Wooded Hills": -2}
# City Types chart, Barbarossa General Charts v1.6, p9.
CITY_ATTACK_FACTORS = {
    "Great City": (Fraction(1, 2), -3),
    "Major City": (Fraction(3, 4), -2),
    "Small City": (Fraction(1), -1),
    "Large Town": (Fraction(1), 0),
    "Town": (Fraction(1), 0),
    "Point of Interest": (Fraction(1), 0),
    "None": (Fraction(1), 0),
}
COMBAT_CLASSES = ("Motorised", "Cavalry", "Others")
WEATHER = ("G", "P", "S")

# C16 pp7–8 combat entries marked R. The adjacent movement column has
# different R entries, so Rule 10.A needs both checks.
def combat_requires_road(terrain, weather, unit_class, *, relief=None):
    if terrain == "Salt Marsh" and unit_class in ("Motorised", "Others"):
        return True
    return unit_class == "Motorised" and (
        (weather == "S" and (terrain == "Mountains/Desert Mtn" or relief == "Mountain"))
        or (weather in ("P", "S") and (
            terrain in ("Wooded Mountain", "Lakes & Mountain#") or relief == "Wooded Mountain"
        ))
    )


@dataclass(frozen=True)
class GroundCombatFactors:
    attack: Fraction | None
    defence: Fraction | None
    modifiers: tuple[tuple[str, int], ...]
    details: tuple[str, ...]
    printed_attack: Fraction | None = None
    printed_defence: Fraction | None = None
    attack_crossings_known: bool = False


def terrain_combat_factor(terrain, weather, unit_class):
    if terrain not in TERRAIN_FACTORS or weather not in WEATHER or unit_class not in COMBAT_CLASSES:
        return None
    return Fraction(TERRAIN_FACTORS[terrain][WEATHER.index(weather)][COMBAT_CLASSES.index(unit_class)], 100)


def hexside_combat_factors(properties, weather, temperature, unit_class, *, frozen=False):
    """Return the factor and DRM for an ordinary clear or river crossing.

    Keep special, frozen, obstructed and unverified crossings open for review.
    """
    if weather not in WEATHER or unit_class not in COMBAT_CLASSES:
        return None
    if any(properties.get(field) not in ("None", "Absent")
           for field in ("escarpment", "coastal_cliff", "fortification", "high_mountain")):
        return None
    if properties.get("relief") not in (None, "None", "Absent"):
        return None
    water = properties.get("waterway")
    if water in ("None", "Absent"):
        return Fraction(1), 0
    if frozen or temperature not in ("C", "W", "H"):
        if frozen and water == "Major River" and weather == "S":
            return Fraction(1), -1
        return None
    if water in ("Minor River", "Canal"):
        return Fraction(1), -1
    if water == "Major River":
        values = ((50, 25, 50), (25, 10, 25), (15, 10, 15))
        percent = values[WEATHER.index(weather)][COMBAT_CLASSES.index(unit_class)]
        return Fraction(percent, 100), -1 if weather == "S" else -2
    return None
