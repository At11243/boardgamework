"""R16a 14.E transport lift for a phase-start stack."""

from rules.artillery_effects import ground_face_type
from rules.foundations import to_fraction
from rules.movement import GROUND_TRANSPORT_TYPES, classify_campaign_movement
from rules.turn_sequence import unit_stacking_points


def printed_transport_capacity(view, unit, definitions):
    if not unit:
        return None
    definition = definitions.get(unit["type_id"], {})
    face = view.effective_unit_face(unit)
    if (definition.get("counter_category") != "Ground unit" or definition.get("review_status") != "Verified"
            or ground_face_type(definition, face) not in GROUND_TRANSPORT_TYPES or unit.get("demotorised")):
        return None
    raw = definition.get("ground", {}).get(face, {}).get("printed_rating")
    if raw is None or not str(raw).strip().isdecimal() or int(raw) <= 0:
        return None
    return int(raw)


def transport_manifest(view, transport, passengers, definitions, origins):
    capacity = printed_transport_capacity(view, transport, definitions)
    if capacity is None or not passengers or view.movement_window()[2] != "movement_ground_and_air":
        raise ValueError("Choose a ground transport with a reviewed printed rating and passengers during Ground Movement.")
    uid = transport["unit_id"]
    ids = [unit["unit_id"] for unit in passengers]
    if uid in ids or origins.get(uid) is None or any(origins.get(member) != origins[uid] for member in ids):
        raise ValueError("The transport and all passengers must have started Movement stacked together.")
    shares = {}
    for unit in passengers:
        definition = definitions[unit["type_id"]]
        face = view.effective_unit_face(unit)
        traits = classify_campaign_movement(definition, unit, active_face=face).get("value") or {}
        if not traits or any(traits.get(flag) for flag in ("is_motorised", "is_semi_motorised", "is_rail_only")):
            raise ValueError("Choose verified non-motorised ground passengers without rail-only movement.")
        stack = unit_stacking_points(definition, active_face=face, unit=unit, for_transport=True)
        value = stack.get("value")
        if stack["status"] != "allowed" or value is None:
            raise ValueError("Review the transport size of each passenger.")
        points = to_fraction(value["sp"] if isinstance(value, dict) else value)
        if not points:
            raise ValueError("Choose passengers with a reviewed positive transport load.")
        shares[unit["unit_id"]] = str(points)
    if sum(map(to_fraction, shares.values())) > capacity:
        raise ValueError("The passengers exceed the ground transport's printed lift.")

    manifest = {"unit_id": uid, "capacity": capacity, "passengers": shares}
    history = view.action_history
    previous = next((row for entry in reversed(history["entries"][:history["cursor"]]) if entry["kind"] == "stack_move"
                     and (row := entry["payload"])["window"] == view.movement_window()
                     and any(change["unit_id"] == uid for change in row["counter_changes"])), None)
    if any(view.movement_points_spent(unit) for unit in (transport, *passengers)):
        if not previous or previous.get("ground_transport") != manifest:
            raise ValueError("Start motorised movement together or continue with the same transport and passengers.")
        recorded = {change["unit_id"]: change["after"] for change in previous["counter_changes"]}
        if any(unit[key] != recorded[unit["unit_id"]][key] for unit in (transport, *passengers) for key in ("hex_key", "ground_movement")):
            raise ValueError("The transport and passengers must still match the preceding shared movement step.")
    return manifest
