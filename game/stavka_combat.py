"""Resolve a CRT retreat denied by Order No. 270 (R16a 17.C.10.j.i.4.b)."""

from copy import deepcopy
from fractions import Fraction

from counters.counter_faces import face_pixmap
from game.action_history import append_event, counter_changes
from game.soviet_politics import recorded_combat_withdrawal, soviet_ground
from rules.artillery_effects import artillery_kind
from rules.combat_odds import ground_combat_losses
from rules.foundations import to_fraction
from rules.movement import classify_ground_unit_movement
from rules.turn_sequence import pending_ground_attacks, record_ground_combat_complete


class StavkaCombat:
    def __init__(self, view, attack_id, result, retreated_points=None, *, decisive=None):
        self.view, self.attack_id, self.result = view, attack_id, result
        order = recorded_combat_withdrawal(view, attack_id)
        self.target, side, self.definitions, self.defenders = view.combat_retreat_context(attack_id)
        if not order or order["roll"]["value"] < 4 or side != "allied" or not all(
            uid in order["units"] and soviet_ground(view, self.definitions[view.units[uid]["type_id"]])
            for uid in self.defenders
        ):
            raise ValueError("Apply Order No. 270 to a recorded denied retreat by the Soviet defending force.")
        attack = next(item for item in pending_ground_attacks(view.turn_state) if item["attack_id"] == attack_id)
        self.attackers = attack["attacker_ids"]
        if any(uid not in view.units or view.campaign_unit_side(self.definitions.get(view.units[uid]["type_id"])) != "axis"
               for uid in self.attackers):
            raise ValueError("Verify every declared Axis attacker before assigning losses.")
        self.turn, self.original = deepcopy(view.turn_state), deepcopy(view.units)
        self.units = self.original.copy()
        self.defending_points = view.combat_defending_points(self.target)
        self.retreated_points = view.recorded_retreat_sp(self.target) if retreated_points is None else to_fraction(retreated_points)
        self.decisive_base = None
        self.requirements = (("soviet_order", 4), ("axis_order", 1))
        if decisive is not None:
            if (decisive.original != self.original or decisive.turn != self.turn or not decisive.pending
                    or decisive.decisive["loss_side"] != "defender" or not set(decisive.pending).issubset(self.defenders)):
                raise ValueError("Stage the ordinary decisive casualties before applying the denied Soviet retreat.")
            self.units = decisive.units.copy()
            changes = [
                {"unit_id": uid, "before": self.original[uid], "after": self.units.get(uid),
                 "effects": decisive.effects[uid], "path": path}
                for uid, path in decisive.paths.items() if decisive.effects[uid]
            ]
            self.decisive_base = {
                "decisive": decisive.decisive, "counter_changes": changes,
                "replacement_losses": view.decisive_replacement_losses(decisive, changes, False),
            }
        else:
            axis, soviet, retreat = ground_combat_losses(result, self.defending_points, self.retreated_points)
            if not retreat:
                raise ValueError("This CRT result does not require Soviet retreat.")
            self.requirements = (("axis_crt", axis), ("soviet_crt", soviet), *self.requirements)
        self.stages = []

    def eligible_axis(self, uid):
        unit = self.units[uid]
        definition = self.definitions[unit["type_id"]]
        face = self.view.effective_unit_face(unit)
        kind = (definition.get("ground", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type") or "")
        descriptors = definition.get("ground", {}).get(face, {}).get("descriptors") or definition.get("faces", {}).get(face, {}).get("descriptors") or ()
        classification = classify_ground_unit_movement(definition, active_face=face)
        return (definition.get("review_status") == "Verified" and not artillery_kind(kind, descriptors)
                and classification["status"] == "allowed" and not classification["value"]["is_support_unit"])

    def choices(self):
        stage, required = self.requirements[len(self.stages)]
        ids = self.attackers if stage.startswith("axis") else self.defenders
        available = [uid for uid in ids if uid in self.units and (stage != "axis_order" or self.eligible_axis(uid))]
        options = self.view.combat_casualty_options(available, self.definitions, battle_hex=self.target, units=self.units) if required else []
        capacity = sum((item.full_loss / item.loss_scale for item in options), Fraction())
        return stage, min(capacity, required), options

    def stage(self, selections):
        stage, required, options = self.choices()
        changes, _ = self.view.prepare_combat_casualties(required, options, selections, units=self.units)
        for change in changes:
            uid = change["unit_id"]
            if change["after"] is None:
                self.units.pop(uid)
            else:
                self.units[uid] = change["after"]
        self.stages.append({"stage": stage, "required": str(required), "counter_changes": changes,
                            "capacity": str(sum((item.full_loss / item.loss_scale for item in options), Fraction())),
                            "eligible": [item.unit_id for item in options],
                            "ice": [item.unit_id for item in options if item.loss_scale == 2]})

    def commit(self, *, advance_ids=(), chart=None):
        view = self.view
        if (len(self.stages) != len(self.requirements) or self.turn != view.turn_state
                or self.original != view.units or view.history_blocked()):
            raise ValueError("Finish the current casualty review before applying the result.")
        occupied = any(uid in self.units for uid in self.defenders)
        if advance_ids and occupied:
            raise ValueError("Soviet survivors hold the hex. Axis advance requires an empty target.")
        advanced, owners = ([], []) if occupied else view.prepare_combat_advance(self.attack_id, advance_ids, units=self.units)
        row = {"attack_id": self.attack_id, "result": self.result, "before_turn": self.turn,
               "after_turn": record_ground_combat_complete(self.turn, self.attack_id),
               "defending_sp": str(self.defending_points), "retreated_sp": str(self.retreated_points),
               "defenders": self.defenders, "stages": self.stages, "advances": advanced, "ownership_changes": owners}
        if chart is not None:
            row["chart"] = chart
        if self.decisive_base is not None:
            row["decisive_base"] = self.decisive_base
        changes = counter_changes({"kind": "combat_stavka", "payload": row})
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                   for change in changes if change["after"] is not None}
        append_event(view.action_history, "combat_stavka", row,
                     f"Order No. 270 · {self.result} at {view.mapped_hex_reference(self.target)} · retreat denied")
        view.turn_state = row["after_turn"]
        view.apply_hex_ownership(owners, "after")
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.turn_changed.emit()
        view.history_changed.emit()
