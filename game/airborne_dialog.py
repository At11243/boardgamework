"""Plan a parachute assault or fly from the selected departure hex."""
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox

from game.air_supply import AirSupply
from game.airborne import Airborne, reviewed_parachute_unit
from rules.airborne import AIRBORNE_PLANNING
from rules.air_transport import transport_ratings


class AirborneDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Airborne Landing")
        self.model = Airborne(view)
        self.planning = view.movement_window()[2] in AIRBORNE_PLANNING
        form = QFormLayout(self)
        self.cargo, self.aircraft = QComboBox(), QComboBox()
        self.target, self.ruling = QLineEdit(), QLineEdit()
        self.target.setPlaceholderText("Printed reference with region, e.g. FB-PG:0526")
        self.modifier = QSpinBox()
        self.modifier.setRange(-40, 40)
        for uid, unit in view.units.items():
            if unit["hex_key"] is None or unit["hex_key"] != view.selected_hex_key:
                continue
            try:
                reviewed_parachute_unit(view, uid)
            except ValueError:
                pass
            else:
                self.cargo.addItem(unit["name"], uid)
            if not self.planning:
                try:
                    _, _, definition, face = self.model.ready_aircraft(uid)
                    transport_ratings(definition, face)
                except ValueError:
                    continue
                self.aircraft.addItem(unit["name"], uid)
        form.addRow("Airborne unit at selected hex", self.cargo)
        if not self.planning:
            form.addRow("Transport at selected hex", self.aircraft)
            form.addRow("Reviewed disruption DRM", self.modifier)
        form.addRow("Drop zone", self.target)
        form.addRow("Planning evidence" if self.planning else "Conditions and resolved air defenses", self.ruling)
        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)
        button = QPushButton("Record Next Turn's Plan" if self.planning else "Fly Parachute Landing")
        button.clicked.connect(self.commit)
        button.setEnabled(bool(self.cargo.count() and (self.planning or self.aircraft.count())))
        form.addRow(button)
        if not self.cargo.count():
            self.status.setText("Select the ground counter's departure hex before opening this dialog.")

    def commit(self):
        try:
            target = AirSupply(self.model.view).resolve_drop_reference(self.target.text())
            uid = self.cargo.currentData()
            if self.planning:
                self.model.plan(uid, target, ruling=self.ruling.text())
            else:
                self.model.fly_drop([self.aircraft.currentData()], uid, target,
                                    modifier=self.modifier.value(), ruling=self.ruling.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
