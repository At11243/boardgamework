"""Rail marshalling-yard capacity damage under R16a 8.G.2.b, printed p50 / PDF p52."""
from collections import defaultdict
from fractions import Fraction

from rules.foundations import to_fraction
YARD_CITY_LIMITS = {"Great City": 3, "Major City": 2, "Small City": 1}


def player_turn_number(window):
    return (window[0] - 1) * 2 + window[1]


def is_yard_work(entry):
    return entry["kind"] == "yard_repair" or (
        entry["kind"] == "infrastructure_strike" and entry["payload"]["target_kind"] == "yard"
    )


def yard_damage_schedule(strikes):
    """One hit automatically repairs per Player Turn, oldest damage first."""
    by_yard = defaultdict(list)
    for row in strikes:
        stamp = player_turn_number(row["window"])
        yard = by_yard[tuple(row["site"])]
        if row.get("repair_yard"):
            pending = [index for index, (_, _, repair) in enumerate(yard) if repair > stamp]
            if not pending:
                raise ValueError("There is no remaining marshalling-yard hit to repair.")
            for offset, index in enumerate(pending):
                network, hit, _ = yard[index]
                yard[index] = network, hit, stamp + offset
            continue
        last_repair = max(stamp, yard[-1][2]) if yard else stamp
        for index in range(row["yard_hits"]):
            yard.append((row["yard_network"], stamp, last_repair + index + 1))
    return by_yard


def yard_hits_remaining(entries, site, window):
    now = player_turn_number(window)
    return sum(stamp <= now < repair for _, stamp, repair in yard_damage_schedule(entries).get(site, ()))


def yard_repair_cost(kind, rail_only, allowance):
    if kind not in ("Railway Engineer", "Construction Engineer", "Combat Engineer") or type(rail_only) is not bool:
        raise ValueError("Select a reviewed railway or construction engineer.")
    if rail_only:
        if kind != "Railway Engineer":
            raise ValueError("Only a railway engineer with R can use the half-allowance repair.")
        allowed = to_fraction(allowance)
        if allowed <= 0:
            raise ValueError("Review the railway engineer's current movement allowance.")
        return allowed / 2
    return Fraction(4)


def yard_impact(strikes, site, window, city, scored):
    now = player_turn_number(window)
    existing = yard_damage_schedule(strikes).get(site, ())
    outstanding = sum(stamp <= now < repair for _, stamp, repair in existing)
    active = sum(stamp <= now <= max(stamp + 1, repair - 1) for _, stamp, repair in existing)
    applied = min(scored, max(0, YARD_CITY_LIMITS[city] - active))
    return applied, bool(applied and not outstanding)


def yard_capacity_loss(strikes, network, window):
    now = player_turn_number(window)
    return sum(
        owner == network and stamp <= now <= max(stamp + 1, repair - 1)
        for hits in yard_damage_schedule(strikes).values()
        for owner, stamp, repair in hits
    )
