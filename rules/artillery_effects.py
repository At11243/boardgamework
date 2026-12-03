"""Ground artillery roles and attack multipliers under R16a 10.L.10."""
from fractions import Fraction


def artillery_kind(unit_type, descriptors=()):
    if unit_type in ("Coastal Defense", "Coastal Defence"):
        return "coastal"
    if not any(token in unit_type for token in ("Artillery", "Mortar", "Rocket")) or unit_type.endswith("HQ"):
        return None
    if "Siege" in unit_type or {"Siege", "Very Heavy", "Super Heavy"}.intersection(descriptors):
        return "siege"
    if "Heavy" in unit_type or "Heavy" in descriptors:
        return "heavy"
    return "field"


def artillery_factors(kind, *, support, city=False, major_fort=False, ice=False, major_river=False):
    stack = Fraction(1, 2) if kind != "coastal" and support < 1 else Fraction(1)
    target = (4 if major_fort else 3 if city else 2 if ice else 1) if kind in ("heavy", "siege") else 1
    river = (Fraction(1, 2) if kind == "siege" else Fraction(1)) if major_river and kind != "coastal" else None
    return stack, target, river
