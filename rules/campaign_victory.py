"""Standalone Barbarossa VP chart in C16 pp34–35 and R16a 19.A."""

from fractions import Fraction

from rules.foundations import to_fraction


VICTORY_EVENT = "barbarossa_victory"
SUPPLY_TERMINAL_CAPTURE = "supply_terminal_capture"
VICTORY_FIRST = (1941, 6, 2)
VICTORY_LAST = (1943, 6, 2)
AGREED_WINNERS = {"axis": "Agreed Axis victory", "allied": "Agreed Allied victory", "draw": "Agreed draw"}
REVIEWED_CAPTURE_BONUSES = {"smolensk": "Smolensk", "donbas": "Donbas"}
VP_GENERAL = {
    "oil": ("Oil facility captured or liberated", (20, 60), (20, 60)),
    "factory": ("Factory captured or liberated", (10, 30), (10, 30)),
    "army_hq": ("Army HQ destroyed", (5, 15), (5, 15)),
    "motorised": ("Motorised SP destroyed", (3, 5), (3, 6)),
    "infantry": ("Infantry SP destroyed", (1, 1), (1, 2)),
    "fighter": ("Type F squadron destroyed", (2, 2), (2, 2)),
    "b_r_t": ("Type B, R or T squadron destroyed", (1, 1), (1, 1)),
    "a_d": ("Type A or D squadron destroyed", (1, 1), (2, 2)),
    "capital_ship": ("Capital ship sunk", (6, 10), (10, 10)),
    "major_warship": ("Major combatant sunk", (3, 5), (5, 5)),
    "escort_shipping": ("Escort, SSF step, NSP or full-strength FAS/MSF sunk", (1, 2), (2, 2)),
    "oil_hit": ("Hit on an oil facility", (0, 0), (10, 10)),
    "berlin_hit": ("Hit on Berlin", (0, 0), (15, 25)),
}
VP_BONUSES = {
    "smolensk": ("Capture of Smolensk", 10, ("axis", "allied")),
    "cut_volga": ("Cut the Volga between Astrakhan and Moscow", 20, ("axis", "allied")),
    "donbas": ("Capture of the Donbas", 40, ("axis", "allied")),
    "government_move": ("Soviet government counter moves", 100, ("axis",)),
    "convoy_scatter": ("Western Allied convoy scatters", 60, ("axis",)),
    "motor_demotion": ("German motorised division becomes semi-motorised", 5, ("allied",)),
    "reopen_great_city": ("Open supply to an isolated Great City", 100, ("allied",)),
    "capture_st_qm": ("Capture of supply terminal or quartermaster", 20, ("axis", "allied")),
    "logistics_points": ("Capture or destruction of LP", 5, ("axis", "allied")),
}


def victory_date(date):
    if (not isinstance(date, (list, tuple)) or len(date) != 3 or type(date[0]) is not int
            or type(date[1]) is not int or not 1 <= date[1] <= 12 or date[2] not in ("I", "II")):
        raise ValueError("Enter a valid Barbarossa Game Turn date.")
    return date[0], date[1], 1 if date[2] == "I" else 2


def victory_award(category, side, date, quantity):
    period = victory_date(date)
    if side not in ("axis", "allied") or not VICTORY_FIRST <= period <= VICTORY_LAST:
        raise ValueError("Use an eligible side and a date within the standalone campaign.")
    quantity = to_fraction(quantity)
    if quantity <= 0:
        raise ValueError("Enter a positive quantity for this VP award.")
    if category in VP_GENERAL:
        label, axis, allied = VP_GENERAL[category]
        rate = (axis if side == "axis" else allied)[int(date[0] >= 1942)]
    elif category in VP_BONUSES:
        label, rate, sides = VP_BONUSES[category]
        if side not in sides:
            raise ValueError(f"The chart does not award {label.lower()} to this side.")
    else:
        raise ValueError("Select a printed Barbarossa VP category.")
    if not rate:
        raise ValueError("The chart has no award for this side and condition.")
    if category not in ("motorised", "infantry", "logistics_points") and quantity.denominator != 1:
        raise ValueError("Count this award in whole events or counter steps.")
    return quantity * rate


def victory_level(axis, allied):
    margin = to_fraction(axis) - to_fraction(allied)
    spread = abs(margin)
    if spread < 51:
        return "Draw", margin
    level = "Decisive" if spread >= 151 else "Major" if spread >= 101 else "Minor"
    return f"{level} {'Axis' if margin > 0 else 'Allied'} victory", margin
