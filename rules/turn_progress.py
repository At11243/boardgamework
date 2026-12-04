"""Stable identities for the manual checklist and its saved acknowledgments."""

from rules.turn_sequence import current_substep


TURN_REMINDER = "turn_reminder"
SOVIET_BREAKOUT = "soviet_breakout"
REMINDER_IDS = {
    "game_turn_start_weather_and_initiative": ("weather", "initiative"),
    "initial_supply_and_events": ("events", "spending", "general_supply"),
    "initial_administration": ("administration", "ground_replacements", "offensive_supply"),
    "initial_air_and_naval_coop": ("air_replacements", "naval_assignments"),
    "movement_pre_airbase_attacks": ("phasing_raid", "nonphasing_raid"),
    "movement_pre_naval_spotting": ("naval_spotting",),
    "movement_naval_segments": ("naval_segments", "naval_cooperation"),
    "movement_ground_and_air": ("ground_movement", "air_missions", "stacking"),
    "combat_declare_all_attacks": ("attacks", "offensive_supply"),
    "combat_cas_and_carpet_bombing": ("phasing_missions", "nonphasing_missions", "resolve_air"),
    "combat_isolation_check": ("isolation",),
    "combat_resolution": ("resolve_attacks", "result_steps"),
    "reaction_movement": ("reaction",),
    "pursuit_movement": ("naval_segments", "ground_pursuit"),
    "air_return": ("air_recovery",),
    "end_player_turn": ("casualties", "spotting_cleanup"),
}


def reminder_window(state):
    return [state["game_turn"], state["player_turn_index"], current_substep(state)["substep_id"]]


def validate_reminder(row):
    if not isinstance(row, dict):
        raise ValueError("Invalid campaign reminder.")
    scope = row.get("window")
    if (not isinstance(scope, list) or len(scope) != 3 or type(scope[0]) is not int or scope[0] < 1
            or type(scope[1]) is not int or scope[1] not in (0, 1)
            or not isinstance(scope[2], str) or not scope[2]
            or not isinstance(row.get("reminder"), str) or not row["reminder"].strip()
            or type(row.get("acknowledged")) is not bool):
        raise ValueError("A reminder acknowledgment needs a Game Turn, player turn and substep.")
    return row


def acknowledged_reminders(history, scope):
    acknowledged = set()
    for entry in history["entries"][:history["cursor"]]:
        if entry["kind"] != TURN_REMINDER or entry["payload"]["window"] != scope:
            continue
        row = entry["payload"]
        if row["acknowledged"]:
            acknowledged.add(row["reminder"])
        else:
            acknowledged.discard(row["reminder"])
    return acknowledged
