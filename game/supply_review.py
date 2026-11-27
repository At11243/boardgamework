"""Player review of both sides' ground supply at the start of a Player Turn."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout,
)

from rules.supply import MARKER_COLOURS, SUPPLY_FINDINGS, assess_supply_marker, collapse_modifiers, supply_marker_status
from game.window_style import rule_dialog_layout


class CollapseDialog(QDialog):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.status, self.prior, city, freezing = context
        self.setWindowTitle(f"{self.status} Ground Collapse")
        layout = rule_dialog_layout(self, f"{self.status} collapse check")
        form = QFormLayout()
        self.city = QComboBox()
        self.city.addItem("Confirm city condition", None)
        self.city.addItem("No qualifying city protection", "none")
        self.city.addItem("Major or Great City captured in play", "captured")
        self.city.addItem("Major or Great City held since September I 1939", "since_sep_1939")
        self.city.setCurrentIndex(self.city.findData(city))
        self.freezing = QComboBox()
        self.freezing.addItem("Confirm weather", None)
        self.freezing.addItem("Freezing", "freezing")
        self.freezing.addItem("Not freezing", "other")
        if freezing is not None:
            self.freezing.setCurrentIndex(1 if freezing else 2)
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
            threshold, mods = collapse_modifiers(self.status, self.prior, city, weather == "freezing")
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
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Initial Phase Ground Supply")
        self.resize(850, 590)
        layout = rule_dialog_layout(self, "Ground supply review")
        note = QLabel(
            "Review both sides under R16a 6.3.a.i. Trace from a confirmed source or record a status established from the rules."
        )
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
        form.addRow("Friendly source hex", self.source)
        form.addRow("Trace starts from", self.source_kind)
        source_layout.addLayout(form)
        self.trace = QPushButton("Trace Selected Counter")
        self.trace_side = QPushButton("Trace This Side")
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
        confirmation.addWidget(self.status)
        controls.addWidget(self.record)
        controls.addWidget(self.collapse)
        confirmation.addLayout(controls)
        self.marker_note = QLabel()
        self.marker_note.setWordWrap(True)
        self.marker_note.setTextFormat(Qt.TextFormat.PlainText)
        confirmation.addWidget(self.marker_note)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        confirmation.addWidget(self.feedback)
        review.addWidget(confirm_box)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        definitions = view.load_unit_definitions_lookup()
        self.rows = {}
        self.unit_sides = {}
        for uid, unit in view.units.items():
            definition = definitions.get(unit["type_id"], {})
            if definition.get("counter_category") == "Ground unit":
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
        self.suggested = False
        self.units.currentItemChanged.connect(self.unit_changed)
        self.source.currentIndexChanged.connect(self.source_changed)
        self.source_kind.currentIndexChanged.connect(self.source_changed)
        self.trace.clicked.connect(self.trace_selected)
        self.trace_side.clicked.connect(self.trace_selected_side)
        self.record.clicked.connect(self.record_selected)
        self.collapse.clicked.connect(self.resolve_collapse)
        self.status.currentIndexChanged.connect(self.refresh_marker)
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
        location = self.view.mapped_hex_reference(unit["hex_key"])
        self.rows[uid].setText(f"{unit['name']}\n{side.title() if side else 'Side unknown'} · {location} · {status}")

    def selected_uid(self):
        item = self.units.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def unit_changed(self, item, previous):
        uid = self.selected_uid()
        unit = self.view.units.get(uid)
        side = self.unit_sides.get(uid)
        self.active_side = side
        self.suggested = False
        verified = False
        if unit is not None:
            definition = self.view.load_unit_definitions_lookup().get(unit["type_id"], {})
            verified = definition.get("review_status") == "Verified"
        self.status.setEnabled(verified and side is not None)
        self.record.setEnabled(self.status.isEnabled())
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
        self.source.setCurrentIndex(source_index)
        self.source_kind.setCurrentIndex(int(national))
        self.source.blockSignals(False)
        self.source_kind.blockSignals(False)
        self.feedback.clear()
        self.source_changed()
        self.refresh_marker()
        if unit is None:
            self.report.setPlainText("No ground counters are available to review.")
        elif not self.record.isEnabled():
            self.report.setPlainText("Confirm this counter’s definition and allegiance before reviewing supply.")

    def select_existing_status(self, unit):
        effective = self.view.ground_supply_status(unit) if unit else None
        if effective not in (None, "General", "Offensive"):
            effective = None
        self.status.setCurrentIndex(self.status.findData(effective))

    def refresh_marker(self):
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

    def source_changed(self):
        source = self.source.currentData()
        if self.active_side is not None:
            self.preferred_source[self.active_side] = (source, self.source_kind.currentData())
        self.trace.setEnabled(source is not None and self.record.isEnabled())
        self.trace_side.setEnabled(source is not None and self.active_side is not None)
        if self.suggested:
            unit = self.view.units.get(self.selected_uid())
            self.select_existing_status(unit)
            self.feedback.clear()
            self.suggested = False
        self.report.setPlainText("Trace from a confirmed source to check this counter’s direct Continental route."
                                 if self.trace.isEnabled() else "Choose a confirmed friendly source to trace supply.")

    def trace_selected(self):
        uid = self.selected_uid()
        source = self.source.currentData()
        if uid is None or source is None:
            return
        trace = self.view.trace_counter_supply(uid, source, national_source=self.source_kind.currentData())
        self.report.setPlainText(trace.report)
        if trace.found and self.view.ground_supply_status(self.view.units[uid]) not in ("General", "Offensive"):
            self.status.setCurrentIndex(self.status.findData("General"))
            self.suggested = True
            self.feedback.setText("General Supply suggested. Confirm the route and choose Record Status to apply it.")
        else:
            self.select_existing_status(self.view.units[uid])
            self.suggested = False
            self.feedback.clear()

    def record_selected(self):
        uid = self.selected_uid()
        if uid is None:
            return
        status = self.status.currentData()
        try:
            self.view.review_ground_supply(uid, status)
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.update_row(uid)
        self.refresh_marker()
        self.suggested = False
        unit = self.view.units[uid]
        effective = self.view.ground_supply_status(unit)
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
        if source is None or side is None:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            traces = self.view.trace_ground_supply_side(side, source, national_source=self.source_kind.currentData())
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
        note = QLabel(f"{len(ready)} traced. {unresolved} unresolved. Check the routes and select which findings to record.")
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
            item.setCheckState(Qt.CheckState.Checked)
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
            self.suggested = False
            self.select_existing_status(self.view.units.get(self.selected_uid()))
            self.refresh_marker()
            self.feedback.setText(f"Recorded General Supply for {count} counters. {unresolved} unresolved.")
