"""Combat Gunnery Support under R16a 13.P.1.b and 13.Q, pp93–95."""
from collections import deque
from fractions import Fraction

from rules.foundations import to_fraction
from rules.naval_combat import (critical_hits, gunnery_critical_required, gunnery_result,
                                maneuver_efficiencies, naval_success, sea_gunnery_factors, surface_gunnery_drms, surface_salvo)
from rules.naval_task_groups import cruising_allowance, naval_segment, sea_time_available, ship_fuel, with_ship_fuel

GUNFIRE_WINDOW = "movement_naval_segments"
BOMBARDMENT_TARGETS = ("rail", "port", "coastal_battery", "naval_facility", "airbase", "ship_in_port")


def support_factors(gunnery, spotted_gunnery, sea=None):
    total, spotted = to_fraction(gunnery), to_fraction(spotted_gunnery)
    if not 0 <= spotted <= total or total <= 0:
        raise ValueError("Enter positive in-range gunnery and its floatplane-spotted portion.")
    adjusted = sea_gunnery_factors(total, sea)
    if not adjusted:
        raise ValueError("No in-range gunnery remains after applying the sea condition.")
    return adjusted, adjusted * Fraction(spotted, total)


def support_strength(gunnery, spotted_gunnery, sea=None):
    total, spotted = support_factors(gunnery, spotted_gunnery, sea)
    return Fraction(total - spotted, 8) + Fraction(spotted, 6)


def bombardment_hits(target, strength):
    """R16a 13.Q.4.a.iii. Ten points break a railway or four cause a port hit."""
    points = to_fraction(strength)
    if target == "rail":
        return int(points >= 10)
    if target in ("port", "coastal_battery", "naval_facility", "airbase", "ship_in_port"):
        return points // 4
    raise ValueError("Choose a supported bombardment target.")


def recorded_bombardments(row):
    """Read allocated attacks and the older one-target history format."""
    if "bombardments" in row:
        return row["bombardments"]
    return tuple({"target": target, "site": row["site"], "hits": row[f"{target}_bombardment"],
                  **({"battery_id": row["battery_id"]} if target == "coastal_battery" else {})}
                 for target in BOMBARDMENT_TARGETS if f"{target}_bombardment" in row)


def gunfire_targets(row):
    attacks = recorded_bombardments(row)
    return {tuple(attack["site"]) for attack in attacks} if attacks else {tuple(row["site"])}


def allocate_bombardment(orders, strength, *, site_key=tuple, replay=False, spotted_gunnery=0):
    """Allocate one firing position's strength under R16a 13.Q.4.a.ii–iii."""
    if not isinstance(orders, list) or not orders:
        raise ValueError("Add at least one bombardment target.")
    result, used = [], set()
    total = Fraction()
    ships = Fraction()
    for order in orders:
        if not isinstance(order, dict) or (target := order.get("target")) not in BOMBARDMENT_TARGETS:
            raise ValueError("Choose a supported bombardment target.")
        raw_site = order.get("site")
        if (not isinstance(raw_site, (list, tuple)) or len(raw_site) != 4
                or any(not isinstance(part, str) for part in raw_site[:2])
                or any(type(part) is not int for part in raw_site[2:])):
            raise ValueError("Choose a mapped hex for each bombardment target.")
        site = site_key(raw_site)
        battery = order.get("battery_id")
        facility = order.get("facility")
        if (target == "coastal_battery" and (not isinstance(battery, str) or not battery)
                or target != "coastal_battery" and battery is not None):
            raise ValueError("Identify the battery only for a coastal battery attack.")
        if (target == "naval_facility" and (not isinstance(facility, str) or not facility)
                or target != "naval_facility" and facility is not None):
            raise ValueError("Identify the separate naval facility only for a facility attack.")
        ship = order.get("ship_id")
        if (target == "ship_in_port" and (not isinstance(ship, str) or not ship)
                or target != "ship_in_port" and ship is not None):
            raise ValueError("Identify the ship selected for bombardment in port.")
        key = target, site, battery, facility, ship
        if key in used:
            raise ValueError("Combine points assigned to the same bombardment target.")
        used.add(key)
        points = to_fraction(order.get("points"))
        if points <= 0:
            raise ValueError("Assign positive bombardment points to each target.")
        total += points
        if ship is not None:
            ships += points
        hits = bombardment_hits(target, points)
        if replay and (type(order.get("hits")) is not int or order["hits"] != hits):
            raise ValueError("Bombardment hits must match the points allocated to each target.")
        result.append({**order, "site": list(site), "points": str(points), "hits": hits})
    if total > to_fraction(strength):
        raise ValueError("The allocations exceed the group's available bombardment strength.")
    spotted = to_fraction(spotted_gunnery)
    ship_points_from_spotted_guns = max(Fraction(), ships - (to_fraction(strength) - spotted / 6))
    if total + ship_points_from_spotted_guns / 3 > to_fraction(strength):
        raise ValueError("Apply the floatplane strength bonus only to shore installations. Ship targets use gunnery divided by eight.")
    return result


def bombard_ship(attempts, protection, context, roll):
    """Resolve allocated attacks on a ship in port under R16a 13.Q.4.a.iii.1."""
    chart = surface_gunnery_drms(context["year"], context["sea"], context,
                                soviet_famine=context.get("soviet_famine", False))
    if type(context.get("floatplane")) is not bool:
        raise ValueError("Review whether a Code F warship supplied floatplane spotting.")
    modifier = sum(chart.values()) + int(context["floatplane"])
    shots = []
    for _ in range(attempts):
        die = roll("Bombard ship in port")
        adjusted = die["value"] + modifier
        result = naval_success(die["value"], modifier)
        hits = (2 if adjusted >= 10 else 1) if result == "S" else 0
        critical = roll("Ship bombardment critical") if hits and die["value"] == 10 else None
        extra = critical_hits(critical["value"], 0, protection) if critical else 0
        shots.append({"roll": die, "modifier": modifier, "result": result, "hits": hits,
                      "critical": critical, "critical_hits": extra})
    return shots


def ship_bombardment_strength(orders, available, code_f, firing_group, *, sea=None):
    if (not isinstance(code_f, list) or any(uid not in firing_group for uid in code_f)
            or len(code_f) != len(set(code_f))):
        raise ValueError("Review which warships in the firing group carry Code F.")
    if len(code_f) >= 3:
        eligible = available
    else:
        eligible = {uid: factor for uid, factor in available.items() if uid in code_f}
    points = sum(to_fraction(attack["points"]) for attack in orders if attack["target"] == "ship_in_port")
    if points and (not eligible or points * 8 > sea_gunnery_factors(sum(to_fraction(value) for value in eligible.values()), sea)):
        raise ValueError("Only Code F warships may fire on ships in port unless the group contains at least three.")


def bombardment_base_route(origin, destination, edges):
    """Find the shortest reviewed open route, counting the target's zone."""
    destination = destination.upper()
    routes = deque([[origin.upper()]])
    visited = {origin.upper()}
    while routes:
        route = routes.popleft()
        zone = route[-1]
        if zone == destination:
            return route
        if len(route) == 6:
            continue
        neighbors = {other for edge, allowed in edges.items() if allowed and zone in edge for other in edge - {zone}}
        for neighbor in sorted(neighbors - visited):
            routes.append([*route, neighbor])
            visited.add(neighbor)
    return None


def return_port_fire(source, target, profile, context, roll, *, sea=None):
    """Roll for the right to reply, then apply ordinary surface gunnery."""
    salvo = surface_salvo(source, target, context["range"], profile, sea=sea)
    if salvo is None:
        raise ValueError("Choose a return-fire target in reach of the responding ship's guns.")
    nem = maneuver_efficiencies(context["year"], [context["navy"], None],
                                soviet_famine=context.get("soviet_famine", False))[0]
    if nem is None:
        raise ValueError("Review the targeted ship's naval efficiency.")
    clearance = roll("Ship in port return-fire permission")
    result = naval_success(clearance["value"], nem)
    response = {"clearance": clearance, "nem": nem, "permission": result, "hits": 0,
                "critical_hits": 0, "salvo": salvo}
    if result == "S":
        chart = surface_gunnery_drms(context["year"], context["sea"], context,
                                    soviet_famine=context.get("soviet_famine", False))
        modifier = sum(chart.values())
        die = roll("Ship in port return gunnery")
        outcome, hits = gunnery_result(salvo["net"], target["protection"], die["value"], modifier)
        critical = (roll("Ship in port return critical") if
                    gunnery_critical_required(outcome, hits, target["protection"], source["code"], target["code"]) else None)
        extra = critical_hits(critical["value"], 0, target["protection"]) if critical else 0
        response.update(roll=die, result=outcome, modifier=modifier, hits=hits, critical=critical, critical_hits=extra)
    return response


def bombardment_survivors(group, sunk):
    members = [uid for uid in group["members"] if uid not in sunk]
    if members and members != group["members"]:
        return with_ship_fuel({**group, "members": members}, {uid: ship_fuel(group, uid) for uid in members})
    if not members:
        result = {**group, "members": []}
        result.pop("ship_fuel_surplus", None)
        return result
    return group


def support_position(group, window, *, bombardment=False):
    if window[2] != GUNFIRE_WINDOW:
        raise ValueError("Prepare gunnery support in the naval segment before ground combat.")
    if group["port"]:
        raise ValueError("Move the task group to its firing position at sea before recording gunfire.")
    if not bombardment and not any(kind in group["kind"] for kind in ("Task Force", "Battle Group")):
        raise ValueError("Combat gunnery requires a Naval Task Force or Carrier Battle Group at sea.")
    segment = naval_segment(window)
    cost = 7 if group["kind"].startswith("Fast ") else 5
    if group["fuel"] < cost or not sea_time_available(group, segment) or group.get("held_segment") == segment:
        raise ValueError("The group needs fuel and time at sea left to take up its support position.")
    spent = cost + (group["spent"] if group["segment"] == segment else 0)
    if spent > cruising_allowance(group):
        raise ValueError("The group has too few SMPs to take up its support position.")
    return {**group, "segment": segment, "spent": spent, "fuel": group["fuel"] - cost}
