"""BAI levels and entry costs under R16a 8.G.2.i."""
from fractions import Fraction

from rules.close_air_support import cas_ceiling
from rules.foundations import to_fraction


BAI_THRESHOLDS = (12, 18, 24, 36)
BAI_KINDS = ("bai", "sea_bai")
BAI_MOVE_COST = (0, 1, Fraction(3, 2), 2, 3)
BAI_RAIL_COST = (0, 2, 3, 5, 8)


def bai_ceiling(printed, distance, reach, extended, dive, bonus):
    base = printed * Fraction(3, 2) if distance == 0 and printed > 0 and reach > 0 else (
        cas_ceiling(printed, distance, reach, extended, False))
    return base * (Fraction(3, 2) if dive else 1) + bonus


def bai_delivery(loads, *, weather_scale=1):
    points = weather_scale * sum((to_fraction(load["delivered"]) for load in loads), Fraction())
    return points, sum(points >= threshold for threshold in BAI_THRESHOLDS)


def active_zones(entries, player_turn):
    return [row for entry in entries if entry["kind"] == "infrastructure_strike"
            and (row := entry["payload"]).get("target_kind") in BAI_KINDS
            and row["window"][:2] == list(player_turn) and row["bai_level"]]


def overlapping_levels(zones, sites):
    sites = set(sites)
    return tuple(row["bai_level"] for row in zones if any(tuple(key) in sites for key in row["bai_area"]))


def ferry_interdiction_cost(zones, path):
    """Charge ground passengers for each hex entered, including water hexes."""
    sea_zones = [row for row in zones if row["target_kind"] == "sea_bai"]
    return sum(BAI_MOVE_COST[min(4, sum(overlapping_levels(zones, (site,))))] for site in path[1:]
               if overlapping_levels(sea_zones, (site,)))
