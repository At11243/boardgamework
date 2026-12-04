"""Select one ready aircraft and a friendly owned airbase for a basic transfer."""
from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QVBoxLayout

from game.air_transfer import AirTransfer


class AirTransferDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.transfer = AirTransfer(view)
        self.setWindowTitle("Transfer Aircraft")
        layout = QVBoxLayout(self)
        form = self.form = QFormLayout()
        self.aircraft = QComboBox()
        for uid, unit in view.units.items():
            if unit["hex_key"] == view.selected_hex_key and (unit.get("air_base") or {}).get("kind") == "airbase":
                self.aircraft.addItem(unit["name"], uid)
        form.addRow("Aircraft", self.aircraft)
        self.glider = QComboBox()
        form.addRow("Glider to tow", self.glider)
        self.destination = QComboBox()
        form.addRow("Destination", self.destination)
        self.ruling = QLineEdit()
        form.addRow("Reviewed operating and route conditions", self.ruling)
        layout.addLayout(form)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        self.fly_button = buttons.button(QDialogButtonBox.StandardButton.Apply)
        self.fly_button.setText("Fly Transfer")
        self.fly_button.clicked.connect(self.fly)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.aircraft.currentIndexChanged.connect(self.load_gliders)
        self.glider.currentIndexChanged.connect(self.load_destinations)
        self.load_gliders()

    def load_gliders(self):
        self.glider.blockSignals(True)
        self.glider.clear()
        self.glider.addItem("None", None)
        for unit in self.transfer.gliders(self.aircraft.currentData()):
            self.glider.addItem(unit["name"], unit["unit_id"])
        self.glider.blockSignals(False)
        self.form.setRowVisible(self.glider, self.glider.count() > 1)
        self.load_destinations()

    def load_destinations(self):
        self.destination.clear()
        try:
            choices = self.transfer.destinations(self.aircraft.currentData(), self.glider.currentData())
        except ValueError as error:
            self.feedback.setText(str(error))
        else:
            for key, (base, distance) in sorted(choices.items(), key=lambda item: (item[1][1], item[1][0]["name"])):
                reference = self.transfer.view.mapped_hex_reference(key)
                self.destination.addItem(f"{base['name']} · {reference} · {distance} hexes", key)
            self.feedback.setText("" if choices else "No known friendly owned airbases are within transfer range.")
        self.fly_button.setEnabled(bool(self.destination.count()))

    def fly(self):
        try:
            self.transfer.fly(self.aircraft.currentData(), self.destination.currentData(), ruling=self.ruling.text(),
                              glider_id=self.glider.currentData())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()
