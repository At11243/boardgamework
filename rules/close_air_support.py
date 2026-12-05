"""CAS contribution under R16a 8.G.2.j (printed p52 / PDF p54)."""
from fractions import Fraction
from rules.foundations import ceil_whole, floor_whole, to_fraction

CAS_PHASE = "combat_cas_and_carpet_bombing"
# Ground-attack configuration applies Code T to BAI only. Axis OB v1.7, printed pp58, 63 / PDF pp59, 64.
JU88C6_CONFIGURABLE_T = "vassal:133:235557"


def cas_ceiling(printed, distance, reach, extended, code_t):
    if printed <= 0 or not 0 < distance <= 2 * reach:
        raise ValueError("CAS needs positive operational bombing strength and valid range.")
    if code_t:
        return printed
    if distance * 4 <= reach:
        return printed * Fraction(3, 2)
    if distance <= reach:
        return printed
    return printed / (2 if extended and distance * 2 <= 3 * reach else 4)


def cas_total(loads, *, weather_scale=1):
    return weather_scale * sum(
        (to_fraction(row["delivered"]) * (Fraction(3, 2) if row.get("dive") else 1) / (1 if row["code_t"] else 4)
         for row in loads),
        Fraction(),
    )


def cas_factors(loads, die=None, *, weather_scale=1):
    exact = cas_total(loads, weather_scale=weather_scale)
    whole = floor_whole(exact)
    fraction = exact - whole
    if fraction and (type(die) is not int or not 1 <= die <= 10) or not fraction and die is not None:
        raise ValueError("Roll 1D10 only when the pooled CAS total has a fraction.")
    return whole + int(bool(fraction and die <= fraction * 10))


def cas_after_defense(payload, air_result, aa_result, *, extra_return=False):
    if air_result in ("2", "2R") or aa_result in ("2", "R") or extra_return:
        return Fraction()
    payload *= {"R": Fraction(1, 4), "R*": Fraction(1, 2)}.get(air_result, 1)
    if aa_result == "R*":
        return max(0, payload - ceil_whole(payload / 4))
    if aa_result in ("1", "1R"):
        releasable = payload if air_result in ("R", "R*") else payload / 2
        return max(0, releasable - ceil_whole(payload / 4))
    return payload
