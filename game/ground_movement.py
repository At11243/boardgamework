"""Campaign actions for phase-start stacks and Eastern Front motor breakdown."""

from collections import defaultdict
from copy import deepcopy

from counters.counter_faces import face_pixmap
from counters.counter_state import stack_ids
from game.action_history import append_event, counter_changes
from game.ground_transport import printed_transport_capacity, transport_manifest
from game.national_rules import national_movement_stop
from game.soviet_politics import soviet_order_movement_rating, stavka_constraint
from rules.artillery_effects import ground_face_type
from rules.soviet_rail import assigned_factory_engineers
from rules.foundations import format_fraction, to_fraction
from rules.movement import GROUND_TRANSPORT_TYPES, MOVEMENT_MODE_MULTIPLIERS, classify_campaign_movement, ground_unit_is_support
from rules.opening_setup import PORT_BASING_CAPACITY, opening_movement_restriction
from rules.rail import RAIL_TYPES
from rules.supply import ground_supply_effects
from rules.terminal_supply import MOTORISED_QM_TYPES
from rules.turn_sequence import current_substep, non_phasing_side, phasing_side


STACK_WINDOWS = {"movement_ground_and_air": "Movement Phase", "pursuit_movement": "Pursuit Phase"}


def ground_entry_losses(view, movers, sites, definitions):
    """Resolve Quartermaster and ground transport losses on opposing non-support entry."""
    window = view.movement_window()[2]
    reaction = window == "reaction_movement"
    if window not in STACK_WINDOWS and not reaction:
        return {}
    side = phasing_side(view.turn_state)
    enemy = non_phasing_side(view.turn_state)
    if reaction:
        side, enemy = enemy, side
    for unit in movers:
        definition = definitions.get(unit["type_id"], {})
        mover = classify_campaign_movement(definition, unit, active_face=view.effective_unit_face(unit))
        if (definition.get("review_status") == "Verified" and definition.get("counter_category") == "Ground unit"
                and view.campaign_unit_side(definition) == side and mover["status"] == "allowed"
                and not mover["value"]["is_support_unit"] and definition.get("unit_type") not in MOTORISED_QM_TYPES
                and not unit.get("entrained")):
            break
    else:
        return {}
    losses = defaultdict(list)
    for unit in view.units.values():
        if unit["hex_key"] not in sites:
            continue
        definition = definitions.get(unit["type_id"], {})
        face = definition.get("ground", {}).get(view.effective_unit_face(unit), {})
        kind = face.get("unit_type_override") or definition.get("unit_type")
        if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit"
                or view.campaign_unit_side(definition) != enemy):
            continue
        props = view.map_definitions.get(unit["hex_key"], {})
        emplaced_river = (kind == "River Quarter Master" and (face.get("printed_rating") or "").strip().upper() == "OP"
                          and props.get("port_component_verification_source")
                          and (props.get("port") or {}).get("type") in PORT_BASING_CAPACITY)
        if not reaction and (kind in MOTORISED_QM_TYPES or emplaced_river):
            losses["quartermaster_losses"].append({"unit_id": unit["unit_id"], "before": deepcopy(unit), "after": None})
        if kind in GROUND_TRANSPORT_TYPES and not any(
                guard["hex_key"] == unit["hex_key"] and guard["unit_id"] != unit["unit_id"]
                and (guard_def := definitions.get(guard["type_id"], {})).get("counter_category") == "Ground unit"
                and view.campaign_unit_side(guard_def) == enemy
                and (guard_def.get("review_status") != "Verified"
                     or not ground_unit_is_support(ground_face_type(guard_def, view.effective_unit_face(guard))))
                for guard in view.units.values()):
            losses["transport_losses"].append({"unit_id": unit["unit_id"], "before": deepcopy(unit), "after": None})
    return dict(losses)


class MotorBreakdown:
    def __init__(self, view):
        self.view = view

    def candidate(self, unit, definition=None):
        view = self.view
        window = view.movement_window()
        if window[2] == "reaction_movement":
            acting_side = non_phasing_side(view.turn_state)
        elif window[2] in STACK_WINDOWS:
            acting_side = phasing_side(view.turn_state)
        else:
            return False
        if unit.get("demotorised") or acting_side != "axis":
            return False
        if definition is None:
            definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
        if view.campaign_unit_side(definition) != "axis":
            return False
        result = classify_campaign_movement(definition, unit, active_face=view.effective_unit_face(unit))
        movement = result.get("value") or {}
        return result["status"] == "allowed" and (movement.get("is_motorised") or movement.get("is_semi_motorised"))

    def needs_check(self, unit, key, *, weather=None, candidate=None):
        view = self.view
        if candidate is None:
            candidate = self.candidate(unit)
        if not candidate:
            return False
        prior = unit.get("motor_breakdown_check", {})
        if prior.get("window") == view.movement_window() and tuple(prior.get("hex", ())) == key:
            return False
        if weather is None:
            weather = view.evaluate_hex_weather(key)
        if not (weather.get("value") or {}).get("mud"):
            return False
        return not any(segment["type"] in RAIL_TYPES and key in (segment["source_key"], segment["target_key"])
                       for segment in view.transport_segments.values())

    def record(self, uid, infantry_ma, *, ruling, manual_faces=None):
        view = self.view
        unit = view.units[uid]
        key = unit["hex_key"]
        if view.history_blocked() or not self.needs_check(unit, key):
            raise ValueError("This counter does not need a motor breakdown check here.")
        allowance = to_fraction(infantry_ma)
        if allowance <= 0 or not ruling.strip():
            raise ValueError("Review the Eastern Front location and enter a positive infantry movement allowance.")
        roll = view.dice_service.roll("1D10", manual_faces=manual_faces,
                                       purpose="Eastern Front motor breakdown (R16a 3.A.8.d.iii.2.a.i)")
        window = view.movement_window()
        after = {**unit, "motor_breakdown_check": {"window": window, "hex": list(key), "value": roll["value"]}}
        if roll["value"] >= 6:
            after["demotorised"] = {"infantry_ma": str(allowance)}
        summary = f"{unit['name']} rolled {roll['value']}: " + (
            f"de-motorised, infantry MA {format_fraction(allowance)}" if roll["value"] >= 6 else "remains motorised")
        append_event(view.action_history, "motor_breakdown", {
            "window": window, "side": "axis", "origin": key, "roll": roll, "ruling": ruling.strip(),
            "infantry_ma": str(allowance), "counter_changes": [{"unit_id": uid, "before": unit, "after": after}],
        }, summary)
        view.units[uid] = after
        view.movement_range_signature = None
        view.stack_changed.emit()
        view.history_changed.emit()
        view.window().statusBar().showMessage(summary)
        return roll

    def confirm(self, unit):
        from PySide6.QtWidgets import QInputDialog, QMessageBox

        view = self.view
        if not self.needs_check(unit, unit["hex_key"]):
            return True
        answer = QMessageBox.question(
            view, "Eastern Front Breakdown",
            f"Is {unit['name']} attempting movement in Eastern Front or Balkan mud from a non-rail hex? "
            "If so, R16a 3.A.8.d.iii.2.a.i requires a 1D10 roll.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return answer == QMessageBox.StandardButton.No
        text, accepted = QInputDialog.getText(
            view, "De-motorised Movement", "Enter the adjudicated infantry MA to use if this counter breaks down.",
        )
        if not accepted:
            return False
        self.record(unit["unit_id"], text, ruling="Player confirmed the Eastern Front or Balkans and a non-rail hex.")
        return True


def phase_start_hexes(view):
    """Reconstruct positions at the recorded phase boundary, including naval moves since then."""
    window = view.movement_window()
    phase = STACK_WINDOWS.get(window[2])
    if not phase:
        return {}
    positions = {uid: unit["hex_key"] for uid, unit in view.units.items()}
    entries = view.action_history["entries"][:view.action_history["cursor"]]
    for entry in reversed(entries):
        if entry["kind"] == "turn_advance":
            before, after = (entry["payload"][key] for key in ("before_turn", "after_turn"))
            if ([after["game_turn"], after["player_turn_index"]] == window[:2]
                    and current_substep(after)["phase"] == phase
                    and current_substep(before)["phase"] != phase):
                return positions
        for change in counter_changes(entry):
            before = change["before"]
            positions[change["unit_id"]] = before["hex_key"] if before else None
    return {}


class StackMovement:
    def __init__(self, view):
        self.view = view

    def members(self, transport_id=None):
        from game.movement_sequence import pursuit_ground_issue

        view = self.view
        if reason := pursuit_ground_issue(view):
            raise ValueError(reason)
        selected = view.units.get(view.selected_unit_id)
        if view.history_blocked() or not selected or selected["hex_key"] != view.selected_hex_key:
            raise ValueError("Select a counter and finish any active action before moving its stack.")
        origins = phase_start_hexes(view)
        start = origins.get(view.selected_unit_id)
        if start is None:
            raise ValueError("The selected counter needs a recorded position at the start of this Movement or Pursuit Phase.")
        definitions = view.load_unit_definitions_lookup()
        side = phasing_side(view.turn_state)
        reserved_engineers = assigned_factory_engineers(view.units)
        groups = defaultdict(list)
        for uid in stack_ids(view.units, view.selected_hex_key):
            unit = view.units[uid]
            definition = definitions.get(unit["type_id"], {})
            if (origins.get(uid) != start or definition.get("counter_category") != "Ground unit"
                    or unit.get("entrained") or view.counter_housed(unit)
                    or view.overrun_movement_ended(unit)
                    or uid in reserved_engineers
                    or national_movement_stop(view, uid)
                    or view.campaign_unit_side(definition) != side
                    or view.campaign_control_issue(definition)
                    or opening_movement_restriction(unit, view.turn_state)):
                continue
            finding = classify_campaign_movement(definition, unit, active_face=view.effective_unit_face(unit))
            if finding["status"] != "allowed" or finding["value"].get("is_rail_only"):
                continue
            allowance, mode = view.counter_movement_allowance(unit)
            left = allowance - view.movement_points_spent(unit)
            if not (transport_id and uid != transport_id) and (left < 0 or left == 0 and not (
                    mode in ("Pursuit", "Road Pursuit") and view.allows_minimum_move(unit))):
                continue
            if view.committed_movement(unit):
                if view.ground_supply_status(unit) == "U2" and not soviet_order_movement_rating(view, unit, definition, finding["value"]):
                    continue
            groups[mode].append((unit, left))
        group = next(((mode, members) for mode, members in groups.items()
                      if any(unit["unit_id"] == view.selected_unit_id for unit, _ in members)), ("", []))
        if len(group[1]) < 2:
            raise ValueError("Select at least two eligible counters that were stacked together at phase start and can use the same mode.")
        return group

    def quotes(self, selected_ids=None, transport_id=None):
        mode, quotes, _ = self.step_quotes(selected_ids, transport_id)
        return mode, quotes

    def step_quotes(self, selected_ids, transport_id):
        view = self.view
        mode, members = self.members(transport_id)
        if selected_ids is not None:
            members = [(unit, left) for unit, left in members if unit["unit_id"] in selected_ids]
            if len(members) != len(selected_ids) or len(members) < 2:
                raise ValueError("Choose at least two eligible counters to move together.")
        origin = view.selected_hex_key
        definitions = view.load_unit_definitions_lookup()
        movers = [unit for unit, _ in members]
        contexts = [{"definitions": definitions, "mode": mode, "ezoi": {}, "quartermaster_movers": movers} for _ in members]
        manifest = None
        if transport_id is not None:
            carrier = next((unit for unit in movers if unit["unit_id"] == transport_id), None)
            if carrier is None:
                raise ValueError("Include the selected ground transport in the moving stack.")
            passengers = [unit for unit in movers if unit["unit_id"] != transport_id]
            manifest = transport_manifest(view, carrier, passengers, definitions, phase_start_hexes(view))
            rating = classify_campaign_movement(definitions[carrier["type_id"]], carrier,
                                                 active_face=view.effective_unit_face(carrier))["value"]
            base = to_fraction(rating["effective_base_ma"]) * MOVEMENT_MODE_MULTIPLIERS[mode]
            carrier_left = next(left for unit, left in members if unit["unit_id"] == transport_id)
            for index, (unit, _) in enumerate(members):
                if unit["unit_id"] != transport_id:
                    supply, _ = ground_supply_effects(view.ground_supply_status(unit))
                    left = min(carrier_left, base * supply - view.movement_points_spent(unit))
                    members[index] = unit, left
                    contexts[index]["carried_by_ground_transport"] = True
        constraints = [stavka_constraint(view, unit["unit_id"]) for unit, _ in members]
        quotes = {}
        for destination, side in view.movement_neighbors(origin, {}):
            charges = []
            for (unit, available), context, constraint in zip(members, contexts, constraints):
                if constraint and constraint((origin, destination)):
                    break
                cost, estimated, reason = view.movement_edge_cost(unit, origin, destination, side, context)
                if (reason or estimated or cost > available and not view.allows_minimum_move(unit)
                        or view.lake_stop_issue(unit, destination, context=context)):
                    break
                charges.append((unit, min(cost, available), cost))
            else:
                quotes[destination] = charges
        return mode, quotes, manifest

    def step(self, destination, selected_ids=None, transport_id=None):
        view = self.view
        origin = view.selected_hex_key
        mode, quotes, manifest = self.step_quotes(selected_ids, transport_id)
        if destination not in quotes:
            raise ValueError("That adjacent hex is no longer a verified, legal step for every stack member.")
        breakdown = MotorBreakdown(view)
        starting_members = [unit["unit_id"] for unit, _, _ in quotes[destination]]
        for unit, _, _ in quotes[destination]:
            if not breakdown.confirm(unit):
                return
        mode, quotes, manifest = self.step_quotes(selected_ids, transport_id)
        if destination not in quotes or [unit["unit_id"] for unit, _, _ in quotes[destination]] != starting_members:
            raise ValueError("A recorded breakdown changed the stack's available movement. Review the stack again.")
        order = max((view.units[uid]["stack_order"] for uid in stack_ids(view.units, destination)), default=-1)
        changes, pixmaps = [], {}
        window = view.movement_window()
        for before, charge, terrain_cost in quotes[destination]:
            uid = before["unit_id"]
            order += 1
            prior = view.committed_movement(before) or {}
            after = {**before, "hex_key": destination, "stack_order": order,
                     "ground_movement": {**prior, "window": window, "mode": mode,
                                         "spent": str(view.movement_points_spent(before) + charge)}}
            change = {"unit_id": uid, "before": deepcopy(before), "after": deepcopy(after), "mp": str(charge)}
            if charge < terrain_cost:
                change["terrain_mp"] = str(terrain_cost)
            changes.append(change)
            pixmaps[uid] = face_pixmap(after, view.counter_project_dir)
        after_stack = {**view.units, **{change["unit_id"]: change["after"] for change in changes}}
        definitions = view.load_unit_definitions_lookup()
        detail = ground_entry_losses(view, [change["after"] for change in changes], {destination}, definitions)
        losses = [change for items in detail.values() for change in items]
        for loss in losses:
            after_stack.pop(loss["unit_id"])
        _, owner = view.assess_hex_occupation(destination, units_by_id=after_stack)
        ownership = ([{"key": list(destination), "before": view.hexes.get(destination, {}).get("owner_side"), "after": owner}]
                     if owner else [])
        if ownership:
            from game.resource_logistics import stage_stock_capture

            stage_stock_capture(view, ownership, (change["after"] for change in changes))
        label = view.mapped_hex_reference(destination)
        description = f"Moved stack of {len(changes)} counters to {label} ({mode})"
        if manifest:
            detail["ground_transport"] = manifest
        append_event(view.action_history, "stack_move",
                     {"window": window, "side": phasing_side(view.turn_state), "origin": origin,
                      "destination": destination, "counter_changes": changes, "ownership_changes": ownership,
                      **detail}, description)
        if destination not in view.hexes:
            view.hexes[destination] = view.movement_hex_record(destination)
        view.apply_hex_ownership(ownership, "after")
        view.selected_hex_key = destination
        view.apply_combat_counter_snapshots([*changes, *losses], "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
        view.window().statusBar().showMessage(description)

    def choose_step(self):
        from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QInputDialog, QVBoxLayout

        view = self.view
        selected = view.units.get(view.selected_unit_id)
        can_transport = (view.movement_window()[2] == "movement_ground_and_air"
                         and printed_transport_capacity(view, selected, view.load_unit_definitions_lookup()))
        _, members = self.members(view.selected_unit_id if can_transport else None)
        dialog = QDialog(view)
        dialog.setWindowTitle("Choose Phase-Start Stack")
        layout = QVBoxLayout(dialog)
        motorise = QCheckBox("Motorise the selected passengers using this ground transport")
        if can_transport:
            layout.addWidget(motorise)
        choices = {}
        for unit, remaining in members:
            uid = unit["unit_id"]
            choice = QCheckBox(f"{unit['name']} · {format_fraction(max(0, remaining))} own MP left")
            choice.setChecked(True)
            choice.setEnabled(uid != view.selected_unit_id)
            choices[uid] = choice
            layout.addWidget(choice)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if not dialog.exec():
            return
        selected_ids = {uid for uid, choice in choices.items() if choice.isChecked()}
        transport_id = view.selected_unit_id if can_transport and motorise.isChecked() else None
        _, quotes = self.quotes(selected_ids, transport_id)
        if not quotes:
            raise ValueError("No adjacent hex has a verified, affordable step for every stack member.")
        choices = {f"{view.mapped_hex_reference(key)} · " + ", ".join(
            f"{unit['name']} {format_fraction(cost)} MP" for unit, cost, _ in charges): key
            for key, charges in quotes.items()}
        label, accepted = QInputDialog.getItem(view, "Move Stack One Hex", "Destination and each counter's cost",
                                               list(choices), editable=False)
        if accepted:
            self.step(choices[label], selected_ids, transport_id)
