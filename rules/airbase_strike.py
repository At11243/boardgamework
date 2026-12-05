"""Operational airbase bombing under R16a 8.F.2.d and 8.G.1/2.d."""
from fractions import Fraction
from rules.foundations import floor_whole, to_fraction

AIRBASE_ATTACK_PHASE = "movement_pre_airbase_attacks"


def strike_factors(loads, *, weather_scale=1):
    return weather_scale * sum((to_fraction(row["delivered"]) * (Fraction(3, 2) if row["dive"] or row.get("target_code_t") else 1)
                                for row in loads), Fraction())


def strike_hits(loads, percentile=None, *, weather_scale=1):
    total = strike_factors(loads, weather_scale=weather_scale) / 3
    whole = floor_whole(total)
    # Rule 8.G.1 calls for a chance roll if factors are insufficient to register a hit.
    if whole or not total:
        if percentile is not None:
            raise ValueError("Airbase chance rolls apply only when bombing falls short of a full hit.")
        return whole
    if type(percentile) is not int or not 1 <= percentile <= 100:
        raise ValueError("A positive sub-threshold airbase strike needs a percentile roll.")
    return int(percentile <= total * 100)
