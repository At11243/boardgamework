"""Plan a parachute assault or fly from the selected departure hex."""
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox

from game.air_supply import AirSupply
from game.airborne import Airborne, crash_cargo_eligible, reviewed_airborne_face, reviewed_parachute_unit
from game.airborne_plans_dialog import AirbornePlansDialog
from rules.airborne import AIRBORNE_PLANNING, AIRBORNE_WINDOW
from rules.air_transport import transport_ratings


class AirborneDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Airborne Landing")
        self.model = Airborne(view)
        self.planning = view.movement_window()[2] in AIRBORNE_PLANNING
        form = QFormLayout(self)
        self.cargo, self.aircraft = QComboBox(), QComboBox()
        self.glider = QComboBox()
        normal_window = view.movement_window()[2] == AIRBORNE_WINDOW
        if normal_window:
            self.glider.addItem("Parachute landing", None)
        self.glider.addItem("Crash landing on newly seized airbase", "crash")
        self.tug_lost = QCheckBox("Tug eliminated during reviewed air combat")
        self.tug_lost.setEnabled(False)
        self.gsp = QSpinBox()
        self.gsp.setRange(0, 100)
        self.gsp_nation = QComboBox()
        for resource, nation, _ in AirSupply(view).stock_choices(view.selected_hex_key):
            if resource == "gsp":
                self.gsp_nation.addItem(nation, nation)
        definitions = view.load_unit_definitions_lookup()
        self.target, self.ruling = QLineEdit(), QLineEdit()
        self.target.setPlaceholderText("Printed reference with region, e.g. FB-PG:0526")
        self.modifier = QSpinBox()
        self.modifier.setRange(-40, 40)
        for uid, unit in view.units.items():
            if unit["hex_key"] is None or unit["hex_key"] != view.selected_hex_key:
                continue
            try:
                _, ground = reviewed_parachute_unit(view, uid, glider=True)
            except ValueError:
                if not self.planning and crash_cargo_eligible(view, unit, definitions.get(unit["type_id"], {})):
                    self.cargo.addItem(unit["name"], uid)
            else:
                if reviewed_airborne_face(ground, view.effective_unit_face(unit), glider=True) != "XX":
                    self.cargo.addItem(unit["name"], uid)
            if not self.planning:
                definition = definitions.get(unit["type_id"], {})
                face = view.effective_unit_face(unit)
                code = (definition.get("aircraft", {}).get(face, {}).get("aircraft_type_code") or "").strip().upper()
                try:
                    _, _, definition, face = self.model.ready_aircraft(uid, towed=code == "G", crash=not normal_window)
                    if code == "T":
                        transport_ratings(definition, face)
                except ValueError:
                    continue
                if normal_window and code == "G" and view.movement_window()[0] >= unit.get("glider_recovery_turn", 0):
                    self.glider.addItem(unit["name"], uid)
                elif code in ("T", "HB"):
                    self.aircraft.addItem(unit["name"], uid)
        form.addRow("Airborne unit at selected hex", self.cargo)
        if not self.planning:
            form.addRow("Transport or tug at selected hex", self.aircraft)
            form.addRow("Delivery method", self.glider)
            form.addRow("Reviewed disruption DRM before glider bonus", self.modifier)
            form.addRow(self.tug_lost)
            form.addRow("Optional GSPs carried by Type T tug", self.gsp)
            form.addRow("GSP stockpile nation", self.gsp_nation)
            self.glider.currentIndexChanged.connect(self.choose_delivery)
            self.choose_delivery()
        form.addRow("Drop zone", self.target)
        form.addRow("Planning evidence" if self.planning else "Conditions and resolved air defenses", self.ruling)
        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)
        button = QPushButton("Record Next Turn's Plan" if self.planning else "Fly Airborne Landing")
        button.clicked.connect(self.commit)
        button.setEnabled(bool(self.cargo.count() and (self.planning or self.aircraft.count())))
        form.addRow(button)
        cancel = QPushButton("Cancel Selected Unit's Drop Plan")
        cancel.clicked.connect(self.cancel_plan)
        cancel.setEnabled(bool(self.cargo.count()))
        form.addRow(cancel)
        alternatives = QPushButton("Divisional and Reinforcement Plans…")
        alternatives.clicked.connect(self.open_plans)
        form.addRow(alternatives)
        if not self.cargo.count():
            self.status.setText("Select the ground counter's departure hex before opening this dialog.")

    def open_plans(self):
        if AirbornePlansDialog(self.model.view, self).exec():
            self.accept()

    def commit(self):
        try:
            target = AirSupply(self.model.view).resolve_drop_reference(self.target.text())
            uid = self.cargo.currentData()
            if self.planning:
                self.model.plan(uid, target, ruling=self.ruling.text())
            elif self.glider.currentData() == "crash":
                self.model.fly_crash(self.aircraft.currentData(), uid, target, ruling=self.ruling.text())
            else:
                self.model.fly_drop([self.aircraft.currentData()], uid, target,
                                    modifier=self.modifier.value(), ruling=self.ruling.text(),
                                    glider_id=self.glider.currentData(), tug_lost=self.tug_lost.isChecked(),
                                    gsp_amount=self.gsp.value(), gsp_nation=self.gsp_nation.currentData())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()

    def choose_delivery(self):
        available = self.glider.currentData() not in (None, "crash")
        self.tug_lost.setEnabled(available)
        self.gsp.setEnabled(available and self.gsp_nation.count() > 0)
        self.gsp_nation.setEnabled(available)
        if not available:
            self.tug_lost.setChecked(False)
            self.gsp.setValue(0)

    def cancel_plan(self):
        try:
            self.model.cancel_plan(self.cargo.currentData(), ruling=self.ruling.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
