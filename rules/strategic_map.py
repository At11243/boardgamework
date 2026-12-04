"""Source-reviewed strategic bases and ground rail movement (R16a 18.A/F)."""
from fractions import Fraction

from rules.foundations import to_fraction
from rules.rail import rail_paths, rail_points_per_mp, rail_trip_cost
from rules.rail_capacity import STRATEGIC_RAIL_MOVE, charged_networks


STRATEGIC_REVIEW = "strategic_map_review"
STRATEGIC_SWITCH = "strategic_map_switch"
STRATEGIC_EVENTS = (STRATEGIC_REVIEW, STRATEGIC_SWITCH, STRATEGIC_RAIL_MOVE)
STRATEGIC_SOURCE = {
    "file": "FB SZ Map 440 -256.png", "edition": "Maps - MBBHAB v1.7g",
}
STRATEGIC_WINDOWS = ("movement_ground_and_air",)
BASE_TYPES = ("ground", "air", "naval")


def state(entries):
    bases, corridors = {}, {}
    for entry in entries:
        if entry["kind"] != STRATEGIC_REVIEW:
            continue
        row = entry["payload"]
        if row["operation"] == "base":
            base = row["base"]
            if base["id"] in bases or any(
                    base["location"]["id"] == recorded["location"]["id"] for recorded in bases.values()):
                raise ValueError("This strategic base or corresponding campaign location was already registered.")
            bases[base["id"]] = base
        else:
            pair = tuple(sorted((row["origin"], row["destination"])))
            if not all(key in bases and "ground" in bases[key]["services"] for key in pair):
                raise ValueError("Register a ground base at both ends of the strategic rail corridor.")
            stamp = (*pair, row["gauge"])
            if stamp in corridors:
                raise ValueError("This strategic rail corridor and gauge were already reviewed.")
            corridors[stamp] = row
    return bases, corridors


def strategic_rate(printed_ma, *, rail_only=False):
    """Round the converted rail rate to nearest whole before spending MPs."""
    return (rail_points_per_mp(printed_ma, rail_only) + 2) // 5


def strategic_rail_quote(corridors, origin, destination, gauge, limit, *, allowed):
    def edges(site):
        for (a, b, recorded_gauge), row in corridors.items():
            if gauge != recorded_gauge or site not in (a, b):
                continue
            other = b if site == a else a
            if allowed(other):
                yield other, row["network"], row["high_hexes"] + 4 * row["low_hexes"]

    quote = rail_paths(origin, edges, limit, destination=destination).get(destination)
    if not quote or origin == destination:
        raise ValueError("No reviewed friendly strategic rail corridor reaches that base within the allowance.")
    return quote


def rail_spending(points, rate, rail_only, multiplier, bank=0):
    mp, next_bank = rail_trip_cost(points, rate, bank, rail_only)
    return mp * multiplier, next_bank


def rail_transfer_result(before, *, window, base, gauge, order, mode, spent, load, networks):
    location = base["location"]
    site = tuple(location["hex_key"]) if location["hex_key"] is not None else None
    after = {**before, "hex_key": site, "stack_order": order,
             "ground_movement": {"window": window, "mode": mode, "spent": str(to_fraction(spent))}}
    after.pop("strategic_display", None)
    if site is None:
        after.pop("entrained", None)
        after.pop("rail_travel", None)
        after["off_map_location"] = location
    else:
        after.pop("off_map_location", None)
        after.update(entrained=True, rail_travel={"window": window, "gauge": gauge, "bank": 0,
                                                 "networks": networks, "load_sp": str(to_fraction(load))})
    return after


def at_base(unit, base):
    location = base["location"]
    site = location["hex_key"]
    if site is not None:
        return unit["hex_key"] == tuple(site)
    return unit["hex_key"] is None and (unit.get("off_map_location") or {}).get("id") == location["id"]


def port_anchor(row):
    if row["operation"] == "base":
        base = row["base"]
        site = base["location"]["hex_key"]
        if site is not None and "naval" in base["services"]:
            return tuple(site), base["naval_exit"]
    return None


def validate_history(entries):
    bases, corridors = state(entries)
    reviewed, reviewed_corridors = set(), set()
    for entry in entries:
        if entry["kind"] == STRATEGIC_REVIEW:
            row = entry["payload"]
            if row["operation"] == "base":
                reviewed.add(row["base"]["id"])
            else:
                reviewed_corridors.add((*sorted((row["origin"], row["destination"])), row["gauge"]))
            continue
        if entry["kind"] not in (STRATEGIC_SWITCH, STRATEGIC_RAIL_MOVE):
            continue
        row = entry["payload"]
        before = row["counter_changes"][0]["before"]
        if entry["kind"] == STRATEGIC_SWITCH:
            if row["base_id"] not in reviewed or not at_base(before, bases[row["base_id"]]):
                raise ValueError("Map switching needs the counter's previously reviewed corresponding base.")
            continue
        path = row["path"]
        if not all(key in reviewed for key in path) or not at_base(before, bases[path[0]]):
            raise ValueError("Strategic rail must depart from the counter's previously reviewed base.")
        stamps = [(*sorted((a, b)), row["gauge"]) for a, b in zip(path, path[1:])]
        if any(stamp not in reviewed_corridors for stamp in stamps):
            raise ValueError("Review each rail corridor before using it.")
        legs = [corridors[stamp] for stamp in stamps]
        if (any(leg["window"][:2] > row["window"][:2] for leg in legs)
                or row["capacity_networks"] != [leg["network"] for leg in legs]
                or row["points"] != sum(leg["high_hexes"] + 4 * leg["low_hexes"] for leg in legs)):
            raise ValueError("Strategic rail distance and capacity must match the reviewed corridor.")
        expected = charged_networks(row["capacity_networks"]) if to_fraction(row["capacity_sp"]) else []
        if row["capacity_charges"] != expected:
            raise ValueError("Charge each railway network traversed by the strategic rail move.")
        after = row["counter_changes"][0]["after"]
        if not at_base(after, bases[path[-1]]):
            raise ValueError("Strategic rail must end at the reviewed receiving base.")
