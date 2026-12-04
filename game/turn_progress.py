"""Project the active turn checklist and order handoff from campaign history."""

from game.action_history import append_event
from game.combat_sequence import orders as combat_orders
from game.movement_sequence import orders as movement_orders
from rules.combat_sequence import SUPPORT
from rules.movement_sequence import AIR, PURSUIT, RAIDS, opposite
from rules.turn_progress import REMINDER_IDS, SOVIET_BREAKOUT, TURN_REMINDER, acknowledged_reminders, reminder_window
from rules.turn_sequence import current_substep, phasing_side


def record_reminder(view, reminder, text, acknowledged):
    if not view.board_records or view.history_blocked():
        return False
    scope = reminder_window(view.turn_state)
    checked = acknowledged_reminders(view.action_history, scope)
    if (reminder in checked) == acknowledged:
        return False
    append_event(view.action_history, TURN_REMINDER, {
        "window": scope, "reminder": reminder, "acknowledged": acknowledged, "text": text,
    }, f"{'Acknowledged' if acknowledged else 'Reopened'} reminder · {text}")
    view.history_changed.emit()
    return True


def reminder_rows(view, substep, soviet_breakout):
    rows = list(zip(REMINDER_IDS[substep["substep_id"]], substep["manual_reminders"], strict=True))
    if soviet_breakout:
        rows.append((SOVIET_BREAKOUT, "The active Soviet political order requires surrounded units to attempt to reach un-isolated forces in General Supply."))
    checked = acknowledged_reminders(view.action_history, reminder_window(view.turn_state))
    return [(key, text, key in checked) for key, text in rows]


def acting_label(view):
    substep = current_substep(view.turn_state)
    phase = substep["substep_id"]
    phasing = phasing_side(view.turn_state)
    default = {"phasing": f"{phasing.title()} (Phasing)",
               "non_phasing": f"{opposite(phasing).title()} (Non-Phasing)", "both": "Both Players"}
    if movement := movement_orders(view):
        if movement.naval and movement.current:
            return f"{movement.current.title()} naval movement"
        if phase == PURSUIT:
            return f"{phasing.title()} ground pursuit"
        if movement.air and movement.random:
            if side := movement.next_sortie:
                return f"{side.title()} air missions"
            return default["both"] if movement.current else f"{phasing.title()} phase handoff"
        if side := movement.current:
            if phase == RAIDS and side in movement.sealed and opposite(side) not in movement.ready:
                return f"{opposite(side).title()} raid defenses"
            if phase == AIR and side != phasing:
                return f"{side.title()} air missions · {phasing.title()} ground movement"
            return side.title()
        return f"{phasing.title()} ground movement" if phase == AIR else f"{phasing.title()} phase handoff"
    if phase == SUPPORT and (combat := combat_orders(view)) is not None:
        side = combat.declaring or combat.next_flyer or phasing
        return side.title()
    return default[substep["acting"]]
