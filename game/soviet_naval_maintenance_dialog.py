"""Review the Leningrad route and track individual Soviet gun-lining refits."""

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox

from game.soviet_naval_maintenance import SovietNavalMaintenance
from rules.soviet_naval_maintenance import FLEET_ROUTES, naval_wear_limit


class SovietNavalMaintenanceDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Soviet Naval Maintenance")
        form = QFormLayout(self)
        self.operation, self.fleet, self.ship = QComboBox(), QComboBox(), QComboBox()
        for value, label in (("access", "Review Leningrad access"), ("assign", "Assign a ship and prior use"),
                             ("start", "Start gun-lining refit"), ("finish", "Complete gun-lining refit")):
            self.operation.addItem(label, value)
        self.fleet.addItem("Northern Fleet · White Sea Canal", "northern")
        self.fleet.addItem("Black Sea Fleet · High-capacity rail", "black_sea")
        self.linked = QCheckBox("The fleet's route to Leningrad is open")
        self.arsenal = QComboBox()
        self.used = QSpinBox()
        self.evidence = QLineEdit()
        self.evidence.setPlaceholderText("Reviewed route, basing or port evidence")
        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow("Operation", self.operation)
        form.addRow("Fleet", self.fleet)
        form.addRow("Ship", self.ship)
        form.addRow(self.linked)
        form.addRow("Reviewed naval-gun (N) arsenal", self.arsenal)
        form.addRow("Prior restricted combat actions", self.used)
        form.addRow("Evidence", self.evidence)
        form.addRow(self.status)
        self.button = QPushButton("Record Naval Maintenance")
        self.button.clicked.connect(self.record)
        form.addRow(self.button)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.fleet.currentIndexChanged.connect(self.refresh)
        self.ship.currentIndexChanged.connect(self.ship_changed)
        self.linked.toggled.connect(self.show_arsenal)
        self.refresh()

    def show_arsenal(self, *_):
        self.layout().setRowVisible(self.arsenal, self.operation.currentData() == "access" and self.linked.isChecked())

    def refresh(self, *_):
        self.maintenance = SovietNavalMaintenance(self.view)
        operation, fleet = self.operation.currentData(), self.fleet.currentData()
        ledger = self.maintenance.ledger
        turn = self.view.turn_state["game_turn"]
        linked = ledger.linked(fleet, turn)
        self.layout().setRowVisible(self.ship, operation != "access")
        self.layout().setRowVisible(self.used, operation == "assign")
        self.layout().setRowVisible(self.linked, operation == "access")
        self.linked.setChecked(linked is True)
        self.arsenal.clear()
        self.arsenal.addItem("Review access for the Leningrad core", None)
        for uid, unit in self.maintenance.arsenals().items():
            self.arsenal.addItem(f"{unit['name']} · {self.view.mapped_hex_reference(unit['hex_key'])}", uid)
        if ledger.arsenal:
            self.arsenal.setCurrentIndex(max(0, self.arsenal.findData(ledger.arsenal["unit_id"])))
        self.arsenal.setEnabled(ledger.arsenal is None)
        self.show_arsenal()
        self.status.setText(f"{FLEET_ROUTES[fleet]} · {'awaiting review' if linked is None else 'open' if linked else 'cut'}")
        self.ship.clear()
        for uid, unit, code in self.maintenance.ships():
            state = ledger.ships.get(uid)
            if operation == "assign" and state is None:
                self.ship.addItem(f"{unit['name']} · {code}", (uid, code))
            elif state and state["fleet"] == fleet and operation in ("start", "finish"):
                if bool(state.get("refit")) != (operation == "finish"):
                    continue
                detail = (f"{ledger.refit_elapsed(state, turn)}/{state['refit']['duration']} linked Game Turns"
                          if state.get("refit") else f"{state['used']}/{state['limit']} restricted actions")
                self.ship.addItem(f"{unit['name']} · {detail}", (uid, code))
        self.button.setEnabled(operation == "access" or self.ship.count() > 0)

    def ship_changed(self, *_):
        selection = self.ship.currentData()
        self.used.setMaximum(naval_wear_limit(selection[1]) if selection else 0)

    def record(self):
        selection = self.ship.currentData()
        try:
            self.maintenance.record(self.operation.currentData(), self.fleet.currentData(),
                                    uid=selection[0] if selection else None, used=self.used.value(),
                                    linked=self.linked.isChecked(), ruling=self.evidence.text(),
                                    arsenal_id=self.arsenal.currentData())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.refresh()
        self.evidence.clear()
