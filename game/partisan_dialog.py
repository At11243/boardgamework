"""Player review of Soviet partisan recruitment and installation raids."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSpinBox

from game.air_supply import AirSupply
from game.partisan_allocation import active_bands, allocate_partisan_losses, pending_partisan_losses
from game.partisan_operations import partisan_pool, raid_partisan, recruit_partisan


RAID_LABELS = {"rail": "Railway", "airbase": "Airbase", "st": "Supply terminal", "qm": "Quartermaster",
               "port": "Port shipping", "hq": "Army HQ"}


class PartisanDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Soviet Partisan Operations")
        form = QFormLayout(self)
        self.operation = QComboBox()
        self.operation.addItem("Recruit a band", "recruit")
        for key, label in RAID_LABELS.items():
            self.operation.addItem(f"Raid {label.lower()}", key)
        self.operation.addItem("Allocate pending port or HQ losses", "allocate")
        self.band = QComboBox()
        self.pending = QComboBox()
        self.limit = QSpinBox()
        self.limit.setRange(1, 38)
        self.reference, self.destination, self.evidence = QLineEdit(), QLineEdit(), QLineEdit()
        self.exception = QCheckBox("Reviewed friendly-territory exception")
        self.slave_labour = QCheckBox("Use the current Axis slave-labour allowance")
        self.confirmed = QCheckBox("Confirm the allowance or raid evidence")
        self.affected = QListWidget()
        self.affected.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.affected.setMaximumHeight(130)
        self.result = QLabel()
        self.result.setWordWrap(True)
        form.addRow("Operation", self.operation)
        form.addRow("Band draw", self.band)
        form.addRow("Pending raid result", self.pending)
        form.addRow("OB or chart allowance reference", self.reference)
        form.addRow("Total bands allowed by this entry", self.limit)
        form.addRow(self.exception)
        form.addRow(self.slave_labour)
        form.addRow("Target hex reference", self.destination)
        form.addRow("Reviewed supplied Axis units", self.affected)
        form.addRow("Evidence", self.evidence)
        form.addRow(self.confirmed)
        button = QPushButton("Record Partisan Operation")
        form.addRow(button)
        form.addRow(self.result)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.pending.currentIndexChanged.connect(self.refresh_allocation)
        button.clicked.connect(self.record)
        self.refresh()

    def refresh(self, *_):
        operation = self.operation.currentData()
        recruiting = operation == "recruit"
        for widget in (self.band, self.reference, self.limit, self.exception, self.slave_labour):
            self.layout().setRowVisible(widget, recruiting)
        self.layout().setRowVisible(self.destination, operation not in ("recruit", "allocate"))
        self.layout().setRowVisible(self.pending, operation == "allocate")
        self.layout().setRowVisible(self.affected, operation in ("st", "qm", "hq"))
        self.layout().labelForField(self.affected).setText("Reviewed supplied Axis units")
        self.band.clear()
        self.affected.clear()
        self.pending.clear()
        definitions = self.view.load_unit_definitions_lookup()
        if recruiting:
            self.band.addItem("Random draw from available bands", None)
            for key in partisan_pool(self.view, definitions):
                self.band.addItem(f"Named OB band · {definitions[key]['designation']} · {definitions[key]['unit_type']}", key)
        elif operation in ("st", "qm", "hq"):
            for uid, unit in self.view.units.items():
                definition = definitions.get(unit["type_id"], {})
                if (unit["hex_key"] is not None and definition.get("review_status") == "Verified"
                        and definition.get("counter_category") == "Ground unit"
                        and self.view.campaign_unit_side(definition) == "axis"):
                    item = QListWidgetItem(f"{unit['name']} · {self.view.mapped_hex_reference(unit['hex_key'])}")
                    item.setData(Qt.ItemDataRole.UserRole, uid)
                    self.affected.addItem(item)
        elif operation == "allocate":
            for source, raid in pending_partisan_losses(self.view).items():
                label = "shipping hits" if raid["outcome"] == "shipping_hits" else "defecting bands"
                self.pending.addItem(f"{self.view.mapped_hex_reference(tuple(raid['site']))} · {raid['quantity']} {label}", source)
            self.refresh_allocation()
        self.confirmed.setChecked(False)

    def refresh_allocation(self, *_):
        if self.operation.currentData() != "allocate":
            return
        self.affected.clear()
        raid = pending_partisan_losses(self.view).get(self.pending.currentData(), {})
        defecting = raid.get("outcome") == "defection"
        self.layout().setRowVisible(self.affected, defecting)
        self.layout().labelForField(self.affected).setText("Implicated Soviet bands" if defecting else "Reviewed supplied Axis units")
        if defecting:
            for uid, unit in active_bands(self.view).items():
                item = QListWidgetItem(f"{unit['name']} · {self.view.mapped_hex_reference(unit['hex_key'])}")
                item.setData(Qt.ItemDataRole.UserRole, uid)
                self.affected.addItem(item)

    def record(self):
        operation = self.operation.currentData()
        review = {"confirmed": self.confirmed.isChecked(), "ruling": self.evidence.text()}
        try:
            if operation == "recruit":
                recruit_partisan(self.view, reference=self.reference.text(), limit=self.limit.value(), type_id=self.band.currentData(),
                                 friendly_exception=self.exception.isChecked(), slave_labour=self.slave_labour.isChecked(), **review)
                message = "Partisan band recruited."
            elif operation == "allocate":
                bands = [item.data(Qt.ItemDataRole.UserRole) for item in self.affected.selectedItems()]
                row = allocate_partisan_losses(self.view, self.pending.currentData(), bands=bands, **review)
                message = f"Losses applied to {len(row['counter_changes'])} counter(s)."
                if row["remaining"] != "0":
                    message += f" {row['remaining']} could not be assigned to available counters."
            else:
                destination = AirSupply(self.view).resolve_drop_reference(self.destination.text())
                affected = [item.data(Qt.ItemDataRole.UserRole) for item in self.affected.selectedItems()]
                row = raid_partisan(self.view, operation, destination, affected_ids=affected, **review)
                dice = ", ".join(str(roll["value"]) for roll in row["rolls"])
                message = f"D10 {dice} · {row['outcome'].replace('_', ' ')}."
                if row["quantity"] is not None:
                    message += f" Recorded {row['quantity']} for allocation."
        except ValueError as error:
            self.result.setText(str(error))
            return
        self.refresh()
        self.result.setText(message)
