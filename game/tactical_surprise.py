"""Record optional regular or commando surprise before the ground CRT roll."""
from fractions import Fraction

from game.action_history import append_event
from game.airborne import airborne_surprise_options, amphibious_surprise_options
from game.ground_special_effects import COMMANDO, active_kind, active_points
from rules.soviet_special_units import is_omsbon
from rules.tactical_surprise import commando_modifier, ground_surprise_drm
from rules.turn_sequence import pending_ground_attacks, phasing_side


def recorded_tactical_surprise(view, attack):
    history = view.action_history
    return next((entry["payload"] for entry in reversed(history["entries"][:history["cursor"]])
                 if entry["kind"] in ("airborne_surprise", "ground_surprise")
                 and entry["payload"]["attack_id"] == attack["attack_id"]), None)


def ground_surprise_plan(view, attack):
    force, alone, modifier, _ = ground_surprise_review(view, attack)
    return force, alone, modifier


def ground_surprise_review(view, attack):
    definitions = view.load_unit_definitions_lookup()
    force, omsbon = {}, []
    side = phasing_side(view.turn_state)
    for uid in attack["attacker_ids"]:
        unit = view.units.get(uid)
        definition = definitions.get(unit["type_id"], {}) if unit else {}
        if definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit":
            continue
        face = view.effective_unit_face(unit)
        if active_kind(definition, face) == COMMANDO:
            points = active_points(definition, face)
            if points is None:
                raise ValueError("Verify the participating commando's stacking points before attempting surprise.")
            if points:
                force[uid] = points
                if side == "allied" and is_omsbon(definition):
                    omsbon.append(uid)
    total = sum(force.values(), Fraction())
    if total < Fraction(1, 2):
        return {}, False, 0, []
    alone = set(force) == set(attack["attacker_ids"])
    modifier = commando_modifier(total, alone=alone) + int(bool(omsbon))
    return {uid: str(points) for uid, points in force.items()}, alone, modifier, sorted(omsbon)


def resolve_ground_surprise(view, attack_id, *, manual_faces=None):
    window = view.movement_window()
    attack = next((item for item in pending_ground_attacks(view.turn_state) if item["attack_id"] == attack_id), None)
    if window[2] != "combat_resolution" or not attack or view.history_blocked():
        raise ValueError("Choose a pending attack during Ground Combat Resolution.")
    if recorded_tactical_surprise(view, attack):
        raise ValueError("Tactical surprise was already rolled for this attack.")
    if airborne_surprise_options(view, attack) or amphibious_surprise_options(view, attack):
        raise ValueError("Use the landing surprise roll for this attack.")
    force, alone, modifier, omsbon = ground_surprise_review(view, attack)
    roll = view.dice_service.roll("1D10", purpose="Ground tactical surprise", manual_faces=manual_faces)
    drm = ground_surprise_drm(roll["value"], modifier, commando=bool(force))
    row = {"window": window, "site": attack["target_hex"], "attack_id": attack_id, "commando_sp": force,
           "alone": alone, "side": phasing_side(view.turn_state), "modifier": modifier, "roll": roll,
           "combat_drm": drm, "ruling": "R16a 10.L.11.b and 10.M, C16 p11", "counter_changes": []}
    if omsbon:
        row["omsbon"] = omsbon
        row["ruling"] += " · R16a 17.C.10.l.vi.1.a, printed p162 / PDF p164"
    label = view.mapped_hex_reference(tuple(row["site"]))
    append_event(view.action_history, "ground_surprise", row, f"{label} · Tactical surprise {'gained' if drm == 2 else 'failed'}")
    view.history_changed.emit()
    return row
