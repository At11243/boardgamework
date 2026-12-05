"""Stack membership, instance selection, reviewed face flipping, and movement ledger."""
from fractions import Fraction
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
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
from game.ground_replacements import GroundReplacements
from game.territory_dialog import TerritoryDialog
from game.sea_ice import ground_on_ice, last_ice_conditions, record_sea_ice, reviewed_surface
from game.air_readiness_dialog import AirReadinessDialog
from game.air_transfer_dialog import AirTransferDialog
from game.air_transport_dialog import AirTransportDialog
from game.air_supply import AirSupply
from game.air_supply_dialog import AirSupplyDialog, InfantryAirStockDialog
from game.airbase_operations_dialog import AirbaseOperationsDialog
from game.air_replacements_dialog import AirReplacementsDialog
from game.naval_task_group_dialog import NavalRouteDialog, NavalTaskGroupDialog
from game.carrier_air_dialog import CarrierAirDialog
from game.naval_intelligence_dialog import NavalIntelligenceDialog
from rules.naval_intelligence import NIM_PHASE
from game.naval_port_service_dialog import NavalPortServiceDialog
from game.coastal_artillery import CoastalArtillery
from game.coastal_supply import coastal_profile
from game.coastal_supply_dialog import CoastalSupplyDialog
from game.naval_routes import NavalRoutes
from game.naval_task_groups import NavalTaskGroups
from rules.naval_task_groups import TASK_GROUP_WINDOWS
from rules.coastal_artillery import COASTAL_EMPLACEMENT_PHASE, coastal_artillery_faces
from game.air_defense import AIR_DEFENSE_WINDOWS
from game.air_defense_dialog import AirDefenseDialog
from rules.air_operations import AIR_READINESS_PHASE, AIR_TRANSFER_PHASE
from rules.sea_ice import ICE_CONDITIONS
from rules.field_fortifications import FIELD_LEVELS, FIELD_PHASE
from rules.turn_sequence import GROUND_SUPPLY_STATES, current_substep, phasing_side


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
        self.symbol_movement = QCheckBox("Use unit symbol off road (half MA)")
        self.symbol_movement.toggled.connect(view.set_semi_mot_symbol_rate)
        layout.addWidget(self.symbol_movement)

        self.move_button = QPushButton("Move Counter")
        self.move_button.setProperty("primary", True)
        self.move_button.clicked.connect(view.begin_counter_move)
        layout.addWidget(self.move_button)
        self.stack_move_button = QPushButton("Move Stack One Hex…")
        self.stack_move_button.clicked.connect(view.choose_stack_step)
        layout.addWidget(self.stack_move_button)
        self.detrain_button = QPushButton("Record Detraining…")
        self.detrain_button.clicked.connect(view.detrain_selected_counter)
        self.detrain_button.hide()
        layout.addWidget(self.detrain_button)
        self.rail_button = QPushButton("Railway & Port Operations")
        self.rail_button.clicked.connect(lambda: RailOperationsDialog(view, self).exec())
        layout.addWidget(self.rail_button)
        self.water_button = QPushButton("River and Ferry Transport")
        self.water_button.clicked.connect(lambda: WaterTransportDialog(view, self).exec())
        layout.addWidget(self.water_button)
        self.field_button = QPushButton("Field Fortifications")
        self.field_button.clicked.connect(lambda: FieldFortificationDialog(view, self).exec())
        layout.addWidget(self.field_button)
        self.air_readiness_button = QPushButton("Airbase Readiness…")
        self.air_readiness_button.clicked.connect(lambda: AirReadinessDialog(view, self).exec())
        self.air_readiness_button.hide()
        layout.addWidget(self.air_readiness_button)
        self.air_replacements_button = QPushButton("Air Replacements…")
        self.air_replacements_button.clicked.connect(lambda: AirReplacementsDialog(view, self).exec())
        self.air_replacements_button.hide()
        layout.addWidget(self.air_replacements_button)
        self.naval_intelligence_button = QPushButton("Naval Intelligence…")
        self.naval_intelligence_button.clicked.connect(lambda: NavalIntelligenceDialog(view, self).exec())
        self.naval_intelligence_button.hide()
        layout.addWidget(self.naval_intelligence_button)
        self.airbase_ops_button = QPushButton("Airbase Operations…")
        self.airbase_ops_button.clicked.connect(lambda: AirbaseOperationsDialog(view, self).exec())
        self.airbase_ops_button.hide()
        layout.addWidget(self.airbase_ops_button)
        self.naval_task_groups_button = QPushButton("Naval Task Groups…")
        self.naval_task_groups_button.clicked.connect(lambda: NavalTaskGroupDialog(view, self).exec())
        self.naval_task_groups_button.hide()
        layout.addWidget(self.naval_task_groups_button)
        self.carrier_air_button = QPushButton("Carrier Air Operations…")
        self.carrier_air_button.clicked.connect(lambda: CarrierAirDialog(view, self).exec())
        self.carrier_air_button.hide()
        layout.addWidget(self.carrier_air_button)
        self.naval_port_service_button = QPushButton("Naval Port Service…")
        self.naval_port_service_button.clicked.connect(lambda: NavalPortServiceDialog(view, self).exec())
        self.naval_port_service_button.hide()
        layout.addWidget(self.naval_port_service_button)
        self.coastal_artillery_button = QPushButton("Coastal Artillery")
        self.coastal_artillery_button.clicked.connect(self.operate_coastal_artillery)
        self.coastal_artillery_button.hide()
        layout.addWidget(self.coastal_artillery_button)
        self.coastal_supply_button = QPushButton("Coastal Battery Supply…")
        self.coastal_supply_button.clicked.connect(self.open_coastal_supply)
        self.coastal_supply_button.hide()
        layout.addWidget(self.coastal_supply_button)
        self.naval_routes_button = QPushButton("Review Sea-Zone Route…")
        self.naval_routes_button.clicked.connect(lambda: NavalRouteDialog(view, self).exec())
        self.naval_routes_button.hide()
        layout.addWidget(self.naval_routes_button)
        self.air_transfer_button = QPushButton("Transfer Aircraft…")
        self.air_transfer_button.clicked.connect(lambda: AirTransferDialog(view, self).exec())
        self.air_transfer_button.hide()
        layout.addWidget(self.air_transfer_button)
        self.air_transport_button = QPushButton("Airlift Ground Unit…")
        self.air_transport_button.clicked.connect(lambda: AirTransportDialog(view, self).exec())
        self.air_transport_button.hide()
        layout.addWidget(self.air_transport_button)
        self.air_supply_button = QPushButton("Fly Air Supplies…")
        self.air_supply_button.clicked.connect(lambda: AirSupplyDialog(view, self).exec())
        self.air_supply_button.hide()
        layout.addWidget(self.air_supply_button)
        self.infantry_air_stock_button = QPushButton("Infantry SRPs at Airbase…")
        self.infantry_air_stock_button.clicked.connect(lambda: InfantryAirStockDialog(view, self).exec())
        self.infantry_air_stock_button.hide()
        layout.addWidget(self.infantry_air_stock_button)
        self.air_defense_button = QPushButton("Review Air Defense…")
        self.air_defense_button.clicked.connect(lambda: AirDefenseDialog(view, self).exec())
        self.air_defense_button.hide()
        layout.addWidget(self.air_defense_button)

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
        self.restore_motor_button = QPushButton("Restore Motorisation…")
        self.restore_motor_button.clicked.connect(self.restore_motorisation)
        self.restore_motor_button.hide()
        layout.addWidget(self.restore_motor_button)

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
        self.review_ownership_button = QPushButton("Review Ownership…")
        self.review_ownership_button.clicked.connect(lambda: TerritoryDialog(view, self).exec())
        layout.addWidget(self.review_ownership_button)
        self.sea_ice_button = QPushButton("Record Sea Ice…")
        self.sea_ice_button.clicked.connect(self.review_sea_ice)
        layout.addWidget(self.sea_ice_button)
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

    def restore_motorisation(self):
        view = self.view
        uid = view.selected_unit_id
        unit = view.units.get(uid)
        if unit is None:
            return
        actions = GroundReplacements(view)
        pools = actions.motor_pools(unit)
        if not pools:
            QMessageBox.information(self, "Restore Motorisation", "No matching theatre pool has Armour SRPs available.")
            return
        choices = {f"{scope[3]} · {format_fraction(balance)} Armour SRPs": scope for scope, balance in pools.items()}
        choice, accepted = QInputDialog.getItem(self, "Restore Motorisation", "Confirm this counter's theatre pool",
                                                list(choices), editable=False)
        if not accepted:
            return
        value, accepted = QInputDialog.getText(
            self, "Restore Motorisation", "Enter the counter's full Armour SRP value. The pool pays half this amount.")
        if accepted:
            try:
                actions.restore_motorisation(uid, choices[choice], value,
                                             ruling="Player confirmed the theatre and full Armour SRP value.")
            except ValueError as error:
                QMessageBox.warning(self, "Cannot Restore Motorisation", str(error))

    def review_sea_ice(self):
        view = self.view
        site = view.selected_hex_key
        options = ICE_CONDITIONS.get(reviewed_surface(view, site), {})
        if not options:
            return
        label, accepted = QInputDialog.getItem(self, "Record Sea Ice", "Condition for this Game Turn",
                                                list(options.values()), editable=False)
        if not accepted:
            return
        condition = next(value for value, name in options.items() if name == label)
        prompt = "Enter the ice marker or other reviewed evidence."
        if (condition == "open" and last_ice_conditions(view).get(site) in ("full", "edge")
                and ground_on_ice(view, {site})):
            prompt += " Recording the thaw eliminates the ground counters on this hex without SRPs."
        ruling, accepted = QInputDialog.getText(self, "Record Sea Ice", prompt)
        if accepted:
            try:
                record_sea_ice(view, site, condition, ruling)
            except ValueError as error:
                QMessageBox.warning(self, "Cannot Record Sea Ice", str(error))

    def operate_coastal_artillery(self):
        try:
            message = CoastalArtillery(self.view).record(self.view.selected_unit_id)
        except ValueError as error:
            message = str(error)
        self.view.window().statusBar().showMessage(message)

    def open_coastal_supply(self):
        uid = self.view.selected_unit_id
        if uid in self.view.units:
            CoastalSupplyDialog(self.view, uid, self).exec()

    def refresh(self):
        view = self.view
        key = view.selected_hex_key
        ids = [uid for uid in stack_ids(view.units, key)
               if not view.counter_housed(view.units[uid]) and not view.counter_screened_by_fog(view.units[uid])]
        props = view.map_definitions.get(key, {})
        reference = view.hexes.get(key, {}).get("game_reference", "")
        settlement = (props.get("settlement") or {}).get("name", "").strip()
        self.heading.setText(settlement or reference or "Select a campaign hex")
        count = f"{len(ids)} {'counter' if len(ids) == 1 else 'counters'}"
        line = f"{reference}  ·  {count}" if settlement else count if reference else ""
        if reference:
            from game.interdiction import zone_levels

            if level := zone_levels(view).get(key):
                line += f"  ·  BAI level {level}"
        self.reference.setText(line)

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
        starting_nation = view.starting_nationality(key)
        if starting_nation:
            designation = "Starting nationality" if props.get("starting_nation") else "Inherited starting nationality"
            ownership.append(f"{designation}: {starting_nation}")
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
        self.review_ownership_button.setEnabled(self.owner_combo.isEnabled())
        self.sea_ice_button.setEnabled(not view.history_blocked() and reviewed_surface(view, key) in ICE_CONDITIONS)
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
                points = unit.get("positional_aa_points")
                item = QListWidgetItem(f"{unit['name']} · {points} AA" if points is not None else unit["name"])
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
        movement_window = view.movement_window()
        phase = movement_window[2]
        ledger_window = [*movement_window[:2], "movement_ground_and_air"] if phase == "movement_naval_segments" else movement_window
        committed = view.committed_movement(unit, window=ledger_window) if unit else None
        has_aircraft = any((view.units[uid].get("air_base") or {}).get("kind") == "airbase"
                           for uid in stack_ids(view.units, key))
        self.air_readiness_button.setVisible(has_aircraft and phase == AIR_READINESS_PHASE)
        self.air_readiness_button.setEnabled(not view.history_blocked())
        self.air_replacements_button.setVisible(phase == AIR_READINESS_PHASE)
        self.air_replacements_button.setEnabled(not view.history_blocked())
        self.naval_intelligence_button.setVisible(phase == NIM_PHASE and bool(view.board_records))
        self.naval_intelligence_button.setEnabled(not view.history_blocked())
        self.airbase_ops_button.setVisible(key in view.hexes and reviewed_surface(view, key) in ("Land", "Mixed land/water"))
        self.airbase_ops_button.setEnabled(not view.history_blocked())
        naval = NavalTaskGroups(view)
        self.naval_task_groups_button.setVisible(
            any(row.get("members") and tuple(row.get("site") or ()) == key for row in naval.states().values())
            or phase in TASK_GROUP_WINDOWS and any(naval.candidates(key)))
        self.naval_task_groups_button.setEnabled(not view.history_blocked())
        from game.carrier_air import CarrierAir

        self.carrier_air_button.setVisible(bool(ids and next(CarrierAir(view).ships(key), None)))
        self.carrier_air_button.setEnabled(not view.history_blocked())
        self.naval_port_service_button.setVisible(
            bool(ids) and phase in (*TASK_GROUP_WINDOWS, "initial_administration")
            and owner in ("axis", "allied") and naval.verified_port(key, owner))
        self.naval_port_service_button.setEnabled(not view.history_blocked())
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {}) if unit else {}
        self.coastal_supply_button.setVisible(bool(unit and phase == COASTAL_EMPLACEMENT_PHASE
                                                   and coastal_profile(view, unit, definition)))
        self.coastal_supply_button.setEnabled(owner == phasing_side(view.turn_state)
                                              and view.campaign_unit_side(definition) == owner and not view.history_blocked())
        coastal_faces = coastal_artillery_faces(definition)
        self.coastal_artillery_button.setVisible(coastal_faces is not None)
        if coastal_faces:
            work = unit.get("coastal_emplacement", {})
            ready = work.get("ready_turn", 0)
            labels = {"emplacing": "Complete coastal emplacement", "unemplacing": "Complete coastal un-emplacement",
                      "emplaced": "Begin coastal un-emplacement"}
            fallback = ("Begin coastal un-emplacement" if view.effective_unit_face(unit) == coastal_faces["coastal"]
                        else "Begin coastal emplacement")
            self.coastal_artillery_button.setText(labels.get(work.get("state"), fallback))
            available = (phase == COASTAL_EMPLACEMENT_PHASE and owner == phasing_side(view.turn_state)
                         and view.campaign_unit_side(definition) == owner and reviewed_surface(view, key) == "Mixed land/water"
                         and not unit.get("entrained") and not view.counter_housed(unit) and not view.history_blocked())
            self.coastal_artillery_button.setEnabled(available and view.turn_state["game_turn"] >= ready)
            self.coastal_artillery_button.setToolTip(f"Ready on game turn {ready}." if ready > view.turn_state["game_turn"]
                                                     else "Requires friendly Initial Administration on a reviewed coast.")
        self.naval_routes_button.setVisible(NavalRoutes(view).anchor_available(key))
        self.naval_routes_button.setEnabled(not view.history_blocked())
        self.air_transfer_button.setVisible(has_aircraft and phase == AIR_TRANSFER_PHASE)
        self.air_transfer_button.setEnabled(not view.history_blocked())
        self.air_transport_button.setVisible(has_aircraft and bool(ids) and phase == AIR_TRANSFER_PHASE)
        self.air_transport_button.setEnabled(not view.history_blocked())
        self.air_supply_button.setVisible(has_aircraft and phase == AIR_TRANSFER_PHASE)
        self.air_supply_button.setEnabled(not view.history_blocked())
        self.infantry_air_stock_button.setVisible(phase == "initial_administration" and key in AirSupply(view).airbases())
        self.infantry_air_stock_button.setEnabled(not view.history_blocked())
        self.air_defense_button.setVisible(key in view.hexes and phase in AIR_DEFENSE_WINDOWS)
        self.air_defense_button.setEnabled(not view.history_blocked())
        demotorised = unit.get("demotorised") if unit else None
        self.restore_motor_button.setVisible(bool(demotorised) and phase == "initial_administration")
        self.restore_motor_button.setEnabled(not view.history_blocked())
        self.stack_move_button.setEnabled(
            not view.history_blocked() and unit is not None and len(stack_ids(view.units, key)) >= 2
            and phase in ("movement_ground_and_air", "pursuit_movement"))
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
        symbol_option = view.semi_mot_symbol_option(unit)
        self.symbol_movement.setVisible(symbol_option)
        self.symbol_movement.setEnabled(symbol_option and not is_moving and not committed and not reason)
        self.symbol_movement.blockSignals(True)
        self.symbol_movement.setChecked(bool(unit and view.semi_mot_symbol_rate(unit)))
        self.symbol_movement.blockSignals(False)
        if unit and (is_moving or committed or not reason):
            if is_moving:
                total, mode, spent = view.move_total_mps, view.movement_mode, view.move_spent_mps
            else:
                total, mode = view.counter_movement_allowance(unit, window=ledger_window)
                spent = view.movement_points_spent(unit, window=ledger_window)
            remaining = max(Fraction(0), total - spent)
            self.movement.setText(f"{format_fraction(remaining)} / {format_fraction(total)} MP")
            self.movement.setToolTip(f"{mode} movement points remaining")
        else:
            self.movement.setText("—")
            self.movement.setToolTip("")
        if demotorised:
            self.movement.setToolTip(f"De-motorised · Infantry MA {demotorised['infantry_ma']}")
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
