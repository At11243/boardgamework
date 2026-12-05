"""Player review of both sides' ground supply at the start of a Player Turn."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout,
)

from game.swedish_supply_data import SWEDISH_SOURCES
from game.supply_graph_dialog import SupplyProfileDialog, SupplyRosterDialog, SupplyRouteDialog
from rules.sides import nationality_key
from rules.supply import MARKER_COLOURS, SUPPLY_FINDINGS, assess_supply_marker, collapse_modifiers, supply_marker_status
from rules.rail import GAUGES
from game.window_style import rule_dialog_layout


class CollapseDialog(QDialog):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.status, self.prior = context.status, context.prior_rolls
        city, freezing = context.city, context.freezing
        self.aircraft = context.aircraft
        self.setWindowTitle(f"{self.status} {'Aircraft' if self.aircraft else 'Ground'} Collapse")
        layout = rule_dialog_layout(self, f"{self.status} collapse check")
        for evidence in (context.city_evidence, context.weather_evidence):
            label = QLabel(evidence)
            label.setWordWrap(True)
            layout.addWidget(label)
        form = QFormLayout()
        self.city = QComboBox()
        self.city.addItem("Confirm city condition", None)
        self.city.addItem("No qualifying city protection", "none")
        self.city.addItem("Major or Great City captured in play", "captured")
        self.city.addItem("Major or Great City held since September I 1939", "since_sep_1939")
        self.city.setCurrentIndex(self.city.findData(city))
        self.city.setEnabled(city is None)
        self.freezing = QComboBox()
        self.freezing.addItem("Confirm weather", None)
        self.freezing.addItem("Freezing", "freezing")
        self.freezing.addItem("Not freezing", "other")
        if freezing is not None:
            self.freezing.setCurrentIndex(1 if freezing else 2)
            self.freezing.setEnabled(False)
        self.die = QSpinBox()
        self.die.setRange(0, 10)
        self.die.setSpecialValueText("Roll automatically")
        form.addRow("City protection", self.city)
        form.addRow("Weather", self.freezing)
        form.addRow("1D10", self.die)
        layout.addLayout(form)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setProperty("ruleResult", True)
        layout.addWidget(self.summary)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.apply = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply.setText("Resolve Collapse Check")
        self.apply.setProperty("primary", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.city.currentIndexChanged.connect(self.refresh)
        self.freezing.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        city, weather = self.city.currentData(), self.freezing.currentData()
        ready = city is not None and (weather is not None or city == "since_sep_1939")
        self.apply.setEnabled(ready)
        if ready:
            threshold, mods = collapse_modifiers(self.status, self.prior, city, weather == "freezing",
                                                 aircraft=self.aircraft)
            self.summary.setText(
                f"Collapse on adjusted {threshold}+ with total modifier {sum(mods.values()):+d}. "
                f"City {mods['city']:+d}, freezing {mods['freezing']:+d}, prior U3 rolls {mods['extended_u3']:+d}."
            )
        else:
            self.summary.setText("Confirm the city and weather conditions.")

    def roll_inputs(self):
        die = self.die.value()
        weather = self.freezing.currentData()
        return {"city": self.city.currentData(), "freezing": weather == "freezing" if weather else None,
                "manual_faces": [die % 10] if die else None}


class SupplyReviewDialog(QDialog):
    def __init__(self, view, parent=None, *, recording=True):
        super().__init__(parent)
        self.view = view
        self.recording = recording
        self.setWindowTitle("Initial Phase Ground Supply" if recording else "Combat Line of Supply Review")
        self.resize(850, 590)
        layout = rule_dialog_layout(self, "Ground supply review")
        note = QLabel("Review both sides under R16a 6.3.a.i. Trace from a confirmed source or record a status established from the rules."
                      if recording else "Review replacement LOS under R16a 15.H.1.b. Record the finding back in Combat Orders.")
        note.setWordWrap(True)
        layout.addWidget(note)
        panels = QHBoxLayout()
        counter_box = QGroupBox("Ground counters")
        counters = QVBoxLayout(counter_box)
        self.units = QListWidget()
        self.units.setAccessibleName("Ground counters for both sides")
        self.units.setWordWrap(True)
        self.units.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.units.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.units.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        counters.addWidget(self.units)
        panels.addWidget(counter_box, 1)
        review = QVBoxLayout()
        panels.addLayout(review, 2)
        layout.addLayout(panels, 1)

        source_box = QGroupBox("Trace inputs")
        source_layout = QVBoxLayout(source_box)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.source = QComboBox()
        self.source_kind = QComboBox()
        self.source_kind.addItem("Confirmed LOC hex", False)
        self.source_kind.addItem("Confirmed national supply source", True)
        self.source_kind.addItem("Find eligible national sources", "auto")
        self.roster = QPushButton("National Supply Sources…")
        self.profiles = QPushButton("Supply System Profiles…")
        self.extended = QPushButton("Review Extended Route…")
        self.finland_attack = QPushButton("Record Soviet Attack on Finland")
        self.finland_attack.setToolTip("Record this dated campaign ruling under R16a 17.C.9.e.ii.")
        self.swedish_access = QCheckBox("Confirm Sweden remains neutral")
        self.neutral_swedish_sources = set()
        self.rail_gauge = QComboBox()
        self.rail_gauge.addItem("Use the reviewed national gauge", None)
        for gauge in GAUGES:
            self.rail_gauge.addItem(gauge.title(), gauge)
        form.addRow("Friendly source hex", self.source)
        form.addRow("Trace starts from", self.source_kind)
        form.addRow("National rail gauge ruling", self.rail_gauge)
        form.addRow(self.roster)
        form.addRow(self.profiles)
        form.addRow(self.extended)
        form.addRow(self.finland_attack)
        form.addRow(self.swedish_access)
        source_layout.addLayout(form)
        self.trace = QPushButton("Trace Selected Counter")
        self.trace_side = QPushButton("Trace This Side")
        self.trace_side.setVisible(recording)
        traces = QHBoxLayout()
        traces.addWidget(self.trace)
        traces.addWidget(self.trace_side)
        source_layout.addLayout(traces)
        review.addWidget(source_box)
        report_box = QGroupBox("Route and findings")
        report_layout = QVBoxLayout(report_box)
        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        self.report.setAccessibleName("Supply route and findings")
        self.report.setMinimumHeight(110)
        report_layout.addWidget(self.report)
        review.addWidget(report_box, 1)
        confirm_box = QGroupBox("Confirm supply status")
        confirmation = QVBoxLayout(confirm_box)
        controls = QHBoxLayout()
        self.status = QComboBox()
        self.status.addItem("Unresolved", None)
        self.status.addItem("General Supply", "General")
        self.status.addItem("Offensive Supply (confirmed)", "Offensive")
        self.status.addItem("Overextended", "Overextended")
        self.status.addItem("Isolated", "Isolated")
        self.status.setItemData(self.status.findData("Overextended"), "LOS open, no supply route", Qt.ItemDataRole.ToolTipRole)
        self.status.setItemData(self.status.findData("Isolated"), "LOS and supply route cut", Qt.ItemDataRole.ToolTipRole)
        self.status.setAccessibleName("Supply status to record")
        self.record = QPushButton("Record Status")
        self.record.setProperty("primary", True)
        self.collapse = QPushButton("Resolve Collapse")
        self.air_qm_aa = QPushButton("Interdict Air QM Supply with AA…")
        self.air_qm_aa.hide()
        confirmation.addWidget(self.status)
        self.route_confirmed = QCheckBox("I confirm the source and route conditions")
        self.route_confirmed.setToolTip(
            "Confirm the selected source is valid for this unit, the route is in Friendly territory "
            "under Rule 15.C.1, and any transport used is serviceable and usable by its nation."
        )
        confirmation.addWidget(self.route_confirmed)
        controls.addWidget(self.record)
        controls.addWidget(self.collapse)
        confirmation.addLayout(controls)
        confirmation.addWidget(self.air_qm_aa)
        self.marker_note = QLabel()
        self.marker_note.setWordWrap(True)
        self.marker_note.setTextFormat(Qt.TextFormat.PlainText)
        confirmation.addWidget(self.marker_note)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        confirmation.addWidget(self.feedback)
        review.addWidget(confirm_box)
        confirm_box.setVisible(recording)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        definitions = view.load_unit_definitions_lookup()
        self.rows = {}
        self.unit_sides = {}
        for uid, unit in view.units.items():
            definition = definitions.get(unit["type_id"], {})
            if view.quartermaster_supply_exempt(unit, definition):
                continue
            if definition.get("counter_category") == "Ground unit" or (
                    definition.get("counter_category") == "Air unit" and unit["hex_key"] is not None):
                side = view.campaign_unit_side(definition)
                self.unit_sides[uid] = side if side in ("axis", "allied") else None
        for uid in sorted(self.unit_sides, key=lambda uid: (self.unit_sides[uid] or "unknown", view.units[uid]["name"])):
            row = QListWidgetItem()
            row.setData(Qt.ItemDataRole.UserRole, uid)
            self.rows[uid] = row
            self.units.addItem(row)
            self.update_row(uid)
        self.sources = {side: [] for side in ("axis", "allied")}
        for key, props in view.hexes.items():
            side = props.get("owner_side")
            if side in self.sources:
                self.sources[side].append((view.mapped_hex_reference(key), key))
        for sources in self.sources.values():
            sources.sort()
        self.preferred_source = {}
        if view.msr_origin is not None:
            side = view.hexes.get(view.msr_origin, {}).get("owner_side")
            self.preferred_source[side] = (view.msr_origin, view.national_supply_origin == view.msr_origin)
        self.active_side = None
        self.finding = None
        self.units.currentItemChanged.connect(self.unit_changed)
        self.source.currentIndexChanged.connect(self.source_hex_changed)
        self.source_kind.currentIndexChanged.connect(self.source_changed)
        self.rail_gauge.currentIndexChanged.connect(self.source_changed)
        self.swedish_access.toggled.connect(self.source_changed)
        self.finland_attack.clicked.connect(self.record_finland_attack)
        self.trace.clicked.connect(self.trace_selected)
        self.roster.clicked.connect(self.open_roster)
        self.profiles.clicked.connect(self.open_profiles)
        self.extended.clicked.connect(self.open_extended)
        self.trace_side.clicked.connect(self.trace_selected_side)
        self.record.clicked.connect(self.record_selected)
        self.collapse.clicked.connect(self.resolve_collapse)
        self.air_qm_aa.clicked.connect(self.open_air_qm_aa)
        self.status.currentIndexChanged.connect(self.refresh_marker)
        self.route_confirmed.toggled.connect(self.refresh_confirmation)
        if self.units.count():
            self.units.setCurrentItem(self.rows.get(view.selected_unit_id, self.units.item(0)))
        else:
            self.unit_changed(None, None)

    def update_row(self, uid):
        unit = self.view.units[uid]
        side = self.unit_sides[uid]
        status = self.view.ground_supply_status(unit) or "Unknown"
        if marker := unit.get("supply_marker"):
            status += f" ({MARKER_COLOURS[marker['phase_side']]})"
            if unit.get("ground_supply", {}).get("player_turn") != self.view.movement_window()[:2]:
                status += " · reassessment due"
        key = unit["hex_key"]
        if key is None:
            location = (unit.get("off_map_location") or {}).get("name") or "Holding area"
            location = f"{location} (off map)"
        else:
            location = self.view.mapped_hex_reference(key)
        self.rows[uid].setText(f"{unit['name']}\n{side.title() if side else 'Side unknown'} · {location} · {status}")

    def selected_uid(self):
        item = self.units.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def unit_changed(self, item, previous):
        uid = self.selected_uid()
        unit = self.view.units.get(uid)
        self.refresh_air_qm_aa(unit)
        side = self.unit_sides.get(uid)
        self.active_side = side
        self.finding = None
        self.route_confirmed.setChecked(False)
        verified = False
        nation = ""
        if unit is not None:
            definition = self.view.load_unit_definitions_lookup().get(unit["type_id"], {})
            verified = definition.get("review_status") == "Verified"
            nation = nationality_key(definition.get("nationality") or "")
        self.status.setEnabled(verified and side is not None and unit["hex_key"] is not None)
        self.extended.setEnabled(self.status.isEnabled())
        self.select_existing_status(unit)
        self.source.blockSignals(True)
        self.source_kind.blockSignals(True)
        self.source.clear()
        self.source.addItem("Choose a confirmed source", None)
        source_key, national = self.preferred_source.get(side, (None, False))
        source_index = 0
        for index, (reference, key) in enumerate(self.sources.get(side, ()), 1):
            self.source.addItem(f"{reference} ({key[0]})", key)
            if key == source_key:
                source_index = index
        self.neutral_swedish_sources.clear()
        if verified and nation in ("finland", "finnish"):
            for key, name in sorted(SWEDISH_SOURCES.items(), key=lambda row: row[1]):
                if self.view.hexes.get(key, {}).get("owner_side") == "neutral":
                    reference = self.view.mapped_hex_reference(key)
                    self.source.addItem(f"{name} ({reference}, neutral Sweden)", key)
                    self.neutral_swedish_sources.add(key)
        self.source.setCurrentIndex(source_index)
        self.source_kind.setCurrentIndex(max(0, self.source_kind.findData(national)))
        self.source.blockSignals(False)
        self.source_kind.blockSignals(False)
        self.swedish_access.setChecked(False)
        self.feedback.clear()
        self.source_changed()
        self.refresh_marker()
        if unit is None:
            self.report.setPlainText("No ground or air counters are available to review.")
        elif unit["hex_key"] is None:
            self.report.setPlainText("This counter is off map. Review its supply and entry using the order of battle.")
        elif not self.status.isEnabled():
            self.report.setPlainText("Confirm this counter’s definition and allegiance before reviewing supply.")
        elif (unit.get("ground_supply", {}).get("player_turn") == self.view.movement_window()[:2]
              and isinstance(saved := unit["ground_supply"].get("continental_trace"), str)):
            self.report.setPlainText(f"Confirmed route for this Player Turn\n\n{saved}")

    def select_existing_status(self, unit):
        effective = self.view.ground_supply_status(unit) if unit else None
        if effective not in (None, "General", "Offensive"):
            effective = None
        self.status.setCurrentIndex(self.status.findData(effective))

    def refresh_marker(self):
        self.refresh_confirmation()
        unit = self.view.units.get(self.selected_uid(), {})
        try:
            self.view.ground_collapse_context(self.selected_uid())
        except ValueError as error:
            self.collapse.setEnabled(False)
            self.collapse.setToolTip(str(error))
        else:
            self.collapse.setEnabled(True)
            self.collapse.setToolTip("Roll the required check for this Initial Phase.")
        marker = unit.get("supply_marker")
        finding = self.status.currentData()
        previous = unit.get("ground_supply", {}).get("status")
        if finding in SUPPLY_FINDINGS:
            next_marker = assess_supply_marker(marker, finding, self.view.turn_state, legacy_status=previous)
            level = supply_marker_status(next_marker)
            phase_side = next_marker["phase_side"]
            note = f"Proposed marker: {level}, {MARKER_COLOURS[phase_side]} ({phase_side.title()} Initial Phase)."
            if marker is None and previous and previous.startswith(("E", "U")):
                note += f" The older {previous} record supplies the starting grade. This phase starts its tracking."
            self.marker_note.setText(note)
        elif marker and finding in ("General", "Offensive"):
            self.marker_note.setText(f"Recording supply clears the existing {supply_marker_status(marker)} marker.")
        elif marker:
            colour = MARKER_COLOURS[marker["phase_side"]]
            self.marker_note.setText(
                f"The recorded {supply_marker_status(marker)} marker stays in effect. "
                f"Its {colour} marker ages on {marker['phase_side'].title()} Initial Phases."
            )
        else:
            self.marker_note.clear()

    def source_hex_changed(self):
        if self.swedish_access.isChecked():
            self.swedish_access.setChecked(False)
        else:
            self.source_changed()

    def record_finland_attack(self):
        try:
            self.view.record_soviet_attack_on_finland()
        except ValueError as error:
            self.feedback.setText(str(error))
        else:
            self.source_changed()

    def source_changed(self):
        source = self.source.currentData()
        automatic = self.source_kind.currentData() == "auto"
        swedish = not automatic and source in self.neutral_swedish_sources
        attacked = swedish and self.view.soviet_attack_on_finland_recorded()
        self.finland_attack.setVisible(swedish and not attacked)
        self.swedish_access.setVisible(swedish)
        self.swedish_access.setEnabled(attacked)
        self.source_kind.setEnabled(not swedish)
        self.source.setEnabled(not automatic)
        self.rail_gauge.setEnabled(not swedish and bool(self.source_kind.currentData()))
        if self.active_side is not None and not swedish:
            self.preferred_source[self.active_side] = (source, self.source_kind.currentData())
        self.trace.setEnabled((source is not None or automatic) and self.status.isEnabled()
                              and (not swedish or attacked and self.swedish_access.isChecked()))
        self.trace_side.setEnabled(not swedish and (source is not None or automatic) and self.active_side is not None)
        if self.finding is not None:
            self.finding = None
            self.select_existing_status(self.view.units.get(self.selected_uid()))
            self.feedback.clear()
        self.route_confirmed.setChecked(False)
        self.refresh_confirmation()
        if swedish:
            note = "Review Finnish General Supply through neutral Sweden via Haparanda and Tornio."
        elif self.trace.isEnabled():
            note = "Trace from a confirmed source to check this counter’s direct Continental route."
        else:
            note = "Choose a confirmed friendly source to trace supply."
        self.report.setPlainText(note)

    def trace_selected(self):
        uid = self.selected_uid()
        source = self.source.currentData()
        automatic = self.source_kind.currentData() == "auto"
        if uid is None or source is None and not automatic:
            return
        swedish = not automatic and source in self.neutral_swedish_sources
        if swedish and not self.swedish_access.isChecked():
            return
        trace = (self.view.trace_registered_supply(uid, rail_gauge=self.rail_gauge.currentData()) if automatic else
                 self.view.trace_counter_supply(uid, source, national_source=swedish or self.source_kind.currentData(),
                                                rail_gauge=self.rail_gauge.currentData(), swedish_access=swedish))
        self.finding = trace
        self.route_confirmed.setChecked(False)
        self.report.setPlainText(trace.report)
        if trace.found and self.view.ground_supply_status(self.view.units[uid]) != "Offensive":
            self.status.setCurrentIndex(self.status.findData("General"))
            self.feedback.setText("Confirm source eligibility, Friendly territory and transport serviceability to record this trace.")
        elif trace.found:
            self.select_existing_status(self.view.units[uid])
            self.feedback.setText("Offensive Supply is already recorded for this counter.")
        else:
            self.status.setCurrentIndex(self.status.findData(None))
            self.feedback.setText(
                "No status recorded. Clear the Swedish source to enter an independently adjudicated status."
                if swedish else "No status recorded. An independently adjudicated status can still be entered manually."
            )
        self.refresh_confirmation()

    def refresh_confirmation(self):
        status = self.status.currentData()
        traced = self.finding is not None and self.finding.found and status == "General"
        swedish = self.source_kind.currentData() != "auto" and self.source.currentData() in self.neutral_swedish_sources
        profiled = self.finding is not None and (
            self.finding.profile_use is not None or self.finding.review_only or self.finding.distribution)
        self.route_confirmed.setVisible(traced and not profiled)
        self.record.setText("Record Status" if traced or self.finding is None else "Record Manual Status")
        self.record.setEnabled(self.recording and self.status.isEnabled() and not profiled and (
            self.route_confirmed.isChecked() if traced else not swedish and (self.finding is None or status is not None)
        ))

    def record_selected(self):
        uid = self.selected_uid()
        if uid is None or not self.record.isEnabled():
            return
        status = self.status.currentData()
        confirming_trace = self.finding is not None and self.finding.found and status == "General"
        try:
            if confirming_trace:
                self.view.confirm_traced_general_supply({uid: self.finding})
            else:
                self.view.review_ground_supply(uid, status)
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.update_row(uid)
        self.finding = None
        self.route_confirmed.setChecked(False)
        self.refresh_marker()
        unit = self.view.units[uid]
        effective = self.view.ground_supply_status(unit)
        if confirming_trace and (saved := unit.get("ground_supply", {}).get("continental_trace")):
            self.report.setPlainText(f"Confirmed route for this Player Turn\n\n{saved}")
        elif not confirming_trace:
            self.report.clear()
        self.feedback.setText(f"Supply for {unit['name']}: {effective or 'Unresolved'}.")

    def resolve_collapse(self):
        uid = self.selected_uid()
        try:
            dialog = CollapseDialog(self.view.ground_collapse_context(uid), self)
            if not dialog.exec():
                return
            message = self.view.roll_ground_collapse(uid, **dialog.roll_inputs())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        if uid in self.view.units:
            self.update_row(uid)
        else:
            self.units.takeItem(self.units.row(self.rows.pop(uid)))
            self.unit_sides.pop(uid)
        self.refresh_marker()
        self.feedback.setText(message)

    def trace_selected_side(self):
        source, side = self.source.currentData(), self.active_side
        if side is None or source is None and self.source_kind.currentData() != "auto":
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            traces = self.view.trace_ground_supply_side(side, source, national_source=self.source_kind.currentData(),
                                                       rail_gauge=self.rail_gauge.currentData())
        finally:
            QApplication.restoreOverrideCursor()
        ready = {uid: trace for uid, trace in traces.items()
                 if trace.found and self.view.ground_supply_status(self.view.units[uid]) != "Offensive"}
        unresolved = sum(not trace.found for trace in traces.values())
        if not ready:
            self.feedback.setText(f"No General Supply suggestions. {unresolved} unresolved.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(f"{side.title()} Direct Supply Review")
        dialog.resize(740, 450)
        layout = rule_dialog_layout(dialog, f"{side.title()} supply findings")
        note = QLabel(
            f"{len(ready)} traced. {unresolved} unresolved. Confirm source eligibility, Friendly territory "
            "and transport serviceability for each route you select."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        results = QListWidget()
        results.setAccessibleName("Counters to confirm for General Supply")
        results.setWordWrap(True)
        results.setTextElideMode(Qt.TextElideMode.ElideNone)
        results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setAccessibleName("Route for the selected counter")
        panels = QHBoxLayout()
        panels.addWidget(results, 1)
        panels.addWidget(details, 2)
        layout.addLayout(panels, 1)
        for uid in ready:
            item = QListWidgetItem(self.rows[uid].text())
            item.setData(Qt.ItemDataRole.UserRole, uid)
            item.setCheckState(Qt.CheckState.Unchecked)
            results.addItem(item)
        results.currentItemChanged.connect(
            lambda item, _: details.setPlainText(ready[item.data(Qt.ItemDataRole.UserRole)].report) if item else None
        )
        results.setCurrentRow(0)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        confirm = buttons.button(QDialogButtonBox.StandardButton.Ok)
        confirm.setText("Confirm Checked Counters")
        confirm.setProperty("primary", True)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec():
            checked = {}
            for row in range(results.count()):
                item = results.item(row)
                if item.checkState() == Qt.CheckState.Checked:
                    uid = item.data(Qt.ItemDataRole.UserRole)
                    checked[uid] = ready[uid]
            try:
                count = self.view.confirm_traced_general_supply(checked)
            except ValueError as error:
                self.feedback.setText(str(error))
                return
            for uid in checked:
                self.update_row(uid)
            self.finding = None
            self.route_confirmed.setChecked(False)
            self.select_existing_status(self.view.units.get(self.selected_uid()))
            self.refresh_marker()
            self.feedback.setText(f"Recorded General Supply for {count} counters. {unresolved} unresolved.")

    def open_roster(self):
        unit = self.view.units.get(self.selected_uid(), {})
        definition = self.view.load_unit_definitions_lookup().get(unit.get("type_id"), {})
        if SupplyRosterDialog(self.view, definition.get("nationality"), self).exec():
            self.source_changed()

    def open_extended(self):
        uid = self.selected_uid()
        dialog = SupplyRouteDialog(self.view, uid, self.source.currentData(), self.rail_gauge.currentData(), self, record=self.recording)
        if not self.recording:
            dialog.mode.setCurrentIndex(dialog.mode.findData("los"))
        if dialog.exec() and (result := dialog.finding) is not None:
            self.finding = result
            self.update_row(uid)
            self.refresh_air_qm_aa(self.view.units[uid])
            self.route_confirmed.setChecked(False)
            self.report.setPlainText(result.report)
            if self.view.ground_supply_status(self.view.units[uid]) != "Offensive":
                self.status.setCurrentIndex(self.status.findData("General" if result.found else None))
            self.refresh_confirmation()

    def refresh_air_qm_aa(self, unit):
        from game.air_qm_interdiction import AirQMInterdiction

        site = (unit or {}).get("hex_key")
        self.air_qm_aa.setVisible(self.recording and site is not None
                                  and any(AirQMInterdiction(self.view, site).recipients()))

    def open_air_qm_aa(self):
        from game.air_qm_interdiction_dialog import AirQMInterdictionDialog

        unit = self.view.units.get(self.selected_uid(), {})
        if unit.get("hex_key") and AirQMInterdictionDialog(self.view, unit["hex_key"], self).exec():
            for uid in self.rows:
                if uid in self.view.units:
                    self.update_row(uid)
            self.refresh_air_qm_aa(unit)
            self.refresh_marker()

    def open_profiles(self):
        unit = self.view.units.get(self.selected_uid(), {})
        definition = self.view.load_unit_definitions_lookup().get(unit.get("type_id"), {})
        SupplyProfileDialog(self.view, self, source=self.source.currentData(), nation=definition.get("nationality")).exec()
        self.source_changed()
