"""Combat Gunnery Support under R16a 13.P.1.b and 13.Q, pp93–95."""
from fractions import Fraction

from rules.foundations import to_fraction
from rules.naval_task_groups import cruising_allowance, naval_segment, sea_time_available

GUNFIRE_WINDOW = "movement_naval_segments"


def support_strength(gunnery, spotted_gunnery):
    total, spotted = to_fraction(gunnery), to_fraction(spotted_gunnery)
    if not 0 <= spotted <= total or total <= 0:
        raise ValueError("Enter positive in-range gunnery and its floatplane-spotted portion.")
    return Fraction(total - spotted, 8) + Fraction(spotted, 6)


def support_position(group, window):
    if window[2] != GUNFIRE_WINDOW:
        raise ValueError("Prepare gunnery support in the naval segment before ground combat.")
    if group["port"] or not any(kind in group["kind"] for kind in ("Task Force", "Battle Group")):
        raise ValueError("Combat gunnery requires a Naval Task Force or Carrier Battle Group at sea.")
    segment = naval_segment(window)
    cost = 7 if group["kind"].startswith("Fast ") else 5
    if group["fuel"] < cost or not sea_time_available(group, segment) or group.get("held_segment") == segment:
        raise ValueError("The group needs fuel and time at sea left to take up its support position.")
    spent = cost + (group["spent"] if group["segment"] == segment else 0)
    if spent > cruising_allowance(group):
        raise ValueError("The group has too few SMPs to take up its support position.")
    return {**group, "segment": segment, "spent": spent, "fuel": group["fuel"] - cost}
