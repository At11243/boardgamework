"""Engineer commitments for destroyed Soviet bridges and supply beaches."""
from fractions import Fraction
from math import floor

from rules.foundations import to_fraction
from rules.weather import BEACH_CARGO_SCALE


MUD_AIRBASE_SUPPORT = "support_mud_airbase"
MUD_AIRBASE_PHASES = ("initial_supply_and_events", "initial_administration", "initial_air_and_naval_coop")
SUPPORT_OPERATIONS = ("support_bridge_loc", "support_beach_supply", "base_beach_craft", MUD_AIRBASE_SUPPORT,
                      "release_engineer_support")
RIVER_HQ_OPERATIONS = ("review_river_hq", "start_river_hq", "complete_river_hq", "pack_river_hq")
BRIDGE_MSR_LOSS = {"G": Fraction(3), "P": Fraction(9, 2), "S": Fraction(6)}
CONSTRUCTION = ("Construction Engineer", "Combat Engineer")


def support_points(operation, engineers):
    totals = {kind: sum(to_fraction(item["sp"]) for item in engineers if item["kind"] == kind)
              for kind in (*CONSTRUCTION, "Port Engineer")}
    construction = sum(totals[kind] for kind in CONSTRUCTION)
    if operation == MUD_AIRBASE_SUPPORT and len(engineers) == 1 and construction > 0:
        return 1
    if operation == "support_bridge_loc" and construction >= 1 and not totals["Port Engineer"]:
        return 1
    if operation == "support_beach_supply":
        beach = construction + totals["Port Engineer"]
        if beach >= Fraction(1, 2):
            return 5 * (beach // 1) + (2 if beach % 1 >= Fraction(1, 2) else 0)
    if operation == "base_beach_craft" and (construction >= 1 or totals["Port Engineer"] >= Fraction(1, 2)):
        return 1
    raise ValueError("The reviewed engineer roster does not meet this assignment's SP requirement.")


def beach_delivery_limit(entries, support_id, capacity, window, craft, *, sea=None):
    from rules.naval_task_groups import naval_segment
    scale = {None: 1, **BEACH_CARGO_SCALE}
    if sea not in scale:
        raise ValueError("Review the sea condition at the supply beach.")
    capacity = floor(capacity * scale[sea])
    remaining = {uid: 4 * to_fraction(points) for uid, points in craft.items()}
    for entry in entries:
        if entry["kind"] != "naval_cargo" or not (beach := entry["payload"].get("beach_support")):
            continue
        row = entry["payload"]
        if row["window"][:2] != window[:2]:
            continue
        quantity = to_fraction(row["cargo"]["gsp"])
        if beach["support_id"] == support_id:
            capacity -= quantity
        if naval_segment(row["window"]) == naval_segment(window) and remaining.keys() & beach["craft"].keys():
            return 0
    return max(0, min(capacity, floor(sum(remaining.values()) * scale[sea])))


def active_engineer_support(entries, windows, *, game_turn=None):
    """Select applied and unreleased commitments in their relevant owning turn."""
    active = {}
    for index, entry in enumerate(entries):
        if entry["kind"] != "engineering_work":
            continue
        row = entry["payload"]
        if row["operation"] == "release_engineer_support":
            active.pop(row["support_id"], None)
        elif row["operation"] in SUPPORT_OPERATIONS:
            active[entry["action_id"]] = index, row
    return {key: (index, row) for key, (index, row) in active.items()
            if (row["operation"] != "support_beach_supply" or tuple(row["window"][:2]) == tuple(windows.get(row["side"], ())))
            and (row["operation"] != MUD_AIRBASE_SUPPORT or row["window"][0] == game_turn)}


def validate_engineer_support_history(entries):
    orders = {}
    rivers = {}
    for entry in entries:
        if entry["kind"] != "engineering_work":
            continue
        row = entry["payload"]
        if row["operation"] in RIVER_HQ_OPERATIONS:
            river = row["river"].casefold()
            if row["operation"] == "review_river_hq":
                if river in rivers:
                    raise ValueError("This scenario river already has a recorded HQ requirement.")
                rivers[river] = row, None
                continue
            authority, prior = rivers.get(river, ({}, None))
            if not authority or authority["site"] != row["site"] or authority["side"] != row["side"]:
                raise ValueError("Review the scenario's named river and designated port before emplacing an HQ.")
            if row["operation"] == "start_river_hq" and prior:
                raise ValueError("Pack the current River Engineer HQ before starting another one here.")
            if row["operation"] in ("complete_river_hq", "pack_river_hq") and (
                    not prior or prior["hq"] != row["hq"]):
                raise ValueError("Choose this river's currently assigned HQ.")
            if row["operation"] == "complete_river_hq" and (
                    prior["operation"] != "start_river_hq" or row["window"][0] <= prior["window"][0]):
                raise ValueError("A River Engineer HQ takes a full turn to emplace.")
            rivers[river] = authority, None if row["operation"] == "pack_river_hq" else row
            continue
        if row["operation"] == "release_engineer_support":
            previous = orders.pop(row["support_id"], None)
            if not previous or row["side"] != previous["side"] or row["site"] != previous["site"]:
                raise ValueError("Release must match an active friendly engineer assignment.")
        elif row["operation"] in SUPPORT_OPERATIONS:
            engineers = {member["unit_id"] for member in row["engineers"]}
            for prior in orders.values():
                if ((prior["operation"] == "support_beach_supply" and prior["window"][:2] != row["window"][:2])
                        or (prior["operation"] == MUD_AIRBASE_SUPPORT and prior["window"][0] != row["window"][0])):
                    continue
                if engineers.intersection(member["unit_id"] for member in prior["engineers"]):
                    raise ValueError("An engineer cannot have overlapping assignments.")
                if (prior["operation"] == row["operation"] and prior["side"] == row["side"] and
                        frozenset(tuple(site) for site in (prior["site"], prior.get("end", prior["site"])))
                        == frozenset(tuple(site) for site in (row["site"], row.get("end", row["site"])))):
                    raise ValueError("Release the earlier assignment before assigning this site again.")
            orders[entry["action_id"]] = row


def river_hq_records(entries):
    states = {}
    for entry in entries:
        if entry["kind"] != "engineering_work" or (row := entry["payload"])["operation"] not in RIVER_HQ_OPERATIONS:
            continue
        key = row["river"].casefold()
        if row["operation"] == "review_river_hq":
            states[key] = row, None
        elif key in states:
            states[key] = states[key][0], None if row["operation"] == "pack_river_hq" else row
    return states
