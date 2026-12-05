"""Air replacement credits and rebuilding under R16a 16.B.8 (p135 / PDF p137)."""
from fractions import Fraction

from rules.air_operations import aircraft_wing_size
from rules.foundations import to_fraction


SOVIET_AIR_PRODUCTION = "soviet_factory_arp"
SOVIET_ENGINE_FACTORIES = ("engine", "multi-engine")
ARP_INFANTRY_CONVERSION = "air_arp_to_infantry"
AIR_DEAD_TRANSFER = "air_dead_pool_transfer"


def wing_steps(wings):
    steps = to_fraction(wings) * 2
    if steps.denominator != 1 or steps < 0:
        raise ValueError("Enter the Wing Allowance in nonnegative whole or half wings.")
    return int(steps)


def transfer_wing_steps(origin, destination, amount, active_at_origin):
    if amount <= 0 or origin - amount < active_at_origin:
        raise ValueError("The originating theatre must retain enough Wing Allowance for its active aircraft.")
    return origin - amount, destination + amount


def valid_arp_payment(payment, total):
    if not isinstance(payment, dict):
        return False
    models = payment.get("models")
    return (isinstance(models, dict) and bool(models) and isinstance(payment.get("origin"), str)
            and bool(payment["origin"].strip()) and type(payment.get("specialist")) is bool
            and all(isinstance(model, str) and model.strip() and to_fraction(amount) > 0
                    for model, amount in models.items()) and sum(map(to_fraction, models.values())) == total)


def soviet_air_factory_credit(player_turn, date, *, engines, half_capacity, don_shortfall=False):
    """R16a 17.C.10.g/i and Soviet OB v1.7, printed p7."""
    if type(engines) is not int or engines < 0 or type(half_capacity) is not bool:
        raise ValueError("Review the number of active engine factories and the factory's capacity face.")
    if engines < 2 and date[2] != "I":
        raise ValueError("With fewer than two active engine factories, Soviet aircraft production runs on the I turn only.")
    credit = Fraction(1, 4) if half_capacity else Fraction(1, 2)
    if player_turn[0] == 1 and date == [1941, 6, "II"]:
        credit *= Fraction(3, 4)
    if don_shortfall:
        credit /= 2
    return credit


def air_steps(definition, face):
    wings = aircraft_wing_size(definition, face)
    return int(wings * 2) if wings is not None else None


def loss_credit(steps, disposition):
    if type(steps) is not int or steps not in (1, 2) or disposition not in ("EFT", "EHT", "interned"):
        raise ValueError("Review one or two aircraft steps and their territory disposition.")
    if disposition == "interned":
        return Fraction(0)
    return Fraction(steps, 2 if disposition == "EFT" else 4)


def rebuild_step_cost(definition, face, standard_t=False):
    profile = definition.get("aircraft", {}).get(face, {})
    if (profile.get("aircraft_type_code") or "").strip().upper() == "G":
        return 1  # R16a 10.N.4.a.viii, one ARP per glider squadron.
    code = (profile.get("capacity_code") or "").strip().upper()
    if code in ("", "UNKNOWN"):
        raise ValueError("Review the aircraft's code before rebuilding.")
    # Numeric markings record transport payload rather than an aircraft code.
    letters = {letter for letter in code if letter.isalpha()} if code != "N/A" else set()
    exempt = set("DFILQ") | ({"T"} if standard_t else set())
    return 2 if letters - exempt else 1


def arp_spend(steps, rate, specialist_balance):
    """Use matching OA specialist points first, then ordinary points at the code rate."""
    specialist = min(steps, to_fraction(specialist_balance))
    return specialist, (steps - specialist) * rate
