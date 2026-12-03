"""Continental supply stockpiles and traced HQ allocations."""

from fractions import Fraction

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout,
)

from rules.foundations import format_fraction, to_fraction
from rules.logistics import italian_ob_lp_thirds
from rules.sides import nationality_key
from rules.rail import GAUGES
from rules.turn_sequence import current_substep, phasing_side
from game.window_style import rule_dialog_layout


class LogisticsDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Continental Supply and Spending")
        self.resize(860, 500)
        layout = rule_dialog_layout(self, "Continental supply and spending")
        panels = QHBoxLayout()
        layout.addLayout(panels, 1)
        inputs = QGroupBox("Stockpile and operation")
        input_layout = QVBoxLayout(inputs)
        self.form = QFormLayout()
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        panels.addWidget(inputs, 1)
        self.operation, self.nation, self.hex, self.target = (QComboBox() for _ in range(4))
        self.army, self.corps = QComboBox(), QComboBox()
        self.national_source = QComboBox()
        self.rail_gauge = QComboBox()
        self.rail_gauge.addItem("Use the reviewed national gauge", None)
        for gauge in GAUGES:
            self.rail_gauge.addItem(gauge.title(), gauge)
        self.lp, self.gsp = QLineEdit("0"), QLineEdit("0")
        self.italian_allowance = QPushButton("Fill Italian OB Allowance")
        self.italian_allowance.clicked.connect(self.fill_italian_allowance)
        self.air_qualification = QComboBox()
        self.air_qualification.addItem("Ordinary receipt", None)
        self.air_qualification.addItem("Confirmed at the airbase at turn start", "start")
        self.air_qualification.addItem("Confirmed arrival by rail", "rail")
        self.air_qualification.addItem("Confirmed arrival by Quartermaster", "qm")
        self.air_evidence = QLineEdit()
        side = phasing_side(view.turn_state)
        step = current_substep(view.turn_state)["substep_id"]
        if step == "combat_declare_all_attacks":
            self.operation.addItem("Spend GSP for Offensive Supply", "gsp_offensive")
            self.operation.addItem("Distribute a paid Army HQ allocation", "hq_offensive")
        else:
            self.operation.addItem("Record a confirmed stock receipt", "receipt")
            self.operation.addItem("Convert LP to GSP", "convert")
            self.operation.addItem("Allocate 1/3 LP to an Army HQ", "army_lp")
            if step == "initial_supply_and_events":
                self.operation.addItem("Spend GSP for General Supply", "gsp_general")
        for row in view.player_setup["nations"]:
            if row["allegiance"] == side:
                self.nation.addItem(row["name"], nationality_key(row["name"]))
        selected = 0
        self.hex.addItem("Select friendly-owned stockpile hex", None)
        self.national_source.addItem("Select a confirmed national supply source", None)
        source_index = 0
        for ref, key in sorted((view.mapped_hex_reference(key), key) for key, props in view.hexes.items()
                               if props.get("owner_side") == side):
            self.hex.addItem(f"{ref} ({key[0]})", key)
            self.national_source.addItem(f"{ref} ({key[0]})", key)
            if key == view.national_supply_origin:
                source_index = self.national_source.count() - 1
            if key == view.selected_hex_key:
                selected = self.hex.count() - 1
        self.hex.setCurrentIndex(selected)
        self.national_source.setCurrentIndex(source_index)
        for label, field in (("Operation", self.operation), ("Nation", self.nation),
                             ("Stockpile hex", self.hex), ("Recipient", self.target),
                             ("National supply source", self.national_source),
                             ("National rail gauge ruling", self.rail_gauge),
                             ("Paid Army HQ", self.army), ("Corps HQ", self.corps),
                             ("LP amount", self.lp), ("GSP amount", self.gsp),
                             ("Air supply eligibility", self.air_qualification), ("Air supply evidence", self.air_evidence)):
            self.form.addRow(label, field)
        self.form.addRow(self.italian_allowance)
        input_layout.addLayout(self.form)
        self.stock = QLabel()
        self.stock.setWordWrap(True)
        self.stock.setProperty("ruleResult", True)
        input_layout.addWidget(self.stock)
        input_layout.addStretch()
        result_box = QGroupBox("Supply route and result")
        result_layout = QVBoxLayout(result_box)
        panels.addWidget(result_box, 2)
        self.terminal = QCheckBox("Confirm the source, emplacement and HQ assignments")
        self.terminal.setToolTip("Confirm the national source, completed emplacement, and the selected HQ assignments before recording.")
        trace_actions = QHBoxLayout()
        self.verify_terminal = QPushButton("Verify Supply Terminal")
        self.verify_terminal.clicked.connect(self.check_terminal)
        trace_actions.addWidget(self.verify_terminal)
        self.preview = QPushButton("Trace Army and Corps HQs")
        self.preview.clicked.connect(self.preview_chain)
        trace_actions.addWidget(self.preview)
        result_layout.addLayout(trace_actions)
        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        self.report.setAccessibleName("Supply route and spending result")
        result_layout.addWidget(self.report, 1)
        result_layout.addWidget(self.terminal)
        self.record = QPushButton("Record")
        self.record.setProperty("primary", True)
        self.record.clicked.connect(self.record_operation)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.addButton(self.record, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        for combo in (self.operation, self.nation, self.hex):
            combo.currentIndexChanged.connect(self.refresh)
        self.national_source.currentIndexChanged.connect(self.source_changed)
        self.rail_gauge.currentIndexChanged.connect(self.source_changed)
        self.refresh()

    def source_changed(self):
        self.terminal.setChecked(False)
        self.report.setPlainText("Verify the terminal or trace the HQ chain using the selected national source.")

    def refresh(self):
        operation, nation, key = self.operation.currentData(), self.nation.currentData(), self.hex.currentData()
        lp, gsp = self.view.supply_stock(nation, key)
        self.stock.setText(f"Available at this stockpile: {format_fraction(Fraction(lp, 3))} LP, {format_fraction(gsp)} GSP.")
        previous = self.target.currentData()
        self.target.clear()
        headquarters = operation == "army_lp"
        distribution = operation == "hq_offensive"
        direct = operation in ("gsp_general", "gsp_offensive") or distribution
        self.army.clear()
        self.corps.clear()
        self.corps.addItem("Direct from Army HQ (same hex)", None)
        self.army.setEnabled(distribution)
        self.corps.setEnabled(distribution)
        self.lp.setEnabled(operation in ("receipt", "convert"))
        self.gsp.setEnabled(operation == "receipt")
        self.target.setEnabled(headquarters or direct)
        for uid, role in self.view.supply_logistics_targets(nation).items():
            unit = self.view.units[uid]
            ref = self.view.mapped_hex_reference(unit["hex_key"])
            label = f"{unit['name']} ({ref})"
            if direct or headquarters and role.endswith("Army HQ"):
                self.target.addItem(label, uid)
            if distribution and role.endswith("Army HQ"):
                self.army.addItem(label, uid)
            if distribution and role.endswith("Corps HQ") and "Engineer" not in role:
                self.corps.addItem(label, uid)
        if previous is not None and self.target.findData(previous) >= 0:
            self.target.setCurrentIndex(self.target.findData(previous))
        terminal_operation = headquarters or distribution
        for field, visible in (
            (self.target, headquarters or direct), (self.national_source, terminal_operation),
            (self.rail_gauge, terminal_operation),
            (self.army, distribution), (self.corps, distribution),
            (self.lp, operation in ("receipt", "convert")), (self.gsp, operation == "receipt"),
            (self.air_qualification, operation == "receipt"), (self.air_evidence, operation == "receipt"),
        ):
            self.form.setRowVisible(field, visible)
        self.preview.setVisible(terminal_operation)
        self.verify_terminal.setVisible(terminal_operation)
        self.preview.setEnabled(terminal_operation and key is not None)
        self.verify_terminal.setEnabled(terminal_operation and key is not None)
        self.national_source.setEnabled(terminal_operation)
        self.rail_gauge.setEnabled(terminal_operation)
        self.terminal.setVisible(terminal_operation)
        self.terminal.setChecked(False)
        self.record.setEnabled(key is not None and nation is not None)
        italian_receipt = operation == "receipt" and nation == "italy"
        amount = italian_ob_lp_thirds(self.view.turn_state) if italian_receipt else None
        self.form.setRowVisible(self.italian_allowance, italian_receipt and bool(amount))
        notes = {
            "receipt": "Enter the LP and GSP already delivered here under your scenario or supply rules.",
            "convert": "Enter LP in thirds, such as 1/3 or 2/3. Each third converts to 7 GSP.",
            "army_lp": "Select a national source and verify the terminal before tracing to the Army HQ.",
            "gsp_general": "The recipient must stack with or be adjacent to the stockpile. The app charges 1 GSP per current stacking point.",
            "gsp_offensive": "The recipient must already have General Supply and stack with or be adjacent to the stockpile.",
            "hq_offensive": "Select a paid Army HQ and a ground counter in General Supply. Use the Army HQ directly in its own hex or choose an in-range Corps HQ for an eligible stack.",
        }
        note = notes[operation]
        if operation == "receipt" and nation == "slovakia":
            note += ("\n\nBratislava (off map) provides 1/3 LP per month under the Minor Axis order of battle "
                     "(printed p. 38). Enter the amount at this stockpile once its delivery is confirmed.")
        if italian_receipt:
            if amount is None:
                note += ("\n\nReview the withdrawal and any continued allotment with the order of battle. "
                         "The logistics schedule and the withdrawal instructions overlap (printed pp. 19, 21–22).")
            elif amount:
                note += (f"\n\nItalian OB allowance: {format_fraction(Fraction(amount, 3))} LP, including any extra due "
                         "this Game Turn. Confirm delivery and any receipts already recorded this month (printed p. 19).")
            else:
                note += "\n\nThe Italian order of battle makes no logistics allotment before July I 1941 (printed p. 19)."
        self.report.setPlainText(note)

    def fill_italian_allowance(self):
        amount = italian_ob_lp_thirds(self.view.turn_state)
        if amount:
            self.lp.setText(format_fraction(Fraction(amount, 3)))

    def preview_chain(self):
        army_id = self.army.currentData() if self.operation.currentData() == "hq_offensive" else self.target.currentData()
        try:
            _, army, corps = self.view.trace_continental_hq(
                self.nation.currentData(), self.hex.currentData(), army_id,
                national_source=self.national_source.currentData(), require_terminal=True,
                rail_gauge=self.rail_gauge.currentData(),
            )
        except ValueError as error:
            self.report.setPlainText(str(error))
            return
        lines = [army.report]
        if corps:
            lines.append("Corps HQ routes for review. An Army can distribute to up to four.")
            for uid, trace in corps.items():
                lines.append(f"{self.view.units[uid]['name']}\n{trace.report}")
        self.report.setPlainText("\n\n".join(lines))

    def check_terminal(self):
        report = self.view.verify_continental_terminal(
            self.nation.currentData(), self.hex.currentData(), self.national_source.currentData(),
            rail_gauge=self.rail_gauge.currentData(),
        )
        self.report.setPlainText(report.report)

    def record_operation(self):
        operation = self.operation.currentData()
        try:
            lp_thirds = to_fraction(self.lp.text()) * 3 if operation in ("receipt", "convert") else 0
            if lp_thirds != int(lp_thirds):
                raise ValueError("Enter LP as whole points or exact thirds, such as 2/3.")
            gsp = to_fraction(self.gsp.text()) if operation == "receipt" else 0
            air_kind = self.air_qualification.currentData() if operation == "receipt" else None
            air_qualification = {"kind": air_kind, "ruling": self.air_evidence.text().strip()} if air_kind else None
            message = self.view.record_supply_logistics(
                self.nation.currentData(), self.hex.currentData(), operation, lp_thirds=int(lp_thirds),
                gsp=gsp, unit_id=self.target.currentData(), terminal_confirmed=self.terminal.isChecked(),
                army_id=self.army.currentData(), corps_id=self.corps.currentData(),
                national_source=self.national_source.currentData(),
                rail_gauge=self.rail_gauge.currentData(), air_qualification=air_qualification,
            )
        except ValueError as error:
            self.report.setPlainText(str(error))
            return
        self.refresh()
        self.report.setPlainText(message)
