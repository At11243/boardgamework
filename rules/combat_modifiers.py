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
    "Intensive Lakes*": ((75, 75, 100), (75, 75, 100), (75, 100, 100)),
    "Swamp*": ((50, 125, 100), (35, 100, 75), (25, 50, 50)),
    "Lakes & Steppe#": ((100, 75, 100), (100, 75, 100), (100, 100, 100)),
    "Lakes & Swamp*": ((50, 100, 100), (35, 100, 75), (25, 50, 50)),
    "Frozen Lake": ((150, 75, 100), (125, 100, 100), (100, 125, 100)),
    "Waterways*": ((75, 50, 75), (50, 25, 50), (50, 25, 50)),
    "Salt Marsh": ((10, None, 10),) * 3,
    "Desert": ((150, 50, 100), (125, 50, 100), (100, 35, 75)),
    "Sandy Desert": ((125, 50, 100), (100, 50, 100), (50, 35, 75)),
    "Intensive Farm/Irrigation": ((125, 75, 100), (75, 100, 100), (25, 75, 50)),
}
TERRAIN_DRMS = {
    "Clear": (0, 0), "Steppe": (0, 0), "Hills/Desert Hills": (-1, -1), "Woods": (-1, -1),
    "Wooded Hills": (-2, -2), "Mountains/Desert Mtn": (-2, -2), "Wooded Mountain": (-2, -3),
    "Lakes & Mountain#": (-2, -3), "Wooded Swamp#": (-3, -3), "Wooded Lakes#": (-1, -2),
    "Hilly Wooded Lakes#": (-2, -2), "Lakes & Hills#": (-1, -2), "Wood Swamp & Lakes#": (-3, -3),
    "Intensive Lakes*": (-1, -2), "Swamp*": (-2, -2), "Lakes & Steppe#": (-1, -1),
    "Lakes & Swamp*": (-2, -3), "Frozen Lake": (-1, -1), "Waterways*": (-1, -1),
    "Salt Marsh": (-5, -5), "Desert": (0, 0), "Sandy Desert": (0, -1),
    "Intensive Farm/Irrigation": (-1, -1),
}
# C16 pp7 and 9. Each string lists Motorised, Cavalry and Other.
TERRAIN_GOING = {
    "Clear": ("GGG",) * 3, "Steppe": ("GGG",) * 3, "Frozen Lake": ("GGG",) * 3,
    "Hills/Desert Hills": ("FGG",) * 3, "Woods": ("FGG",) * 3,
    "Wooded Hills": ("PFP", "PFP", "PPP"), "Mountains/Desert Mtn": ("PFP", "PFP", "PPP"),
    "Wooded Mountain": ("PFP",) * 3, "Lakes & Mountain#": ("PPP",) * 3,
    "Wooded Swamp#": ("PPF", "PPF", "PPP"), "Wooded Lakes#": ("PFP",) * 3,
    "Hilly Wooded Lakes#": ("FFF", "FFF", "PFF"), "Lakes & Hills#": ("FFF",) * 3,
    "Wood Swamp & Lakes#": ("PPF", "PPF", "PPP"), "Intensive Lakes*": ("FFF",) * 3,
    "Swamp*": ("PPF", "PPF", "PPP"), "Lakes & Steppe#": ("FFF",) * 3,
    "Lakes & Swamp*": ("PPF", "PPF", "PPP"), "Waterways*": ("PPP", "PPF", "PPP"),
    "Salt Marsh": ("P-P",) * 3, "Desert": ("GPG", "GGG", "FFP"),
    "Sandy Desert": ("FPG", "GGG", "PPP"), "Intensive Farm/Irrigation": ("GGG", "PFF", "PPP"),
}
GOING_CEV = {"G": (120, 110, 80), "F": (100, 100, 75), "P": (80, 90, 50)}
NATIONAL_CEV = {
    "germany": (150, 140, 130), "finland": (140, 130, 130),
    "unitedkingdom": (130, 130, 130), "britishcommonwealth": (130, 130, 130),
    "canada": (130, 130, 130), "australia": (130, 130, 130),
    "newzealand": (130, 130, 130), "southafrica": (130, 130, 130),
    "india": (130, 130, 130), "unitedstates": (100, 120, 130),
}
FORT_CROSSINGS = {"Fortifications": (-1, -2, -3), "Major Fortifications": (-2, -3, -4)}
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
    supply_statuses: tuple[str | None, ...] | None = None
    contingent_choices: tuple[tuple[str, tuple[str, ...]], ...] = ()
    ground_units: tuple[tuple[str, str], ...] = ()
    fortification_ruling_required: bool = False
    heavy_aa_candidates: tuple[tuple[str, str], ...] = ()
    ade_candidates: tuple[tuple[str, str], ...] = ()
    political_police: bool = False
    isolated_coastal_fire: tuple[tuple[str, str], ...] = ()


def national_combat_efficiency(nation, year, *, service=None, size=None, designation=None):
    """C16 p12. The Soviet weather and political rules are applied by campaign state."""
    key = "".join(letter for letter in (nation or "").lower() if letter.isalpha())
    if key == "germany":
        # R16a 17.C.4, printed p149 / PDF p151, Waffen SS and SS Polizei Security Forces.
        rear_brigades = {"infantry brigade 1 rffss", "infantry brigade 2 rffss", "infantry brigade polizei",
                         "cavalry brigade kavallerie"}
        if service == "SS Police" or (service == "Waffen SS" and size == "Brigade"
                                     and (designation or "").casefold() in rear_brigades):
            return Fraction(1)
    return Fraction(NATIONAL_CEV.get(key, (100, 100, 100))[min(2, max(0, year - 1941))], 100)


def contingent_factors(participants, lead=None, *, attacking):
    """R16a 10.C.5. Participants map counter IDs to contingent and verified SP."""
    nations = {nation for nation, _ in participants.values()}
    if None in nations:
        return None, ()
    if len(nations) < 2:
        return dict.fromkeys(participants, Fraction(1)), ()
    if any(points is None for _, points in participants.values()):
        return None, ()
    strength = {nation: sum(sp for key, sp in participants.values() if key == nation) for nation in nations}
    tied = tuple(sorted(nation for nation, sp in strength.items() if sp == max(strength.values())))
    if len(tied) > 1 and lead not in tied:
        return None, tied
    majority = tied[0] if len(tied) == 1 else lead
    minority = Fraction(1, 2) if attacking else Fraction(3, 4)
    return {uid: Fraction(1) if nation == majority else minority
            for uid, (nation, _) in participants.items()}, ()


def interdicted_combat_supply(status, levels):
    """R16a 5.A.10.b.iii and 8.G.2.i. Use effective levels of distinct zones."""
    if any(type(level) is not int or level not in (1, 2, 3, 4) for level in levels):
        raise ValueError("Use a BAI level from 1 to 4 for each distinct zone.")
    if 4 in levels and status in ("Offensive", "General"):
        status = "E1"
    elif 3 in levels:
        status = {"Offensive": "General", "General": "E1"}.get(status, status)
    penalty = min(40, sum((0, 10, 15, 20, 25)[level] for level in levels))
    return status, Fraction(100 - penalty, 100)


def going_combat_factor(terrain, weather, unit_class, kind, *, settlement=None):
    # Full sea ice uses R16a 3.B.5.b.v.4. C16 does not assign it a Going grade.
    if terrain == "Sea Ice":
        return Fraction(1)
    if settlement in ("Great City", "Major City", "Small City", "Large Town", "Town") and weather in WEATHER:
        return Fraction(GOING_CEV["G"][WEATHER.index(weather)], 100)  # C16 p9 City Types.
    if terrain not in TERRAIN_GOING or weather not in WEATHER or unit_class not in COMBAT_CLASSES:
        return None
    index = WEATHER.index(weather)
    grade = TERRAIN_GOING[terrain][index][COMBAT_CLASSES.index(unit_class)]
    if kind == "Mountain":
        grade = "F" if "Mountain" in terrain else "G"
    elif kind == "Ski":
        grade = "F" if "Mountain" in terrain or "Hill" in terrain else "G"
    elif kind == "Light Infantry" and terrain in ("Jungle", "Wooded Hills"):
        grade = "G"
    return Fraction(GOING_CEV[grade][index], 100) if grade in GOING_CEV else None


def terrain_combat_factor(terrain, weather, unit_class):
    if terrain not in TERRAIN_FACTORS or weather not in WEATHER or unit_class not in COMBAT_CLASSES:
        return None
    percent = TERRAIN_FACTORS[terrain][WEATHER.index(weather)][COMBAT_CLASSES.index(unit_class)]
    return Fraction(percent, 100) if percent is not None else None


def terrain_combat_drm(terrain, weather):
    if terrain in TERRAIN_DRMS and weather in WEATHER:
        return TERRAIN_DRMS[terrain][weather != "G"]
    return None


def printed_fortification_factors(fort, weather, unit_class):
    if weather not in WEATHER or unit_class not in COMBAT_CLASSES:
        return None
    drms = FORT_CROSSINGS.get(fort)
    if drms:
        return Fraction((50, 25, 75)[COMBAT_CLASSES.index(unit_class)], 100), drms[WEATHER.index(weather)]
    return None


def printed_hex_fortification(properties):
    return {"Improved Fort": "Major Fortifications", "Unimproved Fort": "Fortifications"}.get(
        properties.get("fortification"))


def reduced_printed_fortifications(entries):
    """R16a 4.A.2. Read the retreat and advance from the active history."""
    from .terminal_supply import QM_RETREAT_UNEMPLACEMENT

    reduced = set()
    retreat_effects = {"retreat", "commando retreat", "no legal retreat", "enemy ZOI elimination",
                       "stacking reduction", "enemy ZOI reduction", QM_RETREAT_UNEMPLACEMENT}
    for entry in entries:
        if entry["kind"] == "combat_advance" and entry["payload"].get("defender_retreated") is True:
            reduced.add(tuple(entry["payload"]["advances"][0]["after"]["hex_key"]))
            continue
        if entry["kind"] not in ("combat_retreat", "combat_decisive", "combat_stavka"):
            continue
        payload = entry["payload"]
        if not payload.get("advances"):
            continue
        target = tuple(payload["advances"][0]["after"]["hex_key"])
        changes = [*payload.get("counter_changes", ()),
                   *(change for stage in payload.get("stages", ()) for change in stage["counter_changes"])]
        if any(change.get("path") and tuple(change["path"][0]) == target
               and retreat_effects.intersection(change.get("effects", ())) for change in changes):
            reduced.add(target)
    return reduced


def reviewed_combat_hexside(defender_edge, attacker_edge):
    """Both records describe the same crossing, viewed from opposite directions."""
    from maps.mapping_fields import MOVEMENT_HEXSIDE_FIELDS, reconcile_hexsides

    result, _ = reconcile_hexsides(defender_edge, attacker_edge, MOVEMENT_HEXSIDE_FIELDS)
    for field in MOVEMENT_HEXSIDE_FIELDS:
        result.setdefault(field, None if field == "relief" and field not in defender_edge and field not in attacker_edge else "Unknown")
    return result


def hexside_combat_factors(properties, weather, temperature, unit_class, *, frozen=False,
                           mountain=False, light_infantry=False, river_attack_factor=None,
                           ignore_major_fort_strength=False):
    """Calculate the reviewed approach, including the printed works it crosses."""
    if weather not in WEATHER or unit_class not in COMBAT_CLASSES:
        return None
    absent = ("None", "Absent")
    fort = properties.get("fortification")
    if (fort not in (*absent, *FORT_CROSSINGS) or properties.get("high_mountain") not in absent
            or any(properties.get(field) not in (*absent, "Present") for field in ("escarpment", "coastal_cliff"))):
        return None
    index = WEATHER.index(weather)
    class_index = COMBAT_CLASSES.index(unit_class)
    multiplier, drm = Fraction(1), 0
    if fort in FORT_CROSSINGS:
        multiplier, drm = printed_fortification_factors(fort, weather, unit_class)
        if fort == "Major Fortifications" and ignore_major_fort_strength:
            multiplier = Fraction(1)
    relief = properties.get("relief")
    cliff = properties["coastal_cliff"] == "Present"
    escarpment = properties["escarpment"] == "Present"
    higher = properties.get("higher_ground")
    if escarpment and not cliff and higher not in ("This hex", "Neighbor hex", "Level"):
        return None
    uphill = cliff or escarpment and higher == "This hex"
    water = properties.get("waterway")
    features = [relief] if relief not in (None, *absent) else []
    if uphill:
        features.append("Escarpment/Cliff")
    for feature in features:
        row = RELIEF_CROSSINGS.get(feature)
        if row is None:
            return None
        values, drms = row
        factor = Fraction(values[index][class_index], 100)
        if mountain:
            factor += Fraction(1, 4)
        if light_infantry and feature == "Escarpment/Cliff":
            # R16a 10.L.3 specifies 25 percent, while C16 p8 describes adding 0.25.
            factor *= Fraction(5, 4)
        multiplier *= factor
        drm += drms[index]
    if water in absent:
        return multiplier, drm
    if water == "Full Lake":
        return (multiplier, drm - 1) if frozen else None
    if not frozen and temperature not in ("C", "W", "H"):
        return None
    if water in ("Minor River", "Canal", "Wadi") or (frozen and water == "Major River"):
        factor, water_drm = Fraction(1), -1
    elif water == "Major River":
        values = ((50, 25, 50), (25, 10, 25), (15, 10, 15))
        percent = values[WEATHER.index(weather)][COMBAT_CLASSES.index(unit_class)]
        factor, water_drm = Fraction(percent, 100), -1 if weather == "S" else -2
    else:
        return None
    if water == "Major River" and river_attack_factor is not None:
        factor = river_attack_factor
    elif mountain and not (water == "Major River" and frozen):
        factor += Fraction(1, 4)
    return multiplier * factor, drm + water_drm
