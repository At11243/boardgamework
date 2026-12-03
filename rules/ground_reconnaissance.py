"""Ground reconnaissance combat outcomes in optional R16a 2.K.3–5."""

from fractions import Fraction


GROUND_RECCE = "ground_recce"
RECCE_CEV = {"attacker": Fraction(1, 10), "defender": Fraction(-1, 5),
             "losses": Fraction(0), "none": Fraction(0)}


def recce_outcome(attack_count, defence_count, roll=None):
    attacker, defender = attack_count >= 3, defence_count >= 2
    if attacker and defender:
        if roll is None:
            return "contested"
        if type(roll) is not int or not 1 <= roll <= 10:
            raise ValueError("Contested ground reconnaissance uses one D10.")
        if roll <= 3:
            return "attacker"
        if roll <= 6:
            return "defender"
        return "losses" if roll <= 8 else "none"
    if roll is not None:
        raise ValueError("Only contested ground reconnaissance uses a die roll.")
    return "attacker" if attacker else "defender" if defender else "none"
