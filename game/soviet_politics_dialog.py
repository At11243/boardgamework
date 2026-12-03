"""Issue Soviet political orders and review their campaign effects."""

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox

from game.air_supply import AirSupply
from game.soviet_campaign import record_campaign_review, soviet_campaign_state
from game.soviet_fuel import fuel_air_candidates, record_baku_air_review, record_baku_loss, soviet_fuel_status
from game.soviet_opening import guided_invasion_turn, surrender_opening_pocket
from game.soviet_opening_air import SovietOpeningAir, soviet_plane
from rules.air_defense import day_interception_range
from game.soviet_politics import issue_order_227, issue_order_270, order_227_status, order_270_status, record_stavka_withdrawal


CAMPAIGN_OPERATIONS = ("capture", "relocate", "losses", "don_control", "delivery")


class SovietPoliticalOrdersDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Soviet Political Orders")
        form = QFormLayout(self)
        self.operation = QComboBox()
        self.operation.addItem("Issue Order No. 227", "issue_227")
        self.operation.addItem("Issue Order No. 270", "issue_270")
        self.operation.addItem("Review retreat or voluntary withdrawal", "withdrawal")
        self.operation.addItem("Record Axis capture of Baku", "baku_loss")
        self.operation.addItem("Review Soviet aircraft fuel availability", "baku_air")
        self.operation.addItem("Record surrender of an isolated opening pocket", "opening_pocket")
        self.operation.addItem("Review a June II Soviet airbase frontline", "opening_air_front")
        self.operation.addItem("Roll June II interception over a frontline base", "opening_interception")
        self.operation.addItem("Record Axis capture of the Moscow capital", "capture")
        self.operation.addItem("Record voluntary relocation of the Moscow capital", "relocate")
        self.operation.addItem("Apply Governmental Chaos pocket surrender", "chaos_pocket")
        self.operation.addItem("Review previous Game Turn's isolated or overextended SRP losses", "losses")
        self.operation.addItem("Review control of the Don Basin", "don_control")
        self.operation.addItem("Record external capacity received this month", "delivery")
        self.description, self.state, self.result = QLabel(), QLabel(), QLabel()
        for label in (self.description, self.state, self.result):
            label.setWordWrap(True)
        self.threat, self.evidence = QLineEdit(), QLineEdit()
        self.aircraft = QComboBox()
        self.intercept_modifier = QSpinBox()
        self.intercept_modifier.setRange(-20, 20)
        self.threat.setPlaceholderText("Printed Axis ground force hex, including region")
        self.destination, self.srp, self.receipt = QLineEdit(), QLineEdit(), QLineEdit()
        self.external_sp, self.lend_lease_nsp = QLineEdit("0"), QLineEdit("0")
        self.don_owner = QComboBox()
        self.don_owner.addItem("Enemy owns the defined region", True)
        self.don_owner.addItem("Enemy does not own the defined region", False)
        self.confirmed = QCheckBox("Confirm these conditions")
        form.addRow("Operation", self.operation)
        form.addRow("Order status", self.state)
        form.addRow(self.description)
        form.addRow("Axis threat hex", self.threat)
        form.addRow("Soviet aircraft", self.aircraft)
        form.addRow("Reviewed Success Table modifier", self.intercept_modifier)
        form.addRow("New capital hex reference", self.destination)
        form.addRow("Destroyed Soviet units' reviewed SRP value", self.srp)
        form.addRow("Don Basin control", self.don_owner)
        form.addRow("Unique shipment reference", self.receipt)
        form.addRow("External rail or NSP capacity (SP)", self.external_sp)
        form.addRow("Lend-Lease GCP capacity (NSP)", self.lend_lease_nsp)
        form.addRow(self.confirmed)
        form.addRow("Campaign evidence", self.evidence)
        form.addRow(self.result)
        self.button = QPushButton("Record Soviet Political Order")
        self.button.clicked.connect(self.record)
        form.addRow(self.button)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self, *_):
        operation = self.operation.currentData()
        self.layout().setRowVisible(self.threat, operation in ("withdrawal", "opening_air_front"))
        self.layout().setRowVisible(self.aircraft, operation in ("baku_air", "opening_interception"))
        self.layout().setRowVisible(self.intercept_modifier, operation == "opening_interception")
        self.layout().setRowVisible(self.destination, operation == "relocate")
        self.layout().setRowVisible(self.srp, operation == "losses")
        self.layout().setRowVisible(self.don_owner, operation == "don_control")
        for widget in (self.receipt, self.external_sp, self.lend_lease_nsp):
            self.layout().setRowVisible(widget, operation == "delivery")
        self.aircraft.clear()
        order_227, order_270 = order_227_status(self.view), order_270_status(self.view)
        fuel = soviet_fuel_status(self.view)
        self.state.setText(f"227 · {order_227}\n270 · {order_270}\n{fuel}")
        if operation == "issue_227":
            help_text = ("Axis forces must hold Voronezh and Rostov and be within five hexes of Stalingrad. "
                         "Issue once during 1942.")
            available = order_227 == "Available once in 1942"
        elif operation == "issue_270":
            help_text = ("Issue once through September II 1941. Lasts six Game Turns with +0.1 Soviet CEV for the first four.")
            available = order_270 == "Available once through September II 1941"
        elif operation == "baku_loss":
            help_text = ("Record Baku's loss during the Game Turn it becomes Axis-owned. For the next 12 turns, Soviet motorised "
                         "and semi-motorised assets have half printed MPs, aircraft need a fuel roll, and Armour and Artillery "
                         "factory production in Soviet Strategic Rail is halved.")
            available = fuel == "Baku oil loss has not been recorded"
        elif operation == "baku_air":
            help_text = "Roll once per aircraft per Game Turn. An odd D10 permits flight, subject to normal mission requirements."
            for uid, unit in fuel_air_candidates(self.view).items():
                self.aircraft.addItem(f"{unit['name']} · {self.view.mapped_hex_reference(unit['hex_key'])}", uid)
            available = bool(self.aircraft.count())
        elif operation == "opening_pocket":
            help_text = ("Select a hex in the pocket and record the isolated counters in Supply Review. "
                         "The app checks the perimeter and removes eligible Soviet counters.")
            available = guided_invasion_turn(self.view) == 1 and self.view.selected_hex_key is not None
        elif operation == "opening_air_front":
            help_text = "Select the Soviet airbase and enter the nearest reviewed Axis frontline hex."
            available = guided_invasion_turn(self.view) == 1 and self.view.selected_hex_key is not None
        elif operation == "opening_interception":
            help_text = "A Success Table S permits this fighter to intercept over its reviewed frontline base this Player Turn."
            opening = SovietOpeningAir(self.view)
            definitions = self.view.load_unit_definitions_lookup()
            for uid, unit in self.view.units.items():
                site = unit["hex_key"]
                definition = definitions.get(unit["type_id"], {})
                if (opening.front.get(site, 51) <= 50 and uid not in opening.rolls and soviet_plane(self.view, definition)
                        and tuple((unit.get("air_base") or {}).get("hex_key") or ()) == site
                        and day_interception_range(definition, self.view.effective_unit_face(unit)) is not None):
                    self.aircraft.addItem(f"{unit['name']} · {self.view.mapped_hex_reference(site)}", uid)
            available = bool(self.aircraft.count())
        elif operation in (*CAMPAIGN_OPERATIONS, "chaos_pocket"):
            help_text, available = self.campaign_prompt(operation)
        else:
            help_text = ("Select the withdrawing Soviet stack or, under Order No. 270, the target hex of a pending forced retreat. "
                         "Enter the relevant Axis ground force.")
            available = "Active" in (order_227, order_270)
        self.description.setText(help_text)
        self.confirmed.setChecked(False)
        self.result.clear()
        self.button.setEnabled(available)

    def campaign_prompt(self, operation):
        ledger = soviet_campaign_state(self.view)
        turn = self.view.turn_state
        game_turn = turn["game_turn"]
        sp, nsp = ledger.delivery_totals((turn["year"], turn["month"]))
        if ledger.don_held:
            don = f"Enemy-owned · monthly shortfalls {max(0, 100-sp)} SP and {max(0, 20-nsp)} NSP."
        else:
            don = "No active enemy-control ruling."
        capital = ledger.capital
        capital_label = self.view.mapped_hex_reference(tuple(capital["site"])) if capital else "No displacement recorded"
        self.state.setText(f"Capital · {capital_label}\nExcessive losses CEV penalty · {ledger.loss_penalty(game_turn)}\n"
                           f"Don Basin · {don}\nReceipts this month · {sp} SP and {nsp} Lend-Lease GCP NSP.")
        if operation in ("capture", "relocate"):
            return ("Select the Moscow hex where the Soviet capital marker stood (Kremlin: FB-QG:1003). Confirm the capture or "
                    "the marker's voluntary move through June II 1942.", capital is None and self.view.selected_hex_key is not None)
        if operation == "chaos_pocket":
            return ("Select each pocket in turn and verify isolation and out-of-supply status. "
                    "Pockets may surrender anywhere on the map during the capital displacement Game Turn.",
                    bool(capital and capital["window"][0] == game_turn and self.view.selected_hex_key is not None))
        if operation == "losses":
            return (f"Review the destroyed Soviet units' SRP value for Game Turn {game_turn - 1}, across both Player Turns. "
                    "Include units isolated or overextended when destroyed. At 300 SRP the penalty begins this Game Turn.",
                    game_turn > 1 and game_turn - 1 not in ledger.loss_turns)
        if operation == "don_control":
            return ("Review Small, Major and Great cities in the printed region from Shakhty via Kharkov, Poltava, "
                    "Cherkassy and Kirovograd to Kherson and the Sea of Azov. Exclude Crimea. See R16a 17.C.10.k.i.", True)
        return ("Enter the reviewed capacities credited for this shipment. Record receipts before posting affected factory output.", True)

    def record(self):
        options = {"confirmed": self.confirmed.isChecked(), "ruling": self.evidence.text()}
        try:
            operation = self.operation.currentData()
            if operation == "issue_227":
                issue_order_227(self.view, **options)
                self.refresh()
                self.result.setText("Order No. 227 issued.")
            elif operation == "issue_270":
                issue_order_270(self.view, **options)
                self.refresh()
                self.result.setText("Order No. 270 issued.")
            elif operation == "baku_loss":
                record_baku_loss(self.view, **options)
                self.refresh()
                self.result.setText(soviet_fuel_status(self.view))
            elif operation == "baku_air":
                if not options["confirmed"]:
                    raise ValueError("Confirm the aircraft to review before rolling.")
                row = record_baku_air_review(self.view, self.aircraft.currentData(), ruling=options["ruling"])
                self.refresh()
                result = "May fly" if row["can_fly"] else "Grounded this Game Turn"
                self.result.setText(f"D10 {row['roll']['value']} · {result}")
            elif operation == "opening_pocket":
                row = surrender_opening_pocket(self.view, self.view.selected_hex_key, **options)
                self.refresh()
                self.result.setText(f"Recorded surrender of {len(row['counter_changes'])} isolated Soviet counters.")
            elif operation == "chaos_pocket":
                row = surrender_opening_pocket(self.view, self.view.selected_hex_key, governmental_chaos=True, **options)
                self.refresh()
                self.result.setText(f"Recorded surrender of {len(row['counter_changes'])} isolated Soviet counters.")
            elif operation in CAMPAIGN_OPERATIONS:
                if operation == "relocate":
                    options["destination"] = AirSupply(self.view).resolve_drop_reference(self.destination.text())
                elif operation == "losses":
                    options["srp"] = self.srp.text()
                elif operation == "don_control":
                    options["axis_held"] = self.don_owner.currentData()
                elif operation == "delivery":
                    options.update(receipt=self.receipt.text(), external_sp=self.external_sp.text(),
                                   lend_lease_nsp=self.lend_lease_nsp.text())
                record_campaign_review(self.view, operation, **options)
                self.refresh()
                self.result.setText("Soviet campaign review recorded.")
            elif operation in ("opening_air_front", "opening_interception"):
                if not options["confirmed"]:
                    raise ValueError("Confirm the opening air review before recording.")
                opening = SovietOpeningAir(self.view)
                if operation == "opening_air_front":
                    front = AirSupply(self.view).resolve_drop_reference(self.threat.text())
                    row = opening.front_review(self.view.selected_hex_key, front, ruling=options["ruling"])
                    message = f"Recorded frontline distance of {row['distance']} hexes."
                else:
                    row = opening.interception_review(self.aircraft.currentData(), ruling=options["ruling"],
                                                      modifier=self.intercept_modifier.value())
                    score = row["roll"]["value"] + row["modifier"]
                    message = "S · may intercept over base" if score > 6 else "Interception denied"
                self.refresh()
                self.result.setText(message)
            else:
                threat = AirSupply(self.view).resolve_drop_reference(self.threat.text())
                row = record_stavka_withdrawal(self.view, threat, **options)
                outcome = f"D10 {row['roll']['value']} · {row['outcome']}"
                if row.get("attack_id") and row["roll"]["value"] >= 4:
                    outcome += ". Apply the CRT result to stage the 4 additional Soviet SP and 1 eligible Axis SP of losses."
                self.result.setText(outcome)
                self.button.setEnabled(False)
        except ValueError as error:
            self.result.setText(str(error))
