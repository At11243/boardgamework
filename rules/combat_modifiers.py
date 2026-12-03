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
    "Mountains/Desert Mtn": ((50, 100, 75), (35, 100, 50), (35, 75, 50)),
    "Wooded Mountain": ((35, 125, 75), (35, 125, 50), (10, 75, 35)),
    "Lakes & Mountain#": ((25, 75, 50), (25, 50, 50), (10, 35, 35)),
    "Wooded Swamp#": ((50, 125, 75), (35, 100, 50), (25, 125, 50)),
    "Wooded Lakes#": ((75, 100, 75), (75, 100, 75), (50, 100, 50)),
    "Hilly Wooded Lakes#": ((75, 100, 50), (50, 100, 50), (35, 75, 35)),
    "Lakes & Hills#": ((100, 100, 100), (100, 100, 100), (100, 125, 100)),
    "Wood Swamp & Lakes#": ((50, 100, 75), (35, 100, 50), (25, 100, 50)),
}
TERRAIN_DRMS = {
    "Clear": (0, 0), "Steppe": (0, 0), "Hills/Desert Hills": (-1, -1), "Woods": (-1, -1),
    "Wooded Hills": (-2, -2), "Mountains/Desert Mtn": (-2, -2), "Wooded Mountain": (-2, -3),
    "Lakes & Mountain#": (-2, -3), "Wooded Swamp#": (-3, -3), "Wooded Lakes#": (-1, -2),
    "Hilly Wooded Lakes#": (-2, -2), "Lakes & Hills#": (-1, -2), "Wood Swamp & Lakes#": (-3, -3),
}
RELIEF_CROSSINGS = {
    "Hill": (((125, 100, 100), (100, 100, 100), (100, 125, 100)), (0, 0, 0)),
    "Wooded Hill": (((75, 125, 75), (75, 100, 50), (50, 75, 50)), (-1, -1, -1)),
    "Mountain": (((50, 100, 75), (35, 100, 50), (35, 75, 50)), (-1, -1, -1)),
    "Wooded Mountain": (((50, 100, 50), (25, 75, 50), (15, 50, 25)), (-1, -2, -2)),
    "Escarpment/Cliff": (((75, 50, 100), (50, 75, 75), (75, 100, 100)), (-1, -1, -1)),
}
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
    sea_ice_attackers: int = 0
    all_attackers_on_ice: bool = False
    sea_ice_defenders: bool = False


def terrain_combat_factor(terrain, weather, unit_class):
    if terrain not in TERRAIN_FACTORS or weather not in WEATHER or unit_class not in COMBAT_CLASSES:
        return None
    return Fraction(TERRAIN_FACTORS[terrain][WEATHER.index(weather)][COMBAT_CLASSES.index(unit_class)], 100)


def terrain_combat_drm(terrain, weather):
    if terrain in TERRAIN_DRMS and weather in WEATHER:
        return TERRAIN_DRMS[terrain][weather != "G"]
    return None


def hexside_combat_factors(properties, weather, temperature, unit_class, *, frozen=False,
                           mountain=False, light_infantry=False):
    """Calculate a reviewed single feature on the defender's side of the crossing."""
    if weather not in WEATHER or unit_class not in COMBAT_CLASSES:
        return None
    absent = ("None", "Absent")
    if (any(properties.get(field) not in absent for field in ("fortification", "high_mountain"))
            or any(properties.get(field) not in (*absent, "Present") for field in ("escarpment", "coastal_cliff"))):
        return None
    relief = properties.get("relief")
    cliff = properties["coastal_cliff"] == "Present"
    escarpment = properties["escarpment"] == "Present"
    higher = properties.get("higher_ground")
    if escarpment and not cliff and higher not in ("This hex", "Neighbor hex", "Level"):
        return None
    uphill = cliff or escarpment and higher == "This hex"
    water = properties.get("waterway")
    if relief not in (None, *absent) or uphill:
        if water not in absent or (uphill and relief not in (None, *absent)):
            return None
        row = RELIEF_CROSSINGS.get("Escarpment/Cliff" if uphill else relief)
        if row is None:
            return None
        index = WEATHER.index(weather)
        values, drms = row
        factor = Fraction(values[index][COMBAT_CLASSES.index(unit_class)], 100)
        if mountain:
            factor += Fraction(1, 4)
        if light_infantry and uphill:
            factor *= Fraction(5, 4)
        return factor, drms[index]
    if water in absent:
        return Fraction(1), 0
    if frozen or temperature not in ("C", "W", "H"):
        if frozen and water == "Major River" and weather == "S":
            return Fraction(1), -1
        return None
    elif water in ("Minor River", "Canal"):
        factor, drm = Fraction(1), -1
    elif water == "Major River":
        values = ((50, 25, 50), (25, 10, 25), (15, 10, 15))
        percent = values[WEATHER.index(weather)][COMBAT_CLASSES.index(unit_class)]
        factor, drm = Fraction(percent, 100), -1 if weather == "S" else -2
    else:
        return None
    return factor + (Fraction(1, 4) if mountain else 0), drm
