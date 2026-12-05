"""Source-reviewed strategic bases and ground rail movement (R16a 18.A/F)."""
from fractions import Fraction

from rules.dice import validate_roll
from rules.foundations import to_fraction
from rules.naval_combat import HIT_POINTS, SURFACE_SHIPS, critical_hits
from rules.naval_service import CAPITAL_SHIPS, MAJOR_COMBATANTS, transit_counter_result
from rules.naval_task_groups import sailing_loss_survivors
from rules.rail import rail_paths, rail_points_per_mp, rail_trip_cost
from rules.rail_capacity import STRATEGIC_RAIL_MOVE, charged_networks
from rules.sides import nationality_key


STRATEGIC_REVIEW = "strategic_map_review"
STRATEGIC_SWITCH = "strategic_map_switch"
STRATEGIC_EVENTS = (STRATEGIC_REVIEW, STRATEGIC_SWITCH, STRATEGIC_RAIL_MOVE)
STRATEGIC_SOURCE = {
    "file": "FB SZ Map 440 -256.png", "edition": "Maps - MBBHAB v1.7g",
}
STRATEGIC_WINDOWS = ("movement_ground_and_air",)
BASE_TYPES = ("ground", "air", "naval")
APPROACH_HULLS = SURFACE_SHIPS | CAPITAL_SHIPS | MAJOR_COMBATANTS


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
        elif row["operation"] == "approach":
            base = bases.get(row["base_id"])
            if not base or base.get("navigation_hazard") or not port_anchor({"operation": "base", "base": base}):
                raise ValueError("Review an approach hazard once at a registered tactical naval port.")
            bases[base["id"]] = {**base, "navigation_hazard": True}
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


def omsk_base(base):
    return (base["location"]["hex_key"] is None and "ground" in base["services"] and base["owner"] == "allied"
            and nationality_key(base["location"]["name"]) in ("omsk", "omsk engine factory"))


def validate_omsk_engine_link(entries, site, evidence):
    """R16a 4.F.1, printed p23 / PDF p25. The Omsk link uses high-capacity rail throughout."""
    bases, corridors = state(entries)
    path = evidence["bases"]
    if (any(base not in bases or "ground" not in bases[base]["services"] for base in path)
            or bases[path[0]]["location"]["hex_key"] != site or not omsk_base(bases[path[-1]])
            or bases[path[-1]]["location"]["id"] != evidence["location"]):
        raise ValueError("Link the aircraft factory to the previously reviewed Soviet Omsk engine base.")
    for a, b in zip(path, path[1:]):
        segment = corridors.get((*sorted((a, b)), evidence["gauge"]))
        if not segment or segment["low_hexes"]:
            raise ValueError("Every reviewed leg to Omsk must be high-capacity railway on the recorded gauge.")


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


def docked_switch_survivors(group, ship, site):
    """Remove a single unnotified switch loss from its docked group under 18.A.5."""
    if (not isinstance(group, dict) or group.get("port") is not True
            or group.get("site") != list(site) or not isinstance(group.get("members"), list)
            or ship not in group["members"] or group.get("refueling")):
        raise ValueError("An unnotified switch needs a docked task group clear of refueling.")
    return sailing_loss_survivors(group, {ship})


def port_approach_result(group, arrivals, checks, *, unreviewed=None):
    """Resolve recorded strategic port-entry dice under R16a 18.F.5, printed p171 / PDF p173."""
    manual = [] if unreviewed is None else unreviewed
    if (not isinstance(checks, dict) or not checks or not isinstance(manual, list)
            or any(not isinstance(uid, str) for uid in manual)
            or len(set(manual)) != len(manual) or set(manual) & checks.keys()
            or set(manual) | checks.keys() != set(group["members"])):
        raise ValueError("Roll for each supported ship and record any remaining ships for approach review.")
    if not group["port"] or group["members"] != [change["unit_id"] for change in arrivals]:
        raise ValueError("Navigation checks must match the group arriving in port.")
    damaged, losses = [], set()
    for change in arrivals:
        uid = change["unit_id"]
        if uid in manual:
            damaged.append(change)
            continue
        check = checks[uid]
        if not isinstance(check, dict) or check.get("code") not in APPROACH_HULLS | {"NSP"}:
            raise ValueError("Review the entering surface warship's printed type and protection.")
        shipping = check["code"] == "NSP"
        capacity = check.get("capacity")
        protection = 1 if shipping else check.get("protection")
        if shipping and (type(capacity) is not int or capacity <= change["after"].get("nsp_losses", 0)):
            raise ValueError("Record the printed capacity of each NSP entering the strategic port approach.")
        if not shipping and (type(protection) is not int or not 1 <= protection <= len(HIT_POINTS)):
            raise ValueError("Review the entering surface warship's printed protection.")
        roll = validate_roll(check.get("approach"))
        effect = check.get("effect")
        if roll["roll_type"] != "percentile" or (effect is not None) != (roll["value"] >= 98):
            raise ValueError("Strategic port navigation uses a percentile roll and a D10 on 98–100.")
        hits = 0
        if effect is not None:
            effect = validate_roll(effect)
            if effect["roll_type"] != "1D10":
                raise ValueError("Use one D10 for strategic port navigation damage.")
            hits = critical_hits(effect["value"], 0, protection) if roll["value"] == 100 else effect["value"] // 5
        ship = change["after"]
        if shipping:
            prior = ship.get("nsp_losses", 0)
            sunk = effect is not None and roll["value"] == 100 and effect["value"] == 10
            if sunk or prior + hits >= capacity:
                ship = None
            elif hits:
                ship = {**ship, "nsp_losses": prior + hits}
        else:
            ship = transit_counter_result(ship, check, hits)
        damaged.append({**change, "after": ship})
        if ship is None:
            losses.add(uid)
    return (sailing_loss_survivors(group, losses) if losses else group), damaged


def port_approach_shipping_losses(checks, changes):
    capacity, lost = 0, 0
    for change in changes:
        check = checks.get(change["unit_id"], {})
        if check.get("code") != "NSP":
            continue
        prior = change["before"].get("nsp_losses", 0)
        after = change["after"]
        remaining = check["capacity"] - prior
        capacity += remaining
        lost += remaining if after is None else after.get("nsp_losses", 0) - prior
    return capacity, lost


def validate_history(entries):
    bases, corridors = state(entries)
    reviewed, reviewed_corridors = set(), set()
    for entry in entries:
        if entry["kind"] == STRATEGIC_REVIEW:
            row = entry["payload"]
            if row["operation"] == "base":
                reviewed.add(row["base"]["id"])
            elif row["operation"] == "rail":
                reviewed_corridors.add((*sorted((row["origin"], row["destination"])), row["gauge"]))
            continue
        if entry["kind"] not in (STRATEGIC_SWITCH, STRATEGIC_RAIL_MOVE):
            continue
        row = entry["payload"]
        before = row["counter_changes"][0]["before"]
        if entry["kind"] == STRATEGIC_SWITCH:
            if row["base_id"] not in reviewed or not at_base(before, bases[row["base_id"]]):
                raise ValueError("Map switching needs the counter's previously reviewed corresponding base.")
            if "naval_group_loss" in row and "naval" not in bases[row["base_id"]]["services"]:
                raise ValueError("A docked switch loss requires a reviewed strategic naval base.")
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
