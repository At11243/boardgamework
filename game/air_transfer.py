"""Basic no-cargo transfer missions under R16a 8.D (printed p48 / PDF p50)."""
from copy import deepcopy

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.air_readiness import AirReadiness
from game.airbases import airbase_access_issue, airbase_launches, recorded_airbase
from game.soviet_fuel import check_fuel_launches
from game.soviet_opening_air import SovietOpeningAir
from maps.hex_model import projected_hex_distance
from rules.air_operations import AIR_TRANSFER_PHASE, aircraft_wing_size, basic_transfer_range
from rules.foundations import format_fraction, to_fraction


class AirMission:
    opening_mission = "escort"

    def __init__(self, view):
        self.view = view

    def available(self):
        view = self.view
        return (bool(view.board_records) and not view.history_blocked()
                and view.movement_window()[2] == AIR_TRANSFER_PHASE)

    def airbases(self):
        """Use permanent markers and airbase assignments already known to the campaign."""
        bases = {}
        for unit in self.view.units.values():
            site = unit["hex_key"]
            base = unit.get("airfield") or unit.get("air_base") or {}
            if site is not None and base.get("kind") == "airbase" and tuple(base.get("hex_key") or ()) == site:
                bases[site] = base
        history = self.view.action_history
        for entry in history["entries"][:history["cursor"]]:
            if entry["kind"] == "airbase_operation":
                row = entry["payload"]
                bases[tuple(row["site"])] = row["after_base"]["base"]
        return bases

    def ready_aircraft(self, uid):
        view = self.view
        if not self.available():
            raise ValueError("Use aircraft during Ground Movement and Non-CAS Air Missions.")
        unit = view.units.get(uid)
        if unit is None:
            raise ValueError("Select an aircraft at a friendly owned on-map airbase.")
        origin = unit["hex_key"]
        base = unit.get("air_base") or {}
        if origin is None or base.get("kind") != "airbase" or tuple(base.get("hex_key") or ()) != origin:
            raise ValueError("This aircraft needs an ordinary on-map airbase assignment.")
        if unit.get("mission") or (unit.get("last_air_mission") or {}).get("player_turn") == view.movement_window()[:2]:
            raise ValueError("This aircraft has already flown or is assigned to a mission this Player Turn.")
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
        SovietOpeningAir(view).check_mission(unit, definition, self.opening_mission)
        face = view.effective_unit_face(unit)
        side = view.campaign_unit_side(definition)
        if side not in ("axis", "allied") or not self.friendly_owned(origin, side):
            raise ValueError("The aircraft must take off from a friendly owned, friendly accessible airbase.")
        if issue := airbase_access_issue(view, origin, side):
            raise ValueError(issue)
        ready = AirReadiness(view, origin).saved(side) or {}
        selected = {row["unit_id"]: to_fraction(row["wings"]) for row in ready.get("aircraft", ())}
        wings = aircraft_wing_size(definition, face)
        if wings is None or selected.get(uid) != wings:
            raise ValueError("This aircraft and its current strength need a matching availability review for this Player Turn.")
        self.check_launch_capacity(origin, side, [unit["unit_id"]])
        return unit, side, definition, face

    def check_launch_capacity(self, origin, side, ids):
        view = self.view
        if side == "allied":
            check_fuel_launches(view, ids)
        state = recorded_airbase(view, origin)
        if state is None:
            return
        ready = AirReadiness(view, origin).saved(side) or {}
        wings = {row["unit_id"]: to_fraction(row["wings"]) for row in ready.get("aircraft", ())}
        if airbase_launches(view, origin, ready) + sum(wings[uid] for uid in ids) > state["capacity"] - state["hits"]:
            raise ValueError("The selected flight exceeds the airbase's remaining launch capacity after damage.")

    def can_land(self, key, side):
        return self.friendly_owned(key, side) and not airbase_access_issue(self.view, key, side, landing=True)

    def friendly_owned(self, key, side):
        view = self.view
        if view.hexes.get(key, {}).get("owner_side") != side:
            return False
        control, claimant = view.assess_hex_occupation(key)
        if (control or claimant or side) != side:
            return False
        definitions = view.load_unit_definitions_lookup()
        return key not in view.enemy_ground_hexes(side, definitions)

    def distances(self, origin, sites, limit):
        view = self.view
        grid, x, y = view.hex_key_geometry(origin)
        distances, uncertain = {}, []
        for site in sites:
            dest_grid, dx, dy = view.hex_key_geometry(site)
            distance = projected_hex_distance(grid, (x, y), (dx, dy))
            if distance and distance == projected_hex_distance(dest_grid, (dx, dy), (x, y)):
                if distance <= limit:
                    distances[site] = distance
            else:
                uncertain.append(site)
        if uncertain:
            by_grid = view.hex_distances({origin}, int(limit))
            distances.update((site, by_grid[site]) for site in uncertain if site in by_grid)
        return distances


class AirTransfer(AirMission):
    opening_mission = "transfer"
    def available(self):
        return super().available() and not self.view.turn_state["rules_profile"]["options"]["tactical_rebasing"]

    def launch_limit(self, uid):
        if not self.available():
            raise ValueError("Use basic Transfer during Ground Movement and Non-CAS Air Missions, with Tactical Rebasing off.")
        unit, side, definition, face = self.ready_aircraft(uid)
        return unit, side, basic_transfer_range(definition, face)

    def destinations(self, uid):
        unit, side, maximum = self.launch_limit(uid)
        origin = unit["hex_key"]
        bases = {key: base for key, base in self.airbases().items() if key != origin and self.can_land(key, side)}
        return {key: (bases[key], distance) for key, distance in self.distances(origin, bases, maximum).items()}

    def fly(self, uid, destination, *, ruling):
        before, side, maximum = self.launch_limit(uid)
        view = self.view
        origin = before["hex_key"]
        base = self.airbases().get(destination)
        if destination == origin or base is None or not self.can_land(destination, side):
            raise ValueError("Select a different known airbase in a friendly owned hex.")
        distance = self.distances(origin, [destination], maximum).get(destination)
        if distance is None:
            raise ValueError(f"That base is outside the {format_fraction(maximum)}-hex transfer range or its distance needs review.")
        before = deepcopy(before)
        window = view.movement_window()
        after = {**before, "hex_key": destination, "air_base": deepcopy(base),
                 "stack_order": max((unit["stack_order"] for unit in view.units.values()
                                     if unit["hex_key"] == destination), default=-1) + 1,
                 "last_air_mission": {"kind": "transfer", "player_turn": window[:2]}}
        pixmap = face_pixmap(after, view.counter_project_dir)
        change = {"unit_id": uid, "before": before, "after": after}
        append_event(view.action_history, "air_transfer", {
            "window": window, "side": side, "distance": distance, "printed_range": str(maximum / 6),
            "ruling": ruling.strip(), "counter_change": change,
        }, f"{before['name']} transferred to {base['name']} · {distance} hexes")
        view.selected_hex_key = destination
        view.apply_combat_counter_snapshots([change], "after", {uid: pixmap})
        view.stack_changed.emit()
        view.history_changed.emit()
