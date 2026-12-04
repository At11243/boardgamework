"""Count verified ground recce equivalents and record a contested result before the CRT."""

from collections import defaultdict
from copy import deepcopy

from counters.counter_state import stack_ids
from game.action_history import append_event
from game.ground_special_effects import active_kind, active_points
from rules.airborne import occupied_airborne_site
from rules.ground_reconnaissance import GROUND_RECCE, RECCE_CEV, recce_outcome
from rules.partisans import is_soviet_partisan
from rules.soviet_special_units import is_dovator
from rules.turn_sequence import non_phasing_side, pending_ground_attacks, phasing_side
from rules.foundations import effective_option


def recce_reviews(view):
    history = view.action_history
    return [entry["payload"] for entry in history["entries"][:history["cursor"]]
            if entry["kind"] == GROUND_RECCE and entry["payload"]["window"][:2] == view.movement_window()[:2]]


def surviving_attackers(view, attack):
    if effective_option(view.turn_state["rules_profile"]["options"], "fog_of_war") == "off":
        return attack["attacker_ids"]
    eliminated = {change["unit_id"] for row in recce_reviews(view) for change in row["counter_changes"]}
    return [uid for uid in attack["attacker_ids"] if uid not in eliminated]


def recce_group(view, ids, side, definitions, depleted):
    standalone, divisions, partisans = [], defaultdict(list), []
    for uid in ids:
        unit = view.units.get(uid)
        if not unit or unit.get("naval_cargo") or unit.get("mission"):
            continue
        definition = definitions.get(unit["type_id"], {})
        if definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit":
            continue
        if view.campaign_unit_side(definition) != side or uid in depleted:
            continue
        face = view.effective_unit_face(unit)
        face_data = (definition.get("faces") or {}).get(face, {})
        descriptors = {text.strip().casefold() for text in face_data.get("descriptors") or ()}
        size = face_data.get("unit_size_override") or definition.get("unit_size")
        kind = active_kind(definition, face)
        if is_dovator(definition) or descriptors.intersection({"recce capable", "reconnaissance", "recce"}):
            standalone.append(uid)
        elif is_soviet_partisan(unit["type_id"], definition, face) and active_points(definition, face) == 1:
            standalone.append(uid)
            partisans.append(uid)
        elif kind in ("Light Armour", "Cavalry") and size in ("Battalion", "Regiment", "Brigade"):
            standalone.append(uid)
        elif size == "Division":
            divisions[unit["hex_key"]].append(uid)
    organic = [sorted(ids)[index:index + 3] for ids in divisions.values() for index in range(0, len(ids) - 2, 3)]
    return {"standalone": sorted(standalone), "organic": sorted(organic), "partisans": sorted(partisans)}


def recce_combat(view, attack):
    if effective_option(view.turn_state["rules_profile"]["options"], "fog_of_war") == "off":
        return None
    reviews = recce_reviews(view)
    previous = next((row for row in reviews if row["attack_id"] == attack["attack_id"]), None)
    if previous:
        return previous
    depleted = {uid for row in reviews if row["outcome"] == "losses"
                for group in row["groups"] for trio in group["organic"] for uid in trio}
    target = tuple(attack["target_hex"])
    retreated = view.recorded_retreat_ids(target)
    defenders = [uid for uid in stack_ids(view.units, target) if uid not in retreated
                 and occupied_airborne_site(view.units[uid], view.movement_window()) != target]
    definitions = view.load_unit_definitions_lookup()
    groups = [recce_group(view, ids, side, definitions, depleted)
              for ids, side in ((surviving_attackers(view, attack), phasing_side(view.turn_state)),
                                (defenders, non_phasing_side(view.turn_state)))]
    counts = [len(group["standalone"]) + len(group["organic"]) for group in groups]
    return {"groups": groups, "counts": counts, "outcome": recce_outcome(*counts)}


def require_recce_resolution(view, attack_id):
    attack = next((item for item in pending_ground_attacks(view.turn_state) if item["attack_id"] == attack_id), None)
    review = recce_combat(view, attack) if attack else None
    if review and review["outcome"] == "contested":
        raise ValueError("Resolve contested ground reconnaissance before applying the combat result.")


def resolve_recce(view, attack_id, *, manual_faces=None):
    attack = next((item for item in pending_ground_attacks(view.turn_state) if item["attack_id"] == attack_id), None)
    window = view.movement_window()
    if not attack or view.history_blocked() or window[2] != "combat_resolution":
        raise ValueError("Choose a pending attack during Ground Combat Resolution.")
    plan = recce_combat(view, attack)
    if not plan or plan["outcome"] != "contested":
        raise ValueError("This attack has no unresolved contested ground reconnaissance.")
    roll = view.dice_service.roll("1D10", manual_faces=manual_faces, purpose="Contested ground reconnaissance")
    outcome = recce_outcome(*plan["counts"], roll["value"])
    changes = []
    if outcome == "losses":
        changes = [{"unit_id": uid, "before": view.units[uid], "after": None}
                   for group in plan["groups"] for uid in group["standalone"]]
    row = {**plan, "attack_id": attack_id, "site": attack["target_hex"], "window": window,
           "before_turn": deepcopy(view.turn_state), "roll": roll, "outcome": outcome,
           "counter_changes": changes, "ruling": "R16a 2.K.5, printed p11 / PDF p13"}
    append_event(view.action_history, GROUND_RECCE, row, f"Contested reconnaissance · D10 {roll['value']} · {outcome}")
    view.apply_combat_counter_snapshots(changes, "after", {})
    view.history_changed.emit()
    view.stack_changed.emit()
    return row


def recce_cev(review):
    return RECCE_CEV.get(review["outcome"], 0) if review else 0
