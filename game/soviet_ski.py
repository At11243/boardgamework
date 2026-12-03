"""City conversion of a verified Soviet ski/light infantry pair."""

from counters.counter_faces import flipped_instance, identified_face
from game.action_history import append_event
from game.ground_special_effects import active_kind
from game.national_supply import reviewed_soviet_city
from rules.soviet_special_units import SKI_CONVERSION_CITIES, SKI_CONVERSION_PAIRS, SOVIET_SKI_CONVERSION, verified_soviet_ground
from rules.turn_sequence import phasing_side


def convert_ski_face(view, uid):
    unit = view.units[uid]
    site = unit["hex_key"]
    definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
    pair = SKI_CONVERSION_PAIRS.get(unit["type_id"])
    faces = definition.get("faces", {})
    if (not pair or not verified_soviet_ground(definition) or definition.get("back_appearance") != "Printed image"
            or any(active_kind(definition, face) != "Light Infantry" for face in ("front", "back"))
            or sum("Ski" in (face.get("descriptors") or ()) for face in (faces.get("front", {}), faces.get("back", {}))) != 1):
        raise ValueError("This counter needs a reviewed ski and light infantry face pair.")
    if (view.history_blocked() or view.turn_state["at_game_turn_start"] or phasing_side(view.turn_state) != "allied"
            or view.campaign_unit_side(definition) != "allied" or unit.get("mission") or unit.get("naval_cargo")):
        raise ValueError("Convert the deployed formation during its Soviet Player Turn.")
    props = view.map_definitions.get(site, {})
    settlement = props.get("settlement") or {}
    city = settlement.get("type")
    reviewed = "Verified" in (props.get("review_status"), props.get("details_review_status")) or reviewed_soviet_city(site, settlement)
    if (city not in SKI_CONVERSION_CITIES
            or not reviewed
            or view.hexes.get(site, {}).get("owner_side") != "allied"):
        raise ValueError("Ski and light infantry conversions require a reviewed friendly Major or Great City.")
    after, pixmap = flipped_instance(unit, view.counter_project_dir)
    kind = "ski" if "Ski" in (faces[after["active_face"]].get("descriptors") or ()) else "light infantry"
    change = {"unit_id": uid, "before": unit, "after": after}
    row = {"window": view.movement_window(), "year": view.turn_state["year"], "site": list(site), "city": city,
           "pair": pair, "from_face": identified_face(unit, after["face_assignment"], view.counter_project_dir),
           "ruling": "R16a 17.C.10.l.vi.2, printed p162 / PDF p164", "counter_changes": [change]}
    label = f"{unit['name']} converted to {kind}"
    append_event(view.action_history, SOVIET_SKI_CONVERSION, row, label)
    view.apply_combat_counter_snapshots([change], "after", {uid: pixmap})
    view.stack_changed.emit()
    view.history_changed.emit()
    return label
