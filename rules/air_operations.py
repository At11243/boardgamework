"""Airbase launch allowance and active-face wing sizes (R16a 4.B.3, 5.B.1)."""
from fractions import Fraction
from rules.foundations import to_fraction


AIR_READINESS_PHASE = "initial_air_and_naval_coop"
AIR_TRANSFER_PHASE = "movement_ground_and_air"
WING_SIZES = {"Wing": Fraction(1), "Squadron": Fraction(1, 2)}


def aircraft_wing_size(definition, face):
    if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Air unit"
            or face not in ("front", "back")):
        return None
    face_definition = definition.get("faces", {}).get(face, {})
    return WING_SIZES.get(face_definition.get("unit_size_override") or definition.get("unit_size"))


def operational_air_capacity(capacity, hits):
    if type(capacity) is not int or type(hits) is not int or capacity < 1 or not 0 <= hits <= capacity + 1:
        raise ValueError("Enter a positive printed capacity and damage between zero and capacity plus one.")
    return max(0, capacity - hits)


def basic_transfer_range(definition, face):
    if aircraft_wing_size(definition, face) is None:
        raise ValueError("Transfer requires a verified aircraft with a reviewed Wing or Squadron face.")
    aircraft = definition.get("aircraft", {}).get(face, {})
    kind = (aircraft.get("aircraft_type_code") or "").strip().upper()
    code = (aircraft.get("capacity_code") or "").upper()
    if not kind or kind in ("N/A", "UNKNOWN"):
        raise ValueError("Review the aircraft type on its active face.")
    if kind == "G" or "F" in code:
        raise ValueError("Gliders and Code F aircraft use separate transfer or basing rules.")
    return printed_air_range(aircraft) * 6


def printed_air_range(aircraft):
    try:
        printed = to_fraction(aircraft.get("range"))
    except ValueError as error:
        raise ValueError("Review the positive printed range of the current aircraft face.") from error
    if printed <= 0:
        raise ValueError("Review the positive printed range of the current aircraft face.")
    return printed
