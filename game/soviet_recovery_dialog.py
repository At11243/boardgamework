"""Campaign controls for Soviet weather milestones, famine and liberation manpower."""

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox

from game.soviet_recovery import record_manpower, record_recovery, soviet_recovery_state
from rules.soviet_recovery import MANPOWER_CREDITS


OPERATIONS = {
    "first_snow": ("First Moscow snow", "Select a representative snow hex within 15 hexes of Moscow."),
    "second_snow": ("Second Moscow snow", "Select a representative Moscow snow hex and complete this turn's initiative review."),
    "spring_clear": ("First post-winter Kharkov clearing", "Select a representative clear hex within 15 hexes of Kharkov after the first winter."),
    "winter_restore": ("Restore winter CEV", "Review prevalent Moscow snow, Axis control of Rostov and Voronezh, Order No. 227, and July I 1941 HQs."),
    "food_control": ("Review Volga food-area control", "Review whether the Soviets have lost the food-production area west of the Volga."),
    "food_import": ("Record food imports", "Enter food received in this Game Turn. The threshold is 50 NSP of GCPs per Game Turn."),
    "manpower": ("Post Infantry SRPs", "Select a liberated hex or a verified Soviet partisan band. Confirm 1941 borders or KZ/EZ map evidence as applicable."),
}


class SovietRecoveryDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Soviet Recovery and Manpower")
        form = QFormLayout(self)
        self.operation = QComboBox()
        for key, (label, _) in OPERATIONS.items():
            self.operation.addItem(label, key)
        self.prompt, self.state, self.result = QLabel(), QLabel(), QLabel()
        for label in (self.prompt, self.state, self.result):
            label.setWordWrap(True)
        self.hqs, self.acev, self.nem = QSpinBox(), QSpinBox(), QSpinBox()
        for box in (self.acev, self.nem):
            box.setRange(-10, 10)
        self.nem.setValue(-1)
        self.control, self.kind = QComboBox(), QComboBox()
        self.control.addItem("Soviets have lost the food area", True)
        self.control.addItem("Soviets hold the food area", False)
        for kind in (*MANPOWER_CREDITS, "KZ or EZ"):
            self.kind.addItem(kind)
        self.receipt, self.nsp, self.ruling = QLineEdit(), QLineEdit(), QLineEdit()
        self.service, self.theatre = QLineEdit("Red Army"), QLineEdit("Barbarossa")
        self.confirmed = QCheckBox("Confirm the reviewed conditions")
        form.addRow("Operation", self.operation)
        form.addRow(self.prompt)
        form.addRow("Printed Soviet ACEV", self.acev)
        form.addRow("Printed Soviet NEM", self.nem)
        form.addRow(self.state)
        form.addRow("Army Group HQs in play in July I 1941", self.hqs)
        form.addRow("Food-area control", self.control)
        form.addRow("Unique shipment reference", self.receipt)
        form.addRow("NSP loads of GCPs", self.nsp)
        form.addRow("Settlement or band", self.kind)
        form.addRow("Receiving service", self.service)
        form.addRow("Receiving theatre", self.theatre)
        form.addRow("Campaign evidence", self.ruling)
        form.addRow(self.confirmed)
        self.record_button = QPushButton("Record Campaign Review")
        form.addRow(self.record_button)
        form.addRow(self.result)
        self.record_button.clicked.connect(self.record)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.acev.valueChanged.connect(self.refresh_status)
        self.nem.valueChanged.connect(self.refresh_status)
        self.refresh()

    def refresh_status(self, *_):
        ledger = soviet_recovery_state(self.view)
        turn = self.view.turn_state["game_turn"]
        food = ledger.food_effects(turn)
        guided = self.view.campaign_metadata.get("opening_setup", {}).get("stage") == "complete"
        base = ledger.baseline_cev(turn, guided)
        received = sum(ledger.imports.get(turn, {}).values())
        self.state.setText(f"Weather CEV ×{base} · Food CEV ×{food.cev_factor}\n"
                           f"Effective ACEV {food.acev(self.acev.value()):+d} · Effective NEM {food.nem(self.nem.value()):+d}\n"
                           f"Food received this turn {received} NSP · Shortfall turns {food.deficient} · Relief turns {food.relief}\n"
                           f"Food-area holding streak {food.control_turns} turns · Cumulative PP deductions {food.pp_debits}")

    def refresh(self, *_):
        operation = self.operation.currentData()
        self.prompt.setText(OPERATIONS[operation][1])
        for key, widgets in {"winter_restore": (self.hqs,), "food_control": (self.control,),
                             "food_import": (self.receipt, self.nsp),
                             "manpower": (self.kind, self.service, self.theatre)}.items():
            for widget in widgets:
                self.layout().setRowVisible(widget, operation == key)
        self.confirmed.setChecked(False)
        self.result.clear()
        self.refresh_status()

    def record(self):
        operation = self.operation.currentData()
        review = {"confirmed": self.confirmed.isChecked(), "ruling": self.ruling.text()}
        try:
            if operation == "manpower":
                row = record_manpower(self.view, self.kind.currentText(), service=self.service.text(),
                                      theatre=self.theatre.text(), **review)
                result = f"Posted {row['credit']} Infantry SRP."
                if "roll" in row:
                    result += f" KZ/EZ D10 rolled {row['roll']['value']}."
            else:
                record_recovery(self.view, operation, enemy_held=self.control.currentData(), receipt=self.receipt.text(),
                                nsp=self.nsp.text(), july_hqs=self.hqs.value(), **review)
                result = "Soviet recovery review recorded."
        except ValueError as error:
            self.result.setText(str(error))
            return
        self.refresh()
        self.result.setText(result)
