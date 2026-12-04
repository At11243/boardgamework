"""Ground overrun odds and costs, R16a 7.E (printed pp39–40 / PDF pp41–42)."""
from fractions import Fraction

from .foundations import ceil_whole, floor_whole, to_fraction
from .turn_sequence import current_substep, phasing_side

OVERRUN_WINDOWS = ("movement_ground_and_air", "combat_resolution", "pursuit_movement")
OPENING_SHOCK_WINDOWS = ("movement_ground_and_air", "pursuit_movement")
OVERRUN_LOSS_TABLE = (
    (15, 97, Fraction(1, 20), False),
    (12, 90, Fraction(3, 40), False),
    (10, 87, Fraction(1, 10), True),
    (7, 80, Fraction(3, 20), True),
    (5, 70, Fraction(1, 5), True),
    (4, 60, Fraction(1, 4), True),
    (3, 45, Fraction(7, 20), True),
    (2, 15, Fraction(3, 4), True),
)


def overrun_odds(attack, defence, *, operational=False):
    attack, defence = to_fraction(attack), to_fraction(defence)
    if attack <= 0 or defence < 0:
        raise ValueError("An overrun needs positive attack strength and a known nonnegative defence.")
    if operational and defence:
        raise ValueError("Operational Movement can overrun only zero adjusted defence (R16a 7.D.2.b.ii).")
    return attack / defence if defence else Fraction(12 if operational else 15)


def opening_shock_odds(turn, raw_odds, ase):
    date = turn["year"], turn["month"], turn["half"]
    if (date != (1941, 6, "II") or phasing_side(turn) != "axis"
            or current_substep(turn)["substep_id"] not in OPENING_SHOCK_WINDOWS
            or not 6 <= raw_odds < 12 or to_fraction(ase) < 2):
        raise ValueError("Opening shock requires a first-turn Axis Movement or Pursuit overrun at 6:1 or better and at least 2 ASE.")
    return Fraction(12)


def opening_shock_usage(entries):
    """Track June's six stacks and July's four uses across Movement and Pursuit."""
    stacks, assigned = {}, set()
    july_uses = 0
    for entry in entries:
        if entry["kind"] != "ground_overrun":
            continue
        row = entry["payload"]
        if "july_shock" in row["review"]:
            july_uses += 1
            if july_uses > 4:
                raise ValueError("The four July shock overruns have already been used.")
        if "opening_shock_ase" not in row["review"]:
            continue
        unit_ids = frozenset(row["attackers"])
        window = current_substep(row["before_turn"])["substep_id"]
        if unit_ids not in stacks:
            if len(stacks) >= 6 or assigned.intersection(unit_ids):
                raise ValueError("Opening shock may be used by up to six distinct Axis stacks.")
            assigned.update(unit_ids)
            stacks[unit_ids] = set()
        if window in stacks[unit_ids]:
            raise ValueError("This Axis stack already used opening shock in this substep.")
        stacks[unit_ids].add(window)


def july_shock_review(turn, odds, evidence):
    if (not isinstance(evidence, dict) or not isinstance(evidence.get("zone"), str)
            or evidence["zone"] not in ("SA", "CC", "GP", "ST", "HC", "CD", "MW", "NW")
            or (turn["year"], turn["month"]) != (1941, 7) or phasing_side(turn) != "axis"
            or current_substep(turn)["substep_id"] not in OPENING_SHOCK_WINDOWS
            or not 6 <= odds < 10 or to_fraction(evidence.get("ase")) < 3):
        raise ValueError("July shock needs at least 3 ASE, odds from 6:1 to below 10:1, and Axis Movement or Pursuit outside Zone A.")
    points = to_fraction(evidence.get("defender_sp"))
    if points < 0:
        raise ValueError("Record the defending force's stacking points.")
    return points <= 2


def overrun_surcharge(odds, *, special=False):
    """C16 printed/PDF p11. The listed thresholds include exactly 10:1 and 15:1."""
    return (2 if odds >= 15 else 4 if odds > 10 else 6) - (2 if special else 0)


def overrun_roll_type(odds, *, weak_defence=False):
    if odds < 1:
        raise ValueError("An overrun requires odds of at least 1:1.")
    if odds >= 20 or (weak_defence and odds >= 12):
        return None
    return "2D10" if odds < 2 else "percentile"


def overrun_loss(odds, stacking_points, roll=None, *, weak_defence=False):
    """Return the required attacker SP loss and whether that loss is DA."""
    points = to_fraction(stacking_points)
    kind = overrun_roll_type(odds, weak_defence=weak_defence)
    if points < 0 or (kind is None and roll is not None) or (
        kind is not None and (not isinstance(roll, dict) or roll.get("roll_type") != kind
                              or type(roll.get("value")) is not int)
    ):
        raise ValueError("Overrun dice or stacking points do not match the odds band.")
    if kind is None:
        return Fraction(0), False
    if kind == "2D10":
        return min(Fraction(roll["value"]), points), True
    for minimum, threshold, fraction, round_up in OVERRUN_LOSS_TABLE:
        if odds >= minimum:
            da = minimum <= 7
            if roll["value"] < threshold:
                return Fraction(0), da
            round_points = ceil_whole if round_up else floor_whole
            return min(Fraction(round_points(points * fraction)), points), da
    raise ValueError("Missing overrun loss band.")
