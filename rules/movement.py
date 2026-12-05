"""TSWW Ground Unit Movement Classes, Terrain/Hexside Semantics & MP Costs (G02, M01-M03).

Sources:
- R16a 3.A.8 (Freezing, Flooding, Mud, Snow), printed pp14-15 / PDF pp16-17
- R16a 3.B.1 (Arctic Region Movement), printed pp15-16 / PDF pp17-18
- R16a 5.A.3 (Ground Unit Types), printed p25 / PDF p27
- R16a 7.C-G (General Movement, Modes, Roads/Tracks/Bridges, Special Units), printed pp37-44 / PDF pp39-46
- C16 pp7-9 (Terrain Effects Chart Parts 1-3)
"""
from fractions import Fraction
import re

from maps.mapping_fields import MOVEMENT_HEXSIDE_FIELDS, reconcile_hexsides, terrain_component_verified
from .coastal_artillery import emplacement_movement_reason
from .foundations import decision_result, source_locator, to_fraction, format_fraction
from .weather import hex_weather_status, parse_climate_zone

MOVEMENT_SOURCE = source_locator("R16a", "7.C-D", printed_page=37, pdf_page=39)
MOVEMENT_MODE_SOURCE = source_locator("R16a", "7.D.2", printed_page=39, pdf_page=41)
ROADS_SOURCE = source_locator("R16a", "7.F.3-5", printed_page=42, pdf_page=44)
SPECIAL_UNITS_SOURCE = source_locator("R16a", "7.G", printed_page=44, pdf_page=46)
ARCTIC_MOVEMENT_SOURCE = source_locator("R16a", "3.B.1", printed_page=16, pdf_page=18)
MUD_FLOOD_SOURCE = source_locator("R16a", "3.A.8.c-d", printed_page=15, pdf_page=17)
LAKE_HEXSIDE_SOURCE = source_locator("R16a", "3.A.8.b.iii.3", printed_page=14, pdf_page=16)
TEC_1_SOURCE = source_locator("C16", "Terrain Effects Chart Part 1", printed_page=7, pdf_page=7)
TEC_2_SOURCE = source_locator("C16", "Terrain Effects Chart Part 2", printed_page=8, pdf_page=8)
TEC_3_SOURCE = source_locator("C16", "Terrain Effects Chart Part 3", printed_page=9, pdf_page=9)

MOVEMENT_MODE_MULTIPLIERS = {"Tactical": Fraction(1), "Operational": Fraction(3, 2), "Administrative": Fraction(2)}
MOVEMENT_MODES = tuple(MOVEMENT_MODE_MULTIPLIERS)
GROUND_TRANSPORT_TYPES = frozenset(("Transport", "Heavy Transport"))

MOTORISED_UNIT_TYPES = frozenset({
    "Armour",
    "Light Armour",
    "Mechanised",
    "Flamethrower Tanks",
    "Assault Gun",
    "Tank Destroyer",
    "Engineer Tanks",
    "Motorcycle",
    "Quarter Master",
    "Motorised Quarter Master",
}) | GROUND_TRANSPORT_TYPES

# R16a 5.A.3.b.i: Semi-motorised armour/lt arm/mech must always move as motorised.
SEMI_MOT_ALWAYS_MOTORISED_TYPES = frozenset({"Armour", "Light Armour", "Mechanised"})
UNIT_MOBILITY_DESCRIPTORS = {"Motorized", "Semi Motorized"}

# C16 p7: MP cost cells per (TEC terrain row, weather G/P/S, class Motorised/Cavalry/Others).
# Values: int, "R<int>" (allowed only along road/track), or "Prohib".
TEC_HEX_MP = {
    "Clear": {
        "G": {"Motorised": 1, "Cavalry": 1, "Others": 1},
        "P": {"Motorised": 2, "Cavalry": 1, "Others": 2},
        "S": {"Motorised": 3, "Cavalry": 2, "Others": 3},
    },
    "Steppe": {
        "G": {"Motorised": 1, "Cavalry": 1, "Others": 1},
        "P": {"Motorised": 2, "Cavalry": 1, "Others": 2},
        "S": {"Motorised": 3, "Cavalry": 2, "Others": 3},
    },
    "Intensive Lakes*": {
        "G": {"Motorised": 2, "Cavalry": 1, "Others": 1},
        "P": {"Motorised": 3, "Cavalry": 2, "Others": 2},
        "S": {"Motorised": 3, "Cavalry": 2, "Others": 2},
    },
    "Hills/Desert Hills": {
        "G": {"Motorised": 2, "Cavalry": 1, "Others": 2},
        "P": {"Motorised": 3, "Cavalry": 2, "Others": 3},
        "S": {"Motorised": 4, "Cavalry": 3, "Others": 4},
    },
    "Mountains/Desert Mtn": {
        "G": {"Motorised": 4, "Cavalry": 2, "Others": 2},
        "P": {"Motorised": 5, "Cavalry": 3, "Others": 3},
        "S": {"Motorised": "R6", "Cavalry": 4, "Others": 4},
    },
    "Woods": {
        "G": {"Motorised": 2, "Cavalry": 2, "Others": 2},
        "P": {"Motorised": 3, "Cavalry": 3, "Others": 3},
        "S": {"Motorised": 4, "Cavalry": 3, "Others": 4},
    },
    "Swamp*": {
        "G": {"Motorised": 4, "Cavalry": 3, "Others": 3},
        "P": {"Motorised": 5, "Cavalry": 4, "Others": 4},
        "S": {"Motorised": 7, "Cavalry": 6, "Others": 5},
    },
    "Wooded Swamp#": {
        "G": {"Motorised": 5, "Cavalry": 4, "Others": 4},
        "P": {"Motorised": 6, "Cavalry": 5, "Others": 5},
        "S": {"Motorised": 8, "Cavalry": 6, "Others": 6},
    },
    "Wooded Hills": {
        "G": {"Motorised": 3, "Cavalry": 2, "Others": 3},
        "P": {"Motorised": 4, "Cavalry": 3, "Others": 4},
        "S": {"Motorised": 5, "Cavalry": 4, "Others": 5},
    },
    "Wooded Lakes#": {
        "G": {"Motorised": 3, "Cavalry": 2, "Others": 2},
        "P": {"Motorised": 4, "Cavalry": 3, "Others": 3},
        "S": {"Motorised": 5, "Cavalry": 4, "Others": 4},
    },
    "Hilly Wooded Lakes#": {
        "G": {"Motorised": 3, "Cavalry": 2, "Others": 3},
        "P": {"Motorised": 4, "Cavalry": 3, "Others": 4},
        "S": {"Motorised": 5, "Cavalry": 4, "Others": 5},
    },
    "Lakes & Steppe#": {
        "G": {"Motorised": 2, "Cavalry": 1, "Others": 1},
        "P": {"Motorised": 3, "Cavalry": 2, "Others": 2},
        "S": {"Motorised": 4, "Cavalry": 3, "Others": 3},
    },
    "Lakes & Hills#": {
        "G": {"Motorised": 2, "Cavalry": 1, "Others": 2},
        "P": {"Motorised": 4, "Cavalry": 3, "Others": 4},
        "S": {"Motorised": 5, "Cavalry": 4, "Others": 5},
    },
    "Lakes & Swamp*": {
        "G": {"Motorised": 6, "Cavalry": 3, "Others": 3},
        "P": {"Motorised": 8, "Cavalry": 5, "Others": 5},
        "S": {"Motorised": 9, "Cavalry": 6, "Others": 5},
    },
    "Wood Swamp & Lakes#": {
        "G": {"Motorised": 6, "Cavalry": 4, "Others": 4},
        "P": {"Motorised": 8, "Cavalry": 5, "Others": 6},
        "S": {"Motorised": 10, "Cavalry": 6, "Others": 6},
    },
    "Wooded Mountain": {
        "G": {"Motorised": 6, "Cavalry": 4, "Others": 4},
        "P": {"Motorised": "R8", "Cavalry": 6, "Others": 6},
        "S": {"Motorised": "R10", "Cavalry": 7, "Others": 8},
    },
    "Lakes & Mountain#": {
        "G": {"Motorised": 6, "Cavalry": 3, "Others": 3},
        "P": {"Motorised": "R8", "Cavalry": 5, "Others": 5},
        "S": {"Motorised": "R9", "Cavalry": 6, "Others": 6},
    },
    "Frozen Lake": {
        "G": {"Motorised": 2, "Cavalry": 2, "Others": 1},
        "P": {"Motorised": 3, "Cavalry": 2, "Others": 3},
        "S": {"Motorised": 4, "Cavalry": 3, "Others": 4},
    },
    "Waterways*": {
        "G": {"Motorised": 3, "Cavalry": 2, "Others": 2},
        "P": {"Motorised": 4, "Cavalry": 3, "Others": 3},
        "S": {"Motorised": 5, "Cavalry": 4, "Others": 4},
    },
    "Salt Marsh": {
        "G": {"Motorised": "R3", "Cavalry": "Prohib", "Others": "R3"},
        "P": {"Motorised": "R5", "Cavalry": "Prohib", "Others": "R5"},
        "S": {"Motorised": "R7", "Cavalry": "Prohib", "Others": "R7"},
    },
    "Desert": {
        "G": {"Motorised": 1, "Cavalry": 3, "Others": 1},
        "P": {"Motorised": 2, "Cavalry": 4, "Others": 2},
        "S": {"Motorised": "R4", "Cavalry": 5, "Others": 3},
    },
    "Sandy Desert": {
        "G": {"Motorised": 3, "Cavalry": 3, "Others": 2},
        "P": {"Motorised": 4, "Cavalry": 4, "Others": 3},
        "S": {"Motorised": "R5", "Cavalry": 6, "Others": 4},
    },
    "Intensive Farm/Irrigation": {
        "G": {"Motorised": 1, "Cavalry": 1, "Others": 1},
        "P": {"Motorised": 3, "Cavalry": 2, "Others": 2},
        "S": {"Motorised": "R6", "Cavalry": 5, "Others": 5},
    },
}

# C16 p9 Inaccessible Terrain (* Special Forces treat as Clear)
INACCESSIBLE_TERRAIN = {
    "Salt Lake": "R*",
    "Glacier": "P",
    "Unfrozen Sea/Lake": "P",
    "High Mtn/Lava Flow": "P",
}

# C16 p8 Terrain Hexsides & Fortification Types additional MP costs
TEC_HEXSIDE_MP = {
    "River/Canal/Wadi": {
        "G": {"Motorised": 2, "Cavalry": 2, "Others": 2},
        "P": {"Motorised": 3, "Cavalry": 3, "Others": 3},
        "S": {"Motorised": 1, "Cavalry": 1, "Others": 1},
    },
    "Major River": {
        "G": {"Motorised": 4, "Cavalry": 4, "Others": 4},
        "P": {"Motorised": 6, "Cavalry": 6, "Others": 6},
        "S": {"Motorised": 2, "Cavalry": 2, "Others": 2},
    },
    "Frozen Lake": {
        "G": {"Motorised": 1, "Cavalry": 1, "Others": 1},
        "P": {"Motorised": 1, "Cavalry": 1, "Others": 1},
        "S": {"Motorised": 1, "Cavalry": 1, "Others": 1},
    },
    "Sea Ice": {
        "G": {"Motorised": 2, "Cavalry": 2, "Others": 2},
        "P": {"Motorised": 2, "Cavalry": 2, "Others": 2},
        "S": {"Motorised": "N/A", "Cavalry": "N/A", "Others": "N/A"},
    },
    "Hill": {
        "G": {"Motorised": 1, "Cavalry": 1, "Others": 1},
        "P": {"Motorised": 2, "Cavalry": 1, "Others": 2},
        "S": {"Motorised": 2, "Cavalry": 2, "Others": 2},
    },
    "Escarpment": {
        "G": {"Motorised": 1, "Cavalry": 1, "Others": 1},
        "P": {"Motorised": 2, "Cavalry": 2, "Others": 2},
        "S": {"Motorised": 1, "Cavalry": 1, "Others": 1},
    },
    "Wooded Hill": {
        "G": {"Motorised": 2, "Cavalry": 1, "Others": 2},
        "P": {"Motorised": 2, "Cavalry": 2, "Others": 2},
        "S": {"Motorised": 3, "Cavalry": 2, "Others": 3},
    },
    "Wooded Mountain": {
        "G": {"Motorised": 4, "Cavalry": 2, "Others": 2},
        "P": {"Motorised": "R", "Cavalry": 2, "Others": 2},
        "S": {"Motorised": "R", "Cavalry": 2, "Others": 2},
    },
    "Mountain": {
        "G": {"Motorised": 2, "Cavalry": 1, "Others": 1},
        "P": {"Motorised": 3, "Cavalry": 2, "Others": 2},
        "S": {"Motorised": 3, "Cavalry": 2, "Others": 2},
    },
    "High Mountain": {
        "G": {"Motorised": "Prohib", "Cavalry": "Prohib", "Others": "Prohib"},
        "P": {"Motorised": "Prohib", "Cavalry": "Prohib", "Others": "Prohib"},
        "S": {"Motorised": "Prohib", "Cavalry": "Prohib", "Others": "Prohib"},
    },
}

_TERRAIN_COMBOS = {
    frozenset({"Clear"}): "Clear",
    frozenset({"Steppe"}): "Steppe",
    frozenset({"Intensive Lakes"}): "Intensive Lakes*",
    frozenset({"Hills"}): "Hills/Desert Hills",
    frozenset({"Desert Hills"}): "Hills/Desert Hills",
    frozenset({"Mountain"}): "Mountains/Desert Mtn",
    frozenset({"Desert Mountain"}): "Mountains/Desert Mtn",
    frozenset({"Woods"}): "Woods",
    frozenset({"Swamp"}): "Swamp*",
    frozenset({"Woods", "Swamp"}): "Wooded Swamp#",
    frozenset({"Woods", "Hills"}): "Wooded Hills",
    frozenset({"Woods", "Desert Hills"}): "Wooded Hills",
    frozenset({"Woods", "Lakes"}): "Wooded Lakes#",
    frozenset({"Hills", "Woods", "Lakes"}): "Hilly Wooded Lakes#",
    frozenset({"Lakes", "Steppe"}): "Lakes & Steppe#",
    frozenset({"Lakes", "Hills"}): "Lakes & Hills#",
    frozenset({"Lakes", "Desert Hills"}): "Lakes & Hills#",
    frozenset({"Lakes", "Swamp"}): "Lakes & Swamp*",
    frozenset({"Woods", "Swamp", "Lakes"}): "Wood Swamp & Lakes#",
    frozenset({"Woods", "Mountain"}): "Wooded Mountain",
    frozenset({"Woods", "Desert Mountain"}): "Wooded Mountain",
    frozenset({"Lakes", "Mountain"}): "Lakes & Mountain#",
    frozenset({"Lakes", "Desert Mountain"}): "Lakes & Mountain#",
    frozenset({"Waterways"}): "Waterways*",
    frozenset({"Salt Marsh"}): "Salt Marsh",
    frozenset({"Desert"}): "Desert",
    frozenset({"Sandy Desert"}): "Sandy Desert",
    frozenset({"Irrigation Intensive"}): "Intensive Farm/Irrigation",
    frozenset({"Salt Lake"}): "Salt Lake",
    frozenset({"Glacier"}): "Glacier",
    frozenset({"Lake/Sea"}): "Unfrozen Sea/Lake",
    frozenset({"Lava Flow"}): "High Mtn/Lava Flow",
}


def classify_ground_unit_movement(definition, *, active_face="front", semi_mot_cross_country=False,
                                  stationary_combat=False):
    """Classify a Verified ground counter for TEC movement & special terrain abilities (G02)."""
    sources = [
        source_locator("R16a", "5.A.3", printed_page=25, pdf_page=27),
        SPECIAL_UNITS_SOURCE,
        TEC_1_SOURCE,
    ]
    if not isinstance(definition, dict) or definition.get("review_status") != "Verified":
        return decision_result("insufficient_information", "Unit definition is not Verified.", sources=sources)

    if definition.get("counter_category") != "Ground unit":
        return decision_result(
            "prohibited",
            f"{definition.get('counter_category')} cannot use ground unit movement.",
            sources=sources,
        )

    ground_face = (definition.get("ground") or {}).get(active_face) or {}
    face_details = (definition.get("faces") or {}).get(active_face) or {}
    printed_symbol = str(face_details.get("printed_size_status") or "").strip()
    unit_type = ground_face.get("unit_type_override") or definition.get("unit_type", "Unknown")
    clean_sym = re.sub(r"[\[\]()]", "", printed_symbol).strip()
    size_name = face_details.get("unit_size_override") or definition.get("unit_size", "Unknown")
    size_map = {"Corps": "XXX", "Division": "XX", "Brigade": "X", "Regiment": "III", "Battalion": "II", "Company": "I"}
    size_symbol = clean_sym if clean_sym in ("XXX", "XX", "X", "III", "II", "I") else size_map.get(size_name, "None")

    descriptors = set(face_details.get("descriptors") or [])
    is_support = ground_unit_is_support(unit_type) or "Railway" in descriptors

    if unit_type == "Fortified Region (UR)" and not stationary_combat:
        return decision_result("prohibited", "Soviet fortified regions cannot move (R16a 4.A.5.c).", sources=sources)
    if ground_face.get("format") == "Coastal defense":
        return decision_result("prohibited", "An emplaced coastal defense cannot move on this face (R16a 4.A.3).", sources=sources)
    raw_ma = "1" if unit_type == "Fortified Region (UR)" else ground_face.get("movement")
    if raw_ma is None or not str(raw_ma).strip() or str(raw_ma).strip().casefold() == "unknown":
        return decision_result(
            "insufficient_information",
            "Printed movement rating is unknown.",
            inputs={"unit_type": unit_type, "movement": raw_ma},
            sources=sources,
        )

    ma_text = str(raw_ma).strip()
    rail_match = re.fullmatch(r"R(?:\((\d+)\))?", ma_text, flags=re.IGNORECASE)
    if rail_match:
        if rail_match.group(1) == "0":
            return decision_result("prohibited", "The printed rail-only movement rating is zero.", sources=sources)
        return decision_result(
            "allowed",
            f"Rail-only unit ({ma_text}); moves only on friendly reconditioned rails (R16a 7.G.7).",
            value={
                "tec_class": "Others",
                "printed_ma": "0",
                "effective_base_ma": "0",
                "is_rail_only": True,
                "rail_rating": int(rail_match.group(1)) if rail_match.group(1) else None,
                "is_motorised": False,
                "is_semi_motorised": False,
                "is_cavalry": False,
                "is_mountain_unit": False,
                "is_light_infantry": False,
                "is_ski_unit": False,
                "is_special_forces": False,
                "is_support_unit": is_support,
                "unit_size_symbol": size_symbol,
            },
            inputs={"unit_type": unit_type, "movement": ma_text},
            sources=sources,
        )

    if ma_text.upper() == "N/A":
        return decision_result(
            "prohibited",
            "Static unit (movement N/A) cannot move (R16a 7.C.2.f).",
            value={"printed_ma": "0", "effective_base_ma": "0", "tec_class": "Others"},
            inputs={"unit_type": unit_type, "movement": ma_text},
            sources=sources + [MOVEMENT_SOURCE],
        )

    try:
        printed_ma = to_fraction(ma_text)
    except (ValueError, ZeroDivisionError):
        return decision_result("insufficient_information", f"Review the printed movement rating '{ma_text}'.", sources=sources)
    if printed_ma < 0 or not isinstance(unit_type, str) or unit_type.strip() in ("", "Unknown", "N/A"):
        return decision_result("insufficient_information", "Review the active face's ground-unit type or movement rating.", sources=sources)
    if printed_ma <= 0:
        return decision_result(
            "prohibited",
            "Units with a zero ('0') movement rating cannot move (R16a 7.C.2.f).",
            value={"printed_ma": "0", "effective_base_ma": "0", "tec_class": "Others"},
            inputs={"unit_type": unit_type, "movement": ma_text},
            sources=sources + [MOVEMENT_SOURCE],
        )

    if UNIT_MOBILITY_DESCRIPTORS <= descriptors:
        return decision_result("insufficient_information", "The active face lists conflicting motorisation symbols.", sources=sources)
    is_semi_mot = "Semi Motorized" in descriptors
    is_cavalry_type = unit_type in ("Cavalry", "Cavalry/Mechanised") and "Motorized" not in descriptors
    is_motorised = ("Motorized" in descriptors) or (unit_type in MOTORISED_UNIT_TYPES and not is_semi_mot)

    effective_base_ma = printed_ma
    modifiers = []
    if is_semi_mot:
        if unit_type in SEMI_MOT_ALWAYS_MOTORISED_TYPES:
            tec_class = "Motorised"
        elif semi_mot_cross_country:
            tec_class = "Cavalry" if is_cavalry_type else "Others"
            effective_base_ma = printed_ma * Fraction(1, 2)
            modifiers.append({"name": "Semi-motorised cross-country symbol rate (5.A.3.b)", "multiplier": "1/2"})
        else:
            tec_class = "Motorised"
    elif is_motorised:
        tec_class = "Motorised"
    elif is_cavalry_type:
        tec_class = "Cavalry"
    else:
        tec_class = "Others"

    return decision_result(
        "allowed",
        f"{unit_type} ({tec_class}, base MA {format_fraction(effective_base_ma)})",
        value={
            "tec_class": tec_class,
            "printed_ma": format_fraction(printed_ma),
            "effective_base_ma": format_fraction(effective_base_ma),
            "is_rail_only": False,
            "is_motorised": tec_class == "Motorised",
            "is_semi_motorised": is_semi_mot,
            "can_use_symbol_rate": is_semi_mot and unit_type not in SEMI_MOT_ALWAYS_MOTORISED_TYPES,
            "is_cavalry": tec_class == "Cavalry",
            "is_mountain_unit": unit_type == "Mountain Infantry" or "Mountain" in descriptors,
            "is_light_infantry": unit_type == "Light Infantry",
            "is_ski_unit": "Ski" in descriptors,
            "is_special_forces": ground_unit_is_commando(unit_type, descriptors),
            "unit_size_symbol": size_symbol,
            "is_support_unit": is_support,
        },
        inputs={"unit_type": unit_type, "descriptors": sorted(descriptors), "movement": ma_text},
        modifiers=modifiers,
        sources=sources,
    )


def movement_allowance_for_mode(base_ma, mode):
    """Calculate total available MPs for Tactical (1x), Operational (1.5x), or Administrative (2x) mode."""
    if mode not in MOVEMENT_MODES:
        raise ValueError(f"Unknown movement mode: {mode}")
    ma = to_fraction(base_ma)
    mult = MOVEMENT_MODE_MULTIPLIERS[mode]
    total = ma * mult
    return decision_result(
        "allowed",
        f"{mode} movement allowance: {format_fraction(ma)} × {format_fraction(mult)} = {format_fraction(total)} MP (R16a 7.D.2).",
        value=total,
        inputs={"base_ma": format_fraction(ma), "mode": mode},
        sources=[MOVEMENT_MODE_SOURCE],
    )


def classify_campaign_movement(definition, unit, *, active_face, semi_mot_cross_country=False):
    """Apply the saved movement-only effects without changing the counter definition."""
    if reason := emplacement_movement_reason(unit):
        return decision_result("prohibited", reason, sources=[
            source_locator("R16a", "10.L.10.c.i.3", printed_page=78, pdf_page=80),
        ])
    classification = classify_ground_unit_movement(definition, active_face=active_face,
                                                   semi_mot_cross_country=semi_mot_cross_country)
    if classification["status"] != "allowed" or not unit.get("demotorised"):
        return classification
    ma = format_fraction(to_fraction(unit["demotorised"]["infantry_ma"]))
    value = {**classification["value"], "tec_class": "Others", "effective_base_ma": ma,
             "is_motorised": False, "is_semi_motorised": False, "is_cavalry": False, "can_use_symbol_rate": False}
    return {**classification, "value": value, "explanation": f"De-motorised; infantry movement allowance {ma} MP."}


def resolve_terrain_tec_key(terrain_list, *, frozen_tier=0):
    """Map hex terrain list + zone freeze tier (3.A.8.b.iii) to the C16 p7/p9 TEC key."""
    if not isinstance(terrain_list, (list, tuple)) or not terrain_list:
        return None
    t = set(terrain_list)
    if t == {"Lakes"}:
        return "Frozen Lake" if frozen_tier >= 2 else "Unfrozen Sea/Lake"
    if t == {"Lakes", "Swamp"} and frozen_tier >= 1:
        return "Clear"

    if frozen_tier >= 1:
        # 3.A.8.b.iii.5-7: Swamps, Waterways, Intensive Lakes, Intensive Irrigation freeze -> Clear/ignored
        t -= {"Swamp", "Waterways", "Intensive Lakes", "Irrigation Intensive"}
        if not t:
            t = {"Clear"}
    if frozen_tier >= 2:
        t.discard("Lakes")
        if not t:
            t = {"Clear"}

    return _TERRAIN_COMBOS.get(frozenset(t))


def terrain_ruling_rows():
    """Published land rows available for an explicitly reviewed equivalent."""
    return tuple(row for row in TEC_HEX_MP if row != "Frozen Lake")


def resolve_hex_terrain(properties, *, frozen_tier=0):
    """Use confirmed terrain and distinguish whole bodies of water from other terrain."""
    if not terrain_component_verified(properties) or properties.get("surface") == "Unknown":
        return None
    tags = properties.get("terrain") or ()
    surface = properties.get("surface")
    water_body = properties.get("water_body", "Unknown")
    if surface == "Water" and (set(tags) in ({"Lakes"}, {"Lake/Sea"}) or water_body != "Unknown"):
        if water_body == "Inland Lake" or (water_body == "Unknown" and set(tags) == {"Lakes"}):
            return "Frozen Lake" if frozen_tier >= 2 else "Unfrozen Sea/Lake"
        return "Unfrozen Sea/Lake"
    if surface == "Water" and set(tags) != {"Salt Lake"}:
        return None
    row = resolve_terrain_tec_key(tags, frozen_tier=frozen_tier)
    if row and not (surface in ("Land", "Mixed land/water") and set(tags) in ({"Lakes"}, {"Lake/Sea"})):
        return row
    ruling = properties.get("tec_ruling") or {}
    if not tags or surface == "Water" or ruling.get("row") not in terrain_ruling_rows() or not ruling.get("source", "").strip():
        return None
    equivalent = next(tags for tags, row in _TERRAIN_COMBOS.items() if row == ruling["row"])
    return resolve_terrain_tec_key(sorted(equivalent), frozen_tier=frozen_tier)


def _parse_tec_mp_cell(cell):
    if cell == "Prohib":
        return True, False, None
    if isinstance(cell, str) and cell.startswith("R"):
        return False, True, int(cell[1:])
    return False, False, int(cell)


def ground_unit_is_support(unit_type):
    if not isinstance(unit_type, str):
        return False
    return (any(token in unit_type for token in ("HQ", "Artillery", "Mortar", "Railway"))
            or unit_type in GROUND_TRANSPORT_TYPES
            or unit_type in ("Engineer", "Construction Engineer", "Airbase Engineer", "Port Engineer", "Coastal Defense",
                             "Quarter Master", "Air Quarter Master", "River Quarter Master", "Supply Terminal",
                             "Positional AA", "Static AA"))


def ground_unit_is_commando(kind, descriptors):
    return (kind == "Commando/Special Forces"
            or "Commando/Special Forces" in descriptors or "Command/Special Forces" in descriptors)


def _best_road_or_track(transport_types):
    """Return highest-precedence road/track crossing into the destination hex."""
    order = ("Tarmac Road", "Metalled Road", "Gravel Road", "Track")
    found = set(transport_types or ())
    for kind in order:
        if kind in found:
            return kind
    return None


def _is_hills_or_mountain_tec(tec_key):
    return tec_key in (
        "Hills/Desert Hills",
        "Mountains/Desert Mtn",
        "Wooded Hills",
        "Hilly Wooded Lakes#",
        "Lakes & Hills#",
        "Wooded Mountain",
        "Lakes & Mountain#",
    )


def _is_woods_or_jungle_tec(tec_key):
    return tec_key in (
        "Woods",
        "Wooded Swamp#",
        "Wooded Hills",
        "Wooded Lakes#",
        "Hilly Wooded Lakes#",
        "Wood Swamp & Lakes#",
        "Wooded Mountain",
    )


def evaluate_unit_climate_entry(unit_class_info, dest_hex_properties):
    """Apply the existing R16a 3.B cavalry exclusion independently of TEC costs.

    A mapped climate can establish this prohibition even while terrain is being
    reviewed. Unknown climate remains unknown; this check does not infer it.
    """
    zone = parse_climate_zone((dest_hex_properties or {}).get("weather_zone", ""))
    if unit_class_info.get("is_cavalry") and zone in ("A", "SA"):
        return decision_result(
            "prohibited",
            "Horse cavalry units are prohibited from entering Arctic/Sub-Arctic (A/SA) weather zones (R16a 3.B).",
            sources=[ARCTIC_MOVEMENT_SOURCE],
        )
    return decision_result("allowed", "No known unit-type climate prohibition.", sources=[ARCTIC_MOVEMENT_SOURCE])


def shared_movement_hexside(forward, reverse):
    """Merge the two map records in the direction the counter is travelling."""
    edge, conflicts = reconcile_hexsides(forward, reverse, MOVEMENT_HEXSIDE_FIELDS)
    if edge.get("escarpment") != "Present":
        edge.pop("higher_ground", None)
        conflicts = tuple(field for field in conflicts if field != "higher_ground")
    return ({}, conflicts[0]) if conflicts else (edge, "")


def evaluate_ground_step_cost(
    unit_class_info,
    dest_hex_properties,
    weather_state,
    *,
    hexside_properties=None,
    crossed_transports=(),
    dest_has_rail=False,
    eastern_front_mud=True,
    bridge_destroyed=False,
    weather_result=None,
    landing_from_sea_ice=False,
    waive_river_mp=False,
    lake_ferry=False,
    transport_reviewed=True,
    deep_defences=False,
):
    """Evaluate exact MP cost and legality of entering an adjacent hex (G02, M03)."""
    sources = [MOVEMENT_SOURCE, ROADS_SOURCE, TEC_1_SOURCE, TEC_2_SOURCE, TEC_3_SOURCE]

    if unit_class_info.get("is_rail_only"):
        return decision_result(
            "prohibited",
            "Rail-only units cannot move via overland ground movement (R16a 7.G.7).",
            sources=sources + [SPECIAL_UNITS_SOURCE],
        )

    if not isinstance(dest_hex_properties, dict) or not terrain_component_verified(dest_hex_properties):
        return decision_result(
            "insufficient_information",
            "Destination hex terrain is not yet Verified.",
            sources=sources,
        )

    entry = evaluate_unit_climate_entry(unit_class_info, dest_hex_properties)
    if entry["status"] == "prohibited":
        return entry

    # A range search may reuse this immutable result for the same climate zone
    # and weather state instead of validating the entire weather ledger per edge.
    w_res = weather_result if weather_result is not None else hex_weather_status(dest_hex_properties, weather_state)
    if w_res["status"] != "allowed":
        return decision_result(
            "insufficient_information",
            f"Cannot compute MP cost: {w_res['explanation']}",
            sources=sources + w_res["sources"],
        )

    w_val = w_res["value"]
    weather = w_val["weather"]          # G / P / S
    temperature = w_val["temperature"]  # H / C / F
    snow = w_val["snow"]
    mud = w_val["mud"]
    flooding = w_val["flooding"]
    frozen_tier = w_val["frozen_tier"]
    arctic = w_val["arctic_restrictions"]
    if arctic:
        sources.append(ARCTIC_MOVEMENT_SOURCE)

    tec_class = unit_class_info["tec_class"]
    is_special_forces = unit_class_info["is_special_forces"]
    is_ski = unit_class_info["is_ski_unit"]
    is_mountain_unit = unit_class_info["is_mountain_unit"]
    is_light_inf = unit_class_info["is_light_infantry"]
    is_cavalry = unit_class_info["is_cavalry"]

    raw_terrain = dest_hex_properties.get("terrain") or []
    tec_key = resolve_hex_terrain(dest_hex_properties, frozen_tier=frozen_tier)
    if tec_key is None:
        return decision_result(
            "insufficient_information",
            f"Terrain combination {raw_terrain} does not map unambiguously to C16 p7/p9 TEC.",
            inputs={"terrain": raw_terrain, "frozen_tier": frozen_tier},
            sources=sources,
        )

    if tec_key in INACCESSIBLE_TERRAIN:
        terrain_cell = INACCESSIBLE_TERRAIN[tec_key]
        if is_special_forces and terrain_cell.endswith("*"):
            tec_key = "Clear"
        elif terrain_cell == "P":
            return decision_result(
                "prohibited",
                f"Terrain '{tec_key}' is prohibited for ground movement (C16 p9).",
                sources=sources,
            )

    road_used = _best_road_or_track(crossed_transports)
    has_road_or_track = road_used is not None
    has_paved_road = road_used in ("Tarmac Road", "Metalled Road")
    road_effective = (
        road_used in ("Tarmac Road", "Metalled Road")
        or (road_used == "Gravel Road" and weather in ("G", "P"))
        or (road_used == "Track" and weather == "G")
    )
    arctic_terrain_exception = (
        tec_key == "Frozen Lake" or landing_from_sea_ice
        or (is_ski and snow)
        or (tec_key in ("Clear", "Steppe") and weather == "G" and temperature == "F")
    )
    manual_checks = []
    modifiers = []

    def road_required(explanation):
        if not transport_reviewed:
            return decision_result("insufficient_information",
                                   f"Verify the transport connection. {explanation}", sources=sources)
        return decision_result("prohibited", explanation, sources=sources)

    # R16a 3.B.1.a: Motorised units in A/SA may only move along roads/tracks or rail.
    if arctic and tec_class == "Motorised" and not arctic_terrain_exception and not has_road_or_track:
        return road_required(
            "Motorised units in Arctic/Sub-Arctic zones (A/SA) may only move along roads/tracks or use rail (R16a 3.B.1.a)."
        )

    # 1. Base Hex Terrain MP Cost (C16 p7 & p9)
    settlement = dest_hex_properties.get("settlement") or {}
    if settlement.get("type") == "Great City":
        hex_mp = Fraction(1)
        modifiers.append({"name": "Great City (C16 p9)", "cost": "1"})
    elif tec_key == "Salt Lake":
        if not has_road_or_track:
            return road_required("Salt Lake may only be entered along a road or track (C16 p9).")
        hex_mp = Fraction(1)
    else:
        cell = TEC_HEX_MP[tec_key][weather][tec_class]
        prohib, road_only, base_cost = _parse_tec_mp_cell(cell)
        if prohib:
            return decision_result(
                "prohibited",
                f"{tec_key} is prohibited for {tec_class} in {weather} weather (C16 p7).",
                sources=sources,
            )
        if road_only and not has_road_or_track:
            return road_required(
                f"{tec_key} in {weather} weather allows {tec_class} entry only along a road or track (R16a 7.C.2, C16 p7)."
            )

        # Apply R16a 7.G.3 Ski in snow or Road/Track reductions (R16a 7.F.3-4, C16 p9)
        if is_ski and snow:
            hex_mp = Fraction(max(1, base_cost - 1)) if _is_hills_or_mountain_tec(tec_key) else Fraction(1)
            modifiers.append({"name": "Ski unit in snow (R16a 7.G.3)", "cost": str(hex_mp)})
        elif road_used == "Tarmac Road":
            hex_mp = Fraction(1)
            modifiers.append({"name": "Tarmac Road (R16a 7.F.3.a)", "cost": "1"})
        elif road_used == "Metalled Road":
            if weather in ("G", "P"):
                hex_mp = Fraction(1)
            else:
                clear_severe = TEC_HEX_MP["Clear"]["S"][tec_class]
                hex_mp = Fraction(max(1, clear_severe, base_cost - 1))
            modifiers.append({"name": f"Metalled Road in {weather} (R16a 7.F.3.b)", "cost": str(hex_mp)})
        elif road_used == "Gravel Road":
            if weather == "G":
                hex_mp = Fraction(1)
            elif weather == "P":
                clear_poor = TEC_HEX_MP["Clear"]["P"][tec_class]
                hex_mp = Fraction(max(1, clear_poor, base_cost - 1))
            else:
                hex_mp = Fraction(base_cost)
            modifiers.append({"name": f"Gravel Road in {weather} (R16a 7.F.3.c)", "cost": str(hex_mp)})
        elif road_used == "Track":
            hex_mp = Fraction(max(1, base_cost - 1)) if weather == "G" else Fraction(base_cost)
            modifiers.append({"name": f"Track in {weather} (R16a 7.F.4)", "cost": str(hex_mp)})
        else:
            hex_mp = Fraction(base_cost)

        # Mountain / Light Infantry hex reductions (C16 p7)
        if not (is_ski and snow):
            if is_mountain_unit and _is_hills_or_mountain_tec(tec_key) and hex_mp > 1:
                hex_mp = max(Fraction(1), hex_mp - 1)
                modifiers.append({"name": "Mountain unit in hills/mountain (C16 p7)", "delta": "-1"})
            elif is_light_inf and (_is_hills_or_mountain_tec(tec_key) or _is_woods_or_jungle_tec(tec_key)) and hex_mp > 1:
                hex_mp = max(Fraction(1), hex_mp - 1)
                modifiers.append({"name": "Light Infantry in hills/woods (C16 p7)", "delta": "-1"})

        # R16a 3.A.8.c.iv.2: Flooding swamp adds +2 MP unless using tarmac road
        if flooding and "Swamp" in raw_terrain and frozen_tier < 1 and road_used != "Tarmac Road":
            hex_mp += 2
            modifiers.append({"name": "Flooded swamp (R16a 3.A.8.c.iv.2)", "delta": "+2"})

    # 2. Hexside Additional MP Costs (C16 p8)
    side_mp = Fraction(0)
    hs = hexside_properties or {}
    has_road_bridge = road_used in ("Tarmac Road", "Metalled Road", "Gravel Road") and not bridge_destroyed

    waterway = hs.get("waterway", "None")
    if waterway == "Narrow Strait" and not has_road_bridge:
        return road_required("A narrow strait requires an operational bridge for ground movement (R16a 7.F.5.a).")
    if waterway == "Full Lake":
        sources.append(LAKE_HEXSIDE_SOURCE)
        if frozen_tier < 2 and not lake_ferry:
            return decision_result("prohibited", "An unfrozen full lake hexside requires a ferry (R16a 3.A.8.b.iii.3).",
                                   sources=sources)
    if waterway in ("Minor River", "Canal", "Wadi", "Major River"):
        if waive_river_mp:
            modifiers.append({"name": "River ferry (R16a 14.H.8.b)", "delta": "+0"})
        elif frozen_tier >= 2:
            modifiers.append({"name": f"Frozen {waterway} (R16a 3.A.8.b.iii.2)", "delta": "+0"})
        elif has_road_bridge:
            modifiers.append({"name": f"Bridge over {waterway} (R16a 7.F.5.a)", "delta": "+0"})
        else:
            row_key = "Major River" if waterway == "Major River" else "River/Canal/Wadi"
            w_cost = Fraction(TEC_HEXSIDE_MP[row_key][weather][tec_class])
            if road_used == "Track":
                w_cost = max(Fraction(1), w_cost - 1)
                modifiers.append({"name": f"Track crossing {waterway} (R16a 7.F.4)", "cost": str(w_cost)})
            if flooding:
                w_cost += 2
                modifiers.append({"name": f"Flooded {waterway} (R16a 3.A.8.c.iv.1)", "delta": "+2"})
            side_mp += w_cost

    if hs.get("high_mountain") == "Present":
        return decision_result(
            "prohibited",
            "High Mountain hexsides are prohibited to ground units (C16 p8).",
            sources=sources,
        )

    relief = hs.get("relief", "None")
    clear_road_crossing = road_used == "Tarmac Road" or (
        road_used == "Metalled Road" and weather in ("G", "P")
    ) or (road_used == "Gravel Road" and weather == "G")
    if relief in ("Hill", "Wooded Hill", "Mountain", "Wooded Mountain"):
        rcell = TEC_HEXSIDE_MP[relief][weather][tec_class]
        if rcell == "R":
            if road_used not in ("Tarmac Road", "Metalled Road", "Gravel Road"):
                return road_required(
                    f"{relief} hexside in {weather} allows {tec_class} only along a road (C16 p8)."
                )
            rcost = Fraction(0)
        elif clear_road_crossing:
            rcost = Fraction(0)
        else:
            rcost = Fraction(rcell)
            if is_mountain_unit and relief in ("Hill", "Mountain"):
                rcost = max(Fraction(0), rcost - 1)
            elif is_light_inf and relief == "Hill":
                rcost = max(Fraction(0), rcost - 1)
        side_mp += rcost

    cliff = hs.get("coastal_cliff") == "Present"
    if not clear_road_crossing and (hs.get("escarpment") == "Present" or cliff):
        ecost = Fraction(TEC_HEXSIDE_MP["Escarpment"][weather][tec_class])
        if is_mountain_unit or is_light_inf:
            ecost = max(Fraction(0), ecost - 1)
        hg = hs.get("higher_ground", "Unknown")
        if hg == "Neighbor hex" or cliff:
            side_mp += ecost
        elif ecost and hg not in ("This hex", "Level"):
            return decision_result(
                "insufficient_information",
                "Confirm the higher side of the escarpment to calculate its uphill cost (C16 p8).",
                sources=sources,
            )

    if deep_defences or hs.get("fortification") in ("Fortifications", "Major Fortifications"):
        side_mp += 1
        modifiers.append({"name": "Fortification (C16 p8)", "delta": "+1"})

    # The C16 p7 Arctic note applies the penalty to all movement costs on the
    # affected terrain step. ZOI costs are evaluated separately by the caller.
    if arctic and not (road_effective or arctic_terrain_exception):
        hex_mp *= 2
        side_mp *= 2
        modifiers.append({"name": "Arctic terrain and hexside doubling (R16a 3.B.1.a, C16 p7)", "multiplier": "2"})
    if waterway == "Full Lake" and frozen_tier >= 2:
        side_mp += 1
        modifiers.append({"name": "Frozen lake hexside (R16a 3.A.8.b.iii.3, C16 p8)", "delta": "+1"})
    total_mp = hex_mp + side_mp

    # 3. Eastern Front Mud multiplier (R16a 3.A.8.d.iii.2.a)
    if mud and eastern_front_mud and not dest_has_rail and not has_paved_road:
        mult = 3 if tec_class == "Motorised" else 2
        total_mp *= mult
        modifiers.append({"name": "Eastern Front Mud multiplier (R16a 3.A.8.d.iii.2.a)", "multiplier": str(mult)})
        if unit_class_info["is_motorised"] or unit_class_info["is_semi_motorised"]:
            manual_checks.append(
                "Axis motorised/semi-motorised in Mud (non-rail hex): check 1D10 >= 6 breakdown roll (R16a 3.A.8.d.iii.2.a.i)."
            )

    return decision_result(
        "allowed",
        f"Enter {tec_key} ({w_val['zone']}, {weather}/{temperature}): {format_fraction(total_mp)} MP.",
        value={
            "total_mp": format_fraction(total_mp),
            "hex_mp": format_fraction(hex_mp),
            "hexside_mp": format_fraction(side_mp),
            "tec_terrain": tec_key,
            "tec_class": tec_class,
            "road_used": road_used,
        },
        inputs={"terrain": raw_terrain, "weather_zone": dest_hex_properties.get("weather_zone")},
        modifiers=modifiers,
        sources=sources + ([MUD_FLOOD_SOURCE] if (mud or flooding) else []),
        manual_checks=manual_checks,
    )
