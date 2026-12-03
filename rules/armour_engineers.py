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
SUPPLIED = {"Offensive", "General", "E1", "U1", "E2", "U2", "U3"}


def combat_points(kind, heavy, sp, calendar):
    armour, at = ARMOUR.get(kind, (0, 0))
    if kind == "Armour" and heavy:
        armour, at = 2, 2
    if kind in ("Anti Tank", "Anti-Tank"):
        at = Fraction(1, 2) if calendar < (1942, 6, 1) else 1 if calendar < (1943, 6, 1) else Fraction(3, 2)
    if kind in INFANTRY:
        at = 0 if calendar < (1942, 6, 1) else Fraction(1, 2) if calendar < (1943, 6, 1) else 1
    return sp * armour, sp * at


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
