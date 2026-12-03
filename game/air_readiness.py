"""Player Turn availability for aircraft at ordinary on-map airbases."""
from game.action_history import append_event
from game.airbases import airbase_access_issue, recorded_airbase
from rules.air_operations import AIR_READINESS_PHASE, aircraft_wing_size, operational_air_capacity


class AirReadiness:
    def __init__(self, view, key):
        self.view = view
        self.key = key

    def available(self):
        return (self.key in self.view.hexes and not self.view.history_blocked()
                and self.view.movement_window()[2] == AIR_READINESS_PHASE)

    def aircraft(self):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        for uid, unit in view.units.items():
            base = unit.get("air_base") or {}
            if (unit["hex_key"] != self.key or base.get("kind") != "airbase"
                    or tuple(base.get("hex_key") or ()) != self.key):
                continue
            definition = definitions.get(unit["type_id"], {})
            size = aircraft_wing_size(definition, view.effective_unit_face(unit))
            side = view.campaign_unit_side(definition)
            yield uid, unit["name"], side, size

    def saved(self, side):
        turn = self.view.movement_window()[:2]
        history = self.view.action_history
        for entry in reversed(history["entries"][:history["cursor"]]):
            if entry["kind"] == "air_readiness":
                row = entry["payload"]
                if row["player_turn"] == turn and row["side"] == side and tuple(row["site"]) == self.key:
                    return row
        return None

    def record(self, side, selected, capacity, hits, *, ruling):
        if not self.available():
            raise ValueError("Record air availability during Initial Phase Air Pool Balancing.")
        view = self.view
        if side not in ("axis", "allied"):
            raise ValueError("Select the side using this airbase.")
        controller, claimant = view.assess_hex_occupation(self.key)
        control = controller or claimant or view.hexes[self.key].get("owner_side")
        if control is not None and control != side:
            raise ValueError("The selected side needs control of the airbase.")
        state = recorded_airbase(view, self.key)
        if state:
            if state["side"] != side or state.get("capture_turn") == view.movement_window()[:2]:
                raise ValueError(airbase_access_issue(view, self.key, side))
            if (capacity, hits) != (state["capacity"], state["hits"]):
                raise ValueError("Use the recorded airbase capacity and damage for this availability review.")
        units = {uid: size for uid, _, allegiance, size in self.aircraft() if allegiance == side}
        if not units or any(units.get(uid) is None for uid in selected):
            raise ValueError("Select based aircraft with reviewed faces, sides, and sizes.")
        launch_capacity = operational_air_capacity(capacity, hits)
        if sum(units[uid] for uid in selected) > launch_capacity:
            raise ValueError(f"The selected aircraft exceed the airbase's {launch_capacity} wing launch capacity.")
        append_event(view.action_history, "air_readiness", {
            "site": list(self.key), "side": side, "player_turn": view.movement_window()[:2],
            "capacity": capacity, "hits": hits, "ruling": ruling.strip(),
            "aircraft": [{"unit_id": uid, "wings": str(units[uid])} for uid in selected],
        }, f"{view.mapped_hex_reference(self.key)} · {side.title()} air readiness · {len(selected)} aircraft")
        view.history_changed.emit()
