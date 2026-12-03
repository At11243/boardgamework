"""Ground-combat consequences and one-turn repairs for river flotillas."""

from counters.counter_faces import face_pixmap
from game.action_history import append_event, river_hull_history
from game.river_movement import river_counter_available, river_stack_points
from game.water_transport import WaterRoutes
from rules.opening_setup import RIVER_UNIT_TYPES
from rules.river_battle import (RIVER_DAMAGE, RIVER_GROUND_HITS, RIVER_REPAIR, RIVER_REPAIR_PHASE,
                                flotilla_after_hits, flotilla_capacity)
from rules.river_cargo import cargo_manifest
from rules.turn_sequence import non_phasing_side, phasing_side


RIVER_REPAIR_SETTLEMENTS = {"Town", "Large Town", "Small City", "Major City", "Great City"}


def river_ship(view, unit, definition):
    if not river_counter_available(unit) or definition.get("unit_type") not in RIVER_UNIT_TYPES:
        return None
    try:
        return definition["unit_type"] if river_stack_points(definition, view.effective_unit_face(unit), unit) else None
    except ValueError:
        return None


class RiverBattle:
    def __init__(self, view):
        self.view = view
        self.window = view.movement_window()
        self.uid = view.selected_unit_id
        self.unit = view.units.get(self.uid)
        definition = view.load_unit_definitions_lookup().get(self.unit["type_id"], {}) if self.unit else {}
        if not view.board_records or view.history_blocked() or river_ship(view, self.unit, definition) != "River Flotilla":
            raise ValueError("Select a deployed River Flotilla with reviewed ratings.")
        self.side = view.campaign_unit_side(definition)
        self.site = self.unit["hex_key"]
        self.hits = self.unit.get("naval_hits", 0)

    def damage_attacks(self):
        turn = self.view.turn_state
        if self.window[2] != "combat_resolution" or self.side != non_phasing_side(turn):
            return {}
        return {row["attack_id"]: row for row in turn["declared_attacks"]
                if tuple(row["target_hex"]) == self.site}

    def cargo(self):
        history = self.view.action_history
        return cargo_manifest(history["entries"][:history["cursor"]], self.uid)

    def repair_status(self):
        if self.window[2] != RIVER_REPAIR_PHASE or self.side != phasing_side(self.view.turn_state):
            raise ValueError("Review a friendly flotilla during its Initial Administration.")
        props = self.view.map_definitions.get(self.site, {})
        if (not self.hits or self.view.hexes.get(self.site, {}).get("owner_side") != self.side
                or "Verified" not in (props.get("review_status"), props.get("details_review_status"))
                or (props.get("settlement") or {}).get("type") not in RIVER_REPAIR_SETTLEMENTS
                or not any(WaterRoutes(self.view).river_sides(self.site, True))):
            raise ValueError("Repairs need a damaged flotilla in a verified friendly town or city on the river.")
        history = self.view.action_history
        return river_hull_history(history["entries"][:history["cursor"]]).get(self.uid)

    def record_damage(self, attack_id, result, losses, *, ruling):
        if attack_id not in self.damage_attacks() or result not in RIVER_GROUND_HITS:
            raise ValueError("Choose a declared ground attack at the flotilla's defending bank.")
        hits = self.hits + RIVER_GROUND_HITS[result]
        after = flotilla_after_hits(self.unit, hits)
        cargo = self.cargo()
        chosen = set(losses) if after else set(cargo)
        if not chosen <= cargo.keys():
            raise ValueError("Choose only cargo presently aboard the selected flotilla.")
        removed = [{"unit_id": uid, "before": self.view.units[uid], "after": None} for uid in sorted(chosen)]
        return self._record(RIVER_DAMAGE, after, ruling, removed=removed, attack_id=attack_id,
                            result=result, capacity=flotilla_capacity(hits))

    def record_repair(self, *, ruling):
        pending = self.repair_status()
        after = flotilla_after_hits(self.unit, self.hits - 1) if pending else self.unit
        return self._record(RIVER_REPAIR, after, ruling, operation="finish" if pending else "start")

    def _record(self, kind, after, ruling, *, removed=(), **facts):
        view = self.view
        changes = [{"unit_id": self.uid, "before": self.unit, "after": after}, *removed]
        row = dict(window=self.window, unit_id=self.uid, site=list(self.site), side=self.side,
                   counter_changes=changes, ruling=ruling.strip(), **facts)
        pictures = {self.uid: face_pixmap(after, view.counter_project_dir)} if after else {}
        append_event(view.action_history, kind, row, f"{self.unit['name']} · {facts.get('result', facts.get('operation'))}")
        view.apply_combat_counter_snapshots(changes, "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
