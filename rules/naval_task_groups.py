"""Surface task-group formation and cruising movement under R16a 9.A–E."""

from rules.foundations import to_fraction


TASK_GROUP_WINDOWS = ("movement_naval_segments", "pursuit_movement")
CONVOY_CODES = {"SL", "NSP", "LC", "LB"}


def surface_group_type(ratings):
    codes, speeds = zip(*ratings)
    if not all(codes) or any(code in ("SSF", "FAS", "RSP", "RF", "SUB", "Unknown") for code in codes):
        raise ValueError("Choose reviewed surface ships suitable for an ordinary task group.")
    if any(speed <= 0 for speed in speeds):
        raise ValueError("Every ship needs a positive reviewed tactical speed.")
    if CONVOY_CODES.intersection(codes):
        if "CV" in codes or "CVL" in codes or codes.count("CVE") > 4:
            raise ValueError("A basic convoy cannot include fleet carriers or more than four CVEs.")
        if {"LC", "LB"}.intersection(codes) or min(speeds) == 1:
            return "Slow Convoy", 8
        if "NSP" in codes and min(speeds) >= 4:
            return "Fast Convoy", 18
        return "Convoy", 14
    kind = "Carrier Battle Group" if {"CV", "CVL"}.intersection(codes) or codes.count("CVE") >= 5 else "Naval Task Force"
    return (("Fast " + kind, 21) if min(speeds) >= 7 else (kind, 14))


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


def apply_sea_route_review(anchors, edges, row):
    if row["operation"] == "anchor":
        anchors[tuple(row["site"])] = row["zone"]
    else:
        edges[frozenset(row["zones"])] = row["open"]


def require_reviewed_route(origin, destination, zones, anchors, edges):
    zones = [zone.strip().upper() for zone in zones]
    if (origin in anchors and zones[0] != anchors[origin]) or (destination in anchors and zones[-1] != anchors[destination]):
        raise ValueError("The route endpoints must match the recorded sea-zone anchors.")
    if origin in anchors or destination in anchors or any(set(zones) & edge for edge in edges):
        for left, right in zip(zones, zones[1:]):
            if not edges.get(frozenset((left, right))):
                raise ValueError(f"Review the printed connection from {left} to {right} before sailing.")


def station_cost(kind):
    if kind == "Slow Convoy":
        return 5
    return 11 if kind.startswith("Fast ") else 8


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


def sea_time_available(group, segment):
    return segment >= group["at_sea_since"] and (group.get("extended_supply") or segment - group["at_sea_since"] < 4)


def finish_cruising_leg(group, segment, arrive, fuel_spent):
    result = {**group, "fuel": group["fuel"] - fuel_spent}
    if arrive:
        if group.get("extended_supply"):
            if segment - group["at_sea_since"] >= 4:
                # The arrival segment is not a full segment spent in port.
                result["recovery_until"] = segment + 3
            # Extended-range points are a cruising allowance, not fuel taken aboard.
            result = with_fuel(result, max(0, fuel_available(result) - group["departure_fuel"] // 2))
        result.pop("departure_fuel", None)
        result.pop("extended_supply", None)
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


def reorganized_groups(before, manifests, ratings):
    """Split or merge using the currently tracked limiting fuel and movement state."""
    if not before or (len(before), len(manifests)) not in ((1, 2), (2, 1)):
        raise ValueError("Split one group or recombine two groups.")
    old = list(before.values())
    original = [uid for row in old for uid in row["members"]]
    new = [uid for row in manifests.values() for uid in row["members"]]
    if not all(row["members"] for row in manifests.values()) or sorted(original) != sorted(new) or len(new) != len(set(new)):
        raise ValueError("The task-group operation must preserve each surviving ship exactly once.")
    first = old[0]
    if any(row["port"] != first["port"] or row["zone"].upper() != first["zone"].upper()
           or (row["port"] and row["site"] != first["site"]) or row.get("refueling") or row.get("cargo") for row in old):
        raise ValueError("Recombine groups at the same port or in the same sea zone, clear of port refueling.")
    if not first["port"] and len({bool(row.get("extended_supply")) for row in old}) > 1:
        raise ValueError("Groups using different cruising modes cannot be tracked as one group at sea.")
    latest = max((row["segment"] for row in old if row["segment"] is not None), default=None)
    departure_fuel = min(item.get("departure_fuel", 0) for item in old)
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
