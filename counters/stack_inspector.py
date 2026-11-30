"""Stack membership, instance selection, reviewed face flipping, and movement ledger."""
from fractions import Fraction
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QInputDialog,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QToolButton,
    QMessageBox,
    QApplication,
    QVBoxLayout,
    QWidget,
)
from counters.counter_state import stack_ids
from rules.foundations import format_fraction
from rules.movement import MOVEMENT_MODES
from game.rail_dialog import RailOperationsDialog
from game.water_dialog import WaterTransportDialog
from game.field_fortification_dialog import FieldFortificationDialog
from rules.field_fortifications import FIELD_LEVELS, FIELD_PHASE
from rules.turn_sequence import GROUND_SUPPLY_STATES, current_substep


class StackInspector(QWidget):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setObjectName("stack-inspector")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName("stack-content")
        content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(7)

        self.heading = QLabel("Select a campaign hex")
        self.heading.setObjectName("hex-heading")
        self.reference = QLabel()
        self.reference.setObjectName("hex-reference")
        for label in (self.heading, self.reference):
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.heading)
        layout.addWidget(self.reference)

        summary = QFrame()
        summary.setObjectName("hex-summary")
        stats = QGridLayout(summary)
        stats.setContentsMargins(10, 7, 10, 7)
        stats.setColumnStretch(1, 1)
        self.control, self.face, self.supply, self.movement = (QLabel() for _ in range(4))
        for row, (caption, value) in enumerate((
            ("Control", self.control), ("Face", self.face),
            ("Supply", self.supply), ("Movement", self.movement),
        )):
            label = QLabel(caption)
            label.setProperty("stackRole", "label")
            value.setProperty("stackRole", "value")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            value.setAccessibleName(caption)
            stats.addWidget(label, row, 0)
            stats.addWidget(value, row, 1)
        layout.addWidget(summary)

        self.results = QListWidget()
        self.results.setObjectName("stack-counters")
        self.results.setAccessibleName("Counters in the selected hex, top first")
        self.results.currentItemChanged.connect(self.choose_instance)
        layout.addWidget(self.results)

        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Move mode"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(MOVEMENT_MODES)
        self.mode_combo.currentTextChanged.connect(self.on_mode_changed)
        mode_row.addWidget(self.mode_combo, 1)
        layout.addLayout(mode_row)

        self.move_button = QPushButton("Move Counter")
        self.move_button.setProperty("primary", True)
        self.move_button.clicked.connect(view.begin_counter_move)
        layout.addWidget(self.move_button)
        self.detrain_button = QPushButton("Record Detraining…")
        self.detrain_button.clicked.connect(view.detrain_selected_counter)
        self.detrain_button.hide()
        layout.addWidget(self.detrain_button)
        self.rail_button = QPushButton("Railway Operations")
        self.rail_button.clicked.connect(lambda: RailOperationsDialog(view, self).exec())
        layout.addWidget(self.rail_button)
        self.water_button = QPushButton("River and Ferry Transport")
        self.water_button.clicked.connect(lambda: WaterTransportDialog(view, self).exec())
        layout.addWidget(self.water_button)
        self.field_button = QPushButton("Field Fortifications")
        self.field_button.clicked.connect(lambda: FieldFortificationDialog(view, self).exec())
        layout.addWidget(self.field_button)

        move_row = QHBoxLayout()
        self.done_move_button = QPushButton("Done Move")
        self.done_move_button.setProperty("primary", True)
        self.done_move_button.clicked.connect(lambda _checked=False: view.finish_counter_move())
        self.cancel_move_button = QPushButton("Cancel Move")
        self.cancel_move_button.setToolTip("Cancel Move (Esc)")
        self.cancel_move_button.clicked.connect(view.cancel_counter_move)
        move_row.addWidget(self.done_move_button)
        move_row.addWidget(self.cancel_move_button)
        layout.addLayout(move_row)

        self.move_reason = QLabel()
        self.move_reason.setObjectName("move-feedback")
        self.move_reason.setWordWrap(True)
        layout.addWidget(self.move_reason)
        counter_row = QHBoxLayout()
        self.flip_button = QPushButton("Flip Counter")
        self.flip_button.clicked.connect(view.flip_selected_counter)
        self.confirm_supply_button = QPushButton("Record Counter Supply")
        self.confirm_supply_button.clicked.connect(self.confirm_ground_supply)
        counter_row.addWidget(self.flip_button)
        counter_row.addWidget(self.confirm_supply_button)
        layout.addLayout(counter_row)

        self.flip_reason = QLabel()
        self.stacking_label = QLabel()
        self.ownership_label = QLabel()
        for label in (self.flip_reason, self.stacking_label, self.ownership_label):
            label.setObjectName("stack-metadata")
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            layout.addWidget(label)

        self.copy_movement_details = QPushButton("Copy Movement Details")
        self.copy_movement_details.clicked.connect(self.copy_range_details)
        layout.addWidget(self.copy_movement_details)
        layout.addWidget(self.build_setup_panel())
        layout.addWidget(self.setup_panel)
        layout.addStretch()
        view.stack_changed.connect(self.refresh)
        view.turn_changed.connect(self.refresh)

    def build_setup_panel(self):
        view = self.view
        self.setup_toggle = QToolButton()
        self.setup_toggle.setText("Hex setup and supply tracing")
        self.setup_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setup_toggle.setCheckable(True)
        self.setup_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.setup_panel = QWidget()
        layout = QVBoxLayout(self.setup_panel)
        layout.setContentsMargins(0, 0, 0, 0)
        self.owner_combo = QComboBox()
        self.owner_combo.setAccessibleName("Hex owner side")
        for label, side in (("Unknown", None), ("Axis", "axis"), ("Allied", "allied"), ("Neutral", "neutral")):
            self.owner_combo.addItem(label, side)
        self.set_owner_button = QPushButton("Set Owner Side")
        self.set_owner_button.clicked.connect(lambda: view.set_selected_hex_owner(self.owner_combo.currentData()))
        owner_row = QHBoxLayout()
        owner_row.addWidget(self.owner_combo, 1)
        owner_row.addWidget(self.set_owner_button)
        layout.addLayout(owner_row)
        self.preview_region_button = QPushButton("Preview Starting Territory")
        self.preview_region_button.clicked.connect(
            lambda: QMessageBox.information(self, "Starting Territory", view.starting_region_report())
        )
        self.set_loc_button = QPushButton("Mark Confirmed LOC Hex")
        self.set_source_button = QPushButton("Mark National Source")
        self.trace_msr_button = QPushButton("Trace Direct Supply")
        self.set_loc_button.clicked.connect(view.set_msr_origin)
        self.set_source_button.clicked.connect(view.set_national_supply_origin)
        self.trace_msr_button.clicked.connect(
            lambda: QMessageBox.information(self, "Direct Continental Supply", view.selected_msr_report())
        )
        for button in (self.preview_region_button, self.set_loc_button, self.set_source_button, self.trace_msr_button):
            layout.addWidget(button)
        self.setup_toggle.toggled.connect(self.setup_panel.setVisible)
        self.setup_toggle.toggled.connect(lambda expanded: self.setup_toggle.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow))
        self.setup_panel.hide()
        return self.setup_toggle

    def set_demo_mode(self, enabled):
        self.setup_toggle.setVisible(not enabled)
        self.setup_panel.setVisible(not enabled and self.setup_toggle.isChecked())

    def on_mode_changed(self, text):
        self.view.movement_mode = text
        self.view.refresh_movement_range()
        self.refresh()

    def copy_range_details(self, *_):
        QApplication.clipboard().setText(self.view.movement_range_report())
        self.view.window().statusBar().showMessage("Movement details copied; paste them to share the current range calculation.")

    def confirm_ground_supply(self, *_):
        view = self.view
        unit = view.units.get(view.selected_unit_id)
        if unit is None:
            return
        choices = ["Unknown", *GROUND_SUPPLY_STATES]
        choice, accepted = QInputDialog.getItem(
            self, "Record Supply", "Player-confirmed status for this counter in the current Player Turn",
            choices, choices.index(view.ground_supply_status(unit) or "Unknown"), editable=False,
        )
        if accepted:
            try:
                view.set_selected_ground_supply(None if choice == "Unknown" else choice)
            except ValueError as error:
                QMessageBox.warning(self, "Cannot Record Supply", str(error))

    def refresh(self):
        view = self.view
        key = view.selected_hex_key
        ids = [uid for uid in stack_ids(view.units, key) if not view.counter_housed(view.units[uid])]
        props = view.map_definitions.get(key, {})
        reference = view.hexes.get(key, {}).get("game_reference", "")
        settlement = (props.get("settlement") or {}).get("name", "").strip()
        self.heading.setText(settlement or reference or "Select a campaign hex")
        count = f"{len(ids)} {'counter' if len(ids) == 1 else 'counters'}"
        self.reference.setText(f"{reference}  ·  {count}" if settlement else count if reference else "")

        if key is not None and key in view.hexes:
            stack_res = view.evaluate_selected_hex_stacking(key)
            self.stacking_label.setText(stack_res["explanation"])
            self.stacking_label.setToolTip("Stacking · R16a 5.A.7")
        else:
            self.stacking_label.setText("")

        has_hex = key in view.hexes
        owner = view.hexes.get(key, {}).get("owner_side")
        controller, claimant = view.assess_hex_occupation(key) if has_hex else (None, None)
        current_control = controller or owner
        self.control.setText((current_control or "Unknown").title() if has_hex else "—")
        ownership = [f"Owner: {(owner or 'unknown').title()}"] if controller and controller != owner else []
        starting_nation = props.get("starting_nation")
        if starting_nation:
            ownership.append(f"Starting nationality: {starting_nation}")
        if controller:
            ownership.append(f"Temporary control: {controller.title()}")
        if claimant:
            ownership.append(f"Qualifying occupation: {claimant.title()}")
        self.ownership_label.setText("  ·  ".join(ownership))
        self.ownership_label.setVisible(bool(ownership))
        self.stacking_label.setVisible(bool(self.stacking_label.text()))
        self.owner_combo.setCurrentIndex(self.owner_combo.findData(owner))
        self.owner_combo.setEnabled(has_hex and not view.history_blocked())
        self.set_owner_button.setEnabled(self.owner_combo.isEnabled())
        self.preview_region_button.setEnabled(has_hex and not view.history_blocked())
        self.set_loc_button.setEnabled(owner in ("axis", "allied") and not view.history_blocked())
        self.set_source_button.setEnabled(self.set_loc_button.isEnabled())
        self.trace_msr_button.setEnabled(view.msr_origin is not None and view.selected_unit_id in view.units
                                        and not view.history_blocked())
        self.trace_msr_button.setToolTip(f"From {view.hex_reference(view.msr_origin)}" if view.msr_origin else "")

        self.results.blockSignals(True)
        try:
            self.results.clear()
            for uid in reversed(ids):
                unit = view.units[uid]
                item = QListWidgetItem(unit["name"])
                item.setData(Qt.ItemDataRole.UserRole, uid)
                item.setToolTip(f"Instance: {uid}\nType: {unit['type_id']}")
                self.results.addItem(item)
                if uid == view.selected_unit_id:
                    self.results.setCurrentItem(item)
        finally:
            self.results.blockSignals(False)
        self.results.setVisible(bool(ids))
        if ids:
            self.results.setFixedHeight(min(108, 3 + len(ids) * max(26, self.results.sizeHintForRow(0))))

        unit = view.units.get(view.selected_unit_id)
        self.confirm_supply_button.setEnabled(
            unit is not None and bool(view.board_records) and not view.history_blocked()
            and not view.turn_state["at_game_turn_start"]
        )
        if unit:
            sp_res = view.evaluate_unit_stacking(unit)
            item = self.results.currentItem()
            if item is not None:
                item.setToolTip(f"{item.toolTip()}\n{sp_res['explanation']}")
        self.face.setText(unit["active_face"].title() if unit else "—")
        self.supply.setText((view.ground_supply_status(unit) or "Unknown") if unit else "—")

        reason = view.flip_unavailable_reason()
        self.flip_button.setEnabled(not reason)
        self.flip_button.setToolTip(reason or "Switch between reviewed faces; no gameplay effects applied.")
        self.flip_reason.setText(reason)
        self.flip_reason.setVisible(bool(reason))

        is_moving = view.moving_unit_id is not None
        reason = view.move_unavailable_reason()
        self.move_button.setEnabled(not is_moving and not reason)
        entrained = bool(unit and unit.get("entrained"))
        detrain_reason = view.detrain_unavailable_reason(unit) if entrained else ""
        self.detrain_button.setVisible(entrained)
        self.detrain_button.setEnabled(entrained and not detrain_reason)
        self.detrain_button.setToolTip(detrain_reason or "Record manual detraining in the current hex.")
        self.rail_button.setEnabled(bool(key in view.hexes) and bool(view.board_records) and not view.history_blocked())
        self.water_button.setEnabled(bool(key in view.hexes) and bool(view.board_records) and not view.history_blocked())
        field_phase = current_substep(view.turn_state)["substep_id"]
        level = view.field_fortification_level(key)
        self.field_button.setText(f"Field Fortifications · {FIELD_LEVELS[level]}" if level else "Field Fortifications")
        self.field_button.setEnabled(key in view.hexes and bool(view.board_records) and not view.history_blocked()
                                     and field_phase in ("movement_ground_and_air", FIELD_PHASE))
        self.done_move_button.setEnabled(is_moving and len(view.move_path) > 1)
        self.cancel_move_button.setEnabled(is_moving)
        committed = view.committed_movement(unit) if unit else None
        phase = current_substep(view.turn_state)["substep_id"]
        if phase == "reaction_movement":
            modes = ["Reaction"]
        elif phase == "pursuit_movement":
            modes = ["Pursuit"]
            if unit and view.pursuit_road_option(unit):
                modes.append("Road Pursuit")
        else:
            modes = list(MOVEMENT_MODES)
        current = committed["mode"] if committed else view.movement_mode
        self.mode_combo.blockSignals(True)
        if modes != [self.mode_combo.itemText(index) for index in range(self.mode_combo.count())]:
            self.mode_combo.clear()
            self.mode_combo.addItems(modes)
        self.mode_combo.setCurrentText(current if current in modes else modes[0])
        self.mode_combo.blockSignals(False)
        self.mode_combo.setEnabled(not is_moving and not committed and len(modes) > 1)
        self.mode_combo.setToolTip(
            f"{committed['mode']} is locked for this movement window (R16a 7.D.1.d)."
            if committed else ""
        )
        if unit and (is_moving or committed or not reason):
            if is_moving:
                total, mode, spent = view.move_total_mps, view.movement_mode, view.move_spent_mps
            else:
                total, mode = view.counter_movement_allowance(unit)
                spent = view.movement_points_spent(unit)
            remaining = max(Fraction(0), total - spent)
            self.movement.setText(f"{format_fraction(remaining)} / {format_fraction(total)} MP")
            self.movement.setToolTip(f"{mode} movement points remaining")
        else:
            self.movement.setText("—")
            self.movement.setToolTip("")
        self.move_button.setVisible(not is_moving)
        self.done_move_button.setVisible(is_moving)
        self.cancel_move_button.setVisible(is_moving)
        self.results.setEnabled(not is_moving)
        self.copy_movement_details.setEnabled(unit is not None)
        count = max(0, len(view.movement_routes) - 1)
        max_steps = max((len(route["path"]) - 1 for route in view.movement_routes.values()), default=0)
        legend = f"{count} reachable hexes · up to {max_steps} steps"
        self.copy_movement_details.setToolTip(
            "Green: reachable. Dashed: estimated. Dotted green: one-hex minimum move.\n"
            "Yellow: missing or unreviewed data. Red: prohibited.")
        rejected = bool(view.move_feedback and view.move_feedback_rejected)
        if self.move_reason.property("rejected") != rejected:
            self.move_reason.setProperty("rejected", rejected)
            self.move_reason.style().unpolish(self.move_reason)
            self.move_reason.style().polish(self.move_reason)
        prompt = "Choose a highlighted destination." if is_moving else "Choose Move Counter to plan a route."
        self.move_reason.setText((view.move_feedback or reason or prompt)
                                + ("\n" + legend if view.movement_routes else ""))

    def choose_instance(self, current, previous):
        self.view.select_unit(current.data(Qt.ItemDataRole.UserRole) if current else None)
