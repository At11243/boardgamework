"""Derive C16 pp34–35 awards from unique, active campaign history actions."""

from collections import defaultdict
from fractions import Fraction

from game.action_history import counter_changes, ownership_changes
from game.national_surrender import WESTERN_NAMES
from rules.air_operations import aircraft_wing_size
from rules.barbarossa_victory import VICTORY_FIRST, VICTORY_LAST, victory_award, victory_date
from rules.foundations import to_fraction
from rules.logistics import supply_balances
from rules.movement import classify_campaign_movement
from rules.partisans import PARTISAN_ALLOCATION
from rules.port_capture import PORT_SHIPPING
from rules.national_surrender import NATIONAL_SURRENDER
from rules.rail_capacity import SOVIET_FACTORY_CAPTURE
from rules.replacements import LOSS_ACTIONS, loss_disposition
from rules.resources import RESOURCE_EVENT
from rules.soviet_fuel import BAKU, BAKU_LOSS
from rules.strategic_strike import STRATEGIC_STRIKE
from rules.national_defection import defection_sides, update_defection_sides
from rules.sides import nationality_key


AIR_LOSSES = {"close_air_support", "airbase_strike", "infrastructure_strike", "air_transport", "air_supply", "airborne_drop",
              "naval_gunfire", STRATEGIC_STRIKE}
NAVAL_LOSSES = {"naval_transit", "convoy_engagement", "coastal_fire", "naval_gunfire", "submarine_patrol",
                PARTISAN_ALLOCATION, PORT_SHIPPING, NATIONAL_SURRENDER}
SHIP_CLASSES = {
    **dict.fromkeys(("BB", "BBV", "BC"), "capital_ship"),
    **dict.fromkeys(("CA", "CAV", "CL", "CLA", "CLM"), "major_warship"),
    **dict.fromkeys(("DD", "DE", "SSF", "NSP", "FAS", "MSF"), "escort_shipping"),
}
AIR_CODES = {"F": "fighter", "B": "b_r_t", "R": "b_r_t", "T": "b_r_t", "A": "a_d", "D": "a_d"}
OPPONENT = {"axis": "allied", "allied": "axis"}


def action_date(row):
    return [row[key] for key in ("year", "month", "half")]


def combat_quantity(view, entry, change, definition, face):
    uid = change["unit_id"]
    after = change["after"]
    kind, row = entry["kind"], entry["payload"]
    unit_type = (definition.get("unit_type") or "").casefold()
    category = definition.get("counter_category")
    if category == "Ground unit" and (kind in LOSS_ACTIONS or kind == PARTISAN_ALLOCATION):
        if after and view.effective_unit_face(after) == face:
            return None
        if kind in LOSS_ACTIONS and loss_disposition(entry, uid) == "retreat_stacking":
            return None
        if unit_type == "army hq" and after is None:
            return "army_hq", 1
        details = classify_campaign_movement(definition, change["before"], active_face=face).get("value") or {}
        if details.get("is_motorised"):
            award = "motorised"
        elif "infantry" in unit_type:
            award = "infantry"
        else:
            return None
        losses = [item for field in ("replacement_losses", "casualties") for item in row.get(field, [])]
        quantity = next((item.get("sp") for item in losses if item["unit_id"] == uid), change.get("sp"))
        if kind == PARTISAN_ALLOCATION:
            quantity = sum(to_fraction(item["sp"]) for result in row.get("cargo_results", {}).values()
                           for item in result["ground"] if item["unit_id"] == uid)
        if quantity and to_fraction(quantity) > 0:
            return award, quantity
    if category == "Air unit" and kind in AIR_LOSSES:
        code = definition.get("aircraft", {}).get(face, {}).get("aircraft_type_code", "")
        before_wings = aircraft_wing_size(definition, face)
        after_wings = aircraft_wing_size(definition, view.effective_unit_face(after)) if after else 0
        if code in AIR_CODES and before_wings and after_wings is not None and before_wings > after_wings:
            return AIR_CODES[code], 2 * (before_wings - after_wings)
    if category == "Naval unit" and kind in NAVAL_LOSSES:
        if kind == PORT_SHIPPING and row.get("results", {}).get(uid, {}).get("outcome") not in ("scuttled", "sunk"):
            return None
        if kind == NATIONAL_SURRENDER and (row["operation"] != "fleet_arrival"
                                           or row["fleet_result"] != "scuttle_at_nearest_neutral"):
            return None
        ratings = definition.get("naval", {}).get(face, {})
        code = ratings.get("ship_type")
        if code == "NSP":
            capacity = (ratings.get("capacity_code") or "").removesuffix("D")
            if capacity.isdecimal():
                losses = (after.get("nsp_losses", 0) if after else int(capacity)) - change["before"].get("nsp_losses", 0)
                if losses > 0:
                    return "escort_shipping", losses
        elif after is None and code in SHIP_CLASSES:
            status = definition.get("faces", {}).get(face, {}).get("status")
            if code not in ("FAS", "MSF") or status == "Full strength":
                return SHIP_CLASSES[code], 1
    return None


def automatic_awards(view, entries):
    definitions = view.load_unit_definitions_lookup()
    lp_losses = defaultdict(int)
    if any((entry["kind"] == RESOURCE_EVENT and entry["payload"]["operation"] == "capture")
           or any(change.get("stock_capture") for change in ownership_changes(entry)) for entry in entries):
        ledger = supply_balances(entries, resource_ledger=True)
        for (source, side, _), thirds in ledger.lp_captures.items():
            lp_losses[source, side] += thirds
    live_units = {}
    turn_dates = {view.turn_state["game_turn"]: action_date(view.turn_state)}
    for entry in entries:
        row = entry.get("payload")
        if not isinstance(row, dict):
            continue
        for field in ("before_turn", "after_turn"):
            if turn := row.get(field):
                turn_dates[turn["game_turn"]] = action_date(turn)
    fallback_date = turn_dates[min(turn_dates)]
    baku = view.canonical_hex_key(BAKU)
    awarded_baku = False
    oil_fields = {}
    political_sides = defection_sides(entries)
    for entry in entries:
        kind, row = entry["kind"], entry.get("payload")
        update_defection_sides(political_sides, entry)
        if kind == STRATEGIC_STRIKE:
            if row["operation"] in ("oil", "berlin") and row["side"] == "allied" and row["hits"]:
                category = "oil_hit" if row["operation"] == "oil" else "berlin_hit"
                yield (entry["action_id"], category, "allied", victory_award(category, "allied", row["date"], row["hits"]),
                       row.get("name", "Berlin"))
        control = ownership_changes(entry)
        convoy_scattered = False
        if kind == "convoy_engagement":
            shipping = [definitions.get(live_units.get(uid, {}).get("type_id"), {}) for uid in row["lift"]]
            convoy_scattered = bool(shipping) and all(
                definition.get("review_status") == "Verified"
                and nationality_key(definition.get("nationality") or "") in WESTERN_NAMES
                and view.campaign_unit_side(definition) == "allied" for definition in shipping)
        for change in counter_changes(entry):
            uid = change["unit_id"]
            if change["after"] is not None:
                live_units[uid] = change["after"]
            else:
                live_units.pop(uid, None)
        if kind in ("place", "move", "flip"):
            after = entry.get("after") or {}
            before = entry.get("before") or {}
            unit = after or before
            definition = definitions.get(unit.get("type_id"), {})
            if definition.get("review_status") == "Verified" and definition.get("unit_type") == "Oil Field":
                uid = unit["unit_id"]
                if after.get("hex_key") is not None:
                    oil_fields[uid] = (tuple(after["hex_key"]), definition.get("designation") or after["name"])
                else:
                    oil_fields.pop(uid, None)
        if kind not in (*LOSS_ACTIONS, *AIR_LOSSES, *NAVAL_LOSSES, SOVIET_FACTORY_CAPTURE, BAKU_LOSS):
            if not control:
                if kind == "turn_advance":
                    fallback_date = action_date(row["after_turn"])
                continue
        date = turn_dates.get(row.get("window", row.get("player_turn", [None]))[0]) if isinstance(row, dict) else None
        if isinstance(row, dict) and row.get("before_turn"):
            date = action_date(row["before_turn"])
        if date is None and control:
            date = fallback_date
        if date is None or not VICTORY_FIRST <= victory_date(date) <= VICTORY_LAST:
            continue
        candidates = []
        if convoy_scattered:
            candidates.append(("convoy_scatter", "axis", 1, row["before_groups"][1]["name"]))
        for side in ("axis", "allied"):
            if thirds := lp_losses[entry["action_id"], side]:
                candidates.append(("logistics_points", side, Fraction(thirds, 3), "Enemy LP captured or destroyed"))
        for change in control:
            if OPPONENT.get(change["before"]) != change["after"] or change["after"] not in OPPONENT:
                continue
            site = tuple(change["key"])
            if site == baku:
                awarded_baku |= change["after"] == "axis"
                candidates.append(("oil", change["after"], 1, "Baku oil facility"))
            else:
                for label in sorted({label for location, label in oil_fields.values() if location == site}):
                    candidates.append(("oil", change["after"], 1, label))
        if kind == BAKU_LOSS and not awarded_baku:
            awarded_baku = True
            candidates.append(("oil", "axis", 1, "Baku oil facility"))
        if kind == SOVIET_FACTORY_CAPTURE:
            unit = row["counter_changes"][0]["before"]
            candidates.append(("factory", row["side"], 1, unit["name"]))
        if kind in (*LOSS_ACTIONS, *AIR_LOSSES, *NAVAL_LOSSES):
            for change in counter_changes(entry):
                before = change["before"]
                definition = definitions.get(before["type_id"], {}) if before else {}
                if definition.get("review_status") != "Verified":
                    continue
                nation = nationality_key(definition.get("nationality") or "")
                affiliation = before.get("naval_owner") or political_sides.get(nation) or view.campaign_unit_side(definition)
                side = OPPONENT.get(affiliation)
                if side and (credit := combat_quantity(view, entry, change, definition, view.effective_unit_face(before))):
                    category, quantity = credit
                    candidates.append((category, side, quantity, before["name"]))
        for category, side, quantity, label in candidates:
            yield entry["action_id"], category, side, victory_award(category, side, date, quantity), label
