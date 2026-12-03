"""Airlift one ground counter between ordinary friendly airbases."""
from copy import deepcopy

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.air_transfer import AirMission
from rules.air_transport import airlift_group_cost, extended_airlift_available, ground_airlift_load, transport_ratings
from rules.foundations import format_fraction, to_fraction
from rules.movement import MOVEMENT_MODE_MULTIPLIERS
from rules.opening_setup import opening_movement_restriction
from rules.soviet_rail import factory_engineer_assignment_issue
from rules.turn_sequence import phasing_side


class AirTransport(AirMission):
    def load(self, aircraft_ids, ground_id):
        aircraft_ids = [aircraft_ids] if isinstance(aircraft_ids, str) else list(aircraft_ids or ())
        if not aircraft_ids or len(set(aircraft_ids)) != len(aircraft_ids):
            raise ValueError("Select one or more distinct transport aircraft.")
        view = self.view
        side = phasing_side(view.turn_state)
        cargo = view.units.get(ground_id)
        if cargo is None or cargo["hex_key"] is None:
            raise ValueError("Select a ground counter at the departure base.")
        if reason := factory_engineer_assignment_issue(view, ground_id):
            raise ValueError(reason)
        aircraft, loads = [], []
        for uid in aircraft_ids:
            unit, allegiance, definition, face = self.ready_aircraft(uid)
            if allegiance != side or unit["hex_key"] != cargo["hex_key"]:
                raise ValueError("Only phasing-side aircraft at the ground counter's departure base can fly this airlift.")
            printed_range, capacity = transport_ratings(definition, face)
            aircraft.append(unit)
            loads.append({"unit_id": uid, "printed_range": str(printed_range), "printed_capacity": str(capacity),
                          "extended_allowed": extended_airlift_available(definition)})
        self.check_launch_capacity(cargo["hex_key"], side, aircraft_ids)
        definitions = view.load_unit_definitions_lookup()
        ground = definitions.get(cargo["type_id"], {})
        if view.campaign_unit_side(ground) != side or cargo.get("entrained") or view.counter_housed(cargo):
            raise ValueError("The cargo must be a friendly ground counter available to board at this base.")
        if reason := opening_movement_restriction(cargo, view.turn_state):
            raise ValueError(reason)
        if view.overrun_movement_ended(cargo) or view.ground_supply_status(cargo) in ("U2", "U3"):
            raise ValueError("The ground counter's movement or supply status prevents basic airlift.")
        points = ground_airlift_load(ground, view.effective_unit_face(cargo))
        return aircraft, cargo, side, points, loads

    def quote(self, cargo, points, loads, destination, distance):
        view = self.view
        weather = view.evaluate_hex_weather(destination).get("value") or {}
        temperature = weather.get("temperature")
        if temperature not in ("H", "C", "F"):
            raise ValueError("The destination needs a confirmed temperature for its airlift capacity.")
        freezing = temperature == "F"
        band, available, tactical_mp = airlift_group_cost(distance, loads, freezing)
        if points > available:
            raise ValueError(f"The cargo requires {format_fraction(points)} SP, and this flight carries {format_fraction(available)} SP.")
        allowance, mode = view.counter_movement_allowance(cargo)
        spent = view.movement_points_spent(cargo)
        mode_mp = tactical_mp * MOVEMENT_MODE_MULTIPLIERS[mode]
        if spent + mode_mp > allowance:
            raise ValueError(f"The cargo needs {format_fraction(mode_mp)} {mode} MP remaining for this flight.")
        return {"band": band, "capacity": str(available), "tactical_mp": tactical_mp, "mode_mp": str(mode_mp),
                "mode": mode, "freezing": freezing}

    def destinations(self, aircraft_ids, ground_id):
        _, cargo, side, points, loads = self.load(aircraft_ids, ground_id)
        origin = cargo["hex_key"]
        maximum = min(to_fraction(load["printed_range"]) for load in loads) * 2
        bases = {key: base for key, base in self.airbases().items() if key != origin and self.can_land(key, side)}
        result = {}
        for key, distance in self.distances(origin, bases, maximum).items():
            try:
                quote = self.quote(cargo, points, loads, key, distance)
            except ValueError as error:
                result[key] = bases[key], distance, str(error)
            else:
                result[key] = bases[key], distance, quote
        return result

    def fly(self, aircraft_ids, ground_id, destination, *, ruling):
        aircraft, cargo, side, points, loads = self.load(aircraft_ids, ground_id)
        view = self.view
        origin = cargo["hex_key"]
        maximum = min(to_fraction(load["printed_range"]) for load in loads) * 2
        if destination == origin or destination not in self.airbases() or not self.can_land(destination, side):
            raise ValueError("Select a different known, friendly owned airbase for delivery.")
        distance = self.distances(origin, [destination], maximum).get(destination)
        if distance is None:
            raise ValueError("The destination needs a confirmed distance within the selected aircraft's airlift range.")
        quote = self.quote(cargo, points, loads, destination, distance)
        window = view.movement_window()
        prior = view.committed_movement(cargo) or {}
        factor = MOVEMENT_MODE_MULTIPLIERS[quote["mode"]]
        spent = view.movement_points_spent(cargo) + quote["tactical_mp"] * factor
        after_cargo = {**cargo, "hex_key": destination,
                       "stack_order": max((unit["stack_order"] for unit in view.units.values()
                                           if unit["hex_key"] == destination), default=-1) + 1,
                       "ground_movement": {**prior, "window": window, "mode": quote["mode"], "spent": str(spent)}}
        mission = {"kind": "airlift", "player_turn": window[:2]}
        snapshots = [(cargo, after_cargo), *((unit, {**unit, "last_air_mission": mission}) for unit in aircraft)]
        changes = [{"unit_id": before["unit_id"], "before": deepcopy(before), "after": deepcopy(after)}
                   for before, after in snapshots]
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir) for change in changes}
        append_event(view.action_history, "air_transport", {
            "window": window, "side": side, "distance": distance, "aircraft_loads": loads,
            "load": str(points), "ruling": ruling.strip(),
            "counter_changes": changes, **quote,
        }, f"{cargo['name']} airlifted to {view.mapped_hex_reference(destination)} · {distance} hexes")
        view.selected_hex_key = destination
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
