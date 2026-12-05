"""Ground combat chart coordinates and loss arithmetic from player inputs."""

from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations

from .positional_aa import is_positional_aa, positional_aa_points
from .dice import dice_value
from .foundations import floor_whole, parse_printed_combat_rating, to_fraction
from .movement import GROUND_TRANSPORT_TYPES
from .terminal_supply import terminal_faces

LOWEST_ODDS = Fraction(1, 4)
DEFENDER_FAVORED_COLUMNS = (LOWEST_ODDS, Fraction(1, 3), Fraction(1, 2), Fraction(1))
GROUND_CRT_COLUMNS = (*DEFENDER_FAVORED_COLUMNS, *range(2, 10))
DECISIVE_GROUND_RESULTS = ("AE", "EX", "HX", "DE", "DA")

# Attacker quarter-losses, defender quarter-losses, and defender retreat.
# R16a 10.D.2-8/11-12, printed pp73-74 / PDF pp75-76. HQ depends on the choice below.
GROUND_COMBAT_LOSS_RESULTS = {
    "AH": (2, 0, False),
    "AQ": (1, 0, False),
    "HR": (2, 0, True),
    "QR": (1, 0, True),
    "HQ": (2, 1, True),
    "DR": (0, 0, True),
    "QH": (1, 2, True),
    "DQ": (0, 1, True),
    "DH": (0, 2, True),
}

# Attack strength only (R16a 15.I.1.a-b, printed p119 / PDF p121).
SUPPLY_ATTACK_FACTORS = {
    "Offensive": Fraction(1),
    "General": Fraction(1),
    "E1": Fraction(1, 2),
    "E2": Fraction(1, 4),
    "U1": Fraction(1, 2),
    "U2": Fraction(1, 4),
    "U3": Fraction(0),
}
SUPPLY_DEFENCE_FACTORS = {
    "Offensive": Fraction(1), "General": Fraction(1), "E1": Fraction(1),
    "E2": Fraction(1, 2), "U1": Fraction(1, 2), "U2": Fraction(1, 2), "U3": Fraction(1, 4),
}

GROUND_ATTACK_RATING_FIELDS = {
    "Separate attack / defense / movement": "attack",
    "Combined combat strength / movement": "combat_strength",
}


@dataclass(frozen=True)
class GroundCombatOdds:
    ratio: Fraction
    lower: Fraction
    upper: Fraction | None = None
    threshold: int | None = None
    column: Fraction | None = None


def ground_combat_odds(attacker, defender, percentile=None, *, round_down=False):
    """Apply R16a 10.B.3/10.C.6-7 (p73 / PDF p75) and 15.J.2.c (p120 / PDF p122).

    For ratios between defender-favored columns, the book does not specify
    the percentile conversion. Return the two chart columns for a manual ruling.
    """
    attack, defence = to_fraction(attacker), to_fraction(defender)
    if attack <= 0 or defence <= 0:
        raise ValueError("Use a manual ruling for zero or negative adjusted strengths.")
    if percentile is not None and (type(percentile) is not int or not 1 <= percentile <= 100):
        raise ValueError("Enter a percentile result from 1 to 100.")

    ratio = attack / defence
    if ratio <= LOWEST_ODDS:
        return GroundCombatOdds(ratio, LOWEST_ODDS, column=LOWEST_ODDS)
    if ratio >= 9:
        return GroundCombatOdds(ratio, Fraction(9), column=Fraction(9))
    if ratio < 1:
        if ratio in DEFENDER_FAVORED_COLUMNS:
            return GroundCombatOdds(ratio, ratio, column=ratio)
        upper_index = next(i for i, column in enumerate(DEFENDER_FAVORED_COLUMNS) if ratio < column)
        lower, upper = DEFENDER_FAVORED_COLUMNS[upper_index - 1:upper_index + 1]
        if round_down:
            return GroundCombatOdds(ratio, lower, column=lower)
        return GroundCombatOdds(ratio, lower, upper=upper)
    if round_down:
        lower = Fraction(floor_whole(ratio))
        return GroundCombatOdds(ratio, lower, column=lower)

    # The text specifies nearest hundredth. Its 34/9 example instead uses 3.77.
    whole, threshold = divmod(floor_whole(ratio * 100 + Fraction(1, 2)), 100)
    lower = Fraction(whole)
    if not threshold:
        return GroundCombatOdds(ratio, lower, column=lower)
    upper = lower + 1
    column = None if percentile is None else (upper if percentile <= threshold else lower)
    return GroundCombatOdds(ratio, lower, upper, threshold, column)


def ground_combat_row(die_face, modifier=0):
    """Apply the entered total DRM and clamp the row (R16a 10.B.4/6, 10.C.8)."""
    if type(modifier) is not int:
        raise ValueError("Enter an integer total die roll modifier.")
    adjusted = dice_value("1D10", [die_face]) + modifier
    return adjusted, max(-4, min(15, adjusted))


def ground_combat_result(column, row):
    """Read the Ground CRT in Barbarossa General Charts v1.6, page 3."""
    columns = GROUND_CRT_COLUMNS
    if column not in columns or type(row) is not int or not -4 <= row <= 15:
        raise ValueError("Choose a printed CRT column and row.")
    diagonal = row + columns.index(column)
    if diagonal >= 24:
        return "DA"
    results = ("AE", "AH", "AQ", "HR", "QR", "HQ", "DR", "QH", "EX", "HX", "DQ", "DH", "DE")
    return results[max(0, min(diagonal - 3, len(results) - 1))]


def supply_adjusted_attack_strength(definition, face, status):
    """Return a verified printed attack rating after supply's strength penalty.

    Context-dependent ratings such as (1) need an opponent assessment
    (R16a 5.A.2, p25 / PDF p27). CEV and other effects are separate inputs.
    """
    return supply_adjusted_ground_strength(definition, face, status, attacking=True)


def printed_ground_strength(definition, face, *, attacking, irregular_opponent=None, unit=None):
    if definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit":
        return None
    if face in terminal_faces(definition).values():
        # R16a 7.E.3.a and 15.K.1. The ST and OP faces have no combat strength.
        return Fraction()
    if is_positional_aa(definition, face):
        if attacking:
            return Fraction()
        points = positional_aa_points(definition, face, unit)
        return None if points is None else Fraction(points, 4)
    ratings = definition.get("ground", {}).get(face, {})
    kind = ratings.get("unit_type_override") or definition.get("unit_type")
    if kind in GROUND_TRANSPORT_TYPES:
        return Fraction()  # R16a 14.E.1 specifies a zero-strength ground transport.
    if ratings.get("format") == "Fortification level" and kind == "Fortified Region (UR)":
        rating_field = "fortification_level"  # R16a 4.A.5.b
    else:
        rating_field = GROUND_ATTACK_RATING_FIELDS.get(ratings.get("format"))
    if rating_field is None:
        return None
    if rating_field == "attack" and not attacking:
        rating_field = "defense"
    raw = ratings.get(rating_field)
    try:
        if isinstance(raw, str) and raw.strip() in ("(0)", "(1)"):
            if irregular_opponent is None:
                return None
            rating = parse_printed_combat_rating(raw, vs_partisan_or_special_forces=irregular_opponent)
        else:
            rating = to_fraction(raw)
    except (ValueError, ZeroDivisionError):
        return None
    return rating if rating >= 0 else None


def supply_adjusted_ground_strength(definition, face, status, *, attacking, irregular_opponent=None, unit=None):
    factor = (SUPPLY_ATTACK_FACTORS if attacking else SUPPLY_DEFENCE_FACTORS).get(status)
    rating = printed_ground_strength(definition, face, attacking=attacking, irregular_opponent=irregular_opponent, unit=unit)
    return rating * factor if rating is not None and factor is not None else None


def concentric_attack_modifier(hexsides):
    """Award one +1 for a qualifying pair (R16a 10.K.1, p75 / PDF p77)."""
    # Any three distinct sides include a non-adjacent pair. Opposite sides
    # qualify as well. Several qualifying pairs still apply only one modifier.
    return int(any(2 <= (a - b) % 6 <= 4 for a, b in combinations(set(hexsides), 2)))


def ground_combat_losses(result, defending_points, retreated_points=0, *, hold=False, political_police=False):
    """Return minimum attacker/defender SP losses and whether the defender retreats.

    Under 10.G.2.a.iv (p75 / PDF p77), units previously retreated here are
    included in the defender's loss basis only. Both proportional losses
    round down to the nearest half SP under 10.E.1 (p74 / PDF p76).
    """
    if result not in GROUND_COMBAT_LOSS_RESULTS:
        raise ValueError("Choose a supported result from the Ground Combat Resolution Table.")
    total = to_fraction(defending_points)
    retreated = to_fraction(retreated_points)
    if not 0 <= retreated <= total:
        raise ValueError("Previously retreated SP must be between zero and the total defending SP.")
    attacker_quarters, defender_quarters, retreat = GROUND_COMBAT_LOSS_RESULTS[result]
    if result == "HQ" and hold:
        defender_quarters, retreat = 2, False
    attacker_loss = Fraction(floor_whole((total - retreated) * Fraction(attacker_quarters, 2)), 2)
    # R16a 10.L.6 and user ruling. The increase applies to proportional
    # losses in a forced retreat. Decisive losses use their own procedure.
    defender_scale = Fraction(3, 2) if retreat and political_police else Fraction(1)
    defender_loss = Fraction(floor_whole(total * Fraction(defender_quarters, 2) * defender_scale), 2)
    return attacker_loss, defender_loss, retreat


def decisive_loss_side(result, attacking_sp, contributing_defending_sp):
    """Select the force subject to elimination before the owners choose reduced faces."""
    if result == "AE":
        return "attacker"
    if result in ("DE", "DA"):
        return "defender"
    if result not in ("EX", "HX"):
        raise ValueError("Choose AE, EX, HX, DE or DA.")
    if attacking_sp < contributing_defending_sp:
        return "attacker"
    if attacking_sp == contributing_defending_sp and result == "EX":
        return "both"
    return "defender"


def exchange_loss(result, actual_loss):
    """Loss owed by the larger force from actual contributing SP lost, 10.D.9–10 and 10.E.1/5."""
    if result not in ("EX", "HX"):
        raise ValueError("An exchange loss requires EX or HX.")
    actual_loss = to_fraction(actual_loss)
    return Fraction(floor_whole(actual_loss * (2 if result == "EX" else 1)), 2)


def validate_combat_loss_selection(required, selected, unit_options):
    """Check the required SP and whether an exact loss is available (10.E.6)."""
    if selected < required:
        raise ValueError("The selected losses fall short of the required stacking points.")
    if selected == required:
        return
    reachable = {Fraction(0)}
    for options in unit_options:
        reachable |= {total + loss for total in reachable for loss in options
                      if total + loss <= required}
        if required in reachable:
            break
    if required in reachable:
        raise ValueError("An exact loss is available. Use the manual outcome if a required loss prevents that selection.")


def ice_adjusted_loss_requirement(required, options):
    """A doubled loss cannot exceed the entire exposed force."""
    if any(option.loss_scale == 2 for option in options):
        return min(required, sum(option.full_loss / option.loss_scale for option in options))
    return required
