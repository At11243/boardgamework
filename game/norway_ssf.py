"""Review submarine losses and schedule free Norway Holding Box arrivals."""

from counters.counter_faces import face_pixmap, validate_assignment
from game.action_history import append_event
from rules.norway_ssf import NORWAY_SSF_LOSS, due_norway_ssfs, norway_ssf_pending, norway_ssf_replacement
from rules.sides import nationality_key
from rules.turn_sequence import current_substep, phasing_side


def norway_ssf_candidates(view):
    definitions = view.load_unit_definitions_lookup()
    for uid, unit in view.units.items():
        definition = definitions.get(unit["type_id"], {})
        if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Naval unit"
                or nationality_key(definition.get("nationality") or "") != "germany"
                or nationality_key(definition.get("service") or "") != "kriegsmarine"
                or view.campaign_unit_side(definition) != "axis"
                or any(unit.get(field) for field in ("naval_task_group", "naval_cargo", "naval_port_work"))):
            continue
        assignment = unit.get("face_assignment") or {field: definition.get(field) for field in
                                                     ("front_image", "back_image", "back_appearance", "blank_back_color")}
        faces = [face for face, details in (definition.get("faces") or {}).items()
                 if face in ("front", "back") and details.get("status") == "Full strength"
                 and (definition.get("naval") or {}).get(face, {}).get("ship_type") == "SSF"
                 and (face == "front" or assignment.get("back_appearance") == "Printed image")]
        if len(faces) == 1:
            yield uid, unit, faces[0], assignment


def pending_norway_ssfs(view):
    history = view.action_history
    return norway_ssf_pending(history["entries"][:history["cursor"]])


def record_norway_ssf_loss(view, uid, *, confirmed, evidence):
    if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
            or confirmed is not True or not evidence.strip()):
        raise ValueError("Confirm the resolved loss and the flotilla's existing Norway allocation.")
    candidates = {item[0]: item[1:] for item in norway_ssf_candidates(view)}
    if uid not in candidates:
        raise ValueError("Select a verified German submarine flotilla with a reviewed full-strength face.")
    before, face, assignment = candidates[uid]
    validate_assignment(assignment)
    after = norway_ssf_replacement(before, face, assignment)
    face_pixmap(after, view.counter_project_dir)
    window = view.movement_window()
    change = {"unit_id": uid, "before": before, "after": None}
    row = {"window": window, "side": phasing_side(view.turn_state), "ruling": evidence.strip(),
           "due": window[0] + 4, "replacement": after, "counter_changes": [change]}
    append_event(view.action_history, NORWAY_SSF_LOSS, row, f"Norway SSF lost · {before['name']} · returns GT {row['due']}")
    view.apply_combat_counter_snapshots([change], "after", {})
    view.stack_changed.emit()
    view.history_changed.emit()
    return row["due"]


def norway_ssf_arrivals(view, turn):
    if (turn["at_game_turn_start"] or phasing_side(turn) != "axis"
            or current_substep(turn)["substep_id"] != "initial_administration"):
        return [], {}
    rows = due_norway_ssfs(pending_norway_ssfs(view), turn)
    changes, pixmaps = [], {}
    for row in rows:
        after = row["replacement"]
        uid = after["unit_id"]
        if uid in view.units:
            raise ValueError("A scheduled Norway SSF replacement already exists in the campaign.")
        pixmaps[uid] = face_pixmap(after, view.counter_project_dir)
        changes.append({"unit_id": uid, "before": None, "after": after})
    return changes, pixmaps
