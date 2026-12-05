"""Airlift one ground counter between known airbases, including Air Landing access."""
from copy import deepcopy

from counters.counter_faces import face_pixmap, flipped_instance
from game.action_history import append_event
from game.airbases import (AirbaseOperations, available_engineered_air_capacity, floatplane_base,
                           muddy_runway_issue, recorded_airbase)
from game.airlift_interception import AirliftInterception
from game.cas_defense import CASDefense
from game.movement_sequence import sortie
from game.air_transfer import AirMission
from game.target_aa import land_fire
from maps.mapping_fields import terrain_component_verified
from rules.airborne import air_landing_face, airborne_capture_turn
from rules.airlift_aa import airlift_aa_losses, airlift_disrupted, resolve_airlift_fire
from rules.air_operations import aircraft_wing_size
from rules.air_transport import airlift_group_cost, extended_airlift_available, ground_airlift_load, transport_ratings
from rules.engineering import ENGINEERING_EVENT
from rules.foundations import effective_option, format_fraction, to_fraction
from rules.movement import MOVEMENT_MODE_MULTIPLIERS
from rules.opening_setup import opening_movement_restriction
from rules.soviet_rail import factory_engineer_assignment_issue
from rules.turn_sequence import phasing_side


class AirTransport(AirMission):
    def water_landing(self, key, side, loads):
        props = self.view.map_definitions.get(key, {})
        return bool(all(load.get("floatplane") for load in loads)
                    and terrain_component_verified(props) and props.get("surface") == "Mixed land/water"
                    and self.friendly_owned(key, side)
                    and not floatplane_base(self.view, key, {"aircraft_type_code": "T", "capacity_code": "F"},
                                            ordinary_base=False)[0])

    def runway_landing(self, key, side, cargo, loads):
        return (self.cargo_can_land(key, side, cargo)
                and (not any(load.get("floatplane") for load in loads)
                     or not floatplane_base(self.view, key, {"aircraft_type_code": "T", "capacity_code": "F"})[0]))

    def cargo_can_land(self, key, side, cargo):
        """R16a 7.G.9.b–c changes the landing window for marked cargo."""
        view = self.view
        window = view.movement_window()
        history = view.action_history
        entries = history["entries"][:history["cursor"]]
        owner = view.hexes.get(key, {}).get("owner_side")
        occupation = view.assess_hex_occupation(key) if owner != side else (None, None)
        temporary = side in occupation and any(
            entry["kind"] == "airborne_drop" and (row := entry["payload"])["side"] == side
            and row["window"][0] == window[0] and tuple(row["site"]) == key and row["result"] == "normal"
            and (landed := view.units.get(row["counter_changes"][0]["unit_id"])) is not None
            and landed.get("hex_key") == key and landed.get("airborne_landing", {}).get("player_turn") == row["window"][:2]
            and not landed.get("airborne_landing", {}).get("assault_hex") for entry in entries)
        captured = airborne_capture_turn(entries, key, side) == window[0]
        state = recorded_airbase(view, key)
        glider_strip = state and state.get("strip") and any(
            entry["kind"] == ENGINEERING_EVENT and (row := entry["payload"]).get("glider_landing")
            and tuple(row["site"]) == key and row["window"][0] == window[0] and row["side"] == side
            for entry in entries)
        if not (captured or temporary or glider_strip):
            return self.can_land(key, side)
        definitions = view.load_unit_definitions_lookup()
        definition = definitions.get(cargo["type_id"], {})
        state = state or AirbaseOperations(view, key).initial()
        engineered_closed = (state and (state.get("strip") or state.get("restricted_capacity"))
                             and not available_engineered_air_capacity(view, key, state))
        if (not air_landing_face(definition, view.effective_unit_face(cargo))
                or key in view.enemy_ground_hexes(side, definitions)
                or (state and state["side"] != side) or engineered_closed or muddy_runway_issue(view, key, state)):
            return False
        return bool(temporary or self.friendly_owned(key, side))

    def load(self, aircraft_ids, ground_id, *, crash=False, airborne_assault=False):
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
            unit, allegiance, definition, face = self.ready_aircraft(uid, crash=crash)
            if allegiance != side or unit["hex_key"] != cargo["hex_key"]:
                raise ValueError("Only phasing-side aircraft at the ground counter's departure base can fly this airlift.")
            printed_range, capacity = transport_ratings(definition, face, allow_floatplane=not (crash or airborne_assault))
            codes = definition["aircraft"][face].get("capacity_code") or ""
            aircraft.append(unit)
            loads.append({"unit_id": uid, "printed_range": str(printed_range), "printed_capacity": str(capacity),
                          "extended_allowed": extended_airlift_available(definition),
                          **({"floatplane": True} if "F" in codes else {})})
        self.check_launch_capacity(cargo["hex_key"], side, aircraft_ids)
        definitions = view.load_unit_definitions_lookup()
        ground = definitions.get(cargo["type_id"], {})
        if view.campaign_unit_side(ground) != side or cargo.get("entrained") or view.counter_housed(cargo):
            raise ValueError("The cargo must be a friendly ground counter available to board at this base.")
        if reason := opening_movement_restriction(cargo, view.turn_state):
            raise ValueError(reason)
        if view.overrun_movement_ended(cargo) or view.ground_supply_status(cargo) in ("U2", "U3"):
            raise ValueError("The ground counter's movement or supply status prevents basic airlift.")
        from rules.terminal_supply import quartermaster_movement_issue

        face = view.effective_unit_face(cargo)
        if reason := quartermaster_movement_issue(cargo, ground, face):
            raise ValueError(reason)
        points = ground_airlift_load(ground, face,
                                     additional_types=("Glider", "Air Landing") if crash else (),
                                     airborne_assault=airborne_assault)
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
        if mode == "Administrative":
            definitions = view.load_unit_definitions_lookup()
            side = view.campaign_unit_side(definitions.get(cargo["type_id"]))
            context = {"definitions": definitions}
            for site in (cargo["hex_key"], destination):
                if issue := view.administrative_site_issue(site, side, context):
                    raise ValueError(issue)
        spent = view.movement_points_spent(cargo)
        mode_mp = tactical_mp * MOVEMENT_MODE_MULTIPLIERS[mode]
        if spent + mode_mp > allowance:
            raise ValueError(f"The cargo needs {format_fraction(mode_mp)} {mode} MP remaining for this flight.")
        return {"band": band, "capacity": str(available), "tactical_mp": tactical_mp, "mode_mp": str(mode_mp),
                "mode": mode, "freezing": freezing}

    def destinations(self, aircraft_ids, ground_id):
        aircraft, cargo, side, points, loads = self.load(aircraft_ids, ground_id)
        origin = cargo["hex_key"]
        maximum = min(to_fraction(load["printed_range"]) for load in loads) * 2
        bases = {key: base for key, base in self.airbases().items()
                 if key != origin and self.runway_landing(key, side, cargo, loads)}
        if all(load.get("floatplane") for load in loads):
            for key in self.view.hex_distances({origin}, int(maximum)):
                if key != origin and key not in bases and self.water_landing(key, side, loads):
                    bases[key] = {"name": "Open water landing"}
        result = {}
        for key, distance in self.flight_distances(origin, bases, maximum, aircraft).items():
            try:
                quote = self.quote(cargo, points, loads, key, distance)
            except ValueError as error:
                result[key] = bases[key], distance, str(error)
            else:
                result[key] = bases[key], distance, quote
        return result

    def outbound_path(self, origin, destination, waypoints, aircraft, maximum):
        view = self.view
        options = view.turn_state["rules_profile"]["options"]
        if (not any(effective_option(options, key) for key in ("mid_course_aa", "mid_course_interception"))
                or not isinstance(waypoints, (list, tuple)) or not waypoints or len(aircraft) > 100):
            raise ValueError("Enable a mid-course defence option and enter the intermediate hexes for up to 100 transports.")
        if any(not isinstance(site, (tuple, list)) or len(site) != 4 for site in waypoints):
            raise ValueError("Each outbound waypoint must be a mapped hex.")
        path = (origin, *(view.canonical_hex_key(site) for site in waypoints), destination)
        if (len(path) - 1 > maximum or len(set(path)) != len(path)
                or any(left not in view.hexes and left not in view.map_definitions
                       or self.flight_distances(left, (right,), 1, aircraft).get(right) != 1
                       for left, right in zip(path, path[1:]))):
            raise ValueError("Enter every consecutive intermediate hex once on the accessible outbound route, within range.")
        return path

    def outbound_defence(self, path, side, aircraft, faces, interception, *, calculate_aa):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        profiles, current = {}, {unit["unit_id"]: unit for unit in aircraft}
        if interception:
            current.update((uid, unit) for uid, (unit, _) in interception.participants.items())
        for unit in aircraft:
            uid = unit["unit_id"]
            definition = definitions[unit["type_id"]]
            face = view.effective_unit_face(unit)
            size = aircraft_wing_size(definition, face)
            if size not in (to_fraction("1/2"), 1):
                raise ValueError("Review the airlift aircraft's current strength before resolving AA.")
            rating = CASDefense.combat_rating(definition["aircraft"][face])
            profiles[uid] = {"type": rating["kind"], "codes": rating["code"], "steps": int(2 * size)}
        digits = iter(faces) if faces is not None else None

        def roll(kind, purpose):
            count = 2 if kind == "percentile" else 1
            return view.dice_service.roll(kind, purpose=purpose,
                                         manual_faces=[next(digits, None) for _ in range(count)] if digits is not None else None)

        arrived, contacts = True, []
        for index, site in enumerate(path[1:-1], start=1):
            if interception:
                interception.engage(index, current, roll)
                if interception.stopped:
                    break
            if not calculate_aa:
                continue
            fire = land_fire(view, site, side, "Operational bombing")
            owner = view.hexes.get(site, {}).get("owner_side")
            if fire["unconfirmed_organic"]:
                raise ValueError(f"Review unknown organic AA at {view.mapped_hex_reference(site)} before resolving the route.")
            if fire["sources"] and owner not in ("axis", "allied"):
                raise ValueError("Confirm hex ownership where outbound AA could cause an aircraft loss.")
            if contact := resolve_airlift_fire(fire, profiles, roll):
                contacts.append({**contact, "index": index, "owner": owner})
                if airlift_disrupted(contact):
                    arrived = False
                    for uid, loss in airlift_aa_losses(contact).items():
                        if loss >= profiles[uid]["steps"]:
                            current[uid] = None
                        else:
                            unit, _ = flipped_instance(current[uid], view.counter_project_dir)
                            if aircraft_wing_size(definitions[unit["type_id"]], unit["active_face"]) != to_fraction("1/2"):
                                raise ValueError("A one-step loss needs a reviewed reduced aircraft face.")
                            current[uid] = unit
                    break
        if digits is not None and next(digits, None) is not None:
            raise ValueError("Supply one die face per rolled outbound AA die.")
        return {"path": [list(site) for site in path], "contacts": contacts, "arrived": arrived}, current

    def fly(self, aircraft_ids, ground_id, destination, *, ruling, outbound_waypoints=None,
            outbound_aa_faces=None, escorts=(), interceptions=None):
        aircraft, cargo, side, points, loads = self.load(aircraft_ids, ground_id)
        view = self.view
        if not isinstance(escorts, (list, tuple)) or any(not isinstance(uid, str) for uid in escorts):
            raise ValueError("Select the escort aircraft from the departure base.")
        order = sortie(view, side, "air_transport", [*(unit["unit_id"] for unit in aircraft), *escorts], destination)
        origin = cargo["hex_key"]
        maximum = min(to_fraction(load["printed_range"]) for load in loads) * 2
        runway = destination in self.airbases() and self.runway_landing(destination, side, cargo, loads)
        water = not runway and self.water_landing(destination, side, loads)
        if destination == origin or not (runway or water):
            raise ValueError("Select a usable friendly airbase or an eligible open-water landing hex. Air Landing restrictions still apply.")
        if not ruling.strip():
            raise ValueError("Record the airlift's operating conditions.")
        path = (self.outbound_path(origin, destination, outbound_waypoints, aircraft, maximum)
                if outbound_waypoints is not None else None)
        distance = len(path) - 1 if path else self.flight_distances(origin, [destination], maximum, aircraft).get(destination)
        if distance is None:
            raise ValueError("Review airlift range and neutral overflight permission along the route.")
        quote = self.quote(cargo, points, loads, destination, distance)
        route = fighter_route = interception = None
        if escorts or interceptions:
            if not path:
                raise ValueError("Enter the outbound route for the escorted or intercepted airlift.")
            interception = AirliftInterception(self, path, side, aircraft, escorts, interceptions or {})
        aa_enabled = effective_option(view.turn_state["rules_profile"]["options"], "mid_course_aa")
        survivors = {unit["unit_id"]: unit for unit in aircraft}
        if path and (aa_enabled or interception):
            evidence, survivors = self.outbound_defence(path, side, aircraft, outbound_aa_faces, interception,
                                                        calculate_aa=aa_enabled)
            if aa_enabled:
                route = evidence
        if interception:
            fighter_route = interception.receipt()
        stopped_by = ("interception" if fighter_route and fighter_route["stopped"] else
                      "AA" if route and not route["arrived"] else None)
        arrived = stopped_by is None
        window = view.movement_window()
        prior = view.committed_movement(cargo) or {}
        factor = MOVEMENT_MODE_MULTIPLIERS[quote["mode"]]
        spent = view.movement_points_spent(cargo) + quote["tactical_mp"] * factor
        after_cargo = {**cargo, "hex_key": destination,
                       "stack_order": max((unit["stack_order"] for unit in view.units.values()
                                           if unit["hex_key"] == destination), default=-1) + 1,
                       "ground_movement": {**prior, "window": window, "mode": quote["mode"], "spent": str(spent)}}
        if not arrived:
            after_cargo = cargo
        snapshots = [(cargo, after_cargo)]
        flights = [(unit, "airlift") for unit in aircraft]
        if interception:
            flights.extend(interception.participants.values())
        for unit, kind in flights:
            survivor = survivors[unit["unit_id"]]
            mission = {"kind": kind, "player_turn": window[:2]}
            snapshots.append((unit, {**survivor, "last_air_mission": mission} if survivor else None))
        changes = [{"unit_id": before["unit_id"], "before": deepcopy(before), "after": deepcopy(after)}
                   for before, after in snapshots]
        owner = view.hexes[destination].get("owner_side")
        owners = []
        if arrived and owner != side:
            _, claimant = view.assess_hex_occupation(destination, moving_unit=after_cargo)
            if claimant == side:
                owners.append({"key": list(destination), "before": owner, "after": side})
                from game.resource_logistics import stage_stock_capture

                stage_stock_capture(view, owners, (after_cargo,))
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                   for change in changes if change["after"] is not None}
        payload = {
            "window": window, "side": side, "distance": distance, "aircraft_loads": loads,
            "load": str(points), "ruling": ruling.strip(),
            "counter_changes": changes, "ownership_changes": owners, **({"water_landing": True} if water else {}),
            **quote, **order,
        }
        if route:
            payload.update(outbound_aa=route, destination=list(destination))
        if fighter_route:
            payload.update(outbound_atac=fighter_route, destination=list(destination))
        description = (f"{cargo['name']} airlifted to {view.mapped_hex_reference(destination)} · {distance} hexes"
                       if arrived else f"{cargo['name']} · airlift stopped by outbound {stopped_by}")
        append_event(view.action_history, "air_transport", payload, description)
        view.selected_hex_key = destination if arrived else origin
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.apply_hex_ownership(owners, "after")
        view.stack_changed.emit()
        view.history_changed.emit()
        return payload
