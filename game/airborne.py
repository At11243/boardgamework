"""Planned and friendly parachute landings, including opposed drops."""
from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.air_transport import AirTransport
from maps.mapping_fields import terrain_component_verified
from rules.airborne import AIRBORNE_PLANNING, disruption_result, parachute_capacity, surprise_combat_drm, surprise_modifier
from rules.foundations import to_fraction
from rules.movement import classify_ground_unit_movement
from rules.turn_sequence import pending_ground_attacks, phasing_side


def airborne_surprise_options(view, attack):
    window = view.movement_window()
    options = {}
    for uid in attack["attacker_ids"]:
        landing = view.units.get(uid, {}).get("airborne_landing")
        modifier = surprise_modifier(landing, window)
        if modifier is not None:
            options[uid] = modifier
    return options


def recorded_airborne_surprise(view, attack):
    history = view.action_history
    return next((entry["payload"] for entry in reversed(history["entries"][:history["cursor"]])
                 if entry["kind"] == "airborne_surprise" and entry["payload"]["attack_id"] == attack["attack_id"]), None)


def resolve_airborne_surprise(view, attack_id, *, manual_faces=None):
    window = view.movement_window()
    attack = next((item for item in pending_ground_attacks(view.turn_state) if item["attack_id"] == attack_id), None)
    if window[2] != "combat_resolution" or not attack or view.history_blocked():
        raise ValueError("Choose a pending attack during Ground Combat Resolution.")
    if recorded_airborne_surprise(view, attack) is not None:
        raise ValueError("Tactical surprise was already rolled for this attack.")
    options = airborne_surprise_options(view, attack)
    if not options:
        raise ValueError("This attack contains no eligible recent airborne landing.")
    uid = max(options, key=options.get)
    modifier = options[uid]
    roll = view.dice_service.roll("1D10", purpose="Airborne tactical surprise", manual_faces=manual_faces)
    drm = surprise_combat_drm(roll["value"], modifier)
    row = {"window": window, "site": attack["target_hex"], "attack_id": attack_id, "unit_id": uid,
           "side": phasing_side(view.turn_state), "modifier": modifier, "roll": roll, "combat_drm": drm,
           "ruling": "R16a 10.M and 10.N.4.d.v, C16 p11", "counter_changes": []}
    label = view.mapped_hex_reference(tuple(row["site"]))
    append_event(view.action_history, "airborne_surprise", row, f"{label} · Airborne surprise {'gained' if drm else 'failed'}")
    view.history_changed.emit()
    return row


def reviewed_parachute_unit(view, uid):
    unit = view.units.get(uid)
    if not unit or unit["hex_key"] is None:
        raise ValueError("Select a reviewed ground counter on the map.")
    definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
    face = view.effective_unit_face(unit)
    classification = classify_ground_unit_movement(definition, active_face=face)
    inputs = classification.get("inputs") or {}
    descriptors = set(inputs.get("descriptors") or ()) | set(definition.get("faces", {}).get(face, {}).get("descriptors") or ())
    if (definition.get("review_status") != "Verified" or classification["status"] != "allowed"
            or (inputs.get("unit_type") != "Airborne" and "Air Droppable" not in descriptors)):
        raise ValueError("Use a reviewed Airborne or Air Droppable active face.")
    return unit, definition


def airborne_target(view, site):
    props = view.map_definitions.get(site, {})
    owner = view.hexes.get(site, {}).get("owner_side")
    if owner not in ("axis", "allied") or not terrain_component_verified(props) or props.get("surface") not in ("Land", "Mixed land/water"):
        raise ValueError("Review the land terrain and Axis or Allied ownership of the drop zone.")
    return owner


class Airborne(AirTransport):
    def plan(self, uid, target, *, ruling):
        view, window = self.view, self.view.movement_window()
        unit, definition = reviewed_parachute_unit(view, uid)
        side = phasing_side(view.turn_state)
        if (view.history_blocked() or window[2] not in AIRBORNE_PLANNING or not ruling.strip()
                or view.campaign_unit_side(definition) != side or airborne_target(view, target) == side
                or view.ground_supply_status(unit) not in ("General", "Offensive")):
            raise ValueError("Plan the hostile drop in the preceding friendly Initial Phase with the unit in General Supply.")
        row = {"window": window, "side": side, "unit_id": uid, "site": list(target),
               "counter_changes": [], "ruling": ruling.strip()}
        append_event(view.action_history, "airborne_plan", row, f"{unit['name']} plans a drop at {view.mapped_hex_reference(target)}")
        view.history_changed.emit()
        return row

    def fly_drop(self, aircraft_ids, ground_id, target, *, modifier, ruling, manual_faces=None):
        view, window = self.view, self.view.movement_window()
        reviewed_parachute_unit(view, ground_id)
        aircraft, cargo, side, load, ratings = self.load(aircraft_ids, ground_id)
        origin = cargo["hex_key"]
        if not ruling.strip() or target == origin or type(modifier) is not int:
            raise ValueError("Select a different drop zone and record its disruption and defense evidence.")
        owner = airborne_target(view, target)
        definitions = view.load_unit_definitions_lookup()
        occupied = False
        for unit in view.units.values():
            if unit["hex_key"] != target:
                continue
            definition = definitions.get(unit["type_id"], {})
            if definition.get("review_status") != "Verified":
                raise ValueError("Review all counters at the drop zone before confirming its occupation.")
            if definition.get("counter_category") == "Ground unit":
                allegiance = view.campaign_unit_side(definition)
                if allegiance not in ("axis", "allied"):
                    raise ValueError("Review the ground force's allegiance before dropping into its hex.")
                occupied |= allegiance != side
        planned = owner != side
        if planned:
            history = view.action_history
            plan = next((entry["payload"] for entry in reversed(history["entries"][:history["cursor"]])
                         if entry["kind"] == "airborne_plan" and entry["payload"]["unit_id"] == ground_id), {})
            if (not plan or plan["window"][0] != window[0] - 1 or plan["side"] != side or tuple(plan["site"]) != target
                    or view.ground_supply_status(cargo) != "Offensive" or view.get_hex_ezoi_level(origin, side) != "None"):
                raise ValueError("A hostile drop needs last turn's plan, Offensive Supply, and a departure clear of enemy influence.")
        maximum = min(to_fraction(item["printed_range"]) for item in ratings) * 2
        distance = self.distances(origin, [target], maximum).get(target, 0)
        capacity = parachute_capacity(distance, ratings)
        if load > capacity:
            raise ValueError(f"Cargo needs {load} SP. The parachute flight carries {capacity} SP.")
        roll = view.dice_service.roll("1D10", purpose="Airborne landing disruption", manual_faces=manual_faces)
        result = disruption_result(roll["value"], modifier, occupied=occupied)
        landed = {"player_turn": window[:2], "result": result, "planned": planned}
        if occupied:
            landed["assault_hex"] = list(target)
        after = None if result == "eliminated" else {
            **cargo, "hex_key": target, "airborne_landing": landed,
            "stack_order": max((unit["stack_order"] for unit in view.units.values() if unit["hex_key"] == target), default=-1) + 1,
        }
        mission = {"kind": "airborne_drop", "player_turn": window[:2]}
        changes = [{"unit_id": ground_id, "before": cargo, "after": after}]
        changes.extend({"unit_id": unit["unit_id"], "before": unit, "after": {**unit, "last_air_mission": mission}}
                       for unit in aircraft)
        owners = []
        if planned and not occupied and result == "normal":
            _, claim = view.assess_hex_occupation(target, moving_unit=after)
            if claim:
                owners.append({"key": list(target), "before": owner, "after": claim})
        pictures = {item["unit_id"]: face_pixmap(item["after"], view.counter_project_dir) for item in changes if item["after"]}
        row = {"window": window, "side": side, "site": list(target), "distance": distance, "planned": planned,
               "occupied": occupied,
               "load": str(load), "capacity": str(capacity), "ratings": ratings,
               "modifier": modifier, "roll": roll, "result": result, "ruling": ruling.strip(),
               "counter_changes": changes, "ownership_changes": owners}
        append_event(view.action_history, "airborne_drop", row, f"{cargo['name']} · {result.replace('_', ' ')}")
        view.apply_combat_counter_snapshots(changes, "after", pictures)
        view.apply_hex_ownership(owners, "after")
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
