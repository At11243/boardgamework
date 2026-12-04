"""Ship selection and flight operations for the current hex."""
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton

from game.air_supply import AirSupply
from game.carrier_air import CarrierAir


class CarrierAirDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Carrier Air Operations")
        self.view, self.model = view, CarrierAir(view)
        self.ship, self.operation, self.aircraft, self.shore = (QComboBox() for _ in range(4))
        self.partner = QComboBox()
        self.transport = QCheckBox("Carry one land-based fighter as cargo")
        self.target, self.ruling, self.status = QLineEdit(), QLineEdit(), QLabel()
        self.target.setPlaceholderText("Printed hex reference for a reviewed strike")
        self.status.setWordWrap(True)
        self.ships = dict(self.model.ships(view.selected_hex_key))
        for uid, (ship, _, group, face) in self.ships.items():
            station = "in port" if group["port"] else group["zone"]
            self.ship.addItem(f"{ship['name']} · {station} · printed capacity {face.get('capacity_code') or 'unknown'}", uid)
        for label, operation in (("Embark or rejoin from shore", "board"), ("Fly ashore from port", "fly_off"),
                                 ("Review deck readiness", "review"), ("Launch CAP", "cap"),
                                 ("Record a reviewed carrier strike", "strike"),
                                 ("Recover a naval strike for turnaround", "turnaround")):
            self.operation.addItem(label, operation)
        form = QFormLayout(self)
        form.addRow("Ship", self.ship)
        form.addRow("Operation", self.operation)
        form.addRow(self.transport)
        form.addRow("Paired quarter-capacity carrier", self.partner)
        form.addRow("Aircraft", self.aircraft)
        form.addRow("Shore airbase", self.shore)
        form.addRow("Strike destination", self.target)
        form.addRow("Aircraft, deck and flight evidence", self.ruling)
        form.addRow(self.status)
        self.button = QPushButton("Record Deck Operation")
        self.button.clicked.connect(self.apply)
        form.addRow(self.button)
        self.ship.currentIndexChanged.connect(self.refresh)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.transport.toggled.connect(self.refresh)
        self.refresh()

    def refresh(self, *_):
        ship, operation = self.ship.currentData(), self.operation.currentData()
        self.layout().setRowVisible(self.transport, operation == "board")
        self.layout().setRowVisible(self.target, operation == "strike")
        self.layout().setRowVisible(self.shore, operation == "fly_off")
        self.aircraft.clear()
        self.shore.clear()
        self.partner.clear()
        self.partner.addItem("No paired carrier", None)
        if ship and operation == "board" and not self.transport.isChecked():
            for uid, info in self.model.partners(ship).items():
                self.partner.addItem(info[0]["name"], uid)
        self.layout().setRowVisible(self.partner, self.partner.count() > 1)
        if ship:
            if operation == "board":
                ids = self.model.shore_candidates(ship, transport=self.transport.isChecked())
            else:
                ids = self.model.occupants(ship)
            for uid in ids:
                unit = self.view.units[uid]
                home = unit.get("hex_key")
                label = f"{unit['name']} · {self.view.mapped_hex_reference(home)}" if home else unit["name"]
                self.aircraft.addItem(label, uid)
            if operation == "fly_off":
                side = self.model.groups.group_side(self.ships[ship][1])
                for site in self.model.available_sites(ship, side):
                    self.shore.addItem(self.view.mapped_hex_reference(site), site)
        self.button.setEnabled(bool(ship and self.aircraft.count()))

    def apply(self):
        operation = self.operation.currentData()
        mission = operation if operation in ("cap", "strike") else None
        try:
            target = AirSupply(self.view).resolve_drop_reference(self.target.text()) if mission == "strike" else None
            self.model.record(self.ship.currentData(), self.aircraft.currentData(), "launch" if mission else operation,
                              ruling=self.ruling.text(), shore=self.shore.currentData(), mission=mission,
                              target=target, transport=operation == "board" and self.transport.isChecked(),
                              partner=self.partner.currentData())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
