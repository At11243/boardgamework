"""Ship ammunition and repair rules. R16a 5.C.2, 13.M–N, 15.X and 16.C.2."""

from fractions import Fraction
from math import ceil

from rules.engineering import facility_remaining_capacity, naval_facility_works
from rules.naval_combat import HIT_POINTS
from rules.naval_task_groups import group_station_cost, naval_segment, ship_departure_fuel, ship_fuel, with_ship_fuel
from rules.opening_setup import NAVAL_BASING_SIZES
from rules.port_capture import port_capture, port_repair_ceiling


MAGAZINE_CHARGES = 4
CAPITAL_SHIPS = {"CV", "CVL", "CVLS", "BBV", "BB", "BC"}
MAJOR_COMBATANTS = {"CVE", "CVES", "CVF", "CVS", "BD", "CAV", "CA", "CL", "CLA", "CLM", "CLV", "CD", "AC", "AMC", "AMCA"}
SERVICE_KINDS = ("rearm", "rearm_aa", "seaworthy", "dockyard", "fuel_damage", "emergency_dockyard")
GAME_TURN_SERVICE = {"dockyard", "fuel_damage", "emergency_dockyard"}
DOCKYARD_INITIAL = "initial_administration"
MAJOR_DOCKYARD_OWNERS = ("Germany", "Italy", "Japan", "France", "United Kingdom", "Soviet Union", "United States")
DOCKYARD_CAPACITY_WORK = {"dockyard", "fuel_damage", "emergency_dockyard"}
SERVICE_FACILITIES = ("None", "Magazine", "Naval base", "Naval dockyard", "Shipyard", "Shipbuilding centre")
REPAIR_FACILITIES = {"Naval dockyard", "Shipyard", "Shipbuilding centre"}
REARM_FACILITIES = {"Magazine", "Naval base", "Naval dockyard"}
LARGE_PORTS = {"Great Port", "Large Port"}
EMERGENCY_SUPPORT = {"AD", "ST", "DAV", "ASR", "ASO"}
FUEL_TRANSFER_LIMITS = {"Great Port": (300, 600), "Large Port": (200, 400), "General Port": (50, 200)}
EXTENDED_SUPPLY_SHIPS = CAPITAL_SHIPS | MAJOR_COMBATANTS | {"AMM", "MN", "DD", "DE", "DAV", "DMS", "DEF", "APD"}


def fuel_damage_duration(zones, roll):
    """R16a 15.X.4.b.iii. Round the exact half-turn up at the midpoint."""
    return (zones * roll + 1) // 2


def refuel_duration(group):
    return group.get("depleted_refuel_segments", 1)


def require_full_departure_ammunition(ships):
    if any(ship.get(field) for ship in ships
           for field in ("naval_ammo_spent", "naval_ngs_spent", "naval_torpedo_spent", "naval_asw_spent", "naval_aa_spent")):
        raise ValueError("Rearm the task group before confirming a Full Supply departure.")


def prepare_cruising_leg(group, segment, *, full_supply=False, extended_codes=None, long_sea_time=False):
    """R16a 9.D.4 and 15.X.3. Credit longer range once per sortie."""
    result = dict(group)
    if group["port"]:
        if segment < group.get("recovery_until", 0):
            raise ValueError("This extended patrol needs two full naval segments in port before sailing again.")
        result.pop("recovery_until", None)
        if full_supply:
            if group["fuel"] <= 0:
                raise ValueError("A full-supply departure requires a reviewed full tank.")
            result["departure_fuel"] = group["fuel"]
            if group.get("ship_fuel_surplus"):
                result["ship_departure_fuel"] = {uid: int(ship_fuel(group, uid)) for uid in group["members"]
                                                if int(ship_fuel(group, uid)) != group["fuel"]}
        result["at_sea_since"] = segment
        if long_sea_time:
            result["long_sea_time"] = True
    elif full_supply:
        raise ValueError("Review full supply when the group initially leaves port.")
    elif long_sea_time:
        raise ValueError("Confirm the optional eight-segment sea-time rule on departure.")
    if extended_codes is not None:
        idle = 0 if group["port"] else max(0, segment - group["segment"] - 1) * group_station_cost(group)
        if (group.get("extended_supply") or not result.get("departure_fuel") or group["fuel"] <= idle
                or group["segment"] == segment or group["allowance"] not in (14, 21)
                or "Convoy" in group["kind"] or not isinstance(extended_codes, list)
                or len(extended_codes) != len(group["members"])
                or any(not isinstance(code, str) or code not in EXTENDED_SUPPLY_SHIPS for code in extended_codes)):
            raise ValueError("Extended Supply needs an eligible group that left port at Full Supply and a fresh naval segment.")
        result["extended_supply"] = True
        # Sailing spends whole SMA points. A remaining half-point buys no extra zone.
        if result.get("ship_departure_fuel"):
            result = with_ship_fuel(result, {uid: ship_fuel(result, uid) + ship_departure_fuel(result, uid) // 2
                                             for uid in result["members"]})
        else:
            result["fuel"] += result["departure_fuel"] // 2
    return result


def port_fuel_limit(port_type, codes, facility, *, from_stock=False, restriction=None):
    """Ordinary supplied surface groups under R16a 15.X.6–7 and C16 p23."""
    if not (port_type in FUEL_TRANSFER_LIMITS or from_stock and port_type == "Small Port") or facility not in SERVICE_FACILITIES:
        raise ValueError("Use a verified, supplied Great, Large, or General port.")
    naval_base = facility in ("Naval base", "Naval dockyard")
    if not codes or any(not isinstance(code, str) or not code for code in codes):
        raise ValueError("Review the manifest's ship types before refueling.")
    if {"NSP", "LC", "LB", "SL", "SSF"}.intersection(codes):
        raise ValueError("Transport and submarine refueling uses separate eligibility and timing.")
    if port_type == "Small Port":
        if naval_base and not restriction:
            return 100
        if (facility == "Magazine" or from_stock and naval_base) and set(codes) <= {"DD", "DE", "DMS", "DEF", "APD"}:
            return 20
        raise ValueError("Use a Small Port with a magazine for escorts or a Naval Base or Dockyard.")
    if port_type == "General Port" and not naval_base and CAPITAL_SHIPS.intersection(codes):
        raise ValueError("A capital ship needs a Great or Large port, or a Naval Base or Dockyard.")
    effective = restriction.get("grace_port") if restriction else None
    if effective == "Small Port":
        if facility != "Magazine" or not set(codes) <= {"DD", "DE", "DMS", "DEF", "APD"}:
            raise ValueError("The Small Port grace allowance requires a magazine and eligible escorts. Delivered FP can be booked separately.")
        return 20
    return FUEL_TRANSFER_LIMITS[effective or port_type][int(naval_base and not restriction)]


def emergency_damage(ship_code, protection, hits):
    return ship_code in CAPITAL_SHIPS | MAJOR_COMBATANTS and 0 < hits == HIT_POINTS[protection - 1] - 1


def needs_emergency_service(unit, ship_code, protection):
    hits = unit.get("naval_hits", 0)
    return bool(unit.get("naval_emergency_required") or (
        emergency_damage(ship_code, protection, hits) and unit.get("naval_seaworthy_hits") != hits))


def service_port_allowed(kind, ship_code, port_type, facility, support=None):
    if kind == "emergency_dockyard":
        return facility == "Naval dockyard"
    if kind == "seaworthy":
        return port_type in LARGE_PORTS | {"General Port"} or facility != "None" or support is not None
    if kind == "fuel_damage":
        return facility in {"Naval dockyard", "Shipyard"}
    if kind == "dockyard":
        return facility in REPAIR_FACILITIES
    if kind in ("rearm", "rearm_aa"):
        if kind == "rearm" and facility not in REARM_FACILITIES:
            return False
        if facility in ("Naval base", "Naval dockyard"):
            return ship_code != "SL"
        if port_type in LARGE_PORTS:
            return True
        if port_type == "General Port":
            return ship_code not in CAPITAL_SHIPS | {"SL"}
        return port_type == "Small Port" and ship_code in {"DD", "DE", "DAV", "DMS", "DEF", "TBF"}
    return False


def service_ready(kind, start, roll=None, hits=0, arrived_now=False, *, fuel_damage=0, recovery_until=0):
    if kind == "emergency_dockyard":
        return start[0] + 1
    if kind == "dockyard":
        # Work can first be completed in a naval window after the elapsed time.
        return start[0] + roll + ceil(hits)
    if kind == "fuel_damage":
        return start[0] + fuel_damage
    return max(naval_segment(start) + 1 + arrived_now, recovery_until)


def service_mature(work, window):
    if work["kind"] == "emergency_dockyard" and window[2] != DOCKYARD_INITIAL:
        return False
    return (window[0] if work["kind"] in GAME_TURN_SERVICE else naval_segment(window)) >= work["ready"]


def dockyard_repair_hits(unit):
    hits = unit.get("naval_hits", 0)
    temporary = unit.get("naval_emergency_repair")
    return 2 * (temporary["original_hits"] + hits) if temporary else hits


def emergency_capability(unit):
    return Fraction(9, 10) if unit.get("naval_emergency_repair") else Fraction(1)


def emergency_return_due(unit, game_turn):
    temporary = unit.get("naval_emergency_repair")
    return bool(temporary and game_turn >= temporary["return_by"])


def dockyard_capacity_check(entries, row):
    """R16a 16.C.2.c.ii, printed pp135–136. One 12-turn interval per owning power."""
    operation = row["operation"]
    work = row["counter_changes"][0]["before"].get("naval_port_work") or {}
    job = work.get("kind") if operation == "complete" else operation
    if job not in DOCKYARD_CAPACITY_WORK or operation == "complete" and job == "emergency_dockyard":
        return
    turn = row["window"][0]
    site, facility = tuple(row["site"]), row.get("facility")
    state = naval_facility_works(entries).get((site, facility))
    capture = port_capture(entries, site) if row.get("side") else None
    if operation != "complete" and (state or capture and row["side"] == capture[1]):
        if state:
            repair, _ = facility_remaining_capacity(state, turn)
        else:
            repair = {"Shipbuilding centre": 24, "Naval base": 12, "Naval dockyard": 6, "Magazine": 0}.get(facility)
            if repair is None:
                raise ValueError("Review the captured shipyard's printed repair capacity before assigning work.")
        if capture and capture[1] == row.get("side"):
            repair = port_repair_ceiling(entries, site, row["side"], turn, repair)
        active = {}
        for entry in entries:
            if entry["kind"] != "naval_port_service":
                continue
            previous = entry["payload"]
            if tuple(previous["site"]) != site or previous.get("facility") != facility:
                continue
            snapshot = previous["counter_changes"][0]
            uid = snapshot["before"]["unit_id"]
            if previous["operation"] in DOCKYARD_CAPACITY_WORK:
                active[uid] = NAVAL_BASING_SIZES.get(previous["ship_code"], 0)
            elif previous["operation"] == "complete":
                active.pop(uid, None)
        repair -= sum(active.values())
        needed = NAVAL_BASING_SIZES.get(row.get("ship_code"))
        if needed is None:
            raise ValueError("Review the vessel's C16 p10 SP size to use this facility's available repair capacity.")
        if needed > repair:
            raise ValueError(f"This facility has {repair} repair SP available for a {needed} SP vessel.")
    for entry in entries:
        if entry["kind"] != "naval_port_service":
            continue
        prior = entry["payload"]
        prior_operation = prior["operation"]
        prior_work = prior["counter_changes"][0]["before"].get("naval_port_work") or {}
        prior_job = prior_work.get("kind") if prior_operation == "complete" else prior_operation
        if prior_job not in DOCKYARD_CAPACITY_WORK or prior_operation == "complete" and prior_job == "emergency_dockyard":
            continue
        prior_turn = prior["window"][0]
        if (turn == prior_turn and row["site"] == prior["site"]
                and "emergency_dockyard" in (operation, prior_operation)):
            raise ValueError("Emergency repairs use the port's entire repair and new-build capacity this Game Turn.")
        if (operation == prior_operation == "emergency_dockyard" and row["major_owner"] == prior["major_owner"]
                and 0 <= turn - prior_turn < 12):
            raise ValueError("This major power has used its emergency dockyard repair within the last six months.")


def emergency_support_committed(units, members):
    return any(unit.get("naval_port_work", {}).get("support", {}).get("unit_id") in members
               for unit in units)


def complete_service(unit):
    after = dict(unit)
    work = after.pop("naval_port_work")
    if work["kind"] == "rearm":
        after.pop("naval_ammo_spent", None)
        after.pop("naval_ngs_spent", None)
        after.pop("naval_torpedo_spent", None)
        after.pop("naval_asw_spent", None)
        after.pop("naval_aa_spent", None)
    elif work["kind"] == "rearm_aa":
        after.pop("naval_aa_spent", None)
    elif work["kind"] == "seaworthy":
        after.pop("naval_emergency_required", None)
        after["naval_seaworthy_hits"] = unit["naval_hits"]
    elif work["kind"] == "fuel_damage":
        after.pop("naval_fuel_repair_turns")
    elif work["kind"] in ("dockyard", "emergency_dockyard"):
        after.pop("naval_hits", None)
        after.pop("naval_emergency_required", None)
        after.pop("naval_seaworthy_hits", None)
        if work["kind"] == "emergency_dockyard":
            after["naval_emergency_repair"] = {"original_hits": unit["naval_hits"], "return_by": work["ready"] + 3}
        else:
            after.pop("naval_emergency_repair", None)
    return after


def ordnance_ships(ratings, previous=None):
    if previous is None:
        return [[uid for uid, ship in manifest.items() if ship["ammo"] < MAGAZINE_CHARGES] for manifest in ratings]
    return [[uid for uid in armed if uid in manifest] for armed, manifest in zip(previous, ratings)]


def transit_counter_result(unit, ship, hits=0, expend=False):
    after = dict(unit)
    if hits:
        total = unit.get("naval_hits", 0) + hits
        if total >= HIT_POINTS[ship["protection"] - 1]:
            return None
        after["naval_hits"] = total
        if emergency_damage(ship["code"], ship["protection"], total):
            after["naval_emergency_required"] = True
    if expend:
        after["naval_ammo_spent"] = unit.get("naval_ammo_spent", 0) + 1
    return after
