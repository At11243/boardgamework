"""Resolve artillery support from the stack holding each gun counter."""
from fractions import Fraction
from rules.artillery_effects import artillery_kind
from rules.foundations import to_fraction
from rules.movement import classify_ground_unit_movement
from rules.turn_sequence import unit_stacking_points


def artillery_stack(view, site, side, definitions, excluded=()):
    roles, support, heavy, unresolved = {}, Fraction(), Fraction(), False
    for uid, unit in view.units.items():
        if unit["hex_key"] != site or uid in excluded:
            continue
        definition = definitions.get(unit["type_id"], {})
        if definition.get("counter_category") != "Ground unit" or view.campaign_unit_side(definition) != side:
            continue
        face = view.effective_unit_face(unit)
        ground = definition.get("ground", {}).get(face, {})
        descriptors = (ground.get("descriptors") or definition.get("faces", {}).get(face, {}).get("descriptors") or ())
        kind = artillery_kind(ground.get("unit_type_override") or definition.get("unit_type") or "", descriptors)
        if kind:
            roles[uid] = kind
        movement = classify_ground_unit_movement(definition, active_face=face)
        info = movement.get("value") or {}
        if kind not in (None, "heavy") or not kind and info.get("is_support_unit"):
            continue
        size = unit_stacking_points(definition, active_face=face)
        if definition.get("review_status") != "Verified" or size["status"] != "allowed" or not kind and movement["status"] != "allowed":
            if not kind:
                unresolved = True
            continue
        value = size["value"]
        points = to_fraction(value["sp"] if isinstance(value, dict) else value)
        if kind:
            heavy += points
        else:
            support += points
    return roles, support, heavy, unresolved
