"""Campaign reviews for captured Soviet rail and lost Norway submarines."""

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox

from game.norway_ssf import norway_ssf_candidates, pending_norway_ssfs, record_norway_ssf_loss
from game.rail_work import RailWork


class SovietYardCaptureDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Captured Soviet Rail Capacity")
        self.rail = RailWork(view)
        form = QFormLayout(self)
        self.isolation, self.capture = QSpinBox(), QSpinBox()
        gt = view.turn_state["game_turn"]
        for field, value in ((self.isolation, gt - 1), (self.capture, gt)):
            field.setRange(1, gt)
            field.setValue(value)
        self.confirmed = QCheckBox("Confirm continuous isolation with no rail LOC through capture")
        self.evidence = QLineEdit()
        self.status = QLabel()
        self.status.setWordWrap(True)
        selected = view.mapped_hex_reference(view.selected_hex_key) if view.selected_hex_key else "No hex selected"
        form.addRow("Selected hex", QLabel(selected))
        form.addRow("Full Game Turn isolated", self.isolation)
        form.addRow("Capture Game Turn", self.capture)
        form.addRow(self.confirmed)
        form.addRow("Capture and isolation evidence", self.evidence)
        form.addRow("Rule", QLabel("R16a 17.C.4.e.xvi and 17.C.10.d.viii"))
        form.addRow(self.status)
        button = QPushButton("Transfer 1½ SP of Broad-Gauge Capacity")
        button.clicked.connect(self.record)
        form.addRow(button)

    def record(self):
        try:
            if not self.confirmed.isChecked():
                raise ValueError("Confirm the yard's full Game Turn of isolation and lack of a rail LOC.")
            self.rail.record_soviet_yard_capture(isolated_turn=self.isolation.value(), capture_turn=self.capture.value(),
                                                ruling=self.evidence.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()


class NorwaySSFLossDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Norway SSF Loss and Return")
        form = QFormLayout(self)
        self.ship = QComboBox()
        for uid, unit, _, _ in norway_ssf_candidates(view):
            location = unit.get("off_map_location") or {}
            label = location.get("name") or view.mapped_hex_reference(unit["hex_key"])
            self.ship.addItem(f"{unit['name']} · {label}", uid)
        if view.selected_unit_id:
            match = self.ship.findData(view.selected_unit_id)
            if match >= 0:
                self.ship.setCurrentIndex(match)
        self.confirmed = QCheckBox("Confirm the flotilla was allocated to Norway and has been lost")
        self.evidence = QLineEdit()
        self.status = QLabel()
        self.status.setWordWrap(True)
        pending = pending_norway_ssfs(view)
        if pending:
            arrivals = QLabel("\n".join(f"{row['replacement']['name']} · Game Turn {row['due']}"
                                       for row in sorted(pending.values(), key=lambda row: row["due"])))
            form.addRow("Scheduled returns", arrivals)
        form.addRow("Lost flotilla", self.ship)
        form.addRow(self.confirmed)
        form.addRow("Order of battle and loss evidence", self.evidence)
        form.addRow(QLabel("Free full-strength return to the Norway Holding Box after four Game Turns."))
        form.addRow(self.status)
        button = QPushButton("Record Confirmed Loss")
        button.setEnabled(self.ship.count() > 0)
        button.clicked.connect(self.record)
        form.addRow(button)

    def record(self):
        try:
            due = record_norway_ssf_loss(self.view, self.ship.currentData(), confirmed=self.confirmed.isChecked(),
                                        evidence=self.evidence.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.view.window().statusBar().showMessage(f"Norway SSF return scheduled for Game Turn {due}.")
        self.accept()
