"""Day strategic bombing, reviewed Berlin missions and oil repairs."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox,
                               QTableWidget, QTableWidgetItem)

from game.air_defense import AirDefense
from game.strategic_strike import DaylightOilFlight, oil_facilities, record_strategic_strike, recorded_flying_weather, refine_oil
from rules.foundations import to_fraction
from rules.strategic_strike import oil_production, oil_state
from rules.turn_sequence import phasing_side


class StrategicStrikeDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Strategic Bombing and Oil Repairs")
        form = QFormLayout(self)
        self.operation, self.facility, self.bombers, self.weather = (QComboBox() for _ in range(4))
        self.operation.addItem("Resolve daylight oil strike", "oil")
        self.operation.addItem("Record confirmed Berlin hits", "berlin")
        self.operation.addItem("Record an Initial Phase of oil repairs", "repair")
        self.operation.addItem("Refine oil into Fuel Points", "refine")
        self.facilities = oil_facilities(view)
        for uid, (unit, kind) in sorted(self.facilities.items(), key=lambda item: item[1][0]["name"]):
            self.facility.addItem(f"{unit['name']} · {kind} · {view.mapped_hex_reference(unit['hex_key'])}", uid)
        self.oilfield, self.refinery, self.nation = QComboBox(), QComboBox(), QComboBox()
        definitions = view.load_unit_definitions_lookup()
        for uid, (unit, kind) in self.facilities.items():
            if kind == "oilfield":
                self.oilfield.addItem(unit["name"], uid)
            elif definitions[unit["type_id"]].get("unit_type") == "Oil Refinery":
                self.refinery.addItem(unit["name"], uid)
        for row in view.player_setup["nations"]:
            if view.campaign_unit_side({"nationality": row["name"]}) == phasing_side(view.turn_state):
                self.nation.addItem(row["name"], row["name"])
        self.oil_amount = QLineEdit()
        self.bombers.addItem("US or Commonwealth heavy bombers", "western_hb")
        self.bombers.addItem("Other heavy bombers and Type B", "other_bombers")
        self.weather.addItems(("Good", "Poor", "Severe"))
        self.reference, self.targeted, self.nominal, self.ruling = (QLineEdit() for _ in range(4))
        self.targeted.setPlaceholderText("Remaining after ATAC and Heavy AA, before weather and accuracy")
        self.nominal.setPlaceholderText("Optional printed fuel-point capacity for the production preview")
        self.hits = QSpinBox()
        self.hits.setRange(1, 999)
        self.confirmed = QCheckBox("Confirm the mission evidence or engineers committed to repair")
        self.status, self.feedback = QLabel(), QLabel()
        self.status.setWordWrap(True)
        self.feedback.setWordWrap(True)
        for label, widget in (("Operation", self.operation), ("Oil facility", self.facility), ("Accuracy row", self.bombers),
                              ("Target flying weather", self.weather), ("Targeted factors", self.targeted),
                              ("Confirmed Berlin hits", self.hits), ("Mission reference", self.reference),
                              ("Fuel points", self.nominal), ("Oilfield", self.oilfield), ("Refinery", self.refinery),
                              ("Oil Points to process", self.oil_amount), ("Fuel stockpile nation", self.nation), ("Evidence", self.ruling)):
            form.addRow(label, widget)
        form.addRow(self.status)
        form.addRow(self.confirmed)
        button = QPushButton("Record Strategic Result")
        self.flight = QPushButton("Fly Daylight Oil Mission…")
        form.addRow(button)
        form.addRow(self.flight)
        form.addRow(self.feedback)
        button.clicked.connect(self.record)
        self.flight.clicked.connect(self.fly)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.facility.currentIndexChanged.connect(self.refresh)
        self.nominal.editingFinished.connect(self.refresh)
        self.refresh()

    def refresh(self, *_):
        operation = self.operation.currentData()
        for widget, visible in ((self.facility, operation not in ("berlin", "refine")), (self.bombers, operation == "oil"),
                                (self.weather, operation == "oil"), (self.targeted, operation == "oil"),
                                (self.nominal, operation not in ("berlin", "refine")), (self.hits, operation == "berlin"),
                                (self.reference, operation in ("oil", "berlin")), *( (widget, operation == "refine")
                                    for widget in (self.oilfield, self.refinery, self.oil_amount, self.nation))):
            self.layout().setRowVisible(widget, visible)
        history = self.view.action_history
        entries = history["entries"][:history["cursor"]]
        facility = self.facility.currentData()
        recorded = recorded_flying_weather(self.view, self.facilities[facility][0]["hex_key"]) if facility else None
        if recorded:
            self.weather.setCurrentText(recorded)
        self.weather.setEnabled(recorded is None)
        if operation == "berlin":
            text = "Enter hits established by the reviewed Berlin mission report."
        elif operation == "refine":
            text = "Confirm the oil delivery. Each processed Oil Point adds 200 FP to the refinery stockpile."
        elif facility:
            state = oil_state(entries, facility)
            text = f"{state['hits']} recorded hits · {state['segments']} significant damage · {state['required'] - state['completed']} repair turns remaining"
            if self.nominal.text().strip():
                try:
                    nominal = to_fraction(self.nominal.text())
                    if nominal < 0:
                        raise ValueError("Enter a nonnegative printed fuel capacity.")
                    output = oil_production(entries, facility, nominal, self.view.movement_window()[:2], self.view.turn_state["side_order"])
                    text += f" · {output} FP this Player Turn"
                except ValueError as error:
                    text += f" · {error}"
        else:
            text = "Place a reviewed oil-facility order-of-battle counter on the map to record the target."
        self.status.setText(text)
        self.flight.setVisible(operation == "oil")
        self.flight.setEnabled(bool(facility and self.facilities and DaylightOilFlight(self.view).available()))

    def fly(self):
        facility = self.facility.currentData()
        if facility and DaylightOilFlightDialog(self.view, facility, self).exec():
            self.refresh()

    def record(self):
        try:
            if self.operation.currentData() == "refine":
                if not self.confirmed.isChecked():
                    raise ValueError("Confirm the oil delivery and receiving fuel stockpile.")
                row = refine_oil(self.view, self.oilfield.currentData(), self.refinery.currentData(),
                                 amount=self.oil_amount.text(), nation=self.nation.currentData(), ruling=self.ruling.text())
                self.confirmed.setChecked(False)
                self.feedback.setText(f"Recorded {row['fuel_points']} FP at the refinery.")
                return
            row = record_strategic_strike(self.view, self.operation.currentData(), facility=self.facility.currentData(),
                                          targeted=self.targeted.text(), bomber_group=self.bombers.currentData(),
                                          weather=self.weather.currentText(), berlin_hits=self.hits.value(),
                                          reference=self.reference.text(), ruling=self.ruling.text(), confirmed=self.confirmed.isChecked())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.confirmed.setChecked(False)
        self.refresh()
        self.feedback.setText(f"Recorded {row['hits']} hits." if "hits" in row else "Recorded one Game Turn of repairs.")


class DaylightOilFlightDialog(QDialog):
    def __init__(self, view, facility, parent=None):
        super().__init__(parent)
        self.model, self.facility = DaylightOilFlight(view), facility
        unit, _ = oil_facilities(view)[facility]
        target = unit["hex_key"]
        side = phasing_side(view.turn_state)
        enemy = "axis" if side == "allied" else "allied"
        self.setWindowTitle(f"Daylight Oil Mission · {unit['name']}")
        self.resize(700, 480)
        form = QFormLayout(self)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(("Aircraft", "Range-limited factors", "Committed factors", "Enemy interceptor"))
        self.table.horizontalHeader().setStretchLastSection(True)
        self.ids = []
        interceptors = AirDefense(view, target).interceptors(enemy, include_ids=True, require_target_control=False)
        for uid in view.units:
            try:
                bomber, _, rating = self.model.rating(uid, target)
            except ValueError:
                continue
            index = len(self.ids)
            self.ids.append(uid)
            self.table.insertRow(index)
            for column, value in enumerate((bomber["name"], rating["ceiling"], "")):
                item = QTableWidgetItem(value)
                if column < 2:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(index, column, item)
            combo = QComboBox()
            combo.addItem("None", None)
            for fighter, name, *_ in interceptors:
                combo.addItem(name, fighter)
            self.table.setCellWidget(index, 3, combo)
        self.heavy, self.aa_drm, self.intercept_drm, self.return_drm = (QSpinBox() for _ in range(4))
        self.heavy.setRange(0, 99)
        for widget in (self.aa_drm, self.intercept_drm, self.return_drm):
            widget.setRange(-30, 30)
        self.weather = QComboBox()
        self.weather.addItems(("Good", "Poor", "Severe"))
        if recorded := recorded_flying_weather(view, target):
            self.weather.setCurrentText(recorded)
            self.weather.setEnabled(False)
        self.reference, self.ruling = QLineEdit(), QLineEdit()
        self.return_fire = QCheckBox("Allow eligible bombers to return fire")
        self.formation = QCheckBox("Resolve air-to-air formations")
        self.calculate_aa = QCheckBox("Calculate Heavy AA from reviewed sources")
        self.calculate_aa.toggled.connect(lambda checked: self.heavy.setEnabled(not checked))
        self.formation.toggled.connect(lambda enabled: self.table.setColumnHidden(3, enabled))
        self.confirm = QCheckBox("Confirm launch, interception and Heavy AA evidence")
        self.status = QLabel("" if self.ids else "No ready bombers can fly to this target.")
        self.status.setWordWrap(True)
        for label, field in (("Ready aircraft", self.table), ("Reviewed Heavy AA", self.heavy), ("AA modifier", self.aa_drm),
                             ("Interception modifier", self.intercept_drm), ("Return fire modifier", self.return_drm),
                             ("Target flying weather", self.weather), ("Mission reference", self.reference), ("Evidence", self.ruling)):
            form.addRow(label, field)
        for field in (self.return_fire, self.formation, self.calculate_aa, self.confirm, self.status):
            form.addRow(field)
        button = QPushButton("Resolve Daylight Mission")
        button.setEnabled(bool(self.ids))
        button.clicked.connect(self.record)
        form.addRow(button)

    def record(self):
        loads = {uid: amount for index, uid in enumerate(self.ids)
                 if (amount := self.table.item(index, 2).text().strip())}
        pairs = {uid: fighter for index, uid in enumerate(self.ids) if uid in loads
                 and (fighter := self.table.cellWidget(index, 3).currentData())}
        defense = {"interceptions": pairs, "aa": self.heavy.value(), "aa_drm": self.aa_drm.value(),
                   "intercept_drm": self.intercept_drm.value(), "return_drm": self.return_drm.value(),
                   "return_fire": self.return_fire.isChecked()}
        if self.calculate_aa.isChecked():
            defense["calculate_aa"] = True
        try:
            if self.formation.isChecked() and loads:
                from game.air_engagement_dialog import AirEngagementDialog

                view = self.model.view
                target = oil_facilities(view)[self.facility][0]["hex_key"]
                dialog = AirEngagementDialog(self.model, target, phasing_side(view.turn_state), loads, self)
                if not dialog.exec():
                    return
                defense.update(interceptions={}, formation=dialog.result_plan)
            row = self.model.record(self.facility, loads, reference=self.reference.text(), ruling=self.ruling.text(),
                                    confirmed=self.confirm.isChecked(), weather=self.weather.currentText(), defense=defense)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.parent().feedback.setText(f"{row['hits']} oil hits · {row['dispersed_factors']} dispersed factors recorded.")
        self.accept()
