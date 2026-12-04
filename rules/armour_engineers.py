"""Verified ground combat effects under R16a 10.L.1/9 and 15.I/J."""
from fractions import Fraction
from rules.foundations import floor_whole

ARMOUR = {
    "Armour": (1, 1), "Assault Gun": (Fraction(1, 2), 1), "Tank Destroyer": (Fraction(1, 2), 1),
    "Light Armour": (Fraction(3, 4), Fraction(1, 2)), "Armoured Cavalry": (Fraction(3, 4), Fraction(1, 2)),
    "Engineer Tanks": (Fraction(1, 4), Fraction(1, 2)), "Flamethrower Tanks": (Fraction(1, 4), Fraction(1, 2)),
    "Mechanised": (Fraction(1, 4), Fraction(3, 4)),
}
ENGINEERS = {"Combat Engineer", "Assault Engineer", "Engineer Tanks", "Flamethrower Tanks"}
INFANTRY = {"Infantry", "Light Infantry", "Bicycle Infantry", "Naval Infantry"}
INFANTRY_AT = INFANTRY | {"Mountain Infantry", "Motorized Infantry", "Airborne", "Air Landing"}
SUPPLIED = {"Offensive", "General", "E1", "U1", "E2", "U2", "U3"}
HEAVY_AA = {"Heavy Antiaircraft", "Heavy Anti-Aircraft", "Heavy AA"}
ASE_FACTORS = {"full": Fraction(1), "half": Fraction(1, 2), "quarter": Fraction(1, 4), "none": Fraction(0)}
# C16 pp7–9. The ASE column is separate from the attack-strength multiplier.
FULL_ASE = {"Clear", "Steppe", "Hills/Desert Hills", "Woods", "Frozen Lake", "Waterways*", "Desert", "Sea Ice"}
HALF_ASE = {"Intensive Lakes*", "Wooded Hills", "Wooded Lakes#", "Hilly Wooded Lakes#", "Lakes & Steppe#",
            "Lakes & Hills#", "Sandy Desert", "Intensive Farm/Irrigation"}
NO_ASE = {"Mountains/Desert Mtn", "Swamp*", "Wooded Swamp#", "Lakes & Swamp*", "Wood Swamp & Lakes#",
          "Wooded Mountain", "Lakes & Mountain#", "Salt Marsh"}


def target_ase_factor(terrain, settlement):
    if settlement is None and terrain != "Sea Ice":
        return None
    terrain_scale = 1 if terrain in FULL_ASE else Fraction(1, 2) if terrain in HALF_ASE else 0 if terrain in NO_ASE else None
    town_scale = {"Great City": 0, "Major City": 0, "Small City": Fraction(1, 2),
                  "Large Town": Fraction(3, 4)}.get(settlement, 1)
    return terrain_scale * town_scale if terrain_scale is not None else None


def crossing_ase_factor(edge, weather, *, frozen=False):
    """C16 p8. None as a return value means missing or conflicting evidence."""
    absent = ("None", "Absent")
    fort = edge.get("fortification")
    relief, water = edge.get("relief"), edge.get("waterway")
    cliff, escarpment = edge.get("coastal_cliff"), edge.get("escarpment")
    higher = edge.get("higher_ground")
    if (fort not in (*absent, "Fortifications", "Major Fortifications")
            or edge.get("high_mountain") not in absent
            or relief not in (None, *absent, "Hill", "Wooded Hill", "Mountain", "Wooded Mountain")
            or water not in (*absent, "Minor River", "Canal", "Wadi", "Major River", "Full Lake")
            or water == "Full Lake" and not frozen
            or cliff not in (*absent, "Present") or escarpment not in (*absent, "Present")
            or escarpment == "Present" and cliff != "Present" and higher not in ("This hex", "Neighbor hex", "Level")):
        return None
    scale = {"Wooded Hill": Fraction(1, 2), "Mountain": Fraction(1, 2), "Wooded Mountain": 0}.get(relief, 1)
    if cliff == "Present" or escarpment == "Present" and higher == "This hex":
        scale *= Fraction(3, 4)
    if not frozen:
        if water == "Major River":
            scale = 0
        elif water not in absent:
            scale *= Fraction(3, 4) if water == "Wadi" and weather == "G" else Fraction(1, 2)
    return scale if fort in absent else 0


def combat_points(kind, heavy, sp, calendar):
    armour, at = ARMOUR.get(kind, (0, 0))
    if kind == "Armour" and heavy:
        armour, at = 2, 2
    if kind in ("Anti Tank", "Anti-Tank"):
        at = Fraction(1, 2) if calendar < (1942, 6, 1) else 1 if calendar < (1943, 6, 1) else Fraction(3, 2)
    if kind in INFANTRY_AT:
        at = 0 if calendar < (1942, 6, 1) else Fraction(1, 2) if calendar < (1943, 6, 1) else 1
    return sp * armour, sp * at


def soviet_combat_points(kind, size, descriptors, designation, sp, calendar, armour, at):
    """Apply R16a 17.C.10.l.ii, printed pp161–162 / PDF pp163–164."""
    tokens = set(designation.upper().split())
    if kind == "Light Armour":
        return armour / 2, at / 4
    if kind in {"Cavalry", "Cavalry/Mechanised", "Armoured Cavalry"} and (
            "GC" in tokens or "CC" in tokens or "Heavy" in descriptors):
        return sp * Fraction(3, 8), sp * Fraction(1, 4)
    if kind in {"Armour", "Mechanised"} and size == "Division" and not tokens & {"TC", "MC"}:
        return armour * Fraction(3, 4), at / 2
    if kind in {"Armour", "Mechanised"} and (tokens & {"TC", "MC"} or size in ("Brigade", "Regiment")):
        return armour, at
    if "Guards" in descriptors and calendar >= (1942, 11, 1):
        return armour, {"Division": 2, "Brigade": 1, "Regiment": Fraction(1, 2)}.get(size, at)
    return armour, at


def armour_defence_eligibility(nation, kind, designation, calendar):
    """R16a 10.L.1.e and 17.C.10.l.ii.7. Review prerequisites tied to campaign history."""
    if kind not in {"Armour", "Light Armour", "Armoured Cavalry"}:
        return "unavailable"
    if (nation == "germany" and calendar >= (1940, 10, 1)
            or nation == "france" and calendar >= (1939, 9, 1)):
        return "ready"
    if nation in {"soviet union", "ussr", "soviet"} and calendar >= (1943, 6, 2):
        return "review"
    if nation in {"united kingdom", "british commonwealth", "canada", "australia", "new zealand",
                  "south africa", "india", "united states", "usa", "japan"}:
        return "review"
    if nation == "italy" and set(designation.casefold().split()) & {"ariete", "arriete", "centauro"}:
        return "review"
    return "unavailable"


def armour_shock(points):
    return 4 if points >= 13 else 3 if points >= 11 else 2 if points >= 6 else int(points > 0)


def antitank_effect(armour, antitank):
    if armour < 3 or antitank < 2:
        return 0
    if antitank >= 13:
        return -4 if armour >= 13 else -3 if armour >= 9 else -2
    return -2 if antitank >= 6 and armour >= 9 else -1


def attack_supply_scale(status):
    return 1 if status == "Offensive" else Fraction(1, 2) if status in ("General", "E1", "U1") else 0


def engineer_points(kind, sp, *, city, fort, field):
    if kind == "Combat Engineer":
        return sp * (2 if city or fort else 1)
    return 4 * sp if kind in ENGINEERS and (city or fort or field) else 0


def engineer_drm(points, rivers):
    result = []
    if points >= 1:
        result.append(("combat engineers", 2 if points >= 4 else 1))
    if rivers and (bonus := min(3, floor_whole(min(rivers)))) > 0:
        result.append(("river crossing engineers", bonus))
    return result
