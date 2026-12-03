"""C16 p15 Ground NIM allowances by observer, opponent and year."""

from fractions import Fraction


GROUND_NIM = "ground_nim"
GROUND_NIM_CONTACT = "ground_nim_contact"
NIM_PHASE = "initial_administration"
GROUND_NIM_ROWS = {
    "ussr_germany": ("USSR vs. Germany", "allied", "germany", ((2, 1), (2, 1), (3, 1))),
    "ussr_italy": ("USSR vs. Italy", "allied", "italy", ((1, 3), (1, 3), (1, 3))),
    "ussr_other": ("USSR vs. other Axis", "allied", "other_axis", ((1, 1), (1, 1), (2, 1))),
    "germany_ussr": ("Germany vs. USSR", "axis", "soviet union", ((3, 1), (2, 1), (1, 1))),
    "italy_ussr": ("Italy vs. USSR", "axis", "soviet union", (2, (1, 3), 0)),
    "minor_ussr": ("Minor Axis vs. USSR", "axis", "soviet union", (2, (1, 3), 2)),
}


def ground_nim_row(agency, side, year):
    spec = GROUND_NIM_ROWS.get(agency)
    if not spec or spec[1] != side or type(year) is not int or not 1941 <= year <= 1943:
        raise ValueError("Choose the applicable Ground NIM row for this side and year.")
    return spec[3][year - 1941]


def ground_nim_allowance(agency, side, year, rolls, percentile=None):
    row = ground_nim_row(agency, side, year)
    if type(row) is int:
        if rolls or percentile is not None:
            raise ValueError("The printed Ground NIM allowance is fixed.")
        return row
    count, divisor = row
    if len(rolls) != count or any(type(value) is not int or not 1 <= value <= 10 for value in rolls):
        raise ValueError("Record the printed number of D10 results.")
    value = Fraction(sum(rolls), divisor)
    whole = value.numerator // value.denominator
    remainder = value - whole
    if remainder:
        if type(percentile) is not int or not 1 <= percentile <= 100:
            raise ValueError("A fractional Ground NIM allowance requires a percentile rounding roll.")
        percentage = int(remainder * 100 + Fraction(1, 2))
        return whole + int(percentile <= percentage)
    if percentile is not None:
        raise ValueError("An integral allowance needs no rounding roll.")
    return whole
