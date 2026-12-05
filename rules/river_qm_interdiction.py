"""R16a 15.L.3.f uses convoy spotting and damage to River Quartermaster capacity."""

from fractions import Fraction

from rules.naval_combat import (SURFACE_ESCORTS, SURFACE_SHIPS, damage_adjusted_gunnery, gunnery_columns,
                                 gunnery_interference_drm, sea_gunnery_factors)
from rules.naval_service import MAGAZINE_CHARGES

RIVER_QM_INTERDICTION = "river_qm_interdiction"


def river_qm_fire_assignments(row):
    if "fire_assignments" in row:
        return row["fire_assignments"]
    return [{"ship": row.get("fire_ship"), "profile": row.get("fire_profile")}]


def river_qm_gunnery(ship, profile, combat_range):
    code = ship.get("code")
    if code not in SURFACE_SHIPS or combat_range not in ("Long", "Short"):
        raise ValueError("Choose reviewed surface guns and the opening combat range.")
    gunnery = damage_adjusted_gunnery(profile, ship["protection"])
    if combat_range == "Long":
        gunnery *= 0 if code in SURFACE_ESCORTS else Fraction(4, 5) if code == "MN" else Fraction(7, 10)
    if profile["ngs_spent"]:
        gunnery /= 5
    return gunnery


def river_qm_fire_plan(assignments, target, ship_codes, sea, combat_range):
    """Use one protection-one salvo and the ordinary fire-control DRM for all participants."""
    if not isinstance(assignments, list) or not assignments:
        raise ValueError("Choose at least one firing surface ship.")
    gunnery, codes = {}, []
    for assignment in assignments:
        if not isinstance(assignment, dict):
            raise ValueError("Record each firing ship separately.")
        ship, profile = assignment.get("ship"), assignment.get("profile")
        if not isinstance(ship, dict) or not isinstance(profile, dict):
            raise ValueError("Review each firing ship and its printed gunnery.")
        uid, code = profile.get("source"), ship.get("code")
        if (not isinstance(uid, str) or uid in gunnery or uid not in ship_codes or code != ship_codes[uid]
                or profile.get("target") != target or type(ship.get("ammo")) is not int
                or not 0 <= ship["ammo"] < MAGAZINE_CHARGES):
            raise ValueError("Use each armed ship in the searching group only once.")
        factors = river_qm_gunnery(ship, profile, combat_range)
        if factors <= 0:
            raise ValueError("Each firing ship must have available gunnery at the opening range.")
        gunnery[uid] = factors
        codes.append(code)
    columns = gunnery_columns(sea_gunnery_factors(sum(gunnery.values()), sea), 1)
    if not columns:
        raise ValueError("The selected ships have no available fire in these sea conditions.")
    return columns, gunnery_interference_drm(codes)
