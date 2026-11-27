"""Versioned counter actions with complete instance snapshots and a replay cursor."""
from copy import deepcopy
from datetime import datetime, timezone
from uuid import uuid4
from counters.counter_state import restore_units
from rules import to_fraction, validate_roll, validate_attack_result, validate_turn_state
from rules.combat_odds import ground_combat_losses
from rules.hex_control import SIDES
from rules.logistics import logistics_delta, supply_balances
from rules.supply import collapse_modifiers, pending_collapse, validate_collapse_check
from rules.turn_sequence import apply_initiative_check, record_ground_combat_complete

COUNTER_ACTIONS = ("place", "flip", "move", "ground_supply")
COMBAT_TURN_ACTIONS = ("combat_declaration", "combat_completion")
EVENT_ACTIONS = (
    "dice_roll", "attack_result", "turn_advance", "weather_roll", "initiative_check",
    "hex_ownership", "combat_losses", "combat_retreat", "supply_collapse", "supply_batch",
    "supply_logistics", "combat_advance", *COMBAT_TURN_ACTIONS,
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
    if entry["kind"] in ("combat_advance", "combat_retreat"):
        return entry["payload"].get("ownership_changes", [])
    return entry.get("ownership_changes", []) if entry["kind"] == "move" else []


def validate_turn_transition(payload):
    if not isinstance(payload, dict):
        raise ValueError("Invalid turn transition payload.")
    before = validate_turn_state(payload.get("before_turn"))
    after = validate_turn_state(payload.get("after_turn"))
    if before == after:
        raise ValueError("Turn transition before and after states cannot be identical.")
    return {"before_turn": before, "after_turn": after}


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
    return {**checked, "roll": roll}


def counter_changes(entry):
    if entry["kind"] in ("combat_advance", "combat_retreat"):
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
    return [entry] if entry["kind"] in COUNTER_ACTIONS else []


def validate_logistics_event(payload, canonical_key=tuple, hexes=None):
    if not isinstance(payload, dict):
        raise ValueError("Invalid supply ledger entry.")
    operation = payload.get("operation")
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


def empty_history():
    return {"version": 1, "entries": [], "cursor": 0}


def append_action(history, kind, before, after, description, *, ownership=None):
    if before == after:
        return
    entry = {"action_id": uuid4().hex, "timestamp": datetime.now(timezone.utc).isoformat(),
             "kind": kind, "unit_id": (after or before)["unit_id"],
             "description": description, "before": deepcopy(before), "after": deepcopy(after)}
    if ownership:
        entry["ownership_changes"] = validate_ownership_changes(deepcopy(ownership))
    # A new action after Undo replaces the abandoned redo branch.
    history["entries"][history["cursor"]:] = [entry]
    history["cursor"] += 1


def append_event(history, kind, payload, description):
    validator = {
        "dice_roll": validate_roll,
        "attack_result": validate_attack_result,
        "combat_losses": lambda payload: validate_combat_losses_event(deepcopy(payload)),
        "combat_retreat": lambda payload: validate_combat_retreat_event(deepcopy(payload)),
        "combat_advance": lambda payload: validate_combat_advance_event(deepcopy(payload)),
        "supply_collapse": lambda payload: validate_supply_event(deepcopy(payload), "supply_collapse"),
        "supply_batch": lambda payload: validate_supply_event(deepcopy(payload), "supply_batch"),
        "supply_logistics": lambda payload: validate_logistics_event(deepcopy(payload)),
        "turn_advance": validate_turn_transition,
        **dict.fromkeys(COMBAT_TURN_ACTIONS, validate_turn_transition),
        "weather_roll": validate_weather_roll_event,
        "initiative_check": validate_initiative_event,
        "hex_ownership": validate_ownership_changes,
    }.get(kind)
    if validator is None:
        raise ValueError("Unsupported history event.")
    entry = {"action_id": uuid4().hex, "timestamp": datetime.now(timezone.utc).isoformat(),
             "kind": kind, "description": description, "payload": validator(payload),
             "before": None, "after": None}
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
                "combat_advance": lambda payload: validate_combat_advance_event(payload, canonical_key, hexes),
                "supply_collapse": lambda payload: validate_supply_event(payload, "supply_collapse", canonical_key, hexes),
                "supply_batch": lambda payload: validate_supply_event(payload, "supply_batch", canonical_key, hexes),
                "supply_logistics": lambda payload: validate_logistics_event(payload, canonical_key, hexes),
                "turn_advance": validate_turn_transition,
                **dict.fromkeys(COMBAT_TURN_ACTIONS, validate_turn_transition),
                "weather_roll": validate_weather_roll_event,
                "initiative_check": validate_initiative_event,
                "hex_ownership": lambda changes: validate_ownership_changes(changes, canonical_key, hexes),
            }[entry["kind"]]
            entry["payload"] = validator(entry.get("payload"))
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

    supply_balances(history["entries"])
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
