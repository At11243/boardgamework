"""Reviewed printed sea-zone anchors and connections, kept in campaign history."""
from game.action_history import append_event
from maps.mapping_fields import terrain_component_verified
from maps.sea_geometry import reviewed_sea_zone
from rules.naval_task_groups import apply_sea_route_review, require_reviewed_route
from rules.weather import hex_weather_status, parse_climate_zone_parts, subzone_sea_variation
from rules.strategic_map import STRATEGIC_REVIEW, port_anchor


def naval_route_state(view):
    anchors, edges = {}, {}
    history = view.action_history
    for entry in history["entries"][:history["cursor"]]:
        if entry["kind"] == "sea_route_review":
            apply_sea_route_review(anchors, edges, entry["payload"])
        elif entry["kind"] == STRATEGIC_REVIEW and (anchor := port_anchor(entry["payload"])):
            anchors[anchor[0]] = anchor[1]
    return anchors, edges


def active_sea_variations(view, window):
    history = view.action_history
    return {row["subzone"]: row for entry in history["entries"][:history["cursor"]]
            if entry["kind"] == "naval_task_group" and entry["payload"]["window"] == window
            for row in entry["payload"].get("sea_variations", [])}


def local_sea_variations(view, window, origin, destination, zones):
    """R16a 3.A.6. Roll once per segment on a known same-parent subzone entry."""
    anchors, _ = naval_route_state(view)
    anchors = {**anchors, origin: zones[0], destination: zones[-1]}
    climates = {}
    for site, zone in anchors.items():
        code = parse_climate_zone_parts(view.map_definitions.get(site, {}).get("weather_zone", ""))
        if code[0]:
            climates.setdefault(zone, set()).add(code)
    rolled = active_sea_variations(view, window)
    weather = view.turn_state["weather_state"]["zones"]
    rows = []
    for left, right in zip(zones, zones[1:]):
        first, second = climates.get(left, ()), climates.get(right, ())
        if len(first) != 1 or len(second) != 1:
            continue
        parent, subzone = next(iter(second))
        from_parent, from_subzone = next(iter(first))
        sea = weather.get(parent, {}).get("sea_condition")
        if parent != from_parent or not from_subzone or not subzone or subzone == from_subzone or subzone in rolled or not sea:
            continue
        roll = view.dice_service.roll("1D10", purpose=f"Naval sea variation for {subzone}")
        row = {"zone": right, "entry_from": left, "subzone": subzone, "from_subzone": from_subzone,
               "base_sea": sea, "sea": subzone_sea_variation(sea, roll["faces"][0]), "roll": roll}
        rows.append(row)
        rolled[subzone] = row
    return rows


def naval_weather(view, site, *, zone=None):
    """R16a 3.A.1 and 3.A.5.d.ii. Use the worst known climate on a reviewed sea zone."""
    anchors, _ = naval_route_state(view)
    props = view.map_definitions.get(site, {})
    evidence = reviewed_sea_zone(site, props)
    zone = zone or anchors.get(site) or props.get("sea_zone") or (evidence and evidence["name"])
    sites = {site}
    if zone:
        sites.update(key for key, printed in anchors.items() if printed == zone)
        sites.update(key for key, mapped in view.map_definitions.items() if mapped.get("sea_zone") == zone)
        if evidence and evidence["name"] == zone:
            sites.update(key for row in evidence["sites"] if (key := tuple(row["site"])) in view.map_definitions
                         and reviewed_sea_zone(key, view.map_definitions[key]))
    weather_state = view.turn_state["weather_state"]
    variations = active_sea_variations(view, view.movement_window())
    readings = []
    for key in sites:
        climate, subzone = parse_climate_zone_parts(view.map_definitions.get(key, {}).get("weather_zone", ""))
        if not climate:
            continue
        result = hex_weather_status({"weather_zone": climate}, weather_state).get("value")
        if result:
            sea = variations.get(subzone, {}).get("sea", result["sea_condition"])
            readings.append((result["weather"], sea))
    if not readings:
        return view.evaluate_hex_weather(site).get("value") or {}
    return {"weather": max((weather for weather, _ in readings), key="GPS".index),
            "sea_condition": max((sea for _, sea in readings), key=("Calm", "Rough", "Stormy").index)}


class NavalRoutes:
    def __init__(self, view):
        self.view = view

    def anchor_available(self, key):
        props = self.view.map_definitions.get(key, {})
        return key in self.view.hexes and terrain_component_verified(props) and (
            props.get("surface") in ("Water", "Mixed land/water") or bool((props.get("port") or {}).get("type")))

    def record(self, zone, *, ruling, adjacent=None, allowed=True):
        view = self.view
        key = view.selected_hex_key
        if view.history_blocked() or key not in view.hexes:
            raise ValueError("Select a mapped hex and finish any active map action.")
        zone = zone.strip().upper()
        if adjacent is None:
            if not self.anchor_available(key):
                raise ValueError("A sea-zone anchor requires verified water or a coastal port.")
            payload = {"operation": "anchor", "site": list(key), "zone": zone, "ruling": ruling.strip()}
        else:
            payload = {"operation": "edge", "site": list(key), "zones": [zone, adjacent.strip().upper()],
                       "open": allowed, "ruling": ruling.strip()}
        append_event(view.action_history, "sea_route_review", payload, "Reviewed printed sea-zone route")
        view.history_changed.emit()

    def require(self, origin, destination, zones, *, winter_zones=(), icebreaker=False):
        anchors, edges = naval_route_state(self.view)
        require_reviewed_route(origin, destination, zones, anchors, edges)
        from game.regional_ice import regional_entries, regional_markers
        from game.sea_ice import sea_ice_conditions
        from rules.sea_ice import FULL_ICE

        ice = sea_ice_conditions(self.view)
        if (ice.get(destination) in (*FULL_ICE, "coastal") or ice.get(origin) in FULL_ICE
                or ice.get(origin) == "coastal" and not icebreaker):
            raise ValueError("Sea ice closes this sailing endpoint to ordinary naval operations (R16a 3.B.5.b.i–ii).")
        ice_zones = {name.upper() for markers in regional_markers(regional_entries(self.view)).values() for name in markers}
        if (ice_zones - set(winter_zones)).intersection(zone.strip().upper() for zone in zones):
            raise ValueError("A reviewed regional sea ice marker closes this sailing zone (R16a 3.B.5.b.i).")
