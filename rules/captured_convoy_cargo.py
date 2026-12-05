"""Provisional allocation of embarked cargo after a port capture."""

from fractions import Fraction

from rules.foundations import to_fraction
from rules.naval_cargo import barge_load, barge_shipment, convoy_load
from rules.naval_task_groups import ship_fuel, surface_group_type, with_ship_fuel
from rules.resources import freight_sp


def allocate_captured_convoy_cargo(manifest, capacity):
    """Retain indivisible loads first, then recover as much freight as can sail."""
    if capacity < 0:
        raise ValueError("Review the convoy's surviving NSP capacity.")
    remaining, captured = {}, {}
    order = {"unit": 0, "srp": 0, "base_stores": 0, "stock": 1, "fuel": 2}
    if not isinstance(manifest, dict) or any(
            not isinstance(ref, str) or not ref or not isinstance(item, dict)
            or item.get("kind") not in order or item.get("landing_barge") or item.get("tender")
            for ref, item in manifest.items()):
        raise ValueError("Review the convoy's ordinary NSP cargo separately from tenders and landing barges.")
    free = Fraction(capacity)
    for ref, item in sorted(manifest.items(), key=lambda pair: order[pair[1]["kind"]]):
        load, _ = convoy_load(item)
        if load <= free:
            remaining[ref] = dict(item)
            free -= load
        elif item["kind"] == "stock":
            lp, gsp = item["lp_thirds"], to_fraction(item["gsp"])
            whole = min(lp // 3, int(free // 5))
            thirds = 3 * whole + min(lp - 3 * whole, int((free - 5 * whole) // 2))
            carried_gsp = min(gsp, 4 * (free - freight_sp(thirds, 0)))
            if thirds or carried_gsp:
                remaining[ref] = {**item, "lp_thirds": thirds, "gsp": str(carried_gsp)}
                free -= freight_sp(thirds, carried_gsp)
            captured[ref] = {**item, "lp_thirds": lp - thirds, "gsp": str(gsp - carried_gsp)}
        elif item["kind"] == "fuel":
            fuel = to_fraction(item["fuel_points"])
            carried = min(fuel, 30 * free)
            if carried:
                remaining[ref] = {**item, "fuel_points": str(carried)}
                free -= carried / 30
            captured[ref] = {**item, "fuel_points": str(fuel - carried)}
        else:
            captured[ref] = dict(item)
    return remaining, captured


def dedicated_tanker_load(group, ships):
    """Match the tanker counter to its intact fuel consignment before rolling or replaying capture."""
    manifest = group.get("cargo", {})
    loaded = [ship for ship in ships if ship["unit"].get("tanker_fuel")]
    if not loaded:
        return None
    if len(loaded) != 1 or manifest or {ship["unit"]["unit_id"] for ship in ships} != set(group["members"]):
        raise ValueError("Review the dedicated tanker and its single consignment with the entire docked manifest.")
    ship = loaded[0]
    uid = ship["unit"]["unit_id"]
    load = ship["unit"]["tanker_fuel"]
    if not isinstance(load, dict):
        raise ValueError("Review the type ST tanker's dedicated fuel load.")
    ref, fuel = load.get("cargo_id"), load.get("cargo")
    if (ship["code"] != "ST" or not ship.get("escape_group") or not isinstance(ref, str) or not ref or not isinstance(fuel, dict)
            or fuel.get("tender") != uid or fuel.get("kind") != "fuel"
            or not 0 < to_fraction(fuel.get("fuel_points")) <= 15):
        raise ValueError("Review the type ST tanker's dedicated fuel load.")
    return ship, ref, fuel


def loaded_port_barge(ship):
    unit = ship["unit"]
    load = unit.get("landing_barge_cargo")
    if not load:
        return None
    if (ship["code"] != "LB" or not ship.get("escape_group") or not unit.get("naval_task_group")
            or not isinstance(load, dict) or not isinstance(ref := load.get("cargo_id"), str) or not ref):
        raise ValueError("Review the loaded landing barge and its docked manifest.")
    cargo = load.get("cargo")
    if barge_load(cargo, unit["unit_id"]) > to_fraction(ship.get("barge_lift")):
        raise ValueError("The landing barge cargo exceeds its reviewed remaining lift.")
    return ref, cargo


def route_captured_convoy_cargo(row, changes, groups, results):
    """Apply cargo dispositions to the escaping groups, port stocks and passengers."""
    passengers = row.get("cargo_passengers", {})
    changed = {change["unit_id"]: change for change in changes}
    captured = {}
    used_passengers = set()
    for gid, group in row["before_groups"].items():
        ships = [record for record in row["fleet"] if record["unit"].get("naval_task_group") == gid]
        if tanker := dedicated_tanker_load(group, ships):
            ship, ref, fuel = tanker
            uid = ship["unit"]["unit_id"]
            outcome = results[uid]["outcome"]
            if outcome == "escape":
                state = groups[ship["escape_group"]]
                groups[ship["escape_group"]] = with_ship_fuel(state, {uid: ship_fuel(group, uid)})
            elif outcome == "captured":
                changed[uid]["after"].pop("tanker_fuel")
                captured[gid] = {ref: fuel}
            continue
        manifest = group.get("cargo", {})
        if not manifest:
            continue
        transport = [record for record in ships if record["code"] == "NSP"]
        if not transport or sum(convoy_load(item)[0] for item in manifest.values()) > sum(
                record["capacity"] for record in transport):
            raise ValueError("Review the ordinary NSP cargo and lift in each affected convoy.")
        escaping = [record for record in transport if results[record["unit"]["unit_id"]]["outcome"] == "escape"]
        capacity = sum(record["capacity"] - results[record["unit"]["unit_id"]]["captured"] for record in escaping)
        remaining, losses = allocate_captured_convoy_cargo(manifest, capacity)
        if losses:
            captured[gid] = losses
        escape_group = None
        if remaining:
            escape_group = escaping[0]["escape_group"]
            fleet = [record["unit"]["unit_id"] for record in escaping]
            kind, allowance = surface_group_type([("NSP", to_fraction(record["speed"])) for record in escaping])
            state = {**groups[escape_group], "name": group["name"], "members": fleet, "kind": kind,
                     "allowance": allowance, "cargo": remaining}
            groups[escape_group] = with_ship_fuel(state, {uid: ship_fuel(group, uid) for uid in fleet})
            for record, uid in zip(escaping, fleet):
                if record["escape_group"] != escape_group:
                    del groups[record["escape_group"]]
                changed[uid]["after"]["naval_task_group"] = escape_group
        for reference, item in manifest.items():
            if item["kind"] != "unit":
                continue
            uid = item.get("unit_id")
            before = passengers.get(uid)
            if (not before or uid in used_passengers or uid in changed or before.get("hex_key") is not None
                    or before.get("unit_id") != uid or before.get("naval_cargo") != gid):
                raise ValueError("Each loaded ground counter must belong to its recorded convoy and have a live instance.")
            used_passengers.add(uid)
            after = {**before, "naval_cargo": escape_group} if reference in remaining else None
            changes.append({"unit_id": uid, "before": before, "after": after})
    for ship in row["fleet"]:
        if not (load := loaded_port_barge(ship)):
            continue
        ref, cargo = load
        unit = ship["unit"]
        uid, gid = unit["unit_id"], unit["naval_task_group"]
        original = row["before_groups"].get(gid)
        if (not original or uid not in original["members"]
                or any(member not in changed for member in original["members"])
                or ref in original.get("cargo", {})):
            raise ValueError("Review the entire docked manifest carrying the loaded landing barge.")
        outcome = results[uid]["outcome"]
        if outcome == "escape":
            escape_group = ship["escape_group"]
            groups[escape_group] = with_ship_fuel(groups[escape_group], {uid: ship_fuel(original, uid)})
        elif outcome == "captured":
            changed[uid]["after"].pop("landing_barge_cargo")
            if cargo["kind"] == "stock":
                if ref in captured.get(gid, {}):
                    raise ValueError("Each shipment can be recovered only once.")
                captured.setdefault(gid, {})[ref] = cargo
        if cargo["kind"] == "unit":
            passenger = cargo["unit_id"]
            before = passengers.get(passenger)
            if (not before or passenger in used_passengers or passenger in changed or before.get("hex_key") is not None
                    or before.get("unit_id") != passenger or before.get("naval_cargo") != barge_shipment(uid)):
                raise ValueError("Review the live ground passenger aboard the landing barge.")
            used_passengers.add(passenger)
            changes.append({"unit_id": passenger, "before": before, "after": before if outcome == "escape" else None})
    if used_passengers != passengers.keys():
        raise ValueError("Record only ground passengers belonging to the captured convoys.")
    return captured


def captured_cargo_quantities(captured):
    lp, gsp, fuel = 0, Fraction(), Fraction()
    for manifest in captured.values():
        for item in manifest.values():
            if item["kind"] == "stock":
                lp += item["lp_thirds"]
                gsp += to_fraction(item["gsp"])
            elif item["kind"] == "fuel":
                fuel += to_fraction(item["fuel_points"])
    return {"lp_thirds": lp, "gsp": str(gsp), "fuel_points": str(fuel)}
