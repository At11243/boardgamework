"""Apply Order No. 227 to campaign initiative and reviewed Soviet movement."""

from itertools import pairwise

from game.action_history import append_event
from maps.hex_model import projected_hex_distance
from rules.artillery_effects import artillery_kind
from rules.movement import classify_campaign_movement
from rules.soviet_special_units import verified_soviet_ground
from rules.soviet_politics import (
    ORDER_227, ORDER_270, ROSTOV_CORE, SOVIET_MOVEMENT_WINDOWS, STALINGRAD_CORE, STAVKA_WITHDRAWAL, VORONEZH_CORE,
    active_order_227, active_order_270, stavka_limit, stavka_outcome, validate_soviet_order_history,
)
from rules.turn_sequence import non_phasing_side, pending_ground_attacks, phasing_side


def politics_history(view):
    history = view.action_history
    return history["entries"][:history["cursor"]]


def order_227_status(view):
    entries = politics_history(view)
    if active_order_227(entries):
        return "Active"
    return "Ended on Soviet recovery of initiative" if any(row["kind"] == ORDER_227 for row in entries) else "Available once in 1942"


def order_270_status(view):
    entries = politics_history(view)
    turn = view.turn_state["game_turn"]
    if active_order_270(entries, turn):
        return "Active"
    return "Expired" if any(row["kind"] == ORDER_270 for row in entries) else "Available once through September II 1941"


def recorded_combat_withdrawal(view, attack_id):
    window = view.movement_window()
    return next((entry["payload"] for entry in reversed(politics_history(view))
                 if entry["kind"] == STAVKA_WITHDRAWAL and entry["payload"]["window"] == window
                 and entry["payload"].get("attack_id") == attack_id), None)


def check_combat_withdrawal(view, attack_id, *, paths=()):
    row = recorded_combat_withdrawal(view, attack_id)
    if row is None:
        return
    if row["roll"]["value"] >= 4:
        raise ValueError("Order No. 270 denied this retreat. Use the combat result controls to stage the additional "
                         "4 Soviet SP and 1 eligible Axis SP of losses.")
    if any(len(path) > 2 for path in paths):
        raise ValueError("Order No. 270 permits one retreat hex. Use Record Manual Outcome if ordinary retreat requires more.")


def soviet_ground(view, definition):
    return verified_soviet_ground(definition) and view.campaign_unit_side(definition) == "allied"


def issue_order_227(view, *, confirmed, ruling):
    turn = view.turn_state
    window = view.movement_window()
    if (not view.board_records or view.history_blocked() or turn["at_game_turn_start"] or turn["year"] != 1942
            or phasing_side(turn) != "allied" or window[2] != "initial_supply_and_events"
            or confirmed is not True or not ruling.strip()):
        raise ValueError("Issue Order No. 227 once in the Soviet Initial Phase of 1942 with reviewed evidence.")
    if any(view.hexes.get(key, {}).get("owner_side") != "axis" for key in (*VORONEZH_CORE, *ROSTOV_CORE)):
        raise ValueError("Axis ownership is required across the reviewed Voronezh and Rostov city hexes.")
    distances = view.hex_distances(STALINGRAD_CORE, 5)
    enemies = view.enemy_ground_hexes("allied", view.load_unit_definitions_lookup())
    nearby = [(distances[key], key) for key in enemies if key in distances]
    if not nearby:
        raise ValueError("Verified Axis ground forces must be within five hexes of Stalingrad.")
    distance, approach = min(nearby)
    row = {"window": window, "date": [turn[key] for key in ("year", "month", "half")],
           "approach": list(approach), "distance": distance, "ruling": ruling.strip()}
    append_event(view.action_history, ORDER_227, row, "Soviet Order No. 227 issued")
    view.history_changed.emit()
    view.stack_changed.emit()
    return row


def issue_order_270(view, *, confirmed, ruling):
    turn, window = view.turn_state, view.movement_window()
    if (not view.board_records or view.history_blocked() or turn["at_game_turn_start"] or turn["year"] != 1941
            or turn["month"] > 9 or phasing_side(turn) != "allied" or window[2] != "initial_supply_and_events"
            or confirmed is not True or not ruling.strip()):
        raise ValueError("Issue Order No. 270 once in the Soviet Initial Phase through September II 1941.")
    row = {"window": window, "date": [turn[key] for key in ("year", "month", "half")], "ruling": ruling.strip()}
    append_event(view.action_history, ORDER_270, row, "Soviet Order No. 270 issued · six Game Turns, four with a CEV bonus")
    view.history_changed.emit()
    view.stack_changed.emit()
    return row


def record_stavka_withdrawal(view, threat, *, confirmed, ruling, manual_faces=None):
    window = view.movement_window()
    forced = window[2] == "combat_resolution"
    side = non_phasing_side(view.turn_state) if forced or window[2] == "reaction_movement" else phasing_side(view.turn_state)
    entries = politics_history(view)
    order = ORDER_270 if active_order_270(entries, window[0]) else ORDER_227 if active_order_227(entries) else None
    if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"] or side != "allied"
            or not (window[2] in SOVIET_MOVEMENT_WINDOWS or forced and order == ORDER_270) or not order
            or confirmed is not True or not ruling.strip()):
        raise ValueError("The Soviet action must be covered by an active political order and applicable movement or combat substep.")
    definitions = view.load_unit_definitions_lookup()
    if threat not in view.enemy_ground_hexes("allied", definitions):
        raise ValueError("Enter the hex of the verified Axis ground force this stack intends to withdraw from.")
    origin = view.selected_hex_key
    ids = sorted(uid for uid, unit in view.units.items() if unit["hex_key"] == origin and origin
                 and soviet_ground(view, definitions.get(unit["type_id"], {})))
    if not ids or origin == threat:
        raise ValueError("Select the Soviet stack from which the withdrawal is intended.")
    if order == ORDER_270:
        if threat not in view.hex_distances((origin,), 3):
            raise ValueError("Order No. 270 applies only within three hexes of the Axis force.")
        if not any(unit["hex_key"] == threat and definition.get("counter_category") == "Ground unit"
                   and view.campaign_unit_side(definition) == "axis"
                   and view.ground_supply_status(unit) in ("General", "Offensive", "E1", "E2")
                   for unit in view.units.values() if (definition := definitions.get(unit["type_id"], {}))):
            raise ValueError("Confirm an un-isolated Axis ground counter at the threat hex in Supply Review.")
    row = {"window": window, "origin": list(origin), "threat": list(threat), "units": ids, "ruling": ruling.strip(), "order": order}
    if forced:
        attacks = [item["attack_id"] for item in pending_ground_attacks(view.turn_state) if tuple(item["target_hex"]) == origin]
        if len(attacks) != 1:
            raise ValueError("Select the Soviet target hex of one pending Axis attack with a forced retreat.")
        row["attack_id"] = attacks[0]
    validate_soviet_order_history([*entries, {"kind": STAVKA_WITHDRAWAL, "payload": row}])
    number = "270" if order == ORDER_270 else "227"
    roll = view.dice_service.roll("1D10", manual_faces=manual_faces, purpose=f"Order No. {number} retreat review")
    row.update(roll=roll, outcome=stavka_outcome(roll["value"], order))
    append_event(view.action_history, STAVKA_WITHDRAWAL, row, f"Order No. {number} · {row['outcome']}")
    view.history_changed.emit()
    view.stack_changed.emit()
    return row


def soviet_order_movement_rating(view, unit, definition, info=None):
    if view.movement_window()[2] != "movement_ground_and_air" or not soviet_ground(view, definition):
        return None
    if view.ground_supply_status(unit) not in ("E1", "E2", "U1", "U2", "U3"):
        return None
    entries = politics_history(view)
    if not (active_order_227(entries) or active_order_270(entries, view.turn_state["game_turn"])):
        return None
    face = view.effective_unit_face(unit)
    if info is None:
        info = classify_campaign_movement(definition, unit, active_face=face).get("value") or {}
    ground = (definition.get("ground") or {}).get(face, {})
    kind = ground.get("unit_type_override") or definition.get("unit_type") or ""
    descriptors = ground.get("descriptors") or (definition.get("faces") or {}).get(face, {}).get("descriptors") or ()
    if (info.get("effective_base_ma") and not info.get("is_rail_only") and not info.get("is_motorised")
            and not info.get("is_semi_motorised") and not artillery_kind(kind, descriptors)):
        return 3
    return None


def stavka_constraint(view, uid, *, active_steps=0):
    """Return a path check for one reviewed voluntary withdrawal in this substep."""
    entries = politics_history(view)
    if not (active_order_227(entries) or active_order_270(entries, view.turn_state["game_turn"])):
        return None
    window = view.movement_window()
    prior_steps = active_steps
    for entry in reversed(entries):
        kind, row = entry["kind"], entry.get("payload") or {}
        if kind == STAVKA_WITHDRAWAL and row["window"] == window and uid in row["units"]:
            break
        if kind == "move" and entry.get("unit_id") == uid and entry.get("after", {}).get("ground_movement", {}).get("window") == window:
            prior_steps += max(0, len(entry.get("movement_route", {}).get("path", ())) - 1)
        elif (kind in ("stack_move", "river_ferry") and row["window"] == window
              and any(change["unit_id"] == uid for change in row["counter_changes"])):
            prior_steps += 1
        elif kind == "rail_move" and row["window"] == window and row["counter_change"]["unit_id"] == uid:
            prior_steps += len(row["path"]) - 1
    else:
        return None
    limit = stavka_limit(row["roll"]["value"], row.get("order", ORDER_227))
    if limit is None:
        return None
    threat = tuple(row["threat"])
    grid, tx, ty = view.hex_key_geometry(threat)
    distances = {threat: 0}

    def distance(site):
        if site not in distances:
            _, x, y = view.hex_key_geometry(site)
            distances[site] = projected_hex_distance(grid, (tx, ty), (x, y))
        return distances[site]

    def check(path):
        for start, end in pairwise(path):
            near, far = distance(start), distance(end)
            if near is None or far is None:
                return "Review the STAVKA withdrawal direction across this map join."
            if far > near and limit == 0:
                return "STAVKA denied voluntary withdrawal from the reviewed Axis threat."
            if far > near and prior_steps + len(path) - 1 > limit:
                allowance = "one hex" if limit == 1 else "two hexes"
                return f"STAVKA permits at most {allowance} in this reviewed voluntary withdrawal."
        return ""

    return check
