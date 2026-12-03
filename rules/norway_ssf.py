"""Norway submarine flotilla returns. R16a 17.C.4.e.xiv and Axis OB §11."""

from rules.turn_sequence import current_substep, phasing_side


NORWAY_SSF_LOSS = "norway_ssf_loss"
NORWAY_HOLDING_BOX = {
    "id": "norway-holding-box",
    "kind": "holding",
    "name": "Norway Holding Box",
    "reference": "Norway Holding Box",
    "hex_key": None,
    "source": {"file": "Axis OB PRINT.pdf", "edition": "1.7", "printed_page": 7, "pdf_page": 8},
}


def norway_ssf_replacement(before, face, assignment):
    """A lost flotilla returns at full strength with its stable instance ID."""
    replacement = dict(before)
    for key in (
        "mission", "naval_start_location", "naval_home_port", "naval_readiness", "naval_hits",
        "naval_seaworthy_hits", "naval_emergency_required", "naval_emergency_repair", "naval_port_work",
        "naval_fuel_repair_turns", "naval_ammo_spent", "naval_ngs_spent", "naval_torpedo_spent",
    ):
        replacement.pop(key, None)
    return {**replacement, "hex_key": None, "off_map_location": NORWAY_HOLDING_BOX.copy(),
            "active_face": face, "face_assignment": assignment, "image_path": assignment[f"{face}_image"]}


def due_norway_ssfs(pending, turn):
    if (not turn or turn["at_game_turn_start"] or phasing_side(turn) != "axis"
            or current_substep(turn)["substep_id"] != "initial_administration"):
        return []
    return [row for _, row in sorted(pending.items()) if row["due"] <= turn["game_turn"]]


def norway_ssf_pending(entries):
    pending = {}
    for entry in entries:
        kind = entry["kind"]
        if kind == NORWAY_SSF_LOSS:
            row = entry["payload"]
            uid = row["replacement"]["unit_id"]
            if uid in pending:
                raise ValueError("This flotilla already has a scheduled return.")
            pending[uid] = row
        elif kind == "turn_advance":
            row = entry["payload"]
            due = due_norway_ssfs(pending, row["after_turn"]) if pending else []
            expected = [{"unit_id": item["replacement"]["unit_id"], "before": None, "after": item["replacement"]}
                        for item in due]
            if row.get("norway_ssf_returns", []) != expected:
                raise ValueError("Norway flotilla returns must match the due replacements in the Axis Initial Phase.")
            for change in expected:
                pending.pop(change["unit_id"])
    return pending
