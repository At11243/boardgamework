"""Target-hex interception range and AA resolution (R16a 8.F.2.a, 12.C–D, C16 p6)."""

from rules.air_operations import aircraft_wing_size, printed_air_range
from rules.air_transport import EXTENDED_RANGE_NATIONS
from rules.foundations import floor_whole
from rules.sides import nationality_key


FIGHTER_CODES = {"F", "HF", "NF", "NHF", "JF", "RF", "FD", "HFR", "F/D", "F/A", "F/R"}
FULL_INTERCEPTION_RANGE = EXTENDED_RANGE_NATIONS - {"japan"}
# Minimum adjusted roll for each successive outcome on the land-based C16 AA columns.
AA_THRESHOLDS = (
    (1, (10, 11, None, None, None)),
    (2, (9, 10, 15, None, None)),
    (5, (8, 10, 14, None, None)),
    (9, (7, 9, 13, None, None)),
    (13, (6, 8, 12, 15, None)),
    (16, (5, 7, 11, 14, None)),
    (20, (4, 6, 10, 13, 15)),
)
# Minimum adjusted rolls by attack differential, from -7 to +7 (C16 p5).
ATAC_THRESHOLDS = (
    (10, 11, None, None, None), (9, 10, 12, None, None), (8, 9, 12, None, None),
    (7, 8, 12, None, None), (7, 8, 11, None, None), (5, 6, 10, None, None),
    (3, 4, 9, None, None), (3, 4, 8, None, None), (1, 2, 7, None, None),
    (1, 2, 7, 12, None), (-1, 0, 5, 11, None), (-1, 0, 4, 10, 12),
    (-2, -1, 3, 8, 11), (None, -2, 2, 7, 10), (None, -2, 1, 6, 9),
)


def day_interception_range(definition, face):
    aircraft = definition.get("aircraft", {}).get(face, {})
    kind = (aircraft.get("aircraft_type_code") or "").strip().upper()
    code = (aircraft.get("capacity_code") or "").strip().upper()
    if aircraft_wing_size(definition, face) is None or kind not in FIGHTER_CODES or "F" in code:
        return None
    try:
        printed = printed_air_range(aircraft)
    except ValueError:
        return None
    full_range = nationality_key(definition.get("nationality") or "") in FULL_INTERCEPTION_RANGE
    return floor_whole(printed if full_range else printed / 2)


def antiaircraft_result(aa, die, modifier):
    if (type(aa) is not int or aa < 1 or type(die) is not int or not 1 <= die <= 10
            or type(modifier) is not int):
        raise ValueError("AA resolution requires at least one AA point, a 1D10 result, and a whole-number DRM.")
    column, thresholds = next(row for row in reversed(AA_THRESHOLDS) if row[0] <= aa)
    return chart_result(column, die + modifier, thresholds, ("R*", "R", "1", "1R", "2"))


def air_to_air_result(differential, die, modifier):
    if (type(differential) is not int or type(die) is not int or not 1 <= die <= 10
            or type(modifier) is not int):
        raise ValueError("Air combat needs a whole-number strength differential, a 1D10 result, and a whole-number DRM.")
    column = max(-7, min(7, differential))
    return chart_result(column, die + modifier, ATAC_THRESHOLDS[column + 7], ("R*", "R", "1", "2", "2R"))


def chart_result(column, adjusted, thresholds, outcomes):
    result = next((outcome for outcome, threshold in reversed(tuple(zip(outcomes, thresholds)))
                   if threshold is not None and adjusted >= threshold), "-")
    return {"column": column, "adjusted": adjusted, "result": result}
