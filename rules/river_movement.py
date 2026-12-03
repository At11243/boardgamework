"""River Flotilla and RSP movement along river and canal edges (R16a 14.H.2–4)."""

from fractions import Fraction

from rules.zoi import evaluate_zoi_movement_cost


RIVER_MOVE = "river_move"
RIVER_SUPPORT = "river_support"
RIVER_FERRY = "river_ferry"
RIVER_MOVEMENT_PHASE = "movement_ground_and_air"
RIVER_SUPPORT_PHASE = "combat_declare_all_attacks"
RIVER_ALLOWANCE = 120
RIVER_SUPPORT_FACTORS = 2
WATER_REACHES = ("Full Lake", "Partial Lake", "Partial Sea")
FERRY_COSTS = {"river": (0, 0), "lake": (2, 18)}
ZOI_LEVELS = frozenset(("None", "Reduced", "Full"))


def river_edge_cost(origin, bank, levels, *, water=False):
    """Charge for the edge or water hex and for changing banks in an EZOI."""
    base = Fraction(2 if water else 1)
    if len(levels) != 2 or any(level not in ZOI_LEVELS for level in levels):
        raise ValueError("Both bank hexes need resolved enemy zones of influence.")
    prior, current = levels
    if origin == bank:
        if prior != current:
            raise ValueError("One bank cannot have two different enemy zones of influence.")
        return base
    if prior == "None":
        return base
    action = "leave_ezoi" if current == "None" else "ezoi_to_ezoi"
    level = "Full" if "Full" in (prior, current) else "Reduced"
    return base + Fraction(evaluate_zoi_movement_cost(action, level)["value"])


def river_movement_history(entries):
    """Reconstruct spending and the last physical edge for each movement window."""
    journeys = {}
    for entry in entries:
        if entry["kind"] not in (RIVER_MOVE, RIVER_FERRY):
            continue
        row = entry["payload"]
        key = tuple(row["window"]), row["unit_id"]
        spent, last_edge, bank = journeys.get(key, (Fraction(), None, None))
        if entry["kind"] == RIVER_FERRY:
            if (spent != Fraction(row["spent_before"])
                    or bank is not None and bank != tuple(row["station"])):
                raise ValueError("River ferry service must use the recorded station and remaining allowance.")
            journeys[key] = (Fraction(row["spent_after"]), last_edge, tuple(row["station"]))
            continue
        first_edge = {tuple(site) for site in row["start_edge"]} if row["start_edge"] else None
        if (first_edge != last_edge or bank is not None and tuple(row["origin"]) != bank
                or spent != Fraction(row["spent_before"])):
            raise ValueError("River movement must continue from its recorded bank, edge and allowance.")
        last = row["steps"][-1]
        end_edge = None if last["waterway"] in WATER_REACHES else {tuple(site) for site in last["banks"]}
        journeys[key] = (Fraction(row["spent_after"]), end_edge, tuple(last["bank"]))
    return journeys


def river_support_history(entries):
    support = {}
    for entry in entries:
        if entry["kind"] != RIVER_SUPPORT:
            continue
        row = entry["payload"]
        key = tuple(row["window"][:2]), row["unit_id"]
        if key in support:
            raise ValueError("A flotilla may support only one attack each Combat Phase.")
        support[key] = row
    return support
