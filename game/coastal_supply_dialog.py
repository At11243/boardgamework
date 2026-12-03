"""Review coastal battery expenditure and resupply during Initial Administration."""
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton

from game.coastal_supply import CoastalSupply
from rules.coastal_defence import COASTAL_SUPPLY_OPERATIONS, coastal_supply_transition


class CoastalSupplyDialog(QDialog):
    def __init__(self, view, uid, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Coastal Battery Supply")
        self.model, self.uid = CoastalSupply(view), uid
        state = self.model.ledger().state(uid)
        status, start = state
        form = QFormLayout(self)
        form.addRow("Ammunition", QLabel(status))
        if start is not None:
            form.addRow("Route resupply", QLabel(f"Partial on game turn {start + 1}, full on game turn {start + 2}"))
        self.operation, self.stock = QComboBox(), QComboBox()
        self.stock.addItems(self.model.available_nations(uid))
        for operation, label in COASTAL_SUPPLY_OPERATIONS.items():
            if operation == "gsp" and not self.stock.count():
                continue
            try:
                coastal_supply_transition(state, operation, view.turn_state["game_turn"])
            except ValueError:
                continue
            self.operation.addItem(label, operation)
        self.ruling = QLineEdit()
        self.ruling.setPlaceholderText("Confirm isolation and use, an OB exception, or the supply source")
        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow("Operation", self.operation)
        form.addRow("GSP stockpile at this hex", self.stock)
        form.addRow("Reviewed evidence", self.ruling)
        form.addRow(self.status)
        apply = QPushButton("Record")
        apply.setEnabled(self.operation.count() > 0)
        apply.clicked.connect(self.commit)
        form.addRow(apply)
        self.operation.currentIndexChanged.connect(self.update_evidence)
        self.update_evidence()

    def update_evidence(self, *_):
        operation = self.operation.currentData()
        self.layout().setRowVisible(self.stock, operation == "gsp")
        if operation in ("begin", "partial", "full"):
            prompt = "Confirm an MSR to an LOC, or a LOS, and any elapsed turn of continuous access"
        elif operation == "interrupt":
            prompt = "Describe when or where the supply route was broken"
        else:
            prompt = "Confirm isolation and expenditure, an OB exception, or the GSP transfer"
        self.ruling.setPlaceholderText(prompt)

    def commit(self):
        try:
            self.model.record(self.uid, self.operation.currentData(), ruling=self.ruling.text(), nation=self.stock.currentText())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
