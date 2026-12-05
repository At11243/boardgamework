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
        self.use_local_factory = QCheckBox("Use matching isolated factory output with a direct supply route")
        self.specialist = QCheckBox("Order of Appearance specialist ARPs")
        self.due_turn = QSpinBox()
        self.due_turn.setRange(view.turn_state["game_turn"], 9999)
        self.due_side = QComboBox()
        for index, side in enumerate(view.turn_state["side_order"]):
            self.due_side.addItem(side.title(), index)
        self.source_ref, self.origin, self.active_origin = QLineEdit(), QLineEdit(), QLineEdit()
        self.allowance_payment = QLineEdit()
        self.allowance_payment.setPlaceholderText("Ju 88=2, He 111=2")
        self.ground_service = QLineEdit()
        for label, value in (("Post aircraft loss", "post"), ("Record confirmed ARP receipt", "receipt"),
                             ("Schedule Order of Appearance receipt", "schedule"), ("Transfer ARPs between pools", "transfer"),
                             ("Transfer an eliminated aircraft", "dead_transfer"),
                             ("Record Wing Allowance", "allowance"), ("Record off-map Wing Allowance", "off_map_allowance"),
                             ("Transfer Wing Allowance", "transfer_allowance"), ("Purchase Wing Allowance", "purchase_allowance"),
                             ("Convert ARPs to Infantry SRPs", "convert_arp"),
                             ("Rebuild aircraft at this base", "rebuild"), ("Replace gliders awaiting recovery", "glider")):
            if self.model.available() or value == "convert_arp":
                self.operation.addItem(label, value)
        for side in ("axis", "allied"):
            self.side.addItem(side.title(), side)
        self.side.setCurrentIndex(self.side.findData(phasing_side(view.turn_state)))
        self.disposition.addItems(("EFT", "EHT", "interned"))
        for name, value in (("Front", "front"), ("Back", "back")):
            self.face.addItem(name, value)
        for name, field in (("Operation", self.operation), ("Side", self.side), ("Aircraft loss", self.loss),
                            ("Nation", self.nation), ("Air service", self.service), ("Theatre", self.theatre),
                            ("Aircraft model", self.aircraft_model), ("Territory disposition", self.disposition),
                            ("Amount", self.amount), ("Rebuilt face", self.face), ("Evidence", self.ruling),
                            ("Arrival game turn", self.due_turn), ("Arrival Player Turn", self.due_side),
                            ("Order of Appearance page and entry", self.source_ref), ("Originating pool", self.origin),
                            ("Active wings if origin is off-map", self.active_origin),
                            ("ARP payment by aircraft model", self.allowance_payment),
                            ("Receiving ground service", self.ground_service)):
            form.addRow(name, field)
        form.addRow(self.standard_t)
        form.addRow(self.use_local_factory)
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
        if operation == "glider":
            for uid, unit, _, steps in self.model.waiting_gliders(side):
                self.loss.addItem(f"{unit['name']} · {steps} ARP", uid)
        if operation == "dead_transfer":
            for key, (name, record) in self.model.dead_pool_candidates(side).items():
                self.loss.addItem(f"{name} · {record['theatre']}", key)
        form = self.layout()
        receipt = operation in ("receipt", "schedule")
        transfer = operation == "transfer"
        wing_transfer = operation == "transfer_allowance"
        purchase = operation == "purchase_allowance"
        conversion = operation == "convert_arp"
        payment = purchase or conversion
        admin = receipt or transfer or payment or wing_transfer or operation in ("allowance", "off_map_allowance")
        for field, visible in ((self.loss, not admin), (self.nation, admin),
                               (self.service, admin), (self.theatre, operation != "rebuild"),
                               (self.aircraft_model, receipt or transfer or operation == "post"),
                               (self.disposition, operation == "post"), (self.amount, admin),
                               (self.face, operation == "rebuild"), (self.standard_t, operation == "rebuild"),
                               (self.use_local_factory, operation == "rebuild"),
                               (self.specialist, receipt or transfer or payment), (self.due_turn, operation == "schedule"),
                               (self.due_side, operation == "schedule"), (self.source_ref, operation == "schedule" or transfer or wing_transfer),
                               (self.origin, transfer or payment or wing_transfer), (self.active_origin, wing_transfer),
                               (self.allowance_payment, payment),
                               (self.ground_service, conversion)):
            form.setRowVisible(field, visible)
        form.labelForField(self.loss).setText("Waiting glider" if operation == "glider" else "Aircraft loss")
        form.labelForField(self.theatre).setText("Receiving theatre" if wing_transfer or operation == "dead_transfer" else "Theatre")
        amount_label = {"purchase_allowance": "Wings to add", "allowance": "Wing Allowance",
                        "off_map_allowance": "Wing Allowance", "transfer_allowance": "Wings to transfer",
                        "convert_arp": "Infantry SRPs"}
        form.labelForField(self.amount).setText(amount_label.get(operation, "ARP amount"))
        origin_label = "Originating theatre" if wing_transfer else "Reviewed national ARP pool" if purchase else "Originating pool"
        form.labelForField(self.origin).setText(origin_label)
        form.labelForField(self.ruling).setText("Transfer order and delivery evidence" if wing_transfer else "Evidence")
        reference_label = "Unique transfer reference" if transfer or wing_transfer else "Order of Appearance page and entry"
        form.labelForField(self.source_ref).setText(reference_label)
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
            elif operation in ("allowance", "off_map_allowance"):
                self.model.record_allowance(side, self.nation.text(), self.service.text(), self.theatre.text(),
                                            self.amount.text(), ruling, off_map=operation == "off_map_allowance")
            elif operation == "transfer_allowance":
                self.model.transfer_allowance(side, self.nation.text(), self.service.text(), self.origin.text(),
                                              self.theatre.text(), self.amount.text(), ruling,
                                              reference=self.source_ref.text(), active_origin=self.active_origin.text())
            elif operation in ("purchase_allowance", "convert_arp"):
                parts = [entry.partition("=") for entry in self.allowance_payment.text().split(",")]
                payment = {model: points for model, separator, points in parts if model.strip() and separator and points.strip()}
                if len(parts) != len(payment):
                    raise ValueError("List each aircraft model and its ARP amount using the format Ju 88=2, He 111=2.")
                fields = (side, self.nation.text(), self.service.text(), self.theatre.text())
                evidence = {"origin": self.origin.text(), "payment": payment, "specialist": self.specialist.isChecked()}
                if operation == "purchase_allowance":
                    self.model.purchase_allowance(*fields, self.amount.text(), ruling, **evidence)
                else:
                    self.model.convert_to_infantry(*fields, self.ground_service.text(), self.amount.text(), ruling, **evidence)
            elif operation == "transfer":
                self.model.transfer_points(side, self.nation.text(), self.service.text(), self.origin.text(),
                                           self.theatre.text(), self.aircraft_model.text(), self.amount.text(), ruling,
                                           reference=self.source_ref.text(), specialist=self.specialist.isChecked())
            elif operation == "glider":
                self.model.replace_gliders(key, self.theatre.text(), ruling)
            elif key is None:
                raise ValueError("Choose a recorded aircraft loss.")
            elif operation == "dead_transfer":
                self.model.transfer_dead_aircraft(side, tuple(key), self.theatre.text(), ruling)
            elif operation == "post":
                self.model.record_credit(side, tuple(key), self.theatre.text(), self.aircraft_model.text(),
                                         self.disposition.currentText(), ruling)
            else:
                arrival = None
                if key[1] not in self.model.view.units:
                    from game.arrival_supply_dialog import review_arrival

                    view = self.model.view
                    arrival = review_arrival(view, view.selected_hex_key, side, "Air unit", self, ruling=ruling)
                    if arrival is None:
                        return
                self.model.rebuild(tuple(key), self.face.currentData(), standard_t=self.standard_t.isChecked(),
                                   ruling=ruling, arrival=arrival, use_local_factory=self.use_local_factory.isChecked())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()
