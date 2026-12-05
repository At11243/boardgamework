"""Initial Phase review and naval-air commitments (R16a 6.3.a, 8.K)."""

from copy import deepcopy
from fractions import Fraction

from rules.foundations import to_fraction


INITIAL_SUPPLY = "initial_supply_and_events"
INITIAL_ADMIN = "initial_administration"
INITIAL_AIR = "initial_air_and_naval_coop"
NAVAL_AIR_ASSIGNMENT = "naval_air_assignment"

INITIAL_TASKS = {
    INITIAL_SUPPLY: (
        ("events", "Scenario special events"),
        ("logistics", "Phasing LP and GSP spending"),
        ("supply", "Both sides’ General Supply, isolation and collapse"),
    ),
    INITIAL_ADMIN: (
        ("production", "Phasing production and replacements"),
        ("repairs", "Phasing facility and naval repairs"),
        ("nim", "Phasing ground and naval intelligence"),
        ("offensive", "Phasing Offensive Supply for HQs and operation preparations"),
    ),
    INITIAL_AIR: (
        ("axis_pools", "Axis theatre and national air pools"),
        ("allied_pools", "Allied theatre and national air pools"),
        ("axis_assignments", "Axis aircraft availability and Naval Cooperation"),
        ("allied_assignments", "Allied aircraft availability and Naval Cooperation"),
    ),
}
NAVAL_AIR_ROLES = ("cooperation", "area_spotting", "cap", "gunnery_spotting", "convoy_protection", "ordinary")
SPOTTING_BANDS = ("Normal", "Extended", "Long")
INITIAL_OFFENSIVE_PURPOSES = ("airborne", "amphibious")


class InitialPhaseReviewRequired(ValueError):
    def __init__(self, phase):
        super().__init__("Complete the current Initial Phase review before advancing (R16a 6.3.a).")
        self.phase = phase


def validate_initial_review(phase, rows):
    expected = [key for key, _ in INITIAL_TASKS.get(phase, ())]
    if (not expected or not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows)
            or [row.get("task") for row in rows] != expected):
        raise ValueError("Review every task for the current Initial Phase substep.")
    for row in rows:
        if (row.get("finding") not in ("completed", "none_due")
                or not isinstance(row.get("evidence"), str)
                or (row["finding"] == "completed" and not row["evidence"].strip())):
            raise ValueError("Record what was completed, including player rulings, or confirm that nothing was due.")
    return deepcopy(rows)


def validate_naval_air_assignment(row):
    if not isinstance(row, dict):
        raise ValueError("Invalid Naval Cooperation assignment.")
    window, role = row.get("window"), row.get("role")
    if (not isinstance(window, list) or len(window) != 3 or type(window[0]) is not int or window[0] < 1
            or type(window[1]) is not int or window[1] not in (0, 1) or window[2] != INITIAL_AIR
            or row.get("side") not in ("axis", "allied") or role not in NAVAL_AIR_ROLES
            or any(not isinstance(row.get(key), str) or not row[key].strip() for key in ("unit_id", "ruling"))):
        raise ValueError("Record a reviewed Naval Cooperation assignment during Initial Phase Air Pool Balancing.")
    if role == "area_spotting":
        if row.get("range_band") not in SPOTTING_BANDS:
            raise ValueError("Assign Naval Area Spotting at Normal, Extended or Long range.")
    elif row.get("range_band") is not None:
        raise ValueError("Only Naval Area Spotting records a range band.")
    ship, zone = row.get("carrier"), row.get("zone")
    if role == "convoy_protection":
        protection = row.get("protection")
        if (not isinstance(ship, str) or not ship or zone is not None and (not isinstance(zone, str) or not zone)
                or not isinstance(protection, dict) or convoy_protection_points(protection) <= 0):
            raise ValueError("Convoy protection needs a reviewed escort carrier and an eligible A or B air unit.")
    elif role in ("cap", "gunnery_spotting"):
        if any(not isinstance(value, str) or not value.strip() for value in (ship, zone)):
            raise ValueError("Ship-borne assignments require a ship and its reviewed sea zone.")
    elif ship is not None or zone is not None:
        raise ValueError("A shore assignment cannot specify a ship or sea zone.")
    return deepcopy(row)


def convoy_protection_points(profile):
    wings = to_fraction(profile.get("wings"))
    codes = profile.get("codes")
    if (profile.get("type") not in ("A", "B") or not isinstance(codes, str)
            or codes in ("", "Unknown", "UNKNOWN") or wings not in (Fraction(1, 2), Fraction(1))):
        raise ValueError("Review the assigned A or B aircraft, codes and squadron strength (R16a 9.H.4).")
    return int(wings * (48 if codes != "N/A" and "A" in codes else 24))


def naval_air_codes(ratings):
    code = (ratings.get("capacity_code") or "").strip().upper()
    return set(code) & set("AMOSV") if code not in ("", "UNKNOWN", "N/A") else set()
