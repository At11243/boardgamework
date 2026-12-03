"""Review inputs for the Soviet recovery timeline and Infantry SRP credits."""

from game.action_history import append_event, ownership_changes
from game.ground_special_effects import active_kind
from game.soviet_campaign import MOSCOW_KREMLIN
from game.soviet_politics import politics_history
from rules.foundations import to_fraction
from rules.sides import nationality_key
from rules.soviet_politics import ORDER_227, ROSTOV_CORE, VORONEZH_CORE
from rules.soviet_recovery import MANPOWER_CREDITS, SOVIET_MANPOWER, SOVIET_RECOVERY, SovietRecoveryLedger, manpower_credit
from rules.turn_sequence import initiative_rule, phasing_side


KHARKOV_WEST = ("Map 8", "FB-QF", 30, 92)
MOSCOW_CORE = ("Map 5", "FB-QG", 69, 91)
KHARKOV_HEXES = (KHARKOV_WEST, ("Map 8", "FB-QF", 30, 93))
MOSCOW_HEXES = (MOSCOW_CORE, ("Map 5", "FB-QG", 69, 90))
SOVIET_NAMES = {"soviet union", "soviet", "ussr", "the soviet union"}


def soviet_recovery_state(view):
    return SovietRecoveryLedger(politics_history(view))


def soviet_food_effects(view):
    return soviet_recovery_state(view).food_effects(view.turn_state["game_turn"])


def review_context(view, confirmed, ruling):
    if not view.board_records or view.history_blocked() or confirmed is not True or not ruling.strip():
        raise ValueError("Confirm the campaign conditions and record the supporting evidence.")
    return {"window": view.movement_window(), "ruling": ruling.strip(),
            "date": [view.turn_state[key] for key in ("year", "month", "half")]}


def record_recovery(view, operation, *, confirmed, ruling, enemy_held=None, receipt="", nsp=None, july_hqs=None):
    row = {**review_context(view, confirmed, ruling), "operation": operation}
    if operation == "food_control":
        row["enemy_held"] = enemy_held
        description = "Volga food-area control reviewed"
    elif operation == "food_import":
        row.update(receipt=receipt.strip(), nsp=str(to_fraction(nsp)))
        description = f"Soviet food import · {row['receipt']} · {row['nsp']} NSP"
    else:
        row.update(weather_evidence(view, operation, july_hqs))
        description = {
            "first_snow": "First Moscow snow reviewed",
            "second_snow": "Second Moscow snow and initiative reviewed",
            "spring_clear": "First post-winter Kharkov clearing reviewed",
            "winter_restore": "Soviet winter CEV restored",
        }[operation]
    append_event(view.action_history, SOVIET_RECOVERY, row, description)
    view.history_changed.emit()
    view.stack_changed.emit()
    return row


def weather_evidence(view, operation, july_hqs):
    turn, site = view.turn_state, view.selected_hex_key
    clearing = operation == "spring_clear"
    city = KHARKOV_HEXES if clearing else MOSCOW_HEXES
    reference = "FB-QF:1021" if clearing else MOSCOW_KREMLIN
    anchors = tuple(view.canonical_hex_key(key) for key in city)
    if not turn["weather_determined"] or not all(key[0] in view.board_records for key in anchors):
        raise ValueError("Roll Game Turn weather and load the applicable city board.")
    distance = view.hex_distances(anchors, 15).get(site)
    if distance is None:
        raise ValueError(f"Select a representative hex within 15 hexes of {reference}.")
    weather = view.evaluate_hex_weather(site).get("value") or {}
    if clearing:
        if weather.get("weather") != "G" or weather.get("snow"):
            raise ValueError("A post-winter clearing requires Good weather with no snow in the reviewed hex.")
    elif weather.get("snow") is not True:
        raise ValueError("The selected Moscow-area hex must have recorded snow.")
    row = {"site": list(site), "distance": distance}
    if operation == "second_snow":
        if turn["at_game_turn_start"] and initiative_rule(turn) and "initiative_check" not in turn:
            raise ValueError("Complete this turn's initiative review first.")
        row["soviet_initiative"] = turn["side_order"][0] == "allied"
    if operation == "winter_restore":
        if not all(view.hexes.get(view.canonical_hex_key(key), {}).get("owner_side") == "axis"
                   for key in (*ROSTOV_CORE, *VORONEZH_CORE)):
            raise ValueError("The Axis must own both Rostov and Voronezh.")
        if not any(entry["kind"] == ORDER_227 for entry in politics_history(view)):
            raise ValueError("Order No. 227 must have been enacted.")
        row["july_hqs"] = july_hqs
    return row


def record_manpower(view, kind, *, theatre, service, confirmed, ruling, manual_faces=None):
    row = review_context(view, confirmed, ruling)
    if view.turn_state["at_game_turn_start"] or phasing_side(view.turn_state) != "allied":
        raise ValueError("Post Soviet manpower during the Soviet Player Turn.")
    service, theatre = nationality_key(service), nationality_key(theatre)
    if not service or not theatre:
        raise ValueError("Enter the receiving Red Army service and theatre.")
    site = view.selected_hex_key
    row.update(kind=kind, service=service, theatre=theatre, counter_changes=[])
    if kind == "Partisan":
        unit = view.units.get(view.selected_unit_id) or {}
        definition = view.load_unit_definitions_lookup().get(unit.get("type_id"), {})
        if not partisan_band(view, unit, definition) or unit["hex_key"] != site:
            raise ValueError("Select a verified Soviet partisan band on the map.")
        row["counter_changes"] = [{"unit_id": unit["unit_id"], "before": unit, "after": None}]
        description = f"{unit['name']} disbanded for Soviet manpower"
    else:
        row["source_id"] = eligible_liberation(view, site, kind)
        description = f"Liberation manpower at {view.mapped_hex_reference(site)}"
    row["site"] = list(site)
    if kind == "KZ or EZ":
        if any(entry["kind"] == SOVIET_MANPOWER and tuple(entry["payload"]["site"]) == site
               and entry["payload"]["kind"] != "Partisan" for entry in politics_history(view)):
            raise ValueError("This liberated hex already posted Soviet manpower.")
        row["roll"] = view.dice_service.roll("1D10", manual_faces=manual_faces, purpose="KZ or EZ liberation manpower")
    credit = manpower_credit(kind, row.get("roll", {}).get("value"))
    row["credit"] = str(credit)
    append_event(view.action_history, SOVIET_MANPOWER, row, f"{description} · {credit} Infantry SRP")
    view.apply_combat_counter_snapshots(row["counter_changes"], "after", {})
    view.history_changed.emit()
    view.stack_changed.emit()
    return row


def partisan_band(view, unit, definition):
    if (unit.get("hex_key") is None or unit.get("naval_cargo") or unit.get("mission")
            or definition.get("review_status") != "Verified" or view.campaign_unit_side(definition) != "allied"
            or nationality_key(definition.get("nationality") or "") not in SOVIET_NAMES):
        return False
    face = view.effective_unit_face(unit)
    labels = [active_kind(definition, face), *((definition.get("faces") or {}).get(face, {}).get("descriptors") or ())]
    return any(nationality_key(label or "") in ("partisan", "partisans", "partisan band") for label in labels)


def eligible_liberation(view, site, kind):
    if site is None or view.hexes.get(site, {}).get("owner_side") != "allied":
        raise ValueError("Select a liberated, Allied-controlled hex.")
    if kind != "KZ or EZ":
        props = view.map_definitions.get(site, {})
        settlement = (props.get("settlement") or {}).get("type")
        if (kind not in MANPOWER_CREDITS or settlement != kind
                or "Verified" not in (props.get("review_status"), props.get("details_review_status"))
                or nationality_key(view.starting_nationality(site) or "") not in SOVIET_NAMES):
            raise ValueError("Match the verified settlement class in a reviewed 1941 Soviet hex.")
    for entry in reversed(politics_history(view)):
        change = next((row for row in ownership_changes(entry) if tuple(row["key"]) == site), None)
        if change:
            if change["before"] == "axis" and change["after"] == "allied":
                return entry["action_id"]
            break
    raise ValueError("Record the hex's liberation from Axis control in campaign history first.")
