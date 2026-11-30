"""Versioned counter actions with complete instance snapshots and a replay cursor."""
from copy import deepcopy
from datetime import datetime, timezone
from uuid import uuid4
from counters.counter_state import restore_units
from rules import to_fraction, validate_roll, validate_attack_result, validate_turn_state
from rules.combat_odds import (
    DECISIVE_GROUND_RESULTS, GROUND_CRT_COLUMNS, decisive_loss_side, exchange_loss,
    ground_combat_losses, ground_combat_result, ground_combat_row,
)
from rules.hex_control import SIDES
from rules.field_fortifications import FIELD_EVENT, FIELD_PHASE, FieldFortificationLedger, field_contribution
from rules.logistics import logistics_delta, supply_balances
from rules.opening_setup import validate_fortified_region_event
from rules.overrun import OVERRUN_WINDOWS, overrun_loss, overrun_odds
from rules.rail import BRIDGE_RULINGS, GAUGES, RAIL_EVENTS, RAIL_POINTS, RAIL_TYPES, rail_trip_cost
from rules.rail_capacity import (CAPACITY_EVENT, CHART_NETWORKS, CapacityLedger, compact_networks,
                                 extend_journey, valid_network)
from rules.replacements import (BRANCHES, LOSS_ACTIONS, REPLACEMENT_ACTIONS, combat_credit,
                                donation_amounts, loss_disposition, rebuild_cost)
from rules.water_transport import (OPEN_WATER, RAIL_FERRIES, WATER_EVENTS, WATER_SERVICE, WATER_DAMAGE, WATER_MOVE,
                                   WATER_CARGO, WATER_KINDS, WaterLedger, ferry_load, river_mp)
from rules.supply import collapse_modifiers, pending_collapse, validate_collapse_check
from rules.turn_sequence import (
    PHASE_END_STACKING_SUBSTEPS, advance_turn_state, apply_initiative_check, current_substep, initiative_required,
    initiative_rule, record_cleared_overrun, record_ground_combat_complete,
)

COUNTER_ACTIONS = ("place", "flip", "move", "ground_supply", "detrain")
COMBAT_TURN_ACTIONS = ("combat_declaration", "combat_completion")
EVENT_ACTIONS = (
    "dice_roll", "attack_result", "turn_advance", "weather_roll", "initiative_check",
    "hex_ownership", "combat_losses", "combat_retreat", "supply_collapse", "supply_batch",
    "supply_logistics", "combat_advance", "opening_ur", *COMBAT_TURN_ACTIONS,
    "reaction_overrun", "combat_decisive", "ground_overrun", FIELD_EVENT, *REPLACEMENT_ACTIONS, *RAIL_EVENTS, *WATER_EVENTS,
)


def validate_ownership_changes(changes, canonical_key=tuple, hexes=None):
    if not isinstance(changes, list) or not changes:
        raise ValueError("Invalid hex ownership changes.")
    seen = set()
    for change in changes:
        if not isinstance(change, dict):
            raise ValueError("Invalid hex ownership change.")
        key = change.get("key")
        if (not isinstance(key, (tuple, list)) or len(key) != 4
                or not all(isinstance(part, str) for part in key[:2])
                or any(type(part) is not int for part in key[2:])):
            raise ValueError("Invalid hex ownership key.")
        key = canonical_key(key)
        if key in seen or (hexes is not None and key not in hexes):
            raise ValueError("Duplicate or missing hex ownership key.")
        seen.add(key)
        if (any(field not in change or change[field] not in (*SIDES, None)
                for field in ("before", "after")) or change["before"] == change["after"]):
            raise ValueError("Invalid hex ownership transition.")
        change["key"] = list(key)
    return changes


def ownership_changes(entry):
    if entry["kind"] == "hex_ownership":
        return entry["payload"]
    if entry["kind"] in ("combat_advance", "combat_retreat", "combat_decisive", "ground_overrun"):
        return entry["payload"].get("ownership_changes", [])
    return entry.get("ownership_changes", []) if entry["kind"] == "move" else []


def field_fortifications(entries):
    return FieldFortificationLedger(entries, ownership_changes)


def field_site(raw, canonical_key=tuple, hexes=None):
    if (not isinstance(raw, (list, tuple)) or len(raw) != 4
            or not all(isinstance(part, str) for part in raw[:2])
            or not all(type(part) is int for part in raw[2:])):
        raise ValueError("Invalid field fortification hex.")
    key = canonical_key(raw)
    if hexes is not None and key not in hexes:
        raise ValueError("Field fortification hex is missing from the campaign.")
    return key


def validate_field_event(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or row.get("side") not in ("axis", "allied"):
        raise ValueError("Invalid field fortification record.")
    if not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
        raise ValueError("Record the construction or field fortification evidence.")
    window = row.get("window")
    if not isinstance(window, list) or len(window) != 3:
        raise ValueError("Invalid field fortification phase.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    site = field_site(row.get("site"), canonical_key, hexes)
    operation = row.get("operation")
    if operation != "build":
        level = row.get("level")
        if (operation not in ("record", "retain", "remove") or window[2] != FIELD_PHASE
                or type(level) is not int or not 1 <= level <= 4 or row.get("counter_changes")):
            raise ValueError("Invalid Initial Phase fortification ruling.")
        return {**row, "site": site}
    start, levels = (row.get(field) for field in ("from_level", "levels"))
    if (window[2] != "movement_ground_and_air" or type(start) is not int or not 0 <= start <= 3
            or type(levels) is not int or levels not in (1, 2) or start + levels > 4):
        raise ValueError("Build at most two complete field fortification levels in Movement.")
    changes = row.get("counter_changes")
    if not isinstance(changes, list) or not changes:
        raise ValueError("Field construction needs the contributing engineer snapshots.")
    checked, seen, progress = [], set(), to_fraction(0)
    for change in changes:
        if not isinstance(change, dict):
            raise ValueError("Invalid engineer contribution.")
        uid, amount = change.get("unit_id"), change.get("mp")
        rate = to_fraction(change.get("rate"))
        before, after = change.get("before"), change.get("after")
        if (not isinstance(uid, str) or uid in seen or type(amount) is not int or amount <= 0 or rate <= 0
                or any(not isinstance(unit, dict) or unit.get("unit_id") != uid for unit in (before, after))):
            raise ValueError("Each engineer contributes whole MPs once.")
        seen.add(uid)
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[uid]
            after = restore_units([after], canonical_key, hexes)[uid]
        prior = before.get("ground_movement", {})
        same_window = prior.get("window") == window
        spent = to_fraction(prior["spent"]) if same_window else 0
        mode = after.get("ground_movement", {}).get("mode")
        if (mode not in ("Tactical", "Operational", "Administrative")
                or same_window and mode != prior.get("mode")
                or field_site(before.get("hex_key"), canonical_key, hexes) != site
                or after != {**before, "ground_movement": {"window": window, "mode": mode, "spent": str(spent + amount)}}):
            raise ValueError("Engineer snapshots must preserve the hex and unrelated state.")
        progress += to_fraction(amount) / rate
        checked.append({**change, "before": before, "after": after})
    if progress != levels:
        raise ValueError("Engineer contributions must exactly pay for completed field fortification levels.")
    return {**row, "site": site, "counter_changes": checked}


def validate_turn_transition(payload):
    if not isinstance(payload, dict):
        raise ValueError("Invalid turn transition payload.")
    before = validate_turn_state(payload.get("before_turn"))
    after = validate_turn_state(payload.get("after_turn"))
    if before == after:
        raise ValueError("Turn transition before and after states cannot be identical.")
    return {"before_turn": before, "after_turn": after}


def validate_turn_advance_event(payload, canonical_key=tuple, hexes=None):
    transition = validate_turn_transition(payload)
    if "field_decay" in payload:
        before = transition["before_turn"]
        if current_substep(before)["substep_id"] != FIELD_PHASE or advance_turn_state(before) != transition["after_turn"]:
            raise ValueError("Field fortification maintenance occurs in Initial Phase administration.")
        rows = payload["field_decay"]
        if not isinstance(rows, list) or not rows:
            raise ValueError("Invalid field fortification removals.")
        checked, seen = [], set()
        for row in rows:
            if (not isinstance(row, dict) or row.get("side") != before["side_order"][before["player_turn_index"]]
                    or type(row.get("level")) is not int or not 1 <= row["level"] <= 4):
                raise ValueError("Only the owning side's unmaintained field works can lapse.")
            key = field_site(row.get("site"), canonical_key, hexes)
            if key in seen:
                raise ValueError("Duplicate field fortification removal.")
            seen.add(key)
            checked.append({**row, "site": key})
        payload = {**payload, "field_decay": checked}
    if "stacking_review" not in payload:
        return {**payload, **transition}
    before = transition["before_turn"]
    if (current_substep(before)["substep_id"] not in PHASE_END_STACKING_SUBSTEPS
            or advance_turn_state(before) != transition["after_turn"]):
        raise ValueError("A stacking review requires a phase-end transition.")
    rows = payload["stacking_review"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("Invalid recorded phase-end stacking review.")
    review, seen = [], set()
    for finding in rows:
        if not isinstance(finding, dict):
            raise ValueError("Invalid stacking finding.")
        key = finding.get("hex")
        if (not isinstance(key, (tuple, list)) or len(key) != 4
                or any(not isinstance(part, str) for part in key[:2])
                or any(type(part) is not int for part in key[2:])):
            raise ValueError("Invalid stacking review hex.")
        key = canonical_key(key)
        if (key in seen or (hexes is not None and key not in hexes)
                or any(not isinstance(finding.get(field), str) or not finding[field].strip()
                       for field in ("reference", "explanation"))):
            raise ValueError("Duplicate or incomplete stacking review finding.")
        seen.add(key)
        review.append({**finding, "hex": list(key)})
    return {**payload, **transition, "stacking_review": review}


def validate_reaction_overrun(payload, canonical_key=tuple, hexes=None):
    checked = validate_turn_transition(payload)
    before, after = checked["before_turn"], checked["after_turn"]
    known = before.get("cleared_overruns", [])
    entries = after.get("cleared_overruns", [])
    if len(entries) != len(known) + 1 or record_cleared_overrun(before, entries[-1]) != after:
        raise ValueError("A prior overrun record must add one cleared hex during ground movement.")
    if hexes is not None and canonical_key(entries[-1]) not in hexes:
        raise ValueError("The recorded overrun hex is missing from the campaign.")
    return {**payload, **checked}


def validate_ground_overrun(payload, canonical_key=tuple, hexes=None):
    if not isinstance(payload, dict):
        raise ValueError("Invalid ground overrun record.")
    before = validate_turn_state(payload.get("before_turn"))
    after = validate_turn_state(payload.get("after_turn"))
    window = current_substep(before)["substep_id"]

    def key_for(value):
        if (not isinstance(value, (list, tuple)) or len(value) != 4
                or any(not isinstance(part, str) for part in value[:2])
                or any(type(part) is not int for part in value[2:])):
            raise ValueError("Invalid overrun hex key.")
        key = canonical_key(value)
        if hexes is not None and key not in hexes:
            raise ValueError("An overrun hex is missing from the campaign.")
        return key

    target = key_for(payload.get("target"))
    attack_id = payload.get("attack_id")
    if window not in OVERRUN_WINDOWS or (window == "combat_resolution") != (attack_id is not None):
        raise ValueError("The recorded overrun is outside an eligible phase.")
    participants = {}
    for field in ("attackers", "defenders"):
        ids = payload.get(field)
        if (not isinstance(ids, list) or not ids or any(not isinstance(uid, str) for uid in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError("Invalid overrun participants.")
        participants[field] = set(ids)
    attackers, defenders = participants["attackers"], participants["defenders"]
    if attackers & defenders:
        raise ValueError("An overrun counter cannot participate on both sides.")
    if attack_id is not None:
        resolved = before["resolved_attack_ids"]
        attack = next((item for item in before["declared_attacks"] if item["attack_id"] == attack_id), None)
        if (not resolved or attack_id != resolved[-1] or attack is None
                or key_for(attack["target_hex"]) != target or attackers - set(attack["attacker_ids"])):
            raise ValueError("Combat advance overrun must use the latest resolved attack and its attackers.")
    expected_turn = before
    if window == "movement_ground_and_air" and list(target) not in before.get("cleared_overruns", []):
        expected_turn = record_cleared_overrun(before, target)
    if after != expected_turn:
        raise ValueError("The overrun changed unrelated turn state.")

    for flag in ("retreat_first", "weak_defence", "annihilate_attackers", "ends_movement"):
        if type(payload.get(flag)) is not bool:
            raise ValueError("Invalid recorded overrun condition.")
    airborne = payload.get("airborne_stop")
    if (not isinstance(airborne, list) or any(not isinstance(uid, str) or uid not in attackers for uid in airborne)
            or len(set(airborne)) != len(airborne)):
        raise ValueError("Invalid recorded airborne movement stop.")
    review = payload.get("review")
    if not isinstance(review, dict) or (review.get("river_required") and not review.get("river_success")):
        raise ValueError("The overrun needs its site review and any required Major River success.")
    if crossing := review.get("river_check"):
        if not isinstance(crossing, dict):
            raise ValueError("Invalid Major River Success Table record.")
        check = validate_roll(crossing.get("roll"))
        modifier = crossing.get("modifier")
        if (not review.get("river_required") or check["roll_type"] != "1D10"
                or type(modifier) is not int or check["value"] + modifier <= 6):
            raise ValueError("A Major River crossing requires Success Table S.")
    retreat = payload["retreat_first"]
    roll = validate_roll(payload["roll"]) if payload.get("roll") is not None else None
    modes, costs = payload.get("modes"), payload.get("costs")
    if (not isinstance(modes, dict) or set(modes) != attackers or
            any(mode not in ("Tactical", "Operational", "Pursuit", "Road Pursuit") for mode in modes.values())
            or not isinstance(costs, dict) or set(costs) != attackers):
        raise ValueError("Invalid recorded overrun spending.")
    factors = payload.get("factors")
    if not isinstance(factors, list) or len(factors) != 2:
        raise ValueError("Invalid recorded attack and defence factors.")
    odds = overrun_odds(*factors, operational="Operational" in modes.values())
    if odds != to_fraction(payload["odds"]) or (retreat and roll is not None):
        raise ValueError("The recorded overrun odds or dice are inconsistent.")
    required, da = (0, False) if retreat else overrun_loss(odds, payload["attacking_sp"], roll,
                                                            weak_defence=payload["weak_defence"])
    if required != to_fraction(payload["required_sp"]) or da != payload["annihilate_attackers"]:
        raise ValueError("The recorded overrun loss does not match the odds and dice.")
    casualty_sp = {}
    casualties = payload.get("casualties")
    snapshots = payload.get("counter_changes")
    if not isinstance(casualties, list) or not isinstance(snapshots, list):
        raise ValueError("The overrun needs staged casualties and counter snapshots.")
    for change in casualties:
        if not isinstance(change, dict):
            raise ValueError("Invalid recorded attacker casualty.")
        uid = change.get("unit_id")
        points = to_fraction(change.get("sp"))
        if uid not in attackers or uid in casualty_sp or points < 0:
            raise ValueError("Invalid or duplicate attacker casualty.")
        casualty_sp[uid] = points
    if (sum(casualty_sp.values()) < required or (not required and casualty_sp)
            or sum(casualty_sp.values()) > to_fraction(payload["attacking_sp"])):
        raise ValueError("The staged attacker losses do not satisfy the result.")

    seen, checked, origins = set(), [], set()
    for change in snapshots:
        if not isinstance(change, dict) or not isinstance(change.get("path"), list):
            raise ValueError("Invalid overrun counter snapshots or path.")
        uid, old, new = (change.get(field) for field in ("unit_id", "before", "after"))
        if (uid in seen or uid not in attackers | defenders or not isinstance(old, dict) or old.get("unit_id") != uid
                or (new is not None and (not isinstance(new, dict) or new.get("unit_id") != uid))):
            raise ValueError("Invalid overrun counter snapshots.")
        seen.add(uid)
        path = [key_for(item) for item in change["path"]]
        origin = key_for(old["hex_key"])
        if not path or path[0] != origin or len(set(path)) != len(path):
            raise ValueError("Invalid overrun movement or retreat path.")
        if hexes is not None:
            old = restore_units([old], canonical_key, hexes)[uid]
            new = restore_units([new], canonical_key, hexes)[uid] if new is not None else None
        allowed = {"hex_key", "stack_order", "active_face", "face_assignment", "image_path"}
        if uid in attackers:
            origins.add(origin)
            if origin == target or (new is None and (uid not in casualty_sp or len(path) != 1)):
                raise ValueError("An attacker must enter the overrun hex or be eliminated.")
            if new is not None:
                if key_for(new["hex_key"]) != target or path != [origin, target] or da and uid in casualty_sp:
                    raise ValueError("Invalid surviving overrun attacker.")
                if uid not in casualty_sp:
                    allowed -= {"active_face", "face_assignment", "image_path"}
                allowed.update(("ground_movement", "overrun_effects"))
                cost = costs[uid]
                if (not isinstance(cost, dict) or to_fraction(cost.get("entry")) <= 0
                        or type(cost.get("surcharge")) is not int or cost["surcharge"] < 0
                        or (retreat and cost["surcharge"] != 1)
                        or to_fraction(cost.get("total")) != to_fraction(cost["entry"]) + cost["surcharge"]):
                    raise ValueError("Invalid overrun costs.")
                if attack_id is None:
                    move = new.get("ground_movement", {})
                    expected_window = [before["game_turn"], before["player_turn_index"], window]
                    previous = old.get("ground_movement", {})
                    spent = to_fraction(previous["spent"]) if previous.get("window") == expected_window else 0
                    if (move.get("window") != expected_window or move.get("mode") != modes[uid]
                            or to_fraction(move.get("spent")) != spent + to_fraction(cost["total"])):
                        raise ValueError("The overrun did not debit the recorded movement points.")
                elif not new.get("overrun_effects", {}).get("pursuit_half"):
                    raise ValueError("An advance overrun must halve the survivor's Pursuit allowance.")
                effects = new.get("overrun_effects", {})
                if uid in airborne and not effects.get("airborne_stop"):
                    raise ValueError("The airborne counter must stop for the Player Turn.")
                if payload["ends_movement"] and window not in effects.get("ended", ()):
                    raise ValueError("The fortification must end movement for each survivor.")
        elif (origin != target or (new is not None) != retreat or
              (retreat and (len(path) < 2 or key_for(new["hex_key"]) != path[-1])) or
              (not retreat and path != [target])):
            raise ValueError("An overrun defender must be annihilated or complete a before-combat retreat.")
        if new is not None and any(old.get(key) != new.get(key) for key in old.keys() | new.keys() if key not in allowed):
            raise ValueError("The overrun changed an unrelated counter field.")
        checked.append({**change, "before": old, "after": new, "path": path})
    if seen != attackers | defenders or (attack_id is None and len(origins) != 1):
        raise ValueError("Overrun snapshots must account for both forces and the entry hex.")
    owners = payload.get("ownership_changes", [])
    if owners:
        owners = validate_ownership_changes(owners, canonical_key, hexes)
        if len(owners) != 1 or tuple(owners[0]["key"]) != target or not any(
            item["unit_id"] in attackers and item["after"] is not None for item in checked
        ):
            raise ValueError("Only an occupied overrun destination can change ownership.")
    return {**payload, "before_turn": before, "after_turn": after, "target": list(target),
            "counter_changes": checked, "ownership_changes": owners, "roll": roll}


def validate_weather_roll_event(payload):
    if not isinstance(payload, dict):
        raise ValueError("Invalid weather roll payload.")
    roll = validate_roll(payload.get("roll"))
    if roll.get("roll_type") != "percentile":
        raise ValueError("Weather determination must use a 2D10 (tens/ones) roll.")
    before = validate_turn_state(payload.get("before_turn"))
    after = validate_turn_state(payload.get("after_turn"))
    if before == after:
        raise ValueError("Weather roll before and after turn states cannot be identical.")
    return {"roll": roll, "before_turn": before, "after_turn": after}


def validate_initiative_event(payload):
    checked = validate_turn_transition(payload)
    roll = payload.get("roll")
    if roll is not None:
        roll = validate_roll(roll)
        if roll["roll_type"] != "percentile":
            raise ValueError("Initiative requires percentile dice.")
    expected = apply_initiative_check(checked["before_turn"], roll["value"] if roll else None)
    if checked["after_turn"] != expected:
        raise ValueError("Initiative record does not match its turn order or roll.")
    if "evidence" in payload:
        required = initiative_required(initiative_rule(checked["before_turn"]), payload["evidence"])
        if required is None or required != (roll is not None):
            raise ValueError("Initiative roll does not match the confirmed location evidence.")
        checked["evidence"] = deepcopy(payload["evidence"])
    return {**payload, **checked, "roll": roll}


def counter_changes(entry):
    if entry["kind"] == FIELD_EVENT:
        return entry["payload"].get("counter_changes", [])
    if entry["kind"] in ("combat_advance", "combat_retreat", "combat_decisive"):
        payload = entry["payload"]
        changes = {change["unit_id"]: change for change in payload.get("counter_changes", [])}
        for change in payload.get("attacker_losses", {}).get("counter_changes", []):
            changes[change["unit_id"]] = change
        for advance in payload.get("advances", []):
            uid = advance["unit_id"]
            changes[uid] = {**advance, "before": changes.get(uid, advance)["before"]}
        return list(changes.values())
    if entry["kind"] == "supply_logistics":
        return entry["payload"].get("counter_changes", [])
    if entry["kind"] in ("combat_losses", "supply_collapse", "supply_batch"):
        return entry["payload"]["counter_changes"]
    if entry["kind"] == "ground_overrun":
        return entry["payload"]["counter_changes"]
    if entry["kind"] == "replacement_rebuild":
        return [entry["payload"]["counter_change"]]
    if entry["kind"] in RAIL_EVENTS + WATER_EVENTS:
        change = entry["payload"].get("counter_change")
        return [change] if change else []
    return [entry] if entry["kind"] in COUNTER_ACTIONS else []


def validate_water_event(kind, row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or row.get("side") not in ("axis", "allied"):
        raise ValueError("Invalid ferry action.")
    window = row.get("window")
    if not isinstance(window, list) or len(window) != 3 or not isinstance(window[2], str):
        raise ValueError("Invalid ferry action window.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    for field in ("service", "ruling"):
        if not isinstance(row.get(field), str) or not row[field].strip():
            raise ValueError("Record the ferry service and its reviewed conditions.")

    def key(raw, require_hex=True):
        if (not isinstance(raw, (list, tuple)) or len(raw) != 4
                or any(not isinstance(part, str) for part in raw[:2]) or any(type(part) is not int for part in raw[2:])):
            raise ValueError("Invalid ferry hex reference.")
        site = canonical_key(raw)
        if require_hex and hexes is not None and site not in hexes:
            raise ValueError("Ferry port is missing from the campaign.")
        return site

    if kind == WATER_DAMAGE:
        action, hits, nms = row.get("action"), row.get("hits"), row.get("nms")
        if (action not in ("hit", "repair_last", "order_replacement", "restore_service")
                or type(hits) is not int or not 1 <= hits <= 3 or type(nms) is not int or nms not in (1, 2)
                or (action == "hit" and window[2] not in ("movement_naval_segments", "pursuit_movement"))
                or (action != "hit" and window[2] not in ("initial_supply_and_events", "initial_administration"))):
            raise ValueError("Invalid ferry damage or repair action.")
        return row
    service_kind = row.get("kind")
    if service_kind not in WATER_KINDS:
        raise ValueError("Invalid ferry service type.")
    if kind == WATER_SERVICE:
        for field in ("theatre", "group"):
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise ValueError("Confirm a theatre and a common ferry route or navigable stretch.")
        for field in ("navigation_review", "heavy_allowed", "continental"):
            if type(row.get(field)) is not bool:
                raise ValueError("Invalid ferry service ruling.")
        if "derrick" in row and type(row["derrick"]) is not bool:
            raise ValueError("Invalid Small Port loading ruling.")
        if (service_kind in RAIL_FERRIES and row.get("gauge") not in GAUGES
                or service_kind not in RAIL_FERRIES and row.get("gauge") is not None):
            raise ValueError("A rail ferry needs a reviewed gauge.")
        if not isinstance(row.get("ends"), (list, tuple)) or len(row["ends"]) != 2:
            raise ValueError("A ferry service needs two ports.")
        ends = tuple(key(value) for value in row["ends"])
        path = row.get("path")
        if ends[0] == ends[1] or not isinstance(path, (tuple, list)) or not path:
            raise ValueError("Invalid ferry route.")
        if service_kind == "river_general":
            checked = []
            for pair in path:
                if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                    raise ValueError("River ferry paths must follow hexsides.")
                link = tuple(sorted(key(value, False) for value in pair))
                if link[0] == link[1] or checked and not set(checked[-1]).intersection(link):
                    raise ValueError("River hexsides must form one connected stretch.")
                checked.append(link)
            if ends[0] not in checked[0] or ends[1] not in checked[-1] or len(set(checked)) != len(checked):
                raise ValueError("The navigable stretch must connect both reviewed ports.")
        else:
            checked = [key(value, False) for value in path]
            if (checked[0], checked[-1]) != ends or len(set(checked)) != len(checked):
                raise ValueError("The ferry path must connect both reviewed ports.")
            if service_kind == "river_rail" and len(checked) != 2:
                raise ValueError("River rail ferries cross between opposite ports.")
        return {**row, "ends": ends, "path": tuple(checked)}

    phases = ("movement_naval_segments", "pursuit_movement") if service_kind in OPEN_WATER else ("movement_ground_and_air",)
    if window[2] not in phases or to_fraction(row.get("ferry_sp")) <= 0:
        raise ValueError("Invalid ferry window or transport load.")
    if service_kind in RAIL_FERRIES and type(row.get("start_ruling")) is not bool:
        raise ValueError("Record the rail ferry turn-start ownership evidence.")
    origin, destination = key(row.get("origin")), key(row.get("destination"))
    if origin == destination:
        raise ValueError("A ferry trip needs a different arrival port.")
    row = {**row, "origin": origin, "destination": destination}
    if kind == WATER_CARGO:
        if (not isinstance(row.get("nation"), str)
                or not row["nation"] or ferry_load(row) != to_fraction(row["ferry_sp"])):
            raise ValueError("Invalid ferry stockpile transfer.")
        if service_kind in RAIL_FERRIES:
            networks = row.get("capacity_networks")
            if (row.get("stock_entrained") is not True or row.get("gauge") not in GAUGES
                    or not isinstance(networks, list) or len(networks) != 2 or not all(map(valid_network, networks))
                    or service_kind == "river_rail" and networks[0] != networks[1]
                    or not isinstance(row.get("capacity_nation"), str) or not row["capacity_nation"]
                    or to_fraction(row.get("capacity_sp")) != ferry_load(row)
                    or row.get("capacity_charges") != extend_journey([], networks)[1]):
                raise ValueError("Invalid rail ferry freight booking.")
        return row
    change = row.get("counter_change")
    if not isinstance(change, dict) or not isinstance(change.get("unit_id"), str):
        raise ValueError("Ferry movement needs a counter snapshot.")
    uid, before, after = change["unit_id"], change.get("before"), change.get("after")
    if any(not isinstance(unit, dict) or unit.get("unit_id") != uid for unit in (before, after)):
        raise ValueError("Ferry snapshots must reference the same counter.")
    if hexes is not None:
        before = restore_units([before], canonical_key, hexes)[uid]
        after = restore_units([after], canonical_key, hexes)[uid]
    if origin != key(before.get("hex_key")) or destination != key(after.get("hex_key")):
        raise ValueError("Ferry counter snapshots must match the service ports.")
    price = to_fraction(row.get("mp"))
    ground_window = [*window[:2], "movement_ground_and_air"]
    prior = before.get("ground_movement", {})
    mode = after.get("ground_movement", {}).get("mode")
    if (row.get("ground_window") != ground_window or mode not in ("Tactical", "Operational", "Administrative")
            or prior.get("window") == ground_window and mode != prior["mode"]
            or bool(before.get("entrained")) != (service_kind in RAIL_FERRIES)):
        raise ValueError("The ferry does not match the counter's movement or entrainment state.")
    if row.get("positional_aa") is True:
        if (service_kind in RAIL_FERRIES or price != 0 or to_fraction(row["ferry_sp"]) != to_fraction("1/4")
                or service_kind == "river_general" and (
                    type(row.get("river_sides")) is not int or not 1 <= row["river_sides"] <= 120
                    or row.get("printed_ma") != "1"
                )):
            raise ValueError("Invalid positional AA ferry load or R-row movement.")
    elif service_kind == "river_general":
        sides = row.get("river_sides")
        if type(sides) is not int or sides < 1 or price != 2 + river_mp(sides, row.get("printed_ma")):
            raise ValueError("Incorrect port or river movement cost.")
    elif (service_kind == "river_rail" and price not in (1, 2)) or (service_kind in OPEN_WATER and price != 2):
        raise ValueError("Incorrect ferry MP charge.")
    spent = to_fraction(prior["spent"]) if prior.get("window") == ground_window else 0
    expected = {**before, "hex_key": after["hex_key"], "stack_order": after["stack_order"],
                "ground_movement": {"window": ground_window, "mode": mode, "spent": str(spent + price)}}
    if service_kind in RAIL_FERRIES:
        gauge, networks = row.get("gauge"), row.get("capacity_networks")
        load = to_fraction(row.get("capacity_sp"))
        travel = before.get("rail_travel", {})
        current = travel.get("window") == ground_window
        previous = travel.get("networks", row.get("legacy_networks", [])) if current else []
        if (gauge not in GAUGES or travel.get("gauge", gauge) != gauge or load < 0
                or not isinstance(networks, list) or len(networks) != 2 or not all(map(valid_network, networks))
                or service_kind == "river_rail" and networks[0] != networks[1]
                or not isinstance(row.get("capacity_nation"), str) or not row["capacity_nation"]
                or previous and previous[-1] != networks[0]):
            raise ValueError("Review the rail ferry gauge, network and capacity booking.")
        journey, charges = extend_journey(previous, networks)
        if row.get("capacity_charges") != (charges if load else []):
            raise ValueError("The rail ferry booking does not match the continuous train route.")
        expected["rail_travel"] = {"gauge": gauge, "window": ground_window, "bank": travel["bank"] if current else 0,
                                   "networks": journey, "load_sp": str(load)}
    if after != expected:
        raise ValueError("Ferry movement changed unrelated counter data.")
    return {**row, "counter_change": {**change, "before": before, "after": after}}


def validate_rail_event(kind, payload, canonical_key=tuple, hexes=None):
    if not isinstance(payload, dict) or payload.get("side") not in ("axis", "allied"):
        raise ValueError("Invalid rail action.")
    window = payload.get("window")
    if not isinstance(window, list) or len(window) != 3 or not isinstance(window[2], str) or not window[2]:
        raise ValueError("Invalid rail action window.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    if not isinstance(payload.get("ruling"), str) or not payload["ruling"].strip():
        raise ValueError("Record the reviewed rail conditions and any player ruling.")

    def key(value):
        if (not isinstance(value, (list, tuple)) or len(value) != 4
                or not all(isinstance(part, str) for part in value[:2])
                or not all(type(part) is int for part in value[2:])):
            raise ValueError("Invalid rail hex.")
        canonical = canonical_key(value)
        if hexes is not None and canonical not in hexes:
            raise ValueError("Rail action references a missing campaign hex.")
        return canonical

    if kind == CAPACITY_EVENT:
        network, gauge, sites = (payload.get(field) for field in ("network", "gauge", "sites"))
        access = payload.get("access")
        if (not valid_network(network) or gauge not in GAUGES or not isinstance(sites, list)
                or (network in CHART_NETWORKS and CHART_NETWORKS[network][2] != gauge)
                or (access is not None and (not isinstance(access, str) or not access.strip()))):
            raise ValueError("Invalid railway network ruling.")
        sites = [key(site) for site in sites]
        if len(set(sites)) != len(sites):
            raise ValueError("A hex may be listed only once in a rail network ruling.")
        checked = {**payload, "sites": sites}
        for field in ("limit", "carry_in"):
            if payload.get(field) is not None:
                value = to_fraction(payload[field])
                if value < 0:
                    raise ValueError("Rail capacity and prior spending cannot be negative.")
                checked[field] = str(value)
        return checked

    operation = payload.get("operation") if kind == "rail_work" else "move"
    if operation in ("break", "repair"):
        payload = {**payload, "hex": key(payload.get("hex"))}
    elif operation in ("regauge", "bridge"):
        segment = payload.get("segment")
        if not isinstance(segment, (tuple, list)) or len(segment) != 3 or segment[2] not in RAIL_TYPES:
            raise ValueError("Rail work needs a reviewed line between adjacent hexes.")
        a, b = key(segment[0]), key(segment[1])
        if a == b or (operation == "regauge" and payload.get("gauge") not in GAUGES
                      or operation == "bridge" and payload.get("bridge") not in BRIDGE_RULINGS):
            raise ValueError("Invalid gauge or bridge ruling.")
        payload = {**payload, "segment": [a, b, segment[2]]}
    elif operation != "move":
        raise ValueError("Unknown rail work operation.")

    change = payload.get("counter_change")
    price = to_fraction(payload.get("mp"))
    if change is None:
        if operation not in ("break", "bridge") or price != 0:
            raise ValueError("This rail operation needs a counter and its MP spending.")
        return payload
    if (not isinstance(change, dict) or not isinstance(change.get("unit_id"), str)
            or not all(isinstance(change.get(field), dict) and change[field].get("unit_id") == change["unit_id"]
                       for field in ("before", "after"))):
        raise ValueError("Rail action snapshots must refer to one counter.")
    uid = change["unit_id"]
    before, after = change["before"], change["after"]
    if hexes is not None:
        before = restore_units([before], canonical_key, hexes)[uid]
        after = restore_units([after], canonical_key, hexes)[uid]
    mode = after.get("ground_movement", {}).get("mode")
    prior = before.get("ground_movement", {})
    current = prior.get("window") == window
    if price < 0 or (current and mode != prior.get("mode")) or mode not in ("Tactical", "Operational", "Administrative"):
        raise ValueError("Invalid rail action MP spending or movement mode.")
    expected = {**before, "ground_movement": {"window": window, "mode": mode,
                                             "spent": str((to_fraction(prior["spent"]) if current else 0) + price)}}
    if operation == "move":
        raw_path, links, points = (payload.get(field) for field in ("path", "lines", "points"))
        if (not isinstance(raw_path, (tuple, list)) or len(raw_path) < 2
                or not isinstance(links, (tuple, list)) or not isinstance(points, (tuple, list))
                or len(links) != len(raw_path) - 1 or len(points) != len(links)
                or any(kind not in RAIL_TYPES for kind in links) or any(type(p) is not int or p not in (1, 4) for p in points)
                or window[2] != "movement_ground_and_air" or payload.get("gauge") not in GAUGES):
            raise ValueError("Invalid recorded rail route.")
        path = [key(value) for value in raw_path]
        if len(set(path)) != len(path) or path[0] != key(before["hex_key"]) or path[-1] != key(after["hex_key"]):
            raise ValueError("Rail route endpoints must match the counter snapshots.")
        rate, rail_only = payload.get("rate"), payload.get("rail_only")
        if (type(rate) is not int or rate not in RAIL_POINTS or type(rail_only) is not bool
                or rail_only and rate != RAIL_POINTS[0] or to_fraction(payload.get("capacity_sp")) < 0):
            raise ValueError("Invalid rail conversion rate.")
        travel = before.get("rail_travel", {})
        if before.get("entrained") and travel.get("gauge", payload["gauge"]) != payload["gauge"]:
            raise ValueError("The counter must detrain before switching gauges.")
        bank = travel["bank"] if before.get("entrained") and travel.get("window") == window else 0
        spent, remaining = rail_trip_cost(sum(points), rate, bank, rail_only)
        if spent != price:
            raise ValueError("Recorded rail MP spending does not match the journey.")
        next_travel = {"gauge": payload["gauge"], "window": window, "bank": remaining}
        if "capacity_networks" not in payload and any(
            field in payload for field in ("capacity_charges", "capacity_nation", "legacy_networks")
        ):
            raise ValueError("The recorded rail capacity evidence is incomplete.")
        if "capacity_networks" in payload:
            networks = payload["capacity_networks"]
            nation = payload.get("capacity_nation")
            if (not isinstance(networks, list) or len(networks) != len(path)
                    or not all(valid_network(item) and
                               (item not in CHART_NETWORKS or CHART_NETWORKS[item][2] == payload["gauge"])
                               for item in networks)
                    or not isinstance(nation, str) or not nation.strip()):
                raise ValueError("Invalid railway network evidence for the recorded route.")
            continuing = before.get("entrained") and travel.get("window") == window
            previous = travel.get("networks", []) if continuing else []
            if "legacy_networks" in payload:
                legacy = payload["legacy_networks"]
                if (not continuing or "networks" in travel or not isinstance(legacy, list) or not legacy
                        or not all(valid_network(item) for item in legacy) or legacy != compact_networks(legacy)
                        or legacy[-1] != networks[0]):
                    raise ValueError("Invalid capacity reconciliation for an earlier rail journey.")
                previous = legacy
            if previous and previous[-1] != networks[0]:
                raise ValueError("The rail network at the start differs from the current train's recorded network.")
            amount = to_fraction(payload["capacity_sp"])
            if previous and travel.get("load_sp") is not None and amount != to_fraction(travel["load_sp"]):
                raise ValueError("The train's capacity load changed during the journey.")
            journey, charges = extend_journey(previous, networks)
            if payload.get("capacity_charges") != (charges if amount else []):
                raise ValueError("The recorded network charges do not match the railway journey.")
            next_travel.update(networks=journey, load_sp=str(amount))
        expected.update(hex_key=after["hex_key"], stack_order=after["stack_order"], entrained=True,
                        rail_travel=next_travel)
        payload = {**payload, "path": path}
    else:
        site = key(before["hex_key"])
        if (operation == "break" and (price != 1 or site != payload["hex"])
                or operation == "repair" and (price != to_fraction("1/2") or site != payload["hex"])
                or operation == "regauge" and (not price or site not in payload["segment"][:2])
                or operation == "bridge" or window[2] != "movement_ground_and_air"):
            raise ValueError("Invalid work site, phase or MP charge for railway work.")
    if after != expected:
        raise ValueError("The rail action changed unrelated counter state.")
    return {**payload, "counter_change": {**change, "before": before, "after": after}}


def validate_replacement_event(kind, payload, canonical_key=tuple, hexes=None):
    if not isinstance(payload, dict):
        raise ValueError("Invalid ground replacement record.")
    fields = ("nation", "service", "theatre", "ruling")
    if kind == "replacement_donation":
        fields += ("recipient_nation", "recipient_service")
    else:
        fields += ("source_id", "unit_id")
    for field in fields:
        if not isinstance(payload.get(field), str) or not payload[field].strip():
            raise ValueError(f"Ground replacement requires a recorded {field.replace('_', ' ')}.")
    validate_collapse_check({"player_turn": payload.get("player_turn"), "u3_rolls": 0})
    if payload.get("side") not in ("axis", "allied"):
        raise ValueError("Invalid replacement pool side.")
    if kind == "replacement_donation":
        if payload["nation"] == payload["recipient_nation"]:
            raise ValueError("A donation must go to a different friendly nation.")
        donation_amounts(payload)
        return payload
    if kind == "replacement_post":
        if type(payload.get("replaceable")) is not bool or type(payload.get("penal")) is not bool:
            raise ValueError("Review the order of battle and any Penal return before posting.")
        combat_credit(payload.get("basis"), payload.get("mode"), payload.get("divisor"),
                      payload.get("share"), payload.get("disposition"))
        return payload
    change = payload.get("counter_change")
    if not isinstance(change, dict) or change.get("unit_id") != payload["unit_id"]:
        raise ValueError("Rebuild must change the counter from the recorded loss.")
    before, after = change.get("before"), change.get("after")
    for snapshot in (before, after):
        if snapshot is not None and (not isinstance(snapshot, dict) or snapshot.get("unit_id") != payload["unit_id"]):
            raise ValueError("Invalid ground replacement counter snapshot.")
    if (not after or not after.get("hex_key") or after == before
            or after.get("active_face") not in ("front", "back")
            or (before and (before["hex_key"] != after["hex_key"] or before["type_id"] != after["type_id"]))):
        raise ValueError("A rebuilt counter needs a reviewed face and a legal placement.")
    step = payload.get("step")
    if step not in ("dead_to_full", "dead_to_reduced", "reduced_to_full", "penal_return") or (
        (before is not None) != (step == "reduced_to_full")
    ):
        raise ValueError("Rebuild type does not match its counter state.")
    if step != "penal_return":
        rebuild_cost(payload.get("basis"), step, payload.get("heavy"), payload.get("heavy_class"), payload["nation"])
    if hexes is not None:
        uid = change["unit_id"]
        before = restore_units([before], canonical_key, hexes)[uid] if before else None
        after = restore_units([after], canonical_key, hexes)[uid]
    return {**payload, "counter_change": {**change, "before": before, "after": after}}


def replacement_history(entries):
    """Reconstruct exact theatre balances and the reviewed dead/reduced records."""
    balances, posts, rebuilt = {}, {}, {}
    sources = {}
    for entry in entries:
        kind = entry["kind"]
        if kind in LOSS_ACTIONS:
            sources[entry["action_id"]] = entry
        if kind not in REPLACEMENT_ACTIONS:
            continue
        row = entry["payload"]
        scope = tuple(row[field] for field in ("side", "nation", "service", "theatre"))
        pool = balances.setdefault(scope, dict.fromkeys(BRANCHES, to_fraction(0)))
        if kind == "replacement_donation":
            recipient = (row["side"], row["recipient_nation"], row["recipient_service"], row["theatre"])
            destination = balances.setdefault(recipient, dict.fromkeys(BRANCHES, to_fraction(0)))
            values = donation_amounts(row)
            if any(pool[branch] < values[branch] for branch in BRANCHES):
                raise ValueError("Insufficient SRPs in the donating theatre pool.")
            for branch in BRANCHES:
                pool[branch] -= values[branch]
                destination[branch] += values[branch]
            continue
        loss_id = row["source_id"], row["unit_id"]
        source = sources.get(row["source_id"])
        change = next((change for change in counter_changes(source) if change["unit_id"] == row["unit_id"]), None
                      ) if source else None
        if (not change or not change["before"] or (change["after"] is not None
                and all(change["before"].get(field) == change["after"].get(field)
                        for field in ("active_face", "image_path")))):
            raise ValueError("Ground replacements must reference an actual earlier combat casualty.")
        turn = source["payload"]["before_turn"]
        loss_turn = [turn["game_turn"], turn["player_turn_index"]]
        if loss_turn >= row["player_turn"]:
            raise ValueError("Ground replacements are available from the next owning Initial Phase.")
        if kind == "replacement_post":
            if loss_id in posts or row["disposition"] != loss_disposition(source, row["unit_id"]):
                raise ValueError("This casualty has already been reviewed or the combat disposition has changed.")
            credit = combat_credit(row["basis"], row["mode"], row["divisor"], row["share"], row["disposition"])
            posts[loss_id] = (row, change)
            for branch in BRANCHES:
                pool[branch] += credit[branch]
            continue
        posted = posts.get(loss_id)
        step = row["step"]
        previous = rebuilt.get(loss_id)
        topping_up = (previous and previous["step"] == "dead_to_reduced" and step == "reduced_to_full"
                      and row["player_turn"] > previous["player_turn"])
        if (not posted or (previous and not topping_up) or not posted[0]["replaceable"]
                or any(row[field] != posted[0][field] for field in ("side", "nation", "service", "theatre"))
                or row["player_turn"] < posted[0]["player_turn"]
                or (step == "reduced_to_full") != (change["after"] is not None or bool(topping_up))
                or row["counter_change"]["after"]["type_id"] != change["before"]["type_id"]):
            raise ValueError("This loss cannot be rebuilt from the selected replacement pool.")
        penal = posted[0]["penal"] and change["after"] is None
        if step == "penal_return":
            if not penal or row["player_turn"][0] < loss_turn[0] + 2:
                raise ValueError("An eliminated Penal unit returns after one month.")
        else:
            if penal:
                raise ValueError("An eliminated Penal unit belongs on the one-month return track.")
            cost = rebuild_cost(row["basis"], step, row["heavy"], row["heavy_class"], row["nation"])
            if any(cost[branch] > pool[branch] for branch in BRANCHES):
                raise ValueError("This theatre pool has insufficient SRPs in the required branches.")
            for branch in BRANCHES:
                pool[branch] -= cost[branch]
        rebuilt[loss_id] = row
    return balances, posts, rebuilt


def validate_logistics_event(payload, canonical_key=tuple, hexes=None):
    if not isinstance(payload, dict):
        raise ValueError("Invalid supply ledger entry.")
    operation = payload.get("operation")
    if "rail_gauge" in payload and payload["rail_gauge"] not in GAUGES:
        raise ValueError("A supply rail gauge ruling requires a recognized gauge.")
    delta = logistics_delta(payload)
    window = payload.get("player_turn")
    validate_collapse_check({"player_turn": window, "u3_rolls": 0})
    key = payload.get("hex_key")
    if (payload.get("side") not in ("axis", "allied") or not isinstance(payload.get("nation"), str)
            or not payload["nation"].strip() or not isinstance(key, (list, tuple)) or len(key) != 4
            or any(not isinstance(x, str) for x in key[:2]) or any(type(x) is not int for x in key[2:])):
        raise ValueError("Invalid owner or hex for the supply stockpile.")
    key = canonical_key(key)
    if hexes is not None and key not in hexes:
        raise ValueError("Supply stockpile hex is missing from the campaign.")
    if operation in ("army_lp", "hq_offensive"):
        for name in ("army_id", "route"):
            if not isinstance(payload.get(name), str) or not payload[name]:
                raise ValueError("A supply allocation needs an Army HQ and a traced route.")
    if operation in ("army_lp", "hq_offensive") and (
        not isinstance(payload.get("terminal_id"), str) or not payload["terminal_id"]
    ):
        raise ValueError("An LP allocation needs a supply terminal.")
    if operation == "hq_offensive" and payload.get("corps_id") is not None and not isinstance(payload["corps_id"], str):
        raise ValueError("Invalid Corps HQ assignment.")
    changes = payload.get("counter_changes", [])
    is_gsp = operation in ("gsp_general", "gsp_offensive")
    supplies_unit = is_gsp or operation == "hq_offensive"
    if not isinstance(changes, list) or len(changes) != int(supplies_unit):
        raise ValueError("A unit supply expenditure needs one recipient snapshot.")
    checked = []
    if supplies_unit:
        change = changes[0]
        if not isinstance(change, dict):
            raise ValueError("Invalid GSP recipient snapshots.")
        uid, before, after = (change.get(field) for field in ("unit_id", "before", "after"))
        if (not isinstance(uid, str) or any(not isinstance(record, dict) or record.get("unit_id") != uid
                                           for record in (before, after))):
            raise ValueError("Invalid GSP recipient.")
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[uid]
            after = restore_units([after], canonical_key, hexes)[uid]
        new_status = "General" if operation == "gsp_general" else "Offensive"
        assessment = after.get("ground_supply", {})
        was_general = before.get("ground_supply", {}).get("status") == "General" and (
            before["ground_supply"].get("player_turn") == window
        )
        permitted = {"ground_supply", "supply_marker", "collapse_check"}
        if (after == before or (new_status == "Offensive" and not was_general)
                or "supply_marker" in after or assessment.get("status") != new_status
                or assessment.get("player_turn") != window
                or any(before.get(k) != after.get(k) for k in before.keys() | after.keys() if k not in permitted)):
            raise ValueError("The recorded GSP expenditure does not match its supply effect.")
        checked.append({**change, "before": before, "after": after})
    record = {**payload, "hex_key": list(key), "counter_changes": checked}
    if "national_source" in payload:
        source = payload["national_source"]
        if (operation not in ("army_lp", "hq_offensive") or not isinstance(source, (list, tuple)) or len(source) != 4
                or any(not isinstance(value, str) for value in source[:2])
                or any(type(value) is not int for value in source[2:])):
            raise ValueError("Invalid national source for the supply allocation.")
        source = canonical_key(source)
        if hexes is not None and source not in hexes:
            raise ValueError("The national source hex is missing from the campaign.")
        record["national_source"] = list(source)
    if operation == "receipt" or is_gsp:
        record["gsp"] = str(abs(delta[1]))
    return record


def validate_supply_event(payload, kind, canonical_key=tuple, hexes=None):
    if not isinstance(payload, dict):
        raise ValueError("Invalid supply history payload.")
    window = payload.get("player_turn")
    validate_collapse_check({"player_turn": window, "u3_rolls": 0})
    changes = payload.get("counter_changes")
    if not isinstance(changes, list) or not changes or (kind == "supply_collapse" and len(changes) != 1):
        raise ValueError("Invalid supply history counter changes.")
    seen, checked = set(), []
    for change in changes:
        if not isinstance(change, dict) or not all(k in change for k in ("unit_id", "before", "after")):
            raise ValueError("Invalid supply snapshot.")
        uid, before, after = change["unit_id"], change["before"], change["after"]
        if (not isinstance(uid, str) or uid in seen or not isinstance(before, dict) or before.get("unit_id") != uid
                or (after is not None and (not isinstance(after, dict) or after.get("unit_id") != uid))):
            raise ValueError("Invalid or duplicate supply counter ID.")
        seen.add(uid)
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[uid]
            after = restore_units([after], canonical_key, hexes)[uid] if after is not None else None
        if kind == "supply_collapse":
            for field in ("city_evidence", "weather_evidence"):
                if field in payload and (not isinstance(payload[field], str) or not payload[field].strip()):
                    raise ValueError("Invalid collapse evidence.")
            details = pending_collapse(before, window)
            roll = validate_roll(payload.get("roll"))
            if details is None or roll["roll_type"] != "1D10":
                raise ValueError("A recorded collapse needs a pending U2/U3 check and a 1D10 roll.")
            status, prior = details
            threshold, modifiers = collapse_modifiers(status, prior, payload.get("city"), payload.get("freezing"))
            adjusted = roll["value"] + sum(modifiers.values())
            outcome = payload.get("outcome")
            expected = "survived" if adjusted < threshold else ("eliminated" if after is None else "reduced")
            if (outcome != expected or (after is None) != (expected == "eliminated")
                    or payload.get("modifiers") != modifiers or payload.get("adjusted") != adjusted):
                raise ValueError("Collapse outcome does not match the roll.")
            if after is not None:
                check = {"player_turn": window, "u3_rolls": prior + 1 if status == "U3" else 0}
                if after.get("collapse_check") != check:
                    raise ValueError("Invalid recorded collapse check.")
                allowed = {"collapse_check"}
                if outcome == "reduced":
                    allowed.update(("active_face", "image_path", "face_assignment"))
                    if after.get("active_face") not in ("front", "back") or after.get("active_face") == before.get("active_face"):
                        raise ValueError("Collapse reduction must change the counter face.")
        else:
            if (after is None or after.get("ground_supply", {}).get("status") != "General"
                    or after["ground_supply"].get("player_turn") != window or "supply_marker" in after):
                raise ValueError("A batch supply review can only confirm General Supply.")
            allowed = {"ground_supply", "supply_marker", "collapse_check"}
        if after is not None and any(before.get(k) != after.get(k)
                                     for k in before.keys() | after.keys() if k not in allowed):
            raise ValueError("Supply review changed an unrelated counter field.")
        checked.append({**change, "before": before, "after": after})
    return {**payload, "counter_changes": checked}


def validate_combat_losses_event(payload, canonical_key=tuple, hexes=None, *, combined=False):
    transition = validate_turn_transition(payload)
    attack_id = payload.get("attack_id")
    result = payload.get("result")
    if result not in (("QR", "HR", "QH", "HQ", "DQ", "DH") if combined else ("AH", "AQ")) or not isinstance(attack_id, str):
        raise ValueError("Invalid recorded combat losses result.")
    before = transition["before_turn"]
    if record_ground_combat_complete(before, attack_id) != transition["after_turn"]:
        raise ValueError("Recorded combat losses do not match their declared attack.")
    attack = next(item for item in before["declared_attacks"] if item["attack_id"] == attack_id)
    changes = payload.get("counter_changes")
    if not isinstance(changes, list):
        raise ValueError("Invalid recorded combat counter changes.")
    seen = set()
    checked = []
    for change in changes:
        if not isinstance(change, dict) or not all(key in change for key in ("unit_id", "before", "after", "sp")):
            raise ValueError("Invalid recorded combat counter change.")
        uid = change["unit_id"]
        if uid not in attack["attacker_ids"] or uid in seen or not isinstance(change["before"], dict):
            raise ValueError("Recorded casualty must be a distinct declared attacker.")
        seen.add(uid)
        old, new = change["before"], change["after"]
        if hexes is not None:
            old = restore_units([old], canonical_key, hexes).get(uid)
            if new is not None:
                new = restore_units([new], canonical_key, hexes).get(uid)
        if old is None or old.get("unit_id") != uid:
            raise ValueError("Invalid original combat counter snapshot.")
        if change["after"] is not None and (
            not isinstance(new, dict)
            or any(new.get(field) != old.get(field) for field in (old.keys() | new.keys())
                   if field not in ("active_face", "face_assignment", "image_path"))
            or new.get("active_face") not in ("front", "back") or new.get("active_face") == old.get("active_face")
        ):
            raise ValueError("Invalid reduced combat counter snapshot.")
        points = to_fraction(change["sp"])
        if points <= 0:
            raise ValueError("Recorded losses must be positive.")
        checked.append({**change, "before": old, "after": new, "sp": str(points)})
    required = to_fraction(payload.get("required_sp"))
    actual = sum(to_fraction(change["sp"]) for change in checked)
    defending = to_fraction(payload.get("defending_sp"))
    retreated = to_fraction(payload.get("retreated_sp"))
    expected, _, _ = ground_combat_losses(result, defending, retreated)
    if defending <= 0 or required != expected or actual < required or (not required and actual):
        raise ValueError("Recorded combat casualties do not satisfy the required losses.")
    return {**payload, **transition, "defending_sp": str(defending), "retreated_sp": str(retreated),
            "required_sp": str(required), "counter_changes": checked}


def validate_advance_changes(payload, attack, canonical_key, hexes):
    target = canonical_key(attack["target_hex"])
    advances = payload.get("advances", [])
    if not isinstance(advances, list):
        raise ValueError("Invalid combat advance snapshots.")
    checked, seen = [], set()
    for change in advances:
        if not isinstance(change, dict):
            raise ValueError("Invalid combat advance snapshot.")
        uid, old, new = (change.get(field) for field in ("unit_id", "before", "after"))
        if (not isinstance(uid, str) or uid in seen or uid not in attack["attacker_ids"]
                or any(not isinstance(unit, dict) or unit.get("unit_id") != uid for unit in (old, new))):
            raise ValueError("Only distinct declared attackers can advance.")
        if hexes is not None:
            old = restore_units([old], canonical_key, hexes)[uid]
            new = restore_units([new], canonical_key, hexes)[uid]
        if (tuple(old.get("hex_key", ())) == target or tuple(new.get("hex_key", ())) != target
                or any(old.get(field) != new.get(field) for field in old.keys() | new.keys()
                       if field not in ("hex_key", "stack_order"))):
            raise ValueError("Advance snapshots must move the counter into the attacked hex.")
        seen.add(uid)
        checked.append({**change, "before": old, "after": new})
    result = {"advances": checked}
    owners = payload.get("ownership_changes", [])
    if not isinstance(owners, list):
        raise ValueError("Invalid combat advance ownership changes.")
    if owners:
        owners = validate_ownership_changes(owners, canonical_key, hexes)
        if not checked or len(owners) != 1 or tuple(owners[0]["key"]) != target:
            raise ValueError("Only an occupied combat target can change ownership.")
        result["ownership_changes"] = owners
    return result


def validate_combat_advance_event(payload, canonical_key=tuple, hexes=None):
    transition = validate_turn_transition(payload)
    before = transition["before_turn"]
    attack_id = payload.get("attack_id")
    if not isinstance(attack_id, str) or record_ground_combat_complete(before, attack_id) != transition["after_turn"]:
        raise ValueError("Recorded advance does not match its declared attack.")
    attack = next(item for item in before["declared_attacks"] if item["attack_id"] == attack_id)
    checked = validate_advance_changes(payload, attack, canonical_key, hexes)
    if not checked["advances"] or not isinstance(payload.get("outcome"), str) or not payload["outcome"].strip():
        raise ValueError("A manual result with advance needs an outcome and advancing counters.")
    return {**payload, **transition, **checked}


def validate_combat_retreat_event(payload, canonical_key=tuple, hexes=None):
    transition = validate_turn_transition(payload)
    before = transition["before_turn"]
    attack_id = payload.get("attack_id")
    if not isinstance(attack_id, str) or record_ground_combat_complete(before, attack_id) != transition["after_turn"]:
        raise ValueError("Recorded retreat does not match its declared attack.")
    attack = next(item for item in before["declared_attacks"] if item["attack_id"] == attack_id)
    target = tuple(attack["target_hex"])
    result = payload.get("result", "DR")
    hold = payload.get("hold", False)
    if type(hold) is not bool or (hold and (result != "HQ" or payload.get("advances"))):
        raise ValueError("Invalid HQ hold record.")
    changes = payload.get("counter_changes")
    if not isinstance(changes, list) or (not changes and not hold):
        raise ValueError("A recorded retreat needs defending counters.")
    checked, seen = [], set()
    for change in changes:
        if not isinstance(change, dict) or not all(k in change for k in ("unit_id", "before", "after", "path", "effects")):
            raise ValueError("Invalid recorded retreat counter change.")
        uid, old, new = change["unit_id"], change["before"], change["after"]
        if (not isinstance(uid, str) or uid in seen or uid in attack["attacker_ids"]
                or not isinstance(old, dict) or old.get("unit_id") != uid):
            raise ValueError("Invalid or duplicate defender in retreat history.")
        seen.add(uid)
        path, effects = change["path"], change["effects"]
        known = ("retreat", "stacking reduction", "enemy ZOI reduction", "enemy ZOI elimination", "no legal retreat")
        if not isinstance(effects, list) or not effects:
            raise ValueError("Invalid recorded retreat effects.")
        casualty = effects[0] if result in ("QH", "HQ", "DQ", "DH") and effects[0] in (
            "combat loss elimination", "combat loss reduction"
        ) else None
        retreat_effects = effects[1:] if casualty else effects
        if (not isinstance(path, list) or not path
                or (casualty == "combat loss elimination" and (retreat_effects or len(path) != 1))
                or (hold and (not casualty or retreat_effects or len(path) != 1))
                or (not hold and casualty != "combat loss elimination" and (
                    not retreat_effects or any(effect not in known for effect in retreat_effects)
                    or len(retreat_effects) != len(path) - (retreat_effects[-1] != "no legal retreat")
                ))):
            raise ValueError("Invalid recorded retreat path or effect.")
        if any(not isinstance(key, (tuple, list)) or len(key) != 4
               or not all(isinstance(part, str) for part in key[:2])
               or any(type(part) is not int for part in key[2:]) for key in path):
            raise ValueError("Invalid hex in recorded retreat path.")
        path = [canonical_key(key) for key in path]
        if len(set(path)) != len(path) or path[0] != canonical_key(target) or (
            hexes is not None and any(key not in hexes for key in path)
        ):
            raise ValueError("Recorded retreat path does not match the campaign.")
        if hexes is not None:
            old = restore_units([old], canonical_key, hexes)[uid]
            if new is not None:
                new = restore_units([new], canonical_key, hexes).get(uid)
                if new is None:
                    raise ValueError("Recorded retreat counter changes instance ID.")
        eliminated = effects[-1] in ("enemy ZOI elimination", "no legal retreat", "combat loss elimination")
        allowed_changes = {"hex_key", "stack_order"}
        if any(effect.endswith("reduction") for effect in effects):
            allowed_changes.update(("active_face", "face_assignment", "image_path"))
        if tuple(old.get("hex_key", ())) != path[0] or eliminated != (new is None) or (
            new is not None and (
                not isinstance(new, dict) or tuple(new.get("hex_key", ())) != path[-1]
                or any(new.get(k) != old.get(k) for k in old.keys() | new.keys() if k not in allowed_changes)
            )
        ):
            raise ValueError("Recorded retreat snapshots do not match the retreat path.")
        checked.append({**change, "before": old, "after": new, "path": path})
    advance = validate_advance_changes(payload, attack, canonical_key, hexes)
    extra = {}
    if result in ("QR", "HR", "QH", "HQ", "DQ", "DH"):
        losses = payload.get("attacker_losses")
        if not isinstance(losses, dict):
            raise ValueError("A combined result requires attacker loss records.")
        validated = validate_combat_losses_event(
            {**losses, **transition, "attack_id": attack_id, "result": result},
            canonical_key, hexes, combined=True,
        )
        after_losses = {change["unit_id"]: change["after"] for change in validated["counter_changes"]}
        for change in advance["advances"]:
            uid = change["unit_id"]
            if uid in after_losses and change["before"] != after_losses[uid]:
                raise ValueError("An advance must use the surviving counter after its losses.")
        extra["attacker_losses"] = {key: validated[key] for key in
                                    ("defending_sp", "retreated_sp", "required_sp", "counter_changes")}
    elif result != "DR" or "attacker_losses" in payload:
        raise ValueError("Invalid recorded retreat result.")
    return {**payload, **transition, "counter_changes": checked, **advance, **extra}


def validate_combat_decisive_event(payload, canonical_key=tuple, hexes=None):
    transition = validate_turn_transition(payload)
    before = transition["before_turn"]
    attack_id = payload.get("attack_id")
    result, decision = payload.get("result"), payload.get("decisive")
    if (result not in DECISIVE_GROUND_RESULTS or not isinstance(decision, dict)
            or not isinstance(attack_id, str) or record_ground_combat_complete(before, attack_id) != transition["after_turn"]):
        raise ValueError("Invalid decisive combat transition.")
    attack = next(item for item in before["declared_attacks"] if item["attack_id"] == attack_id)
    target = canonical_key(attack["target_hex"])
    attackers = set(attack["attacker_ids"])
    defenders = decision.get("defender_ids")
    prior = decision.get("previously_retreated")
    if (decision.get("attacker_ids") != attack["attacker_ids"] or not isinstance(defenders, list) or not defenders
            or not isinstance(prior, list) or any(not isinstance(uid, str) for uid in [*defenders, *prior])
            or len(set(defenders)) != len(defenders) or attackers.intersection(defenders)
            or not set(prior).issubset(defenders) or len(set(prior)) != len(prior)):
        raise ValueError("Invalid decisive combat participants.")
    defenders = set(defenders)
    loser = decisive_loss_side(result, to_fraction(decision.get("attacking_sp")),
                               to_fraction(decision.get("contributing_defending_sp")))
    initial, reciprocal = decision.get("initial_losses"), decision.get("exchange_losses")
    losing = {"attacker": attackers, "defender": defenders, "both": attackers | defenders}[loser]
    if (decision.get("loss_side") != loser or not isinstance(initial, dict) or set(initial) != losing
            or not isinstance(reciprocal, dict) or set(reciprocal) - ((attackers | defenders) - losing)
            or any(to_fraction(value) < 0 for value in (*initial.values(), *reciprocal.values()))):
        raise ValueError("Invalid decisive combat losses.")
    required = (exchange_loss(result, sum(to_fraction(sp) for uid, sp in initial.items() if uid not in prior))
                if result in ("EX", "HX") and loser != "both" else 0)
    if (to_fraction(decision.get("required_exchange_sp")) != required
            or sum(to_fraction(value) for value in reciprocal.values()) < required
            or (not required and reciprocal)):
        raise ValueError("Recorded exchange losses do not match the smaller force's actual loss.")
    retires = decision.get("defender_retires")
    changes = payload.get("counter_changes")
    if type(retires) is not bool or not isinstance(changes, list):
        raise ValueError("Invalid decisive combat snapshots.")
    retreat_force = attackers if result == "AE" else (
        defenders if retires or (loser == "defender" and result != "DA") else set()
    )
    checked = {}
    retreated, eliminated_at_start, losses_with_effect = set(), set(), set()
    for change in changes:
        if not isinstance(change, dict):
            raise ValueError("Invalid decisive casualty.")
        uid, old, new = (change.get(field) for field in ("unit_id", "before", "after"))
        path, effects = change.get("path"), change.get("effects")
        if (not isinstance(uid, str) or uid in checked or uid not in attackers | defenders
                or not isinstance(old, dict) or old.get("unit_id") != uid
                or (new is not None and (not isinstance(new, dict) or new.get("unit_id") != uid))
                or not isinstance(path, list) or not path or not isinstance(effects, list) or not effects
                or any(not isinstance(key, (tuple, list)) or len(key) != 4
                       or any(not isinstance(v, str) for v in key[:2])
                       or any(type(v) is not int for v in key[2:]) for key in path)):
            raise ValueError("Invalid decisive combat counter, path, or effects.")
        path = [canonical_key(key) for key in path]
        if hexes is not None:
            if any(key not in hexes for key in path):
                raise ValueError("A decisive combat retreat hex is missing from the campaign.")
            old = restore_units([old], canonical_key, hexes)[uid]
            new = restore_units([new], canonical_key, hexes)[uid] if new is not None else None
        casualty = uid in initial or uid in reciprocal
        retreat = effects[1:] if casualty else effects
        valid_retreat_effects = ("retreat", "stacking reduction", "enemy ZOI reduction",
                                 "enemy ZOI elimination", "no legal retreat")
        eliminated = effects[-1] in ("combat loss elimination", "enemy ZOI elimination", "no legal retreat")
        allowed_fields = {"hex_key", "stack_order"}
        reduced = any(effect in ("combat loss reduction", "stacking reduction", "enemy ZOI reduction") for effect in effects)
        if reduced:
            allowed_fields.update(("active_face", "face_assignment", "image_path"))
        if (path[0] != tuple(old["hex_key"]) or len(set(path)) != len(path)
                or (uid in defenders) != (path[0] == target)
                or (casualty and effects[0] not in ("combat loss elimination", "combat loss reduction"))
                or (retreat and uid not in retreat_force)
                or any(effect not in valid_retreat_effects for effect in retreat)
                or (effects[0] == "combat loss elimination" and retreat)
                or len(path) != 1 + sum(effect != "no legal retreat" for effect in retreat)
                or eliminated != (new is None) or (result == "DA" and new is not None)
                or (new is not None and (
                    tuple(new["hex_key"]) != path[-1] or
                    (reduced and (new.get("active_face") not in ("front", "back")
                                  or new.get("active_face") == old.get("active_face"))) or
                    any(new.get(key) != old.get(key) for key in old.keys() | new.keys() if key not in allowed_fields)
                ))):
            raise ValueError("Recorded decisive combat effects do not match the snapshots.")
        if retreat:
            retreated.add(uid)
        if effects[0] == "combat loss elimination":
            eliminated_at_start.add(uid)
        if eliminated or reduced:
            losses_with_effect.add(uid)
        checked[uid] = {**change, "before": old, "after": new, "path": path}
    if (not (set(initial) | set(reciprocal)).issubset(checked)
            or retreat_force - retreated - eliminated_at_start
            or retires and (result != "HX" or loser != "attacker"
                            or any(checked[uid]["after"] is not None for uid in attackers))):
        raise ValueError("The decisive combat casualties or defender election are incomplete.")
    advance = validate_advance_changes(payload, attack, canonical_key, hexes)
    if advance["advances"] and (loser != "defender" or any(
        uid not in checked or (checked[uid]["after"] is not None and checked[uid]["after"]["hex_key"] == target)
        for uid in defenders
    )):
        raise ValueError("Only a cleared target can receive a decisive combat advance.")
    for move in advance["advances"]:
        uid = move["unit_id"]
        if uid in checked and move["before"] != checked[uid]["after"]:
            raise ValueError("Advance must use the surviving attacker after combat losses.")
    losses = payload.get("replacement_losses")
    if not isinstance(losses, list):
        raise ValueError("Missing decisive combat replacement evidence.")
    seen = set()
    for row in losses:
        if not isinstance(row, dict) or not isinstance(row.get("unit_id"), str):
            raise ValueError("Invalid decisive combat replacement evidence.")
        uid = row["unit_id"]
        side = "attacker" if uid in attackers else "defender"
        disposition = ("annihilated" if result == "DA" else "attacker_advanced" if advance["advances"]
                       else "review_required") if side == "defender" else "review_required"
        if (uid not in checked or uid in seen or row.get("side") != side or row.get("disposition") != disposition
                or row.get("name") != checked[uid]["before"]["name"] or to_fraction(row.get("sp")) < 0):
            raise ValueError("Decisive combat replacement evidence does not match the result.")
        seen.add(uid)
    if seen != losses_with_effect:
        raise ValueError("Replacement evidence must account for each actual decisive loss.")
    return {**payload, **transition, **advance, "counter_changes": list(checked.values())}


def empty_history():
    return {"version": 1, "entries": [], "cursor": 0}


def validate_move_route(route, before, after, canonical_key=tuple, hexes=None):
    if not isinstance(route, dict):
        raise ValueError("Invalid movement route.")
    path, steps = route.get("path"), route.get("steps")
    if (not isinstance(path, list) or not isinstance(steps, list)
            or not steps or len(path) != len(steps) + 1):
        raise ValueError("Movement route and step costs must have matching lengths.")
    keys = []
    for key in path:
        if (not isinstance(key, (list, tuple)) or len(key) != 4
                or any(not isinstance(value, str) for value in key[:2])
                or any(type(value) is not int for value in key[2:])):
            raise ValueError("Invalid movement route hex.")
        key = canonical_key(key)
        if (keys and key == keys[-1]) or (hexes is not None and key not in hexes):
            raise ValueError("Movement route contains a repeated step or missing hex.")
        keys.append(key)
    if keys[0] != tuple(before["hex_key"]) or keys[-1] != tuple(after["hex_key"]):
        raise ValueError("Movement route endpoints do not match its counter snapshots.")
    spent = 0
    for step in steps:
        if not isinstance(step, dict) or type(step.get("estimated")) is not bool:
            raise ValueError("Invalid movement step.")
        paid = to_fraction(step.get("spent"))
        cost = to_fraction(step.get("terrain_cost"))
        if not 0 <= paid <= cost or cost <= 0:
            raise ValueError("Invalid movement step cost.")
        spent += paid
    movement = after.get("ground_movement")
    prior = before.get("ground_movement", {})
    if movement is None:
        raise ValueError("Movement route needs a recorded MP ledger.")
    prior_spent = prior["spent"] if prior.get("window") == movement["window"] else 0
    if spent != to_fraction(movement["spent"]) - to_fraction(prior_spent):
        raise ValueError("Movement step costs do not match the counter's MP ledger.")
    return {**route, "path": [list(key) for key in keys]}


def validate_event_chart(kind, payload, checked):
    if kind not in ("combat_losses", "combat_retreat", "combat_advance", "combat_completion", "combat_decisive") or "chart" not in payload:
        return checked
    chart = payload["chart"]
    if not isinstance(chart, dict) or type(chart.get("manual_column")) is not bool:
        raise ValueError("Invalid recorded combat chart check.")
    if "field_fortification" in chart:
        record = chart["field_fortification"]
        if (not isinstance(record, dict) or type(record.get("level")) is not int or not 1 <= record["level"] <= 4
                or not isinstance(record.get("ruling"), str) or not record["ruling"].strip()
                or record.get("applied") != field_contribution(record["level"], record.get("other_equivalent"))):
            raise ValueError("Invalid recorded combined fortification ruling.")
    column = next((value for value in GROUND_CRT_COLUMNS
                   if f"{value.numerator}:{value.denominator}" == chart.get("column")), None)
    if column is None:
        raise ValueError("Invalid recorded CRT column.")
    _, row = ground_combat_row(chart.get("die_face"), chart.get("modifier"))
    result = ground_combat_result(column, row)
    if (type(chart.get("row")) is not int or chart["row"] != row or chart.get("result") != result
            or (kind in ("combat_losses", "combat_retreat", "combat_decisive") and checked["result"] != result)):
        raise ValueError("Recorded CRT result does not match its column, roll or combat outcome.")
    return {**checked, "chart": deepcopy(chart)}


def append_action(history, kind, before, after, description, *, ownership=None, route=None):
    if before == after:
        return
    entry = {"action_id": uuid4().hex, "timestamp": datetime.now(timezone.utc).isoformat(),
             "kind": kind, "unit_id": (after or before)["unit_id"],
             "description": description, "before": deepcopy(before), "after": deepcopy(after)}
    if ownership:
        entry["ownership_changes"] = validate_ownership_changes(deepcopy(ownership))
    if route is not None:
        entry["movement_route"] = validate_move_route(deepcopy(route), before, after)
    # A new action after Undo replaces the abandoned redo branch.
    history["entries"][history["cursor"]:] = [entry]
    history["cursor"] += 1


def append_event(history, kind, payload, description):
    validator = {
        "dice_roll": validate_roll,
        "attack_result": validate_attack_result,
        "combat_losses": lambda payload: validate_combat_losses_event(deepcopy(payload)),
        "combat_retreat": lambda payload: validate_combat_retreat_event(deepcopy(payload)),
        "combat_decisive": lambda payload: validate_combat_decisive_event(deepcopy(payload)),
        "combat_advance": lambda payload: validate_combat_advance_event(deepcopy(payload)),
        "supply_collapse": lambda payload: validate_supply_event(deepcopy(payload), "supply_collapse"),
        "supply_batch": lambda payload: validate_supply_event(deepcopy(payload), "supply_batch"),
        "supply_logistics": lambda payload: validate_logistics_event(deepcopy(payload)),
        "turn_advance": validate_turn_advance_event,
        "reaction_overrun": validate_reaction_overrun,
        "ground_overrun": lambda payload: validate_ground_overrun(deepcopy(payload)),
        **dict.fromkeys(COMBAT_TURN_ACTIONS, validate_turn_transition),
        "weather_roll": validate_weather_roll_event,
        "initiative_check": validate_initiative_event,
        "hex_ownership": validate_ownership_changes,
        "opening_ur": validate_fortified_region_event,
        **{event: lambda value, event=event: validate_replacement_event(event, deepcopy(value))
           for event in REPLACEMENT_ACTIONS},
        **{event: lambda value, event=event: validate_rail_event(event, deepcopy(value)) for event in RAIL_EVENTS},
        **{event: lambda value, event=event: validate_water_event(event, deepcopy(value)) for event in WATER_EVENTS},
        FIELD_EVENT: lambda value: validate_field_event(deepcopy(value)),
    }.get(kind)
    if validator is None:
        raise ValueError("Unsupported history event.")
    entry = {"action_id": uuid4().hex, "timestamp": datetime.now(timezone.utc).isoformat(),
             "kind": kind, "description": description,
             "payload": validate_event_chart(kind, payload, validator(payload)),
             "before": None, "after": None}
    if kind in REPLACEMENT_ACTIONS:
        replacement_history([*history["entries"][:history["cursor"]], entry])
    if kind in (CAPACITY_EVENT, "rail_move", WATER_MOVE, WATER_CARGO):
        CapacityLedger([*history["entries"][:history["cursor"]], entry])
    if kind in WATER_EVENTS:
        records = [*history["entries"][:history["cursor"]], entry]
        WaterLedger(records)
        if kind == WATER_CARGO:
            supply_balances(records)
    if kind == FIELD_EVENT or kind == "turn_advance" and "field_decay" in entry["payload"]:
        field_fortifications([*history["entries"][:history["cursor"]], entry])
    history["entries"][history["cursor"]:] = [entry]
    history["cursor"] += 1


def restore_history(saved, units, canonical_key, hexes):
    if saved is None:
        return empty_history()
    if (not isinstance(saved, dict) or saved.get("version") != 1
            or not isinstance(saved.get("entries"), list)
            or type(saved.get("cursor")) is not int
            or not 0 <= saved["cursor"] <= len(saved["entries"])):
        raise ValueError("Invalid campaign action history.")
    history = deepcopy(saved)
    ids = set()
    for entry in history["entries"]:
        if not isinstance(entry, dict) or entry.get("kind") not in COUNTER_ACTIONS + EVENT_ACTIONS:
            raise ValueError("Invalid history action.")
        for field in ("action_id", "timestamp", "description"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                raise ValueError(f"Invalid history {field}.")
        if entry["action_id"] in ids:
            raise ValueError("Duplicate history action ID.")
        ids.add(entry["action_id"])
        if entry["kind"] in EVENT_ACTIONS:
            if entry.get("before", "missing") is not None or entry.get("after", "missing") is not None:
                raise ValueError("Result-only history events cannot change counters.")
            validator = {
                "dice_roll": validate_roll,
                "attack_result": validate_attack_result,
                "combat_losses": lambda payload: validate_combat_losses_event(payload, canonical_key, hexes),
                "combat_retreat": lambda payload: validate_combat_retreat_event(payload, canonical_key, hexes),
                "combat_decisive": lambda payload: validate_combat_decisive_event(payload, canonical_key, hexes),
                "combat_advance": lambda payload: validate_combat_advance_event(payload, canonical_key, hexes),
                "supply_collapse": lambda payload: validate_supply_event(payload, "supply_collapse", canonical_key, hexes),
                "supply_batch": lambda payload: validate_supply_event(payload, "supply_batch", canonical_key, hexes),
                "supply_logistics": lambda payload: validate_logistics_event(payload, canonical_key, hexes),
                "turn_advance": lambda payload: validate_turn_advance_event(payload, canonical_key, hexes),
                "reaction_overrun": lambda payload: validate_reaction_overrun(payload, canonical_key, hexes),
                "ground_overrun": lambda payload: validate_ground_overrun(payload, canonical_key, hexes),
                **dict.fromkeys(COMBAT_TURN_ACTIONS, validate_turn_transition),
                "weather_roll": validate_weather_roll_event,
                "initiative_check": validate_initiative_event,
                "hex_ownership": lambda changes: validate_ownership_changes(changes, canonical_key, hexes),
                "opening_ur": validate_fortified_region_event,
                **{event: lambda value, event=event: validate_replacement_event(event, value, canonical_key, hexes)
                   for event in REPLACEMENT_ACTIONS},
                **{event: lambda value, event=event: validate_rail_event(event, value, canonical_key, hexes)
                   for event in RAIL_EVENTS},
                **{event: lambda value, event=event: validate_water_event(event, value, canonical_key, hexes)
                   for event in WATER_EVENTS},
                FIELD_EVENT: lambda value: validate_field_event(value, canonical_key, hexes),
            }[entry["kind"]]
            payload = entry.get("payload")
            entry["payload"] = validate_event_chart(entry["kind"], payload, validator(payload))
            if entry["kind"] == "attack_result":
                key = canonical_key(entry["payload"]["target_hex"])
                if key not in hexes:
                    raise ValueError("History attack target is missing from campaign.")
                entry["payload"]["target_hex"] = list(key)
            continue
        if entry["kind"] == "move" and "ownership_changes" in entry:
            validate_ownership_changes(entry["ownership_changes"], canonical_key, hexes)
        if not isinstance(entry.get("unit_id"), str) or not entry["unit_id"].strip():
            raise ValueError("Invalid history unit_id.")
        for field in ("before", "after"):
            if field not in entry:
                raise ValueError("History action is missing its snapshots.")
            value = entry[field]
            if value is not None:
                restored = restore_units([value], canonical_key, hexes)
                if entry["unit_id"] not in restored:
                    raise ValueError("History snapshot instance ID mismatch.")
                entry[field] = restored[entry["unit_id"]]
        if (entry["after"] is None or (entry["kind"] == "place") != (entry["before"] is None)
                or entry["before"] == entry["after"]):
            raise ValueError("Invalid action snapshots.")
        if entry["kind"] == "move" and "movement_route" in entry:
            entry["movement_route"] = validate_move_route(
                entry["movement_route"], entry["before"], entry["after"], canonical_key, hexes,
            )
        if entry["kind"] == "detrain":
            expected = {**entry["before"], "entrained": False}
            expected.pop("rail_travel", None)
            if entry["before"].get("entrained") is not True or entry["after"] != expected:
                raise ValueError("Invalid detraining snapshots.")

    supply_balances(history["entries"])
    replacement_history(history["entries"])
    CapacityLedger(history["entries"])
    WaterLedger(history["entries"])
    field_fortifications(history["entries"])
    # Validate the ownership track against the saved cursor in both directions.
    for entries, expected, target in (
        (reversed(history["entries"][:history["cursor"]]), "after", "before"),
        (history["entries"][history["cursor"]:], "before", "after"),
    ):
        owners = {}
        for entry in entries:
            for change in ownership_changes(entry):
                key = tuple(change["key"])
                if owners.get(key, hexes[key].get("owner_side")) != change[expected]:
                    raise ValueError("History does not match saved hex ownership.")
                owners[key] = change[target]

    # Derive the starting state, then replay the entire chain, including redo.
    state = deepcopy(units)
    for entry in reversed(history["entries"][:history["cursor"]]):
        for change in counter_changes(entry):
            uid = change["unit_id"]
            if state.get(uid) != change["after"]:
                raise ValueError("History does not match saved counter state.")
            if change["before"] is None:
                state.pop(uid)
            else:
                state[uid] = deepcopy(change["before"])
    for index, entry in enumerate(history["entries"]):
        for change in counter_changes(entry):
            uid = change["unit_id"]
            if state.get(uid) != change["before"]:
                raise ValueError("Inconsistent history action sequence.")
            if change["after"] is None:
                state.pop(uid)
            else:
                state[uid] = deepcopy(change["after"])
        if index + 1 == history["cursor"] and state != units:
            raise ValueError("History cursor does not match campaign state.")
    return history
