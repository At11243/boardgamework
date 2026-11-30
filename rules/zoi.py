"""TSWW Zones of Influence (ZOI) Projection & Movement Costs (M04).

Sources:
- R16a 5.A.9 (ZOI Definition), printed p26 / PDF p28
- R16a 7.B (ZOI Rules, Effects, Negation, River Modification), printed p37 / PDF p39
- C16 p11 (ZOI Charts for Non-Mountain & Mountain, ZOI Movement Cost Chart)
"""
from copy import deepcopy

from .foundations import decision_result, source_locator

ZOI_SOURCE = source_locator("R16a", "7.B", printed_page=37, pdf_page=39)
ZOI_CHART_SOURCE = source_locator("C16", "ZOI Charts", printed_page=11, pdf_page=11)

# C16 p11 ZOI Chart (Non-Mountain Terrain)
ZOI_NON_MOUNTAIN = {
    "XX": {"General": "Full", "A_SA": "Full"},
    "X": {"General": "Reduced", "A_SA": "Full"},
    "III": {"General": "None", "A_SA": "Reduced"},
    "II": {"General": "None", "A_SA": "None"},
}

# C16 p11 ZOI Chart (Mountain Terrain)
ZOI_MOUNTAIN = {
    "XX": {"General": "Full", "A_SA": "Full"},
    "X": {"General": "Full", "A_SA": "Full"},
    "III": {"General": "Reduced", "A_SA": "Full"},
    "II": {"General": "None", "A_SA": "Reduced"},
}

# C16 p11 ZOI Movement Cost Chart (Additional MP above terrain cost)
# Regular units: Full ZOI / Reduced ZOI
ZOI_COSTS_REGULAR = {
    "leave_ezoi": {"Full": 4, "Reduced": 3},
    "ezoi_to_ezoi": {"Full": 5, "Reduced": 3},
}

# Special units (Partisans & Special Forces / Commandos):
ZOI_COSTS_SPECIAL = {
    "leave_ezoi": {"Full": 2, "Reduced": 1},
    "ezoi_to_ezoi": {"Full": 3, "Reduced": 2},
}

ZOI_STRENGTH = {"None": 0, "Reduced": 1, "Full": 2}


def resolve_contested_zoi(friendly, enemy):
    """Return (effective EZOI, contested) under R16a 7.B.1.a.iv–v."""
    if enemy == "None":
        return "None", False
    if "Unknown" in (friendly, enemy):
        return "Unknown", False
    if friendly == enemy:
        return "Reduced", True
    if ZOI_STRENGTH[friendly] > ZOI_STRENGTH[enemy]:
        return "None", False
    return enemy, False


def supply_zoi_permission(level, contested, friendly_sp, *, overland=False, reduced_exception=False):
    """R16a 7.B.1.b.ii and 15.A.28/30. Return allowed, blocked, or pending."""
    if level == "None":
        return "allowed"
    if level == "Unknown":
        return "pending"
    if overland and level == "Reduced" and (contested or reduced_exception):
        return "allowed"
    if friendly_sp is None:
        return "pending"
    return "allowed" if friendly_sp >= (4 if level == "Full" else 1) else "blocked"


def unit_projected_zoi(unit_class_info, *, is_mountain_hex=False, is_arctic_zone=False, supply_status="General"):
    """Determine base ZOI level (Full, Reduced, None) a unit exerts into adjacent hexes."""
    if unit_class_info.get("is_rail_only"):
        return "None"

    # Support units (Artillery, Construction Eng, QM, HQs, Static AA) never exert ZOI (7.B.1.a.vi)
    if unit_class_info.get("is_support_unit"):
        return "None"

    printed_size = unit_class_info.get("unit_size_symbol", "None")  # XX, X, III, II
    chart = ZOI_MOUNTAIN if is_mountain_hex else ZOI_NON_MOUNTAIN
    row = chart.get(printed_size)
    if not row:
        return "None"

    zone_col = "A_SA" if is_arctic_zone else "General"
    base_zoi = row[zone_col]

    # Supply reduction: E or U supply lowers ZOI by one level (C16 p11 note)
    if supply_status in ("E1", "E2", "U1", "U2", "U3"):
        if base_zoi == "Full":
            base_zoi = "Reduced"
        elif base_zoi == "Reduced":
            base_zoi = "None"

    return base_zoi


def modify_zoi_across_hexside(base_zoi, *, hexside_waterway="None"):
    """R16a 7.B.1.c.iii: Across a Major River, Full ZOI becomes Reduced; Reduced becomes None."""
    if hexside_waterway == "Major River":
        if base_zoi == "Full":
            return "Reduced"
        return "None"
    return base_zoi


def evaluate_zoi_movement_cost(action, ezoi_level, *, is_special_forces=False):
    """Calculate additional MP cost for leaving an EZOI or moving EZOI-to-EZOI (C16 p11)."""
    if ezoi_level == "None" or not ezoi_level:
        return decision_result("allowed", "No EZOI cost.", value=0, sources=[ZOI_CHART_SOURCE])

    table = ZOI_COSTS_SPECIAL if is_special_forces else ZOI_COSTS_REGULAR
    costs = table.get(action)
    if not costs or ezoi_level not in costs:
        raise ValueError(f"Invalid ZOI action '{action}' or level '{ezoi_level}'")

    cost = costs[ezoi_level]
    return decision_result(
        "allowed",
        f"Additional {cost} MP to {action.replace('_', ' ')} ({ezoi_level} EZOI).",
        value=cost,
        inputs={"action": action, "ezoi_level": ezoi_level, "special_forces": is_special_forces},
        sources=[ZOI_SOURCE, ZOI_CHART_SOURCE],
    )
