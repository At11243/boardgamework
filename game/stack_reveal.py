"""Record a digital stacking marker and the opposing report permitted by FoW."""

from hashlib import sha256

from counters.counter_state import stack_ids
from game.action_history import append_event
from game.field_fortifications import FieldWorks
from game.ground_reconnaissance import recce_group
from game.ground_special_effects import active_kind, active_points
from rules.armour_engineers import combat_points
from rules.combat_odds import printed_ground_strength
from rules.movement import classify_campaign_movement
from rules.soviet_campaign import calendar_key
from rules.stack_reveals import STACK_REVEAL, fortification_disclosure
from rules.ground_intelligence import GROUND_NIM_CONTACT
from rules.soviet_special_units import SOVIET_SPECIAL_ACTION
from rules.turn_sequence import non_phasing_side, phasing_side
from rules.foundations import effective_option


def ground_stack(view, site, side, definitions):
    return [view.units[uid] for uid in stack_ids(view.units, site)
            if (definition := definitions.get(view.units[uid]["type_id"], {})).get("counter_category") == "Ground unit"
            and view.campaign_unit_side(definition) == side and not view.units[uid].get("naval_cargo")]


def stack_signature(units):
    data = sorted(f"{unit['unit_id']}:{unit['type_id']}:{unit.get('active_face')}" for unit in units)
    return sha256("\n".join(data).encode()).hexdigest()


def stack_history(view):
    history = view.action_history
    return [row for event in history["entries"][:history["cursor"]]
            if (event["kind"] in (STACK_REVEAL, SOVIET_SPECIAL_ACTION, GROUND_NIM_CONTACT)
                and (row := event["payload"]).get("marker_face") in ("H", "R"))]


def visible_stack_markers(view):
    if effective_option(view.turn_state["rules_profile"]["options"], "fog_of_war") == "off":
        return {}
    latest = {tuple(row["marker_site"]): row for row in stack_history(view)}
    if not latest:
        return latest
    definitions = view.load_unit_definitions_lookup()
    active = {}
    for site, row in latest.items():
        units = ground_stack(view, site, row["owner"], definitions)
        if units and site[0] in view.board_records:
            face = row["marker_face"] if stack_signature(units) == row["signature"] else "H"
            active[site] = (face, row["report"] if face == "R" else None)
    return active


def stack_marker_owners(view):
    if effective_option(view.turn_state["rules_profile"]["options"], "fog_of_war") not in ("foggy", "pea_souper"):
        return {}
    return {tuple(row["marker_site"]): row["owner"] for row in stack_history(view)}


def build_reveal(view, destination, category, *, manual_faces=None):
    if category not in ("ASE", "ATE"):
        raise ValueError("Choose one permitted armour disclosure, ASE or ATE.")
    definitions = view.load_unit_definitions_lookup()
    owner = non_phasing_side(view.turn_state)
    units = ground_stack(view, destination, owner, definitions)
    if not units:
        raise ValueError("Select an adjacent opposing ground stack.")
    total, armoured, motorised = [], [], []
    date = calendar_key([view.turn_state[key] for key in ("year", "month", "half")])
    for unit in units:
        definition = definitions[unit["type_id"]]
        if definition.get("review_status") != "Verified":
            total.append(None)
            armoured.append(None)
            motorised.append(None)
            continue
        face = view.effective_unit_face(unit)
        total.append(printed_ground_strength(definition, face, attacking=True))
        points = active_points(definition, face)
        kind = active_kind(definition, face)
        descriptors = ((definition.get("faces") or {}).get(face, {}).get("descriptors") or ())
        armoured.append(None if points is None else combat_points(kind, "Heavy" in descriptors, points, date)[category == "ATE"])
        movement = classify_campaign_movement(definition, unit, active_face=face)
        motorised.append(None if movement["status"] != "allowed" else int(bool(movement["value"]["is_motorised"])))
    works = FieldWorks(view).level(destination)
    props = view.map_definitions.get(destination, {})
    reviewed = "Verified" in (props.get("review_status"), props.get("details_review_status"))
    structures = ["Field works"] if works else []
    if reviewed:
        from game.fortification_operations import port_fort_intact

        if port_fort_intact(view, destination):
            structures.append("Port fortifications")
        from rules.combat_modifiers import reduced_printed_fortifications

        history = view.action_history
        reduced = reduced_printed_fortifications(history["entries"][:history["cursor"]])
        marks = [] if destination in reduced else [
            props.get("fortification"), *((edge or {}).get("fortification") for edge in (props.get("hexsides") or {}).values())]
        structures.extend(mark for mark in marks if mark not in (None, "", "None", "Absent", "Unknown"))
    roll = view.dice_service.roll("1D10", purpose="Ground spotting fortification disclosure", manual_faces=manual_faces)
    disclosure = fortification_disclosure(roll["value"], bool(works), structures)
    def subtotal(values):
        return str(sum(values)) if None not in values else None
    report = {"strength": subtotal(total), "points_kind": category, "points": subtotal(armoured),
              "motorised": None if None in motorised else sum(motorised), "fortifications": disclosure}
    return {"marker_site": list(destination), "owner": owner, "signature": stack_signature(units),
            "marker_face": "R", "roll": roll, "report": report}


def ground_spotting_used(view, uid):
    window = view.movement_window()
    return any(row["window"] == window and uid in row.get("spotters", ()) for row in stack_history(view))


def record_stack_reveal(view, *, mode, destination, category, confirmed, ruling, manual_faces=None):
    window = view.movement_window()
    if (not view.board_records or view.history_blocked() or not confirmed or not ruling.strip()
            or view.turn_state["at_game_turn_start"]
            or effective_option(view.turn_state["rules_profile"]["options"], "fog_of_war") == "off"):
        raise ValueError("Confirm the stack operation in an active Player Turn with Fog of War enabled.")
    site = view.selected_hex_key
    if site is None:
        raise ValueError("Select the friendly ground stack on the map first.")
    side = phasing_side(view.turn_state)
    definitions = view.load_unit_definitions_lookup()
    units = ground_stack(view, site, side, definitions)
    if not units:
        raise ValueError("The selected hex needs a friendly ground stack.")
    row = {"window": window, "site": list(site), "ruling": ruling.strip(), "counter_changes": []}
    if mode == "hide":
        if effective_option(view.turn_state["rules_profile"]["options"], "fog_of_war") not in ("foggy", "pea_souper"):
            raise ValueError("Hidden stacking markers are available in Foggy or Pea Souper mode.")
        if not view.hex_distances((site,), 20).keys() & view.enemy_ground_hexes(side, definitions):
            raise ValueError("Place a stacking replacement marker within twenty hexes of an enemy unit.")
        row.update(marker_site=list(site), marker_face="H", owner=side, signature=stack_signature(units), report=None)
        description = f"Hidden stacking marker at {view.mapped_hex_reference(site)}"
    elif mode == "spot":
        if window[2] != "movement_ground_and_air" or destination not in dict(view.movement_neighbors(site, {})):
            raise ValueError("Ground spotting requires an adjacent stack during the phasing Ground Movement substep.")
        eligible = []
        for unit in units:
            allowance, movement = view.counter_movement_allowance(unit)
            if (movement == "Tactical" and allowance - view.movement_points_spent(unit) >= 2
                    and view.movement_points_spent(unit) > 0 and not ground_spotting_used(view, unit["unit_id"])):
                eligible.append(unit["unit_id"])
        groups = recce_group(view, eligible, side, definitions, set())
        selected = view.selected_unit_id
        if selected in groups["standalone"] and selected not in groups["partisans"]:
            spotters = [selected]
        elif groups["organic"]:
            spotters = groups["organic"][0]
        else:
            raise ValueError("Use an eligible selected recce unit or three co-located divisions after Tactical Movement.")
        row.update(build_reveal(view, destination, category, manual_faces=manual_faces), spotters=spotters)
        description = f"Revealed opposing stacking marker at {view.mapped_hex_reference(destination)}"
    else:
        raise ValueError("Unknown stack reveal operation.")
    append_event(view.action_history, STACK_REVEAL, row, description)
    view.history_changed.emit()
    view.stack_changed.emit()
    view.viewport().update()
    return row
