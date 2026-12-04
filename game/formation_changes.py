"""Campaign breakdown boxes and German Arko assembly (R16a 14.A)."""
from copy import deepcopy
from uuid import uuid4

from counters.counter_faces import face_pixmap, identified_face
from game.action_history import append_event
from rules.airborne import landing_effect
from rules.artillery_effects import artillery_kind
from rules.combat_odds import printed_ground_strength
from rules.engineering import FORMATION_EVENT, FORMATION_PHASES, arko_strength
from rules.foundations import to_fraction
from rules.movement import classify_ground_unit_movement
from rules.opening_setup import opening_movement_restriction
from rules.sides import nationality_key
from rules.turn_sequence import phasing_side


class FormationChanges:
    def __init__(self, view):
        self.view = view
        self.definitions = view.load_unit_definitions_lookup()

    def reviewed(self, unit, *, sizes):
        definition = self.definitions.get(unit["type_id"], {})
        face = identified_face(unit, unit.get("face_assignment") or definition, self.view.counter_project_dir)
        ground = definition.get("ground", {}).get(face, {})
        finding = classify_ground_unit_movement(definition, active_face=face)["value"] or {}
        size = finding.get("unit_size_symbol")
        if size not in sizes or self.view.campaign_unit_side(definition) != phasing_side(self.view.turn_state):
            raise ValueError("Choose correctly sized, verified counters of the acting side.")
        rating_definition = definition
        if not ground.get("format") and definition.get("ground", {}).get("format"):
            rating_definition = {**definition, "ground": {face: {**ground, "format": definition["ground"]["format"]}}}
        ratings = tuple(printed_ground_strength(rating_definition, face, attacking=attack) for attack in (True, False))
        if None in ratings:
            raise ValueError("Review both combat ratings on each counter's active face.")
        return definition, ground, ratings

    def instance(self, type_id, site, order, *, face="front", unit_id=None):
        definition = self.definitions.get(type_id, {})
        if not definition.get(f"{face}_image"):
            raise ValueError(f"Review the {face} artwork for {type_id}.")
        return {"unit_id": unit_id or uuid4().hex, "type_id": type_id,
                "name": definition.get("designation") or type_id,
                "image_path": definition[f"{face}_image"], "hex_key": site, "stack_order": order, "active_face": face}

    def participants(self, ids, sizes, *, airborne_reunion=False):
        view, site = self.view, self.view.selected_hex_key
        if len(ids) != len(set(ids)):
            raise ValueError("Select distinct counters.")
        units = [view.units.get(uid) for uid in ids]
        for unit in units:
            # R16a 10.N.2.d permits reunion in place. The division inherits
            # the landing marker and its same-phase movement restriction.
            reunited_landing = (airborne_reunion and unit
                                and landing_effect(unit, view.movement_window()).get("player_turn") == view.movement_window()[:2]
                                and not view.current_overrun_effects(unit) and not unit.get("river_landing"))
            if (unit is None or unit["hex_key"] != site or unit.get("entrained") or unit.get("naval_cargo")
                    or unit.get("river_cargo") or view.overrun_movement_ended(unit) and not reunited_landing
                    or opening_movement_restriction(unit, view.turn_state)):
                raise ValueError("Place all necessary uncommitted counters together in the selected hex.")
            self.reviewed(unit, sizes=sizes)
        return units

    def box(self, uid, operation):
        history = self.view.action_history
        for entry in reversed(history["entries"][:history["cursor"]]):
            if entry["kind"] == FORMATION_EVENT:
                row = entry["payload"]
                if row["formation"] == uid:
                    return row if row["operation"] == operation else None
        return None

    def split(self, parent_id, type_ids, *, fixed, ruling):
        view = self.view
        self.require("split", ruling)
        parent, = self.participants([parent_id], ("XX",))
        if parent.get("breakdown_parent"):
            raise ValueError("A breakdown component cannot be used as a parent.")
        if len(type_ids) < 2 or len(set(type_ids)) != len(type_ids):
            raise ValueError("Select at least two distinct breakdown counter definitions.")
        previous = self.box(parent_id, "reassemble")
        if previous and previous["fixed"] and (not fixed or sorted(type_ids) != sorted(previous["component_types"])):
            raise ValueError("Use the fixed component designations already recorded for this division.")
        definition, _, strength = self.reviewed(parent, sizes=("XX",))
        children = [self.instance(type_id, parent["hex_key"], parent["stack_order"] + i)
                    for i, type_id in enumerate(type_ids)]
        available = [unit["type_id"] for unit in view.units.values()]
        if any(type_id in available for type_id in type_ids):
            raise ValueError("The designated component counter is already in play.")
        ratings = []
        for child in children:
            child_def, _, values = self.reviewed(child, sizes=("III", "X"))
            if nationality_key(child_def.get("nationality", "")) != nationality_key(definition.get("nationality", "")):
                raise ValueError("Review the component's national designation.")
            ratings.append(values)
            child["breakdown_parent"] = parent_id
            self.carry_state(child, [parent])
        if not fixed and tuple(map(sum, zip(*ratings))) != strength:
            raise ValueError("Open-choice components must match both printed division combat ratings.")
        changes = [self.change(parent, None), *(self.change(None, child) for child in children)]
        self.record("split", parent_id, changes, ruling, fixed=fixed, component_types=list(type_ids))

    def reassemble(self, parent_id, *, ruling):
        self.require("reassemble", ruling)
        box = self.box(parent_id, "split")
        if box is None:
            raise ValueError("Choose a division with an active breakdown box.")
        changes = box["counter_changes"]
        parent = deepcopy(changes[0]["before"])
        ids = [change["unit_id"] for change in changes[1:]]
        children = self.participants(ids, ("III", "X"), airborne_reunion=True)
        if any(child.get("breakdown_parent") != parent_id or child["active_face"] != change["after"]["active_face"]
               for child, change in zip(children, changes[1:])):
            raise ValueError("All designated components must be present on their recorded breakdown faces.")
        parent["hex_key"] = self.view.selected_hex_key
        landings = [landing_effect(child, self.view.movement_window()) for child in children]
        if any(landing.get("assault_hex") for landing in landings) and any(
                landing.get("result") == "cannot_attack" for landing in landings):
            raise ValueError("Resolve the occupied drop zone before joining components unable to attack this turn.")
        self.carry_state(parent, children)
        self.record("reassemble", parent_id, [self.change(None, parent), *(self.change(child, None) for child in children)],
                    ruling, fixed=box["fixed"], component_types=box["component_types"])

    def assemble_arko(self, host_id, other_ids, *, ruling):
        self.require("assemble_arko", ruling)
        battalions = self.participants([host_id, *other_ids], ("II",))
        ratings = []
        for unit in battalions:
            definition, ground, strength = self.reviewed(unit, sizes=("II",))
            face = self.view.effective_unit_face(unit)
            movement = classify_ground_unit_movement(definition, active_face=face)["value"] or {}
            descriptors = definition.get("faces", {}).get(face, {}).get("descriptors", [])
            if (nationality_key(definition.get("nationality", "")) not in ("germany", "german")
                    or artillery_kind(ground.get("unit_type_override") or definition.get("unit_type") or "", descriptors) != "heavy"
                    or not (movement.get("is_motorised") or movement.get("is_semi_motorised"))):
                raise ValueError("Select German motorized or semi-motorized heavy artillery battalions.")
            ratings.append(strength)
        host, *others = battalions
        combined = self.instance(host["type_id"], host["hex_key"], host["stack_order"], face="back", unit_id=host_id)
        _, ground, strength = self.reviewed(combined, sizes=("III",))
        if strength != arko_strength(ratings) or str(ground.get("movement")) != "18":
            raise ValueError("Choose the battalion whose reverse matches the Arko chart result.")
        self.carry_state(combined, battalions)
        self.record("assemble_arko", host_id, [self.change(host, combined), *(self.change(unit, None) for unit in others)],
                    ruling, component_replacements=True)

    def disassemble_arko(self, host_id, *, ruling):
        self.require("disassemble_arko", ruling)
        box = self.box(host_id, "assemble_arko")
        if box is None:
            raise ValueError("Choose a currently assembled Arko.")
        host, = self.participants([host_id], ("III",))
        changes = []
        for change in box["counter_changes"]:
            battalion = deepcopy(change["before"])
            battalion["hex_key"] = host["hex_key"]
            self.carry_state(battalion, [host])
            changes.append(self.change(host if change["unit_id"] == host_id else None, battalion))
        self.record("disassemble_arko", host_id, changes, ruling)

    def carry_state(self, target, sources):
        view = self.view
        commitments = [movement for unit in sources if (movement := view.committed_movement(unit)) is not None]
        if len({movement["mode"] for movement in commitments}) > 1:
            raise ValueError("Combine only counters with compatible committed movement modes (R16a 7.D.1.d).")
        movement = max(commitments, key=lambda row: to_fraction(row["spent"]), default=None)
        if movement:
            target["ground_movement"] = deepcopy(movement)
        else:
            target.pop("ground_movement", None)
        rank = {name: index for index, name in enumerate(
            ("Offensive", "General", "E1", "E2", "U1", "U2", "U3", None))}
        weakest = max(sources, key=lambda unit: rank.get(view.ground_supply_status(unit), len(rank)))
        for field in ("ground_supply", "supply_marker", "pursuit", "overrun_effects", "motor_breakdown_check",
                      "motor_breakdown", "river_landing"):
            target.pop(field, None)
            source = weakest if field in ("ground_supply", "supply_marker") else sources[0]
            if field in source:
                target[field] = deepcopy(source[field])
        landings = [landing_effect(unit, view.movement_window()) for unit in sources]
        landings = [landing for landing in landings if landing]
        target.pop("airborne_landing", None)
        if landings:
            worst = max(landings, key=lambda landing: ("normal", "disrupted", "cannot_attack").index(landing["result"]))
            target["airborne_landing"] = {**worst, "planned": len(landings) == len(sources)
                                         and all(landing["planned"] for landing in landings)}
            if assault := next((landing["assault_hex"] for landing in landings if "assault_hex" in landing), None):
                target["airborne_landing"]["assault_hex"] = list(assault)

    def require(self, operation, ruling):
        view = self.view
        if (not ruling.strip() or view.history_blocked() or view.turn_state["at_game_turn_start"]
                or view.movement_window()[2] not in FORMATION_PHASES[operation]
                or view.selected_hex_key not in view.hexes):
            raise ValueError("Select the formation hex in the applicable owning phase and cite the OB/P&E evidence.")
        if view.movement_window()[2] == "pursuit_movement":
            from game.movement_sequence import pursuit_ground_issue
            if reason := pursuit_ground_issue(view):
                raise ValueError(reason)

    @staticmethod
    def change(before, after):
        return {"unit_id": (before or after)["unit_id"], "before": before, "after": after}

    def record(self, operation, formation, changes, ruling, **fields):
        view = self.view
        pixmaps = {row["unit_id"]: face_pixmap(row["after"], view.counter_project_dir) for row in changes if row["after"]}
        payload = {**fields, "operation": operation, "formation": formation, "site": list(view.selected_hex_key),
                   "window": view.movement_window(), "side": phasing_side(view.turn_state), "ruling": ruling.strip(),
                   "counter_changes": changes}
        append_event(view.action_history, FORMATION_EVENT, payload, f"{operation.replace('_', ' ').capitalize()} · {view.mapped_hex_reference(view.selected_hex_key)}")
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
