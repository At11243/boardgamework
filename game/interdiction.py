"""Campaign queries for saved BAI zones."""
from maps.mapping_fields import terrain_component_verified
from maps.sea_geometry import reviewed_sea_zone, sea_geometry
from rules.interdiction import active_zones, overlapping_levels


def entries(view):
    history = view.action_history
    return history["entries"][:history["cursor"]]


def zones(view):
    return active_zones(entries(view), view.movement_window()[:2])


def sea_bai_target(view, target):
    from game.naval_routes import naval_route_state
    from game.water_transport import WaterRoutes

    anchors, _ = naval_route_state(view)
    properties = view.map_definitions.get(target, {})
    printed = reviewed_sea_zone(target, properties)
    zone = anchors.get(target) or (printed and printed["name"])
    if (not zone or properties.get("surface") not in ("Water", "Mixed land/water")
            or properties.get("water_body") == "Inland Lake"):
        raise ValueError("Select a reviewed water or coastal hex in the target sea zone.")
    mapped = {tuple(row["site"]) for item in sea_geometry()["zones"] if item["name"] == zone for row in item["sites"]}
    mapped.update(site for site, name in anchors.items() if name == zone)
    members = {site for site in mapped if site in view.hexes
               and terrain_component_verified(view.map_definitions.get(site, {}))
               and anchors.get(site, zone) == zone}
    if target not in members:
        raise ValueError("Review the target hex terrain before flying sea-zone interdiction.")
    water = WaterRoutes(view)
    link = next(((left, right) for left in sorted(members & water.ferry.keys())
                 for right in sorted(water.ferry[left] & members)
                 if left < right and water.rail.reviewed(left, right)), None)
    if link is None:
        raise ValueError("Review a printed ferry link within this sea zone before flying interdiction.")
    return zone, (target, *sorted(members - {target})), link


def zone_levels(view):
    levels = {}
    for row in zones(view):
        for key in row["bai_area"]:
            site = tuple(key)
            levels[site] = min(4, levels.get(site, 0) + row["bai_level"])
    return levels


def local_level(view, site, reviewed=0):
    return max(reviewed, zone_levels(view).get(site, 0))


def combat_zones(view, active, unit, side):
    """Return placed and traversed zones separately. Only enemy missions are automatic for CEV."""
    relevant = [row for row in active if row["side"] != side]
    if not relevant:
        return (), ()
    here = overlapping_levels(relevant, (unit["hex_key"],))
    route, seen = {}, set()
    supply = unit.get("ground_supply") or {}
    supplied_sites = ({tuple(key) for key in supply.get("bai_route", ())}
                      if supply.get("player_turn") == view.movement_window()[:2] else set())
    for entry in entries(view):
        payload = entry.get("payload")
        if isinstance(payload, dict) and payload.get("bai_level") and entry["kind"] == "infrastructure_strike":
            seen.add(id(payload))
        if entry.get("unit_id") == unit["unit_id"] and entry["kind"] == "move":
            path = (entry.get("movement_route") or {}).get("path", ())
        elif entry["kind"] == "stack_move" and any(change["unit_id"] == unit["unit_id"] for change in payload["counter_changes"]):
            path = (payload["origin"], payload["destination"])
        elif entry["kind"] == "rail_move" and (payload.get("counter_change") or {}).get("unit_id") == unit["unit_id"]:
            path = payload.get("path", ())
        elif entry["kind"] == "water_move" and (payload.get("counter_change") or {}).get("unit_id") == unit["unit_id"]:
            path = payload.get("bai_ferry_path", ())
        elif entry["kind"] == "ground_overrun":
            path = next((change.get("path", ()) for change in payload["counter_changes"]
                         if change["unit_id"] == unit["unit_id"]), ())
        else:
            continue
        for row in relevant:
            if id(row) in seen:
                route.setdefault(id(row), set()).update(tuple(key) for key in path[1:])
    supply_levels = [min(4, sum(here))] if here else []
    transit_levels = []
    for row in relevant:
        area = {tuple(key) for key in row["bai_area"]}
        if unit["hex_key"] in area:
            continue
        if area & supplied_sites:
            supply_levels.append(row["bai_level"])
        elif area & route.get(id(row), set()):
            transit_levels.append(row["bai_level"])
    return tuple(supply_levels), tuple(transit_levels)
