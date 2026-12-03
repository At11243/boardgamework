"""Romanian peace and Axis-minor defection under R16a 17.C.7.d.v–vi and 17.B.4."""

from rules.barbarossa_victory import victory_date
from rules.dice import validate_roll
from rules.foundations import to_fraction


ROMANIAN_DEFECTION = "romanian_defection"
ROMANIAN_NAMES = {"romania", "romanian", "rumania", "rumanian"}


def romanian_roll(roll):
    roll = validate_roll(roll)
    if roll["roll_type"] != "1D10":
        raise ValueError("The Romanian decision and disposition checks use a D10.")
    return roll["value"]


def romanian_result(decision, roll):
    if decision == "accept" and roll is None:
        return "surrendered"
    if decision == "demand":
        return "defected" if romanian_roll(roll) >= 5 else "stays_axis"
    raise ValueError("Accept surrender or demand defection using the printed procedure.")


def romanian_conditions(row):
    if victory_date(row.get("date")) < (1943, 1, 1):
        raise ValueError("Romanian instability and defection begin January I 1943.")
    if row.get("operation") == "instability":
        replacements, isolated = to_fraction(row.get("romanian_cf")), to_fraction(row.get("axis_isolated_sp"))
        if min(replacements, isolated) < 0 or replacements <= 45 and isolated <= 30:
            raise ValueError("Instability requires more than 45 Romanian combat factors in the replacement pool or more than 30 isolated Axis SP eliminated.")
        return
    if row.get("operation") != "peace" or row.get("turn_start") is not True:
        raise ValueError("Check the Romanian peace terms at the start of a Game Turn.")
    route = row.get("basis")
    if route == "western" and to_fraction(row.get("western_cf")) >= 70 and len(row.get("sites", ())) == 1:
        return
    if route in ("bucharest", "soviet_cities") and row.get("soviet_supply") is True:
        cities = row.get("cities")
        if (isinstance(cities, list) and all(isinstance(name, str) and name.strip() for name in cities)
                and len(set(cities)) == len(cities)
                and (cities == ["Bucharest"] if route == "bucharest" else len(cities) >= 7 and "Bucharest" not in cities)):
            return
    raise ValueError("Review supplied Soviet Bucharest or seven named cities, or establish 70 Western Allied combat factors in one Romanian hex.")


def romanian_campaign_state(entries):
    instability, outcome = None, None
    for entry in entries:
        if entry["kind"] != ROMANIAN_DEFECTION:
            continue
        row = entry["payload"]
        if row["operation"] == "instability":
            if instability:
                raise ValueError("Romanian instability is already recorded.")
            instability = row
        else:
            if not instability or outcome or row["window"][0] < instability["window"][0]:
                raise ValueError("Romanian peace requires recorded instability and can be resolved once.")
            outcome = row
    return instability, outcome


def replacement_blackout(nation, turn, defection_turn):
    return nation in ROMANIAN_NAMES and defection_turn is not None and turn < defection_turn + 7


def romanian_campaign_allegiance(entries):
    for entry in reversed(entries):
        if entry["kind"] == ROMANIAN_DEFECTION and entry["payload"]["operation"] == "peace":
            return {"defected": "allied", "surrendered": "neutral", "stays_axis": "axis"}[entry["payload"]["result"]]
    return None
