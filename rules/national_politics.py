"""Barbarossa national rulings from R16a section 17."""

from fractions import Fraction

from .foundations import to_fraction


SWEDISH_RAIL_CONCESSION = "swedish_rail_concession"


def campaign_month(row):
    if (not isinstance(row, dict) or type(row.get("year")) is not int or row["year"] < 1939
            or type(row.get("month")) is not int or not 1 <= row["month"] <= 12
            or row.get("half") not in ("I", "II")):
        raise ValueError("Enter a valid campaign date.")
    return row["year"], row["month"]


def swedish_transit_charge(row):
    """German monthly concession, R16a 17.C.9.d.i and 15.S.1."""
    if not (1941, 7) <= campaign_month(row) <= (1943, 7):
        raise ValueError("German monthly transit runs from July I 1941 through July II 1943.")
    lp = row.get("lp_thirds")
    sp = to_fraction(row.get("sp"))
    if type(lp) is not int or not 0 <= lp <= 3 or sp < 0:
        raise ValueError("Enter LP in thirds and a nonnegative amount of troop SP.")
    charge = Fraction(5 * lp, 3) + sp
    if not 0 < charge <= 5:
        raise ValueError("Transit needs a positive load of at most 1 LP or its 5 SP rail equivalent.")
    return charge


def swedish_transit_remaining(entries, turn):
    month = campaign_month(turn)
    used = sum((swedish_transit_charge(entry["payload"]) for entry in entries
                if entry["kind"] == "swedish_transit" and campaign_month(entry["payload"]) == month), Fraction())
    return 5 - used


def swedish_dominance_status(turn, ruling=None):
    """Return the R16a 17.C.9.e.i.4.a political status."""
    if campaign_month(turn) < (1943, 7):
        return "axis"
    if ruling is None:
        return "review"
    return "ended" if ruling["axis_invaded_ussr"] and not ruling["soviet_surrender_by_deadline"] else "axis"


def swedish_concession_turn(row):
    year, month = campaign_month(row)
    if type(row.get("game_turn")) is not int or row["game_turn"] < 1:
        raise ValueError("Enter a valid Game Turn for the Swedish rail concession.")
    return row["game_turn"], year, month, row["half"]


def validate_swedish_concession(row):
    swedish_concession_turn(row)
    capacity = to_fraction(row.get("capacity"))
    load = to_fraction(row.get("load"))
    if not 0 < load <= capacity:
        raise ValueError("Enter a positive rail load within the confirmed capacity.")
    for field in ("capacity_evidence", "route_evidence"):
        if not isinstance(row.get(field), str) or not row[field].strip():
            raise ValueError("Record the Swedish capacity basis and the confirmed route and movement.")
    return {**row, "capacity": str(capacity), "load": str(load)}


def swedish_concession_state(entries):
    """Replay the once-per-game privilege and return its opening booking and total SP."""
    first = None
    spent = Fraction()
    dominance = None
    for entry in entries:
        if entry["kind"] == "swedish_dominance":
            dominance = entry["payload"]
        if entry["kind"] != SWEDISH_RAIL_CONCESSION:
            continue
        row = validate_swedish_concession(entry["payload"])
        if swedish_dominance_status(row, dominance) != "axis":
            raise ValueError("The one-turn concession requires confirmed Axis domination of Sweden.")
        if first is None:
            first = row
        elif swedish_concession_turn(first) != swedish_concession_turn(row):
            raise ValueError("The one-turn Swedish rail concession was already used in another Game Turn.")
        elif (row["capacity"], row["capacity_evidence"]) != (first["capacity"], first["capacity_evidence"]):
            raise ValueError("Keep the original Swedish rail capacity ruling for this Game Turn.")
        spent += to_fraction(row["load"])
        if spent > to_fraction(first["capacity"]):
            raise ValueError("The one-turn Swedish rail concession has insufficient capacity remaining.")
    return first, spent
