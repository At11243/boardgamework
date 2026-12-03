"""Player-turn administration for printed coastal artillery faces."""
from counters.counter_faces import face_pixmap, flipped_instance, identified_face
from game.action_history import append_event
from maps.mapping_fields import terrain_component_verified
from rules.coastal_artillery import COASTAL_EMPLACEMENT_PHASE, coastal_artillery_faces, emplacement_transition
from rules.turn_sequence import phasing_side


class CoastalArtillery:
    def __init__(self, view):
        self.view = view

    def record(self, uid):
        view = self.view
        window = view.movement_window()
        unit = view.units.get(uid)
        if not unit or view.history_blocked() or window[2] != COASTAL_EMPLACEMENT_PHASE:
            raise ValueError("Use Coastal Artillery in friendly Initial Administration.")
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
        faces = coastal_artillery_faces(definition)
        side = phasing_side(view.turn_state)
        site = unit["hex_key"]
        if (faces is None or site is None or unit.get("entrained") or view.counter_housed(unit)
                or view.campaign_unit_side(definition) != side
                or view.hexes.get(site, {}).get("owner_side") != side):
            raise ValueError("Choose reviewed dual-face artillery on a friendly coastal hex.")
        props = view.map_definitions.get(site, {})
        if not terrain_component_verified(props) or props.get("surface") != "Mixed land/water":
            raise ValueError("Coastal artillery work requires a verified coastal hex.")
        face = identified_face(unit, unit.get("face_assignment") or definition, view.counter_project_dir)
        state, new_face = emplacement_transition(unit.get("coastal_emplacement"), face, faces, window[0])
        if new_face:
            updated, pixmap = flipped_instance(unit, view.counter_project_dir)
        else:
            updated = dict(unit)
            pixmap = face_pixmap(unit, view.counter_project_dir)
        if state is None:
            updated.pop("coastal_emplacement", None)
        else:
            updated["coastal_emplacement"] = state
        changes = [{"unit_id": uid, "before": unit, "after": updated}]
        label = {"emplacing": "Began emplacement", "emplaced": "Completed emplacement", "unemplacing": "Began un-emplacement"}
        note = f"{label[state['state']] if state else 'Completed un-emplacement'} · {unit['name']}"
        append_event(view.action_history, "coastal_emplacement", {
            "window": window, "site": list(site), "side": side, "faces": faces, "from_face": face,
            "ruling": "Reviewed coastal artillery faces, terrain and friendly ownership.", "counter_changes": changes,
        }, note)
        view.apply_combat_counter_snapshots(changes, "after", {uid: pixmap})
        view.stack_changed.emit()
        view.history_changed.emit()
        return note
