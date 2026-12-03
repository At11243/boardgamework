"""Reviewed printed sea-zone anchors and connections, kept in campaign history."""
from game.action_history import append_event
from maps.mapping_fields import terrain_component_verified
from rules.naval_task_groups import apply_sea_route_review, require_reviewed_route


def naval_route_state(view):
    anchors, edges = {}, {}
    history = view.action_history
    for entry in history["entries"][:history["cursor"]]:
        if entry["kind"] == "sea_route_review":
            apply_sea_route_review(anchors, edges, entry["payload"])
    return anchors, edges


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

    def require(self, origin, destination, zones):
        anchors, edges = naval_route_state(self.view)
        require_reviewed_route(origin, destination, zones, anchors, edges)
