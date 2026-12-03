"""Initial Phase theatre ARP posting, receipts and aircraft rebuilding."""
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox

from game.air_replacements import AirReplacements
from rules.foundations import format_fraction
from rules.sides import nationality_key
from rules.turn_sequence import phasing_side


class AirReplacementsDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Air Replacements")
        self.model = AirReplacements(view)
        form = QFormLayout(self)
        self.operation, self.side, self.loss, self.disposition, self.face = (QComboBox() for _ in range(5))
        self.nation, self.service, self.theatre, self.aircraft_model, self.amount, self.ruling = (QLineEdit() for _ in range(6))
        self.standard_t = QCheckBox("Confirm Code T is standard for this model")
        self.specialist = QCheckBox("Order of Appearance specialist ARPs")
        self.due_turn = QSpinBox()
        self.due_turn.setRange(view.turn_state["game_turn"], 9999)
        self.due_side = QComboBox()
        for index, side in enumerate(view.turn_state["side_order"]):
            self.due_side.addItem(side.title(), index)
        self.source_ref = QLineEdit()
        for label, value in (("Post aircraft loss", "post"), ("Record confirmed ARP receipt", "receipt"),
                             ("Schedule Order of Appearance receipt", "schedule"), ("Record Wing Allowance", "allowance"),
                             ("Rebuild aircraft at this base", "rebuild")):
            self.operation.addItem(label, value)
        for side in ("axis", "allied"):
            self.side.addItem(side.title(), side)
        self.side.setCurrentIndex(self.side.findData(phasing_side(view.turn_state)))
        self.disposition.addItems(("EFT", "EHT"))
        for name, value in (("Front", "front"), ("Back", "back")):
            self.face.addItem(name, value)
        for name, field in (("Operation", self.operation), ("Side", self.side), ("Aircraft loss", self.loss),
                            ("Nation", self.nation), ("Air service", self.service), ("Theatre", self.theatre),
                            ("Aircraft model", self.aircraft_model), ("Territory disposition", self.disposition),
                            ("Amount", self.amount), ("Rebuilt face", self.face), ("Evidence", self.ruling),
                            ("Arrival game turn", self.due_turn), ("Arrival Player Turn", self.due_side),
                            ("Order of Appearance page and entry", self.source_ref)):
            form.addRow(name, field)
        form.addRow(self.standard_t)
        form.addRow(self.specialist)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        form.addRow(self.feedback)
        commit = QPushButton("Record Air Replacement")
        commit.clicked.connect(self.commit)
        form.addRow(commit)
        self.side.currentIndexChanged.connect(self.refresh)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.loss.currentIndexChanged.connect(self.choose_loss)
        self.refresh()

    def refresh(self, *_):
        operation, side = self.operation.currentData(), self.side.currentData()
        balances, posted, restored, specialist, _ = self.model.ledger()
        self.loss.clear()
        self.choices = dict(self.model.casualties(side))
        for key, loss in self.choices.items():
            if operation == "post" and key not in posted:
                self.loss.addItem(f"{loss['before']['name']} · {loss['steps']} lost steps", key)
            if operation == "rebuild" and key in posted and restored.get(key, 0) < posted[key]["steps"]:
                review = posted[key]
                scope = tuple(review[field] for field in ("side", "nation", "service", "theatre", "model"))
                ordinary = format_fraction(balances.get(scope, 0))
                special = format_fraction(specialist.get(scope, 0))
                self.loss.addItem(f"{loss['before']['name']} · {scope[3]} · {ordinary} ordinary / {special} specialist ARP", key)
        form = self.layout()
        receipt = operation in ("receipt", "schedule")
        admin = receipt or operation == "allowance"
        for field, visible in ((self.loss, not admin), (self.nation, admin),
                               (self.service, admin), (self.theatre, operation != "rebuild"),
                               (self.aircraft_model, receipt or operation == "post"),
                               (self.disposition, operation == "post"), (self.amount, admin),
                               (self.face, operation == "rebuild"), (self.standard_t, operation == "rebuild"),
                               (self.specialist, receipt), (self.due_turn, operation == "schedule"),
                               (self.due_side, operation == "schedule"), (self.source_ref, operation == "schedule")):
            form.setRowVisible(field, visible)
        form.labelForField(self.amount).setText("Wing Allowance" if operation == "allowance" else "ARP amount")
        self.specialist.setChecked(operation == "schedule")
        self.choose_loss()

    def choose_loss(self, *_):
        key = self.loss.currentData()
        if key is not None and (loss := self.choices.get(tuple(key))):
            self.aircraft_model.setText(loss["model"])
            self.disposition.setCurrentText(loss["disposition"] or "EFT")
            self.disposition.setEnabled(loss["disposition"] is None)

    def commit(self):
        operation = self.operation.currentData()
        side, key = self.side.currentData(), self.loss.currentData()
        ruling = self.ruling.text()
        try:
            if operation in ("receipt", "schedule"):
                due = [self.due_turn.value(), self.due_side.currentData()] if operation == "schedule" else None
                self.model.record_receipt(side, nationality_key(self.nation.text()), self.service.text(),
                                          self.theatre.text(), self.aircraft_model.text(), self.amount.text(), ruling,
                                          specialist=self.specialist.isChecked(), due=due, source_ref=self.source_ref.text())
            elif operation == "allowance":
                self.model.record_allowance(side, self.nation.text(), self.service.text(), self.theatre.text(), self.amount.text(), ruling)
            elif key is None:
                raise ValueError("Choose a recorded aircraft loss.")
            elif operation == "post":
                self.model.record_credit(side, tuple(key), self.theatre.text(), self.aircraft_model.text(),
                                         self.disposition.currentText(), ruling)
            else:
                self.model.rebuild(tuple(key), self.face.currentData(), standard_t=self.standard_t.isChecked(), ruling=ruling)
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()
