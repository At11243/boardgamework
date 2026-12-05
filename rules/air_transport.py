"""Type T ground airlift under R16a 8.B.6 and 8.M (PDF pp50, 61)."""

from fractions import Fraction
import re

from rules.air_operations import printed_air_range
from rules.airborne import air_landing_face
from rules.foundations import floor_whole, to_fraction
from rules.movement import classify_ground_unit_movement
from rules.sides import nationality_key
from rules.turn_sequence import unit_stacking_points


LIGHT_AIRLIFT_TYPES = {
    "Infantry", "Light Infantry", "Mountain Infantry", "Bicycle Infantry", "Airborne", "Mortar", "Commando/Special Forces",
}
EXTENDED_RANGE_NATIONS = {
    "germany", "italy", "japan", "british commonwealth", "united kingdom", "great britain", "britain",
    "canada", "australia", "new zealand", "south africa", "india", "british india",
    "united states", "united states of america", "usa", "u.s.a.", "france", "free france",
}

AIR_QM_RANGE_BANDS = {
    "Normal": (Fraction(1), 1),
    "Extended": (Fraction(3, 2), 2),
    "Long": (Fraction(2), 4),
}


def extended_airlift_available(definition):
    return nationality_key(definition.get("nationality") or "") in EXTENDED_RANGE_NATIONS


def transport_ratings(definition, face, *, allow_floatplane=False):
    aircraft = definition.get("aircraft", {}).get(face, {})
    kind = (aircraft.get("aircraft_type_code") or "").strip().upper()
    code = (aircraft.get("capacity_code") or "").strip().upper()
    if kind != "T" or "F" in code and not allow_floatplane:
        raise ValueError("Basic ground airlift requires an ordinary Type T transport.")
    if allow_floatplane:
        code = code.replace("F", "").strip()
    capacity = re.fullmatch(r"(\d+)\*?", code)
    if capacity:
        points = Fraction(capacity[1])
    elif code in ("*", "(1)"):
        points = Fraction(1, 2)
    else:
        raise ValueError("Review the aircraft's printed ground-unit cargo capacity.")
    if points <= 0:
        raise ValueError("The selected aircraft has no ground-unit cargo capacity.")
    return printed_air_range(aircraft), points


def ground_airlift_load(definition, face, *, additional_types=(), airborne_assault=False):
    movement = classify_ground_unit_movement(definition, active_face=face)
    info = movement.get("value") or {}
    kind = movement.get("inputs", {}).get("unit_type")
    engineers = kind == "Construction Engineer" and movement["status"] == "allowed" and to_fraction(info["printed_ma"]) <= 6
    if (definition.get("counter_category") != "Ground unit" or movement["status"] != "allowed"
            or info.get("is_rail_only") or info.get("is_motorised") or info.get("is_semi_motorised")
            or info.get("is_cavalry") or info.get("unit_size_symbol") in ("XXX", "XX", "None")
            or "Heavy" in movement["inputs"].get("descriptors", ())
            or (kind not in LIGHT_AIRLIFT_TYPES and kind not in additional_types
                and not (airborne_assault or air_landing_face(definition, face) or engineers))):
        raise ValueError("This ground face is outside basic light-unit airlift eligibility (R16a 5.A.4 and 8.M.1).")
    stacking = unit_stacking_points(definition, active_face=face)
    points = to_fraction(stacking["value"]["sp"]) if isinstance(stacking.get("value"), dict) else Fraction(0)
    if stacking["status"] != "allowed" or points <= 0:
        raise ValueError("Review the counter's active-face SP before loading it.")
    return points


def airlift_cost(distance, printed_range, capacity, freezing, *, extended_allowed=False):
    if (type(distance) is not int or not 0 < distance <= 2 * printed_range or capacity <= 0
            or type(freezing) is not bool or type(extended_allowed) is not bool):
        raise ValueError("Airlift requires a confirmed distance within twice printed range and destination temperature.")
    if distance * 4 <= printed_range:
        band, available, cost = "Short", capacity * 2, 1
    elif distance <= printed_range:
        band, available, cost = "Normal", capacity, 2
    elif extended_allowed and distance * 2 <= printed_range * 3:
        band, available, cost = "Extended", Fraction(floor_whole(capacity / 2)), 3
    else:
        band, available, cost = "Long", Fraction(floor_whole(capacity / 4)), 4
    # R16a 8.M.2 rounds down the range reduction. 8.M.3 separately halves capacity in Freezing.
    return band, available / (2 if freezing else 1), cost


def airlift_group_cost(distance, loads, freezing):
    if not isinstance(loads, (tuple, list)) or not loads or any(not isinstance(load, dict) for load in loads):
        raise ValueError("Select at least one aircraft with reviewed airlift ratings.")
    flights = [airlift_cost(distance, to_fraction(load.get("printed_range")), to_fraction(load.get("printed_capacity")),
                           freezing, extended_allowed=load.get("extended_allowed", False)) for load in loads]
    if any(capacity == 0 for _, capacity, _ in flights):
        raise ValueError("A selected aircraft has no cargo capacity at this destination after range and temperature adjustments.")
    band, _, cost = max(flights, key=lambda flight: flight[2])
    return band, sum(capacity for _, capacity, _ in flights), cost
