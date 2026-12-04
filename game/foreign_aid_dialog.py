"""Player review of delivered and activated replacement aid."""
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton

from game.foreign_aid import ForeignAid
from rules.foreign_aid import aid_quantity


class ForeignAidDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Foreign Aid")
        self.aid = ForeignAid(view)
        form = self.form = QFormLayout(self)
        selected = view.selected_hex_key
        form.addRow("Selected map hex", QLabel(view.mapped_hex_reference(selected) if selected else "No hex selected"))
        self.operation = self.choices("Operation", (("Record completed delivery", "deliver"),
                                                     ("Activate delivered aid", "activate"),
                                                     ("Release activated aid", "release")))
        self.pending = self.choices("Outstanding aid", ())
        self.donor, self.recipient = (self.choices(role, [(name, key) for key, name in self.aid.available_nations().items()])
                                      for role in ("Donor", "Recipient"))
        self.ground_fields = [self.field(label) for label in ("Donor ground service", "Donor theatre",
                                                             "Recipient ground service", "Recipient theatre")]
        self.branch = self.choices("Aid", (("Armour SRPs", "armour"), ("Artillery SRPs", "artillery"),
                                           ("Ordinary ARPs", "arp"), ("Fuel Points", "fuel")))
        self.air_fields = [self.field(label) for label in ("Aircraft model", "Donor air service", "Recipient air service")]
        self.amount = self.field("Quantity")
        self.mode = self.choices("Transport", (("Sea", "sea"), ("Rail", "rail"), ("Air", "air")))
        self.origin = self.field("Source hex")
        self.manifest = self.field("Unique manifest line")
        self.ruling = self.field("Delivery, capacity or activation evidence")
        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)
        record = QPushButton("Record")
        record.clicked.connect(self.commit)
        form.addRow(record)
        for field in (self.operation, self.branch, self.mode):
            field.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def choices(self, label, choices):
        field = QComboBox()
        for name, value in choices:
            field.addItem(name, value)
        self.form.addRow(label, field)
        return field

    def field(self, label):
        field = QLineEdit()
        self.form.addRow(label, field)
        return field

    def refresh(self, *_):
        operation = self.operation.currentData()
        delivery = operation == "deliver"
        fuel = self.branch.currentData() == "fuel"
        for field in (self.donor, self.recipient, self.branch, self.amount, self.mode, self.manifest):
            self.form.setRowVisible(field, delivery)
        for field in self.ground_fields:
            self.form.setRowVisible(field, delivery and not fuel)
        for field in self.air_fields:
            self.form.setRowVisible(field, delivery and self.branch.currentData() == "arp")
        self.form.setRowVisible(self.origin, delivery and (fuel or self.mode.currentData() == "rail"))
        self.form.setRowVisible(self.pending, not delivery)
        self.pending.clear()
        if not delivery:
            stage = "deliver" if operation == "activate" else "activate"
            for key, row in self.aid.deliveries().items():
                if row["stage"] != stage or row["recipient_nation"] not in self.aid.available_nations():
                    continue
                amount, cost = aid_quantity(row)
                expense = f"{cost} Infantry SRP activation" if cost else "Activation without SRP charge"
                self.pending.addItem(f"{row['manifest']} · {row['recipient_nation']} · {amount} {row['branch']} · "
                                     + expense, key)

    def commit(self):
        operation = self.operation.currentData()
        try:
            if operation == "deliver":
                ds, dt, rs, rt = (field.text() for field in self.ground_fields)
                model, da, ra = (field.text() for field in self.air_fields)
                self.aid.deliver(donor=(self.donor.currentData(), ds, dt), recipient=(self.recipient.currentData(), rs, rt),
                                 mode=self.mode.currentData(), branch=self.branch.currentData(), amount=self.amount.text(),
                                 manifest=self.manifest.text(), ruling=self.ruling.text(), origin=self.origin.text(),
                                 model=model, donor_air_service=da, recipient_air_service=ra)
            else:
                self.aid.advance(self.pending.currentData(), operation, ruling=self.ruling.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.status.setText("Recorded.")
        self.refresh()
