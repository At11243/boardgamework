"""Surface task-group formation and cruising movement under R16a 9.A–E."""

from rules.foundations import ceil_whole, to_fraction


TASK_GROUP_WINDOWS = ("movement_naval_segments", "pursuit_movement")
CONVOY_CODES = {"SL", "NSP", "LC", "LB"}
ESCORT_GROUP = "Escort/Support Group"
ESCORT_GROUP_SHIPS = {"DD", "DE", "DAV", "DMS"}
ESCORT_GROUP_FIELDS = ("gunnery", "antiaircraft", "torpedo", "protection", "radar", "hfdf", "fuel_multiplier")


def escort_group_formation(group_id, name, reviews):
    """R16a 9.A.4.d, printed p61 / PDF p63, for individually rated escorts."""
    codes = [ship["code"] for ship in reviews.values()]
    if (sum(code in ESCORT_GROUP_SHIPS for code in codes) != 12 or codes.count("CVE") > 1
            or any(code not in ESCORT_GROUP_SHIPS | {"CVE"} for code in codes)):
        raise ValueError("An Escort/Support Group needs 12 individual escort ships and may add one CVE.")
    if any(value is not None and to_fraction(value) < 0 for ship in reviews.values()
           for field in ESCORT_GROUP_FIELDS if (value := ship.get(field)) is not None):
        raise ValueError("Escort ratings must be nonnegative or left unknown.")
    return {group_id: {"name": name, "ships": reviews}}


def active_escort_groups(group):
    members = set(group["members"])
    return {key: {**entry, "ships": {uid: ship for uid, ship in entry["ships"].items() if uid in members}}
            for key, entry in group.get("escort_groups", {}).items() if members & entry["ships"].keys()}


def escort_firing_rosters(group):
    return {key: escorts for key, entry in active_escort_groups(group).items()
            if (escorts := sorted(uid for uid, ship in entry["ships"].items() if ship["code"] != "CVE"))}


def escort_group_ratings(entry):
    ships = entry["ships"]
    escorts = [ship for ship in ships.values() if ship["code"] != "CVE"]
    carrier = next((ship for ship in ships.values() if ship["code"] == "CVE"), None)
    result = {}
    for field in ESCORT_GROUP_FIELDS:
        values = [ship.get(field) for ship in escorts]
        if field == "fuel_multiplier":
            if carrier is not None:
                values.append(carrier.get(field))
            amount = min(map(to_fraction, values)) if values and None not in values else None
        elif None in values or carrier is not None and carrier.get(field) is None:
            amount = None
        else:
            average = sum(map(to_fraction, values)) / len(values) if values else 0
            amount = (ceil_whole(average) if field in ("radar", "hfdf")
                      else average * (len(values) // 2))
            if carrier is not None:
                amount += to_fraction(carrier[field])
        result[field] = None if amount is None else str(amount)
    return result


def screened_escort_carriers(group):
    return {uid for entry in active_escort_groups(group).values()
            if any(ship["code"] != "CVE" for ship in entry["ships"].values())
            for uid, ship in entry["ships"].items() if ship["code"] == "CVE"}


def escort_asw(group, points):
    """Use current escort strengths, with expended ships contributing zero to the average."""
    remaining = dict(points)
    covered = {}
    for key, entry in active_escort_groups(group).items():
        escorts = [uid for uid, ship in entry["ships"].items() if ship["code"] != "CVE"]
        if escorts and any(uid in remaining for uid in escorts):
            amount = sum((remaining.pop(uid, 0) for uid in escorts), 0)
            covered[key] = str(to_fraction(amount) * (len(escorts) // 2) / len(escorts))
    return {"groups": covered, "points": str(sum(remaining.values(), 0) + sum(map(to_fraction, covered.values()), 0)),
            "bonus": int(any(to_fraction(value) > 0 for value in covered.values()))}


def surface_group_type(ratings, *, fast_exceptions=(), escort_carriers=()):
    codes, speeds = zip(*ratings)
    if not all(codes) or any(code in ("SSF", "FAS", "RSP", "RF", "SUB", "Unknown") for code in codes):
        raise ValueError("Choose reviewed surface ships suitable for an ordinary task group.")
    if any(speed <= 0 for speed in speeds):
        raise ValueError("Every ship needs a positive reviewed tactical speed.")
    if CONVOY_CODES.intersection(codes):
        if "CV" in codes or "CVL" in codes or sum(code == "CVE" and index not in escort_carriers for index, code in enumerate(codes)) > 4:
            raise ValueError("A basic convoy cannot include fleet carriers or more than four CVEs.")
        if {"LC", "LB"}.intersection(codes) or min(speeds) == 1:
            return "Slow Convoy", 8
        if "NSP" in codes and min(speeds) >= 4:
            return "Fast Convoy", 18
        return "Convoy", 14
    kind = "Carrier Battle Group" if {"CV", "CVL"}.intersection(codes) or codes.count("CVE") >= 5 else "Naval Task Force"
    return (("Fast " + kind, 21) if all(speed >= 7 or index in fast_exceptions for index, speed in enumerate(speeds))
            else (kind, 14))


def naval_segment(window):
    if window[2] not in TASK_GROUP_WINDOWS:
        raise ValueError("Task-group movement belongs in a Movement or Pursuit naval segment.")
    return (window[0] - 1) * 4 + window[1] * 2 + int(window[2] == "pursuit_movement")


def naval_zone_cost(zones, underway, current_zone):
    if not isinstance(zones, list) or not zones or any(not isinstance(zone, str) or not zone.strip() for zone in zones):
        raise ValueError("Record the printed sea zones in sailing order.")
    normalized = [zone.strip().upper() for zone in zones]
    if any(left == right for left, right in zip(normalized, normalized[1:])):
        raise ValueError("Enter each sea zone once per consecutive leg.")
    if underway and normalized[0] != current_zone.strip().upper():
        raise ValueError("Start the route in the task group's recorded sea zone.")
    return len(zones) - int(underway)


def apply_sea_route_review(anchors, edges, row, *, water=None):
    if row["operation"] == "anchor":
        anchors[tuple(row["site"])] = row["zone"]
        if water is not None and row.get("water"):
            water[row["zone"].casefold()] = row["water"]
    else:
        edges[frozenset(row["zones"])] = row["open"]


def require_barge_route(zones, water):
    """R16a 9.K.2.d, printed p68 / PDF p70."""
    if all_sea := next((zone for zone in zones if water.get(zone.strip().casefold()) == "All sea"), None):
        raise ValueError(f"Landing barges cannot enter {all_sea}, a reviewed all-sea zone (R16a 9.K.2.d).")


def require_barge_range(zones, port_zones, edges, water):
    """Check each entered zone against the shortest open coastal route to a friendly port."""
    reached = {zone for zone in port_zones if water.get(zone.casefold()) != "All sea"}
    connections = [tuple(edge) for edge, opened in edges.items() if opened and len(edge) == 2
                   and all(water.get(zone.casefold()) != "All sea" for zone in edge)]
    # The departure port's sea zone counts as the first, as in the sailing charge.
    for _ in range(2):
        reached |= {b for a, b in connections if a in reached} | {a for a, b in connections if b in reached}
    if far := next((zone.strip().upper() for zone in zones if zone.strip().upper() not in reached), None):
        raise ValueError(f"Landing barges need a reviewed friendly port within three sea zones of {far} (R16a 9.K.2.d).")


def require_reviewed_route(origin, destination, zones, anchors, edges):
    zones = [zone.strip().upper() for zone in zones]
    if (origin in anchors and zones[0] != anchors[origin]) or (destination in anchors and zones[-1] != anchors[destination]):
        raise ValueError("The route endpoints must match the recorded sea-zone anchors.")
    if origin in anchors or destination in anchors or any(set(zones) & edge for edge in edges):
        for left, right in zip(zones, zones[1:]):
            if not edges.get(frozenset((left, right))):
                raise ValueError(f"Review the printed connection from {left} to {right} before sailing.")


def joint_contact_stop(zones, underway, arrive, hostile_zones):
    """First likely contact on a shared leg. Its water anchor is the common stopping point."""
    end = len(zones) if arrive else len(zones) - 1
    return next((index for index in range(int(underway), end) if zones[index] in hostile_zones), None)


def joint_departure(groups):
    first, *others = groups
    if any(group["port"] != first["port"] or
           (group["site"] != first["site"] if first["port"] else group["zone"].upper() != first["zone"].upper())
           for group in others):
        raise ValueError("Joint sailing requires the same departure port or offshore sea zone.")


def validate_joint_sailing_row(row):
    batch = row["joint_sailing"]
    if not isinstance(batch, dict) or not row.get("before_group") or row.get("hold"):
        raise ValueError("Record a joint sailing only for a task group's movement leg.")
    groups, index = batch.get("groups"), batch.get("index")
    if (not isinstance(batch.get("id"), str) or not batch["id"]
            or not isinstance(groups, list) or len(groups) < 2 or any(not isinstance(uid, str) or not uid for uid in groups)
            or len(groups) != len(set(groups)) or type(index) is not int or not 0 <= index < len(groups)
            or groups[index] != row["group_id"] or type(batch.get("arrive")) is not bool
            or type(batch.get("interrupted")) is not bool):
        raise ValueError("Record each distinct group and its position in the shared sailing order.")
    zones, site = batch.get("zones"), batch.get("destination")
    if (not isinstance(zones, list) or not zones or any(not isinstance(zone, str) or not zone for zone in zones)
            or not isinstance(site, list) or len(site) != 4 or not row["zones"]
            or row["zones"] != zones[:len(row["zones"])]
            or (batch["interrupted"] and (row["after_group"]["port"] or
                                         len(row["zones"]) == len(zones) and not batch["arrive"]))
            or (not batch["interrupted"] and (row["zones"] != zones or row["after_group"]["site"] != site
                                               or row["after_group"]["port"] != batch["arrive"]))):
        raise ValueError("Each group must sail the same reviewed route, or stop at the common contact.")


def validate_joint_sailings(entries, cursor):
    seen = set()
    index = 0
    while index < len(entries):
        entry = entries[index]
        batch = entry.get("payload", {}).get("joint_sailing") if entry["kind"] == "naval_task_group" else None
        if batch is None:
            index += 1
            continue
        size = len(batch["groups"])
        end = index + size
        rows = [item.get("payload", {}) for item in entries[index:end] if item["kind"] == "naval_task_group"]
        common = {key: value for key, value in batch.items() if key != "index"}
        if (batch["id"] in seen or len(rows) != size or index < cursor < end
                or any(row.get("joint_sailing") != {**common, "index": offset}
                       or row["group_id"] != batch["groups"][offset] or row["side"] != rows[0]["side"]
                       or row["window"] != rows[0]["window"] or row["zones"] != rows[0]["zones"]
                       or row["after_group"]["site"] != rows[0]["after_group"]["site"] for offset, row in enumerate(rows))):
            raise ValueError("Joint sailing must contain every leg in one uninterrupted action.")
        joint_departure([row["before_group"] for row in rows])
        ships = [uid for row in rows for uid in row["before_group"]["members"]]
        if len(ships) != len(set(ships)):
            raise ValueError("A ship may sail with only one group in a joint sailing order.")
        seen.add(batch["id"])
        index = end


def station_cost(kind):
    if kind == "Slow Convoy":
        return 5
    return 11 if kind.startswith("Fast ") or kind == ESCORT_GROUP else 8


def cruising_allowance(group):
    return {21: 14, 14: 8}[group["allowance"]] if group.get("extended_supply") else group["allowance"]


def fuel_available(group):
    return group["fuel"] + to_fraction(group.get("fuel_fraction", "0"))


def with_fuel(group, remaining):
    """Keep fractional fuel while presenting only spendable whole SMA to sailing and combat."""
    whole = int(remaining)
    updated = {**group, "fuel": whole}
    if remaining != whole:
        updated["fuel_fraction"] = str(remaining - whole)
    else:
        updated.pop("fuel_fraction", None)
    return updated


def ship_fuel(group, uid):
    """Common group spending leaves each ship's surplus above the limiting balance."""
    return fuel_available(group) + to_fraction(group.get("ship_fuel_surplus", {}).get(uid, "0"))


def surface_ship_depleted(group, uid, rating):
    fuel = ship_fuel(group, uid) if rating.get("fuel_speed_by_ship") else group["fuel"]
    return fuel == 0


def surface_tactical_speed(group, ratings, members=None, *, damage=None):
    """R16a 15.X.4.b.ii. Saved rounds without individual fuel speed use their original group calculation."""
    damage = damage or {}
    speeds = []
    for uid in group["members"] if members is None else members:
        rating = ratings[uid]
        speed = max(0, to_fraction(rating["speed"]) - damage.get(uid, 0))
        speeds.append(speed / 4 if surface_ship_depleted(group, uid, rating) else speed)
    return min(speeds)


def with_ship_fuel(group, balances):
    limiting = min(balances.values())
    result = with_fuel(group, limiting)
    surplus = {uid: str(value - limiting) for uid, value in balances.items() if value != limiting}
    if surplus:
        result["ship_fuel_surplus"] = surplus
    else:
        result.pop("ship_fuel_surplus", None)
    return result


def sailing_loss_survivors(group, lost):
    """Remove sailing losses and retain each surviving ship's fuel and movement record."""
    members = [uid for uid in group["members"] if uid not in lost]
    result = {**group, "members": members}
    if members:
        result = with_ship_fuel(result, {uid: ship_fuel(group, uid) for uid in members})
    else:
        result = with_fuel(result, 0)
        result.pop("ship_fuel_surplus", None)
    for field in ("ship_departure_fuel", "ship_sea_start"):
        if field in result:
            result[field] = {uid: value for uid, value in result[field].items() if uid in members}
    if credit := result.get("ship_movement_credit"):
        ships = {uid: value for uid, value in credit["ships"].items() if uid in members}
        if ships:
            result["ship_movement_credit"] = {**credit, "ships": ships}
        else:
            result.pop("ship_movement_credit")
    if "ship_held" in result:
        result["ship_held"] = [uid for uid in result["ship_held"] if uid in members]
    return result


def reviewed_tank_balances(group, limiting, values):
    if not isinstance(values, dict) or values.keys() - set(group["members"]):
        raise ValueError("Review full-tank SMA only for ships in the group.")
    balances = {uid: values.get(uid, limiting) for uid in group["members"]}
    if (any(type(value) is not int or value <= 0 for value in balances.values())
            or min(balances.values()) != limiting
            or any(value < ship_fuel(group, uid) for uid, value in balances.items())):
        raise ValueError("Enter each higher full-tank SMA and match the lowest to the limiting SMA.")
    return balances


def ship_spent(group, uid, segment):
    if group["segment"] != segment:
        return 0
    review = group.get("ship_movement_credit", {})
    return group["spent"] - (review.get("ships", {}).get(uid, 0) if review.get("segment") == segment else 0)


def ship_sea_start(group, uid):
    return group.get("ship_sea_start", {}).get(uid, group["at_sea_since"])


def ship_departure_fuel(group, uid):
    return group.get("ship_departure_fuel", {}).get(uid, group.get("departure_fuel", 0))


def ship_held(group, uid, segment):
    return group.get("held_segment") == segment and uid in group.get("ship_held", group["members"])


def require_depleted_return(group, *, arrive, confirmed, spent, search):
    """R16a 15.X.4.b and 15.X.7.a.ii for a ship tracked individually."""
    if (group["port"] or group["fuel"] != 0 or len(group["members"]) != 1
            or "Task Force" not in group["kind"] or not arrive or confirmed is not True or search):
        raise ValueError("Fuel-depleted return needs one ship on a confirmed direct route to a friendly port.")
    if spent > cruising_allowance(group) // 4:
        raise ValueError("This port is beyond the ship's fuel-depleted movement allowance for this segment.")


def group_station_cost(group):
    if group.get("extended_supply"):
        return 8 if group["allowance"] == 21 else 5
    return station_cost(group["kind"])


def group_idle_fuel(group, segment):
    if group["port"]:
        return 0
    previous = group["segment"]
    if previous is None:
        previous = group["at_sea_since"] - 1  # Forced port escape has no paid movement segment yet.
    return max(0, segment - previous - 1) * group_station_cost(group)


def hold_station(group, segment, cost, idle_fuel, *, beach=False):
    result = {**group, "fuel": group["fuel"] - cost - idle_fuel, "segment": segment, "spent": cost,
              "held_segment": segment}
    result.pop("ship_movement_credit", None)
    result.pop("ship_held", None)
    if beach:
        result["at_sea_since"] = segment
        result.pop("ship_sea_start", None)
    return result


def sea_time_available(group, segment):
    elapsed = segment - group["at_sea_since"]
    if group.get("long_sea_time"):
        return 0 <= elapsed < 8
    return elapsed >= 0 and (group.get("extended_supply") or elapsed < 4)


def finish_cruising_leg(group, segment, arrive, fuel_spent):
    result = {**group, "fuel": group["fuel"] - fuel_spent}
    if arrive:
        if segment - group["at_sea_since"] >= 4 and (group.get("extended_supply") or group.get("long_sea_time")):
            # The arrival segment is not a full segment spent in port.
            result["recovery_until"] = segment + 3
        if group.get("extended_supply"):
            # Extended-range points are a cruising allowance, not fuel taken aboard.
            if group.get("ship_departure_fuel"):
                balances = {uid: max(0, ship_fuel(result, uid) - ship_departure_fuel(group, uid) // 2)
                            for uid in group["members"]}
                result = with_ship_fuel(result, balances)
            else:
                result = with_fuel(result, max(0, fuel_available(result) - group["departure_fuel"] // 2))
        result.pop("departure_fuel", None)
        result.pop("ship_departure_fuel", None)
        result.pop("extended_supply", None)
        result.pop("long_sea_time", None)
        result.pop("ship_sea_start", None)
    if result.get("ship_movement_credit", {}).get("segment") != segment:
        result.pop("ship_movement_credit", None)
    if result.get("held_segment") != segment:
        result.pop("ship_held", None)
    return result


def search_sailing(kind, codes, zones, underway):
    """R16a 9.I.2, printed p64 / PDF p66. Search covers zones newly entered."""
    destroyers = codes.count("DD") if isinstance(codes, list) else 0
    if (not any(label in kind for label in ("Task Force", "Battle Group")) or len(codes or ()) < 2
            or not destroyers or any(not isinstance(code, str) or not code for code in codes)):
        raise ValueError("Search Mode needs a task force or battle group with at least two ships and a destroyer.")
    entered = [zone.strip().upper() for zone in zones[int(underway):]]
    if not entered:
        raise ValueError("Search Mode requires entering at least one sea zone.")
    screening_destroyers = max(0, 2 - (len(codes) - destroyers))
    return {"codes": codes, "zones": entered, "fuel": max(2, (len(entered) + 1) // 2),
            "modifier": min(3, max(0, (destroyers - screening_destroyers) // 3))}


def reorganized_groups(before, manifests, ratings, *, individual=False, cargo_destinations=None, escort_refit=None):
    """Replay legacy limiting-group orders or preserve the tracked balance of each ship."""
    if not before or (len(before), len(manifests)) not in ((1, 2), (2, 1)):
        raise ValueError("Split one group or recombine two groups.")
    old = list(before.values())
    original = [uid for row in old for uid in row["members"]]
    new = [uid for row in manifests.values() for uid in row["members"]]
    if not all(row["members"] for row in manifests.values()) or sorted(original) != sorted(new) or len(new) != len(set(new)):
        raise ValueError("The task-group operation must preserve each surviving ship exactly once.")
    first = old[0]
    if any(row["port"] != first["port"] or row["zone"].upper() != first["zone"].upper()
           or (row["port"] and row["site"] != first["site"]) or row.get("refueling")
           or not individual and row.get("cargo") for row in old):
        raise ValueError("Recombine groups at the same port or in the same sea zone, clear of port refueling.")
    if not first["port"] and len({bool(row.get("extended_supply")) for row in old}) > 1:
        raise ValueError("Groups using different cruising modes cannot be tracked as one group at sea.")
    latest = max((row["segment"] for row in old if row["segment"] is not None), default=None)
    departure_fuel = min(item.get("departure_fuel", 0) for item in old)
    if individual:
        return reorganized_divisions(old, manifests, ratings, latest, cargo_destinations, escort_refit)
    fuel = min(fuel_available(row) - (max(0, latest - row["segment"]) * group_station_cost(row) if not row["port"] else 0)
               - (row["departure_fuel"] // 2 - departure_fuel // 2 if row.get("extended_supply") else 0)
               for row in old)
    if fuel < 0:
        raise ValueError("The groups lack fuel for elapsed time on station before recombining.")
    spent = max(row["spent"] for row in old if row["segment"] == latest)
    result = {}
    for group, row in manifests.items():
        kind, allowance = surface_group_type([(ratings[uid]["code"], to_fraction(ratings[uid]["speed"])) for uid in row["members"]])
        updated = {**with_fuel(first, fuel), "name": row["name"], "members": row["members"], "kind": kind, "allowance": allowance,
                   "segment": latest, "spent": spent,
                   "at_sea_since": None if first["port"] else min(item["at_sea_since"] for item in old)}
        if first["port"]:
            recovery = max(item.get("recovery_until", 0) for item in old)
            if recovery:
                updated["recovery_until"] = recovery
            refuel = max(item.get("depleted_refuel_segments", 0) for item in old)
            if refuel:
                updated["depleted_refuel_segments"] = refuel
        elif departure_fuel:
            updated["departure_fuel"] = departure_fuel
        else:
            updated.pop("departure_fuel", None)
        if latest is not None and any(item.get("held_segment") == latest for item in old):
            updated["held_segment"] = latest
        else:
            updated.pop("held_segment", None)
        result[group] = updated
    return result


def reorganized_divisions(old, manifests, ratings, latest, cargo_destinations, escort_refit):
    from rules.naval_cargo import convoy_load

    first = old[0]
    source = {uid: row for row in old for uid in row["members"]}
    escorts = {key: entry for group in old for key, entry in active_escort_groups(group).items()}
    if escort_refit is not None:
        if len(old) != 1 or first["kind"] != ESCORT_GROUP or len(escorts) != 1:
            raise ValueError("Release scheduled upgrade ships from one standalone Escort/Support Group.")
        released = set(list(manifests.values())[1]["members"])
        key, entry = next(iter(escorts.items()))
        escorts[key] = {**entry, "ships": {uid: ship for uid, ship in entry["ships"].items() if uid not in released}}
    for entry in escorts.values():
        if sum(bool(set(row["members"]) & entry["ships"].keys()) for row in manifests.values()) != 1:
            raise ValueError("Reorganize an Escort/Support Group as a whole.")
    cargo = {cid: item for row in old for cid, item in row.get("cargo", {}).items()}
    if len(cargo) != sum(len(row.get("cargo", {})) for row in old):
        raise ValueError("Reorganization requires distinct cargo consignments.")
    if not isinstance(cargo_destinations, dict) or cargo.keys() != cargo_destinations.keys() or any(
            key not in manifests for key in cargo_destinations.values()):
        raise ValueError("Assign every embarked consignment to a resulting group.")
    result = {}
    for key, manifest in manifests.items():
        members = manifest["members"]
        sources = [source[uid] for uid in members]
        fast_ships = [uid for uid, row in zip(members, sources) if uid in row.get("fast_cruising_ships", ())]
        assigned = {uid: entry for uid, entry in escorts.items() if set(members) & entry["ships"].keys()}
        escort_members = {uid for entry in assigned.values() for uid in entry["ships"]}
        if len(assigned) == 1 and escort_members == set(members):
            kind, allowance = ESCORT_GROUP, 14
        else:
            kind, allowance = surface_group_type(
                [(ratings[uid]["code"], to_fraction(ratings[uid]["speed"])) for uid in members],
                fast_exceptions={index for index, uid in enumerate(members) if uid in fast_ships},
                escort_carriers={index for index, uid in enumerate(members) if uid in escort_members})
            if assigned and "Convoy" not in kind:
                raise ValueError("Escort/Support Groups may attach only to a convoy.")
            if assigned:
                allowance = min(allowance, 14)
        balances = {uid: ship_fuel(row, uid) - (
            max(0, latest - row["segment"]) * group_station_cost(row) if not row["port"] else 0
        ) for uid, row in zip(members, sources)}
        if min(balances.values()) < 0:
            raise ValueError("The ships lack fuel for elapsed time on station before recombining.")
        spent_by_ship = {uid: ship_spent(row, uid, latest) if row["port"] or row["segment"] == latest
                         else group_station_cost(row) for uid, row in zip(members, sources)}
        spent = max(spent_by_ship.values())
        updated = {**with_ship_fuel(first, balances), **manifest, "kind": kind, "allowance": allowance,
                   "segment": latest, "spent": spent, "at_sea_since": None}
        for field in ("ship_movement_credit", "ship_sea_start", "held_segment", "ship_held", "cargo", "fast_cruising_ships",
                      "recovery_until", "depleted_refuel_segments", "departure_fuel", "ship_departure_fuel",
                      "long_sea_time", "escort_groups"):
            updated.pop(field, None)
        if assigned:
            updated["escort_groups"] = assigned
        if fast_ships:
            updated["fast_cruising_ships"] = fast_ships
        credits = {uid: spent - value for uid, value in spent_by_ship.items() if value < spent}
        if credits:
            updated["ship_movement_credit"] = {"segment": latest, "ships": credits}
        held = [uid for uid, row in zip(members, sources)
                if latest is not None and (ship_held(row, uid, latest) or not row["port"] and row["segment"] < latest)]
        if held:
            updated["held_segment"] = latest
            if len(held) < len(members):
                updated["ship_held"] = held
        if first["port"]:
            for field in ("recovery_until", "depleted_refuel_segments"):
                value = max(row.get(field, 0) for row in sources)
                if value:
                    updated[field] = value
        else:
            starts = {uid: ship_sea_start(row, uid) for uid, row in zip(members, sources)}
            updated["at_sea_since"] = min(starts.values())
            if len(set(starts.values())) > 1:
                updated["ship_sea_start"] = starts
            departures = {uid: ship_departure_fuel(row, uid) for uid, row in zip(members, sources)}
            if min(departures.values()):
                updated["departure_fuel"] = min(departures.values())
            differing = {uid: value for uid, value in departures.items() if value != updated.get("departure_fuel", 0)}
            if differing:
                updated["ship_departure_fuel"] = differing
            if all(row.get("long_sea_time") for row in sources):
                updated["long_sea_time"] = True
        loads = {cid: item for cid, item in cargo.items() if cargo_destinations[cid] == key}
        if loads:
            capacity = sum(ratings[uid].get("lift", 0) for uid in members)
            evacuation_capacity = capacity + sum(ratings[uid].get("evacuation_lift", 0) for uid in members)
            ordinary = sum(convoy_load(item)[0] for item in loads.values() if not item.get("evacuation"))
            combined = sum(convoy_load(item)[0] for item in loads.values())
            if ("Convoy" not in kind or ordinary > capacity or combined > evacuation_capacity
                    or len(loads) > 1 and any(item["kind"] == "base_stores" for item in loads.values())):
                raise ValueError("The selected consignment needs sufficient eligible shipping in its resulting convoy.")
            updated["cargo"] = loads
        result[key] = updated
    return result
