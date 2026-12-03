"""Emplacement of printed dual-face artillery under R16a 10.L.10.c.i.3."""
from rules.artillery_effects import artillery_kind


COASTAL_EMPLACEMENT_PHASE = "initial_administration"
EMPLACEMENT_STATES = ("emplacing", "emplaced", "unemplacing")


def coastal_artillery_faces(definition):
    if (definition.get("counter_category") != "Ground unit" or definition.get("review_status") != "Verified"
            or definition.get("back_appearance") != "Printed image"):
        return None
    ground = definition.get("ground") or {}
    for artillery, coastal in (("front", "back"), ("back", "front")):
        mobile, battery = ground.get(artillery) or {}, ground.get(coastal) or {}
        unit_type = mobile.get("unit_type_override") or definition.get("unit_type") or ""
        if (battery.get("format") == "Coastal defense" and mobile.get("format") not in (None, "", "Unknown", "Coastal defense")
                and artillery_kind(unit_type) in ("field", "heavy", "siege")):
            return {"artillery": artillery, "coastal": coastal}
    return None


def validate_emplacement_state(state):
    if not isinstance(state, dict) or state.get("state") not in EMPLACEMENT_STATES:
        raise ValueError("Invalid coastal artillery emplacement state.")
    if state["state"] == "emplaced":
        if "ready_turn" in state:
            raise ValueError("Finished emplacement has no pending work.")
    elif type(state.get("ready_turn")) is not int or state["ready_turn"] < 2:
        raise ValueError("Coastal artillery work requires a full game turn.")


def emplacement_transition(state, face, faces, game_turn):
    """Return the next state and, when work finishes, the face it enables."""
    if state:
        validate_emplacement_state(state)
        phase = state["state"]
    else:
        phase = "emplaced" if face == faces["coastal"] else None
    expected = faces["coastal"] if phase in ("emplaced", "unemplacing") else faces["artillery"]
    if face != expected:
        raise ValueError("The active face must match the coastal artillery's current work.")
    if phase in ("emplacing", "unemplacing"):
        if game_turn < state["ready_turn"]:
            raise ValueError(f"Coastal artillery work is ready on game turn {state['ready_turn']}.")
        return ({"state": "emplaced"}, faces["coastal"]) if phase == "emplacing" else (None, faces["artillery"])
    return {"state": "unemplacing" if phase == "emplaced" else "emplacing", "ready_turn": game_turn + 1}, None


def emplacement_movement_reason(unit):
    if unit.get("coastal_emplacement"):
        return "Use Coastal Artillery to finish un-emplacing this counter before it moves (R16a 10.L.10.c.i.3)."
    return ""
