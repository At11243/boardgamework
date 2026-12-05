"""Continental supply stockpiles and traced HQ allocations."""

from fractions import Fraction

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout,
)

from rules.foundations import format_fraction, to_fraction
from rules.logistics import italian_ob_lp_thirds
from rules.initial_phase import INITIAL_ADMIN
from rules.sides import nationality_key
from rules.terminal_supply import (MOTORISED_QM_TYPES, RIVER_QM_TYPE, motorised_qm_rating,
                                   motorised_qm_replacement_cost)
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
        self.terminal_pool = QComboBox()
        self.army_group, self.army_group_role = QComboBox(), QComboBox()
        self.army_group_role.addItem("Front · extends the supply chain", "front")
        self.army_group_role.addItem("German rear · co-located with terminal", "rear_bonus")
        self.army_group_role.addItem("Extended Continental · co-located with terminal", "extended")
        self.qm, self.qm_evidence = QComboBox(), QLineEdit()
        self.qm_evidence.setPlaceholderText("If unlimited, cite the rule or counter evidence")
        self.national_source = QComboBox()
        self.rsr_source = QComboBox()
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
        self.preparation, self.preparation_evidence = QComboBox(), QLineEdit()
        self.preparation.addItem("Select the reviewed operation", None)
        self.preparation.addItem("Airborne operation", "airborne")
        self.preparation.addItem("Amphibious operation", "amphibious")
        side = phasing_side(view.turn_state)
        step = current_substep(view.turn_state)["substep_id"]
        self.initial = step == INITIAL_ADMIN
        if step == "combat_declare_all_attacks":
            self.operation.addItem("Spend GSP for Offensive Supply", "gsp_offensive")
            self.operation.addItem("Distribute a paid Army HQ allocation", "hq_offensive")
            self.operation.addItem("Distribute GSP for Offensive Supply through an HQ", "hq_gsp_offensive")
        else:
            self.operation.addItem("Record a confirmed stock receipt", "receipt")
            self.operation.addItem("Convert LP to GSP", "convert")
            self.operation.addItem("Allocate 1/3 LP to an Army HQ", "army_lp")
            if step == "initial_supply_and_events":
                self.operation.addItem("Spend GSP for General Supply", "gsp_general")
                self.operation.addItem("Distribute GSP for General Supply through an HQ", "hq_gsp_general")
            elif self.initial:
                self.operation.addItem("Spend GSP to prepare an operation", "gsp_offensive")
                self.operation.addItem("Use a paid Army HQ to prepare an operation", "hq_offensive")
                self.operation.addItem("Distribute GSP through an HQ to prepare an operation", "hq_gsp_offensive")
                self.operation.addItem("Begin terminal emplacement", "st_start")
                self.operation.addItem("Complete terminal emplacement", "st_complete")
                self.operation.addItem("Pack terminal for transport", "st_pack")
                self.operation.addItem("Replace lost Supply Terminal", "st_replace")
                self.operation.addItem("Replace lost motorised Quartermaster", "qm_replace")
                self.operation.addItem("Begin Quartermaster emplacement", "qm_emplace")
                self.operation.addItem("Begin packing Quartermaster", "qm_pack")
                self.operation.addItem("Complete Quartermaster work", "qm_complete")
        for row in view.campaign_identity().nations_on(side):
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
                             ("Armour replacement pool", self.terminal_pool),
                             ("National supply source", self.national_source), ("RSR source terminal", self.rsr_source),
                             ("National rail gauge ruling", self.rail_gauge),
                             ("Army Group HQ", self.army_group), ("Army Group role", self.army_group_role),
                             ("Motorised QM", self.qm), ("QM capacity evidence", self.qm_evidence),
                             ("Paid Army HQ", self.army), ("Corps HQ", self.corps),
                             ("LP amount", self.lp), ("GSP amount", self.gsp),
                             ("Air supply eligibility", self.air_qualification), ("Air supply evidence", self.air_evidence),
                             ("Operation preparation", self.preparation), ("Reviewed operation evidence", self.preparation_evidence)):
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
        self.army_group.currentIndexChanged.connect(self.source_changed)
        self.army_group_role.currentIndexChanged.connect(self.source_changed)
        self.qm.currentIndexChanged.connect(self.source_changed)
        self.target.currentIndexChanged.connect(self.refresh_terminal_pools)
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
        site_work = operation in ("st_start", "st_complete", "st_replace")
        overseas_site_route = False
        overseas_qm_route = False
        if site_work and key is not None:
            from game.supply_graph import SupplyGraph
            from game.supply_profiles import port_class, profile_at

            profile = profile_at(self.view, nation, key)
            overseas_site_route = (profile is not None and profile["payload"]["system"] != "continental"
                                   and port_class(self.view, key) not in ("Large Port", "Great Port"))
            overseas_qm_route = overseas_site_route and profile["payload"]["system"] != "no_qm"
        replacing = operation in ("st_replace", "qm_replace")
        terminal_work = operation.startswith("st_") and not replacing
        qm_work = operation.startswith("qm_") and not replacing
        emplacement = terminal_work or qm_work or replacing
        gsp_hq = operation in ("hq_gsp_general", "hq_gsp_offensive")
        distribution = operation == "hq_offensive" or gsp_hq
        direct = operation in ("gsp_general", "gsp_offensive") or distribution
        self.army.clear()
        self.corps.clear()
        self.army_group.clear()
        self.army_group.addItem("Direct from Supply Terminal", None)
        self.qm.clear()
        self.qm.addItem("Choose the motorised QM", None)
        self.rsr_source.clear()
        self.rsr_source.addItem("Use recorded route or select an RSR source", None)
        if overseas_site_route:
            if overseas_qm_route:
                self.qm.setItemText(0, "Use the recorded feeder or review other route evidence")
            graph = SupplyGraph(self.view, None, site_nation=nation)
            for uid in self.view.units:
                relay = graph.element(uid)
                if not relay:
                    continue
                if overseas_qm_route and relay[0] in ("qm", "rqm") and graph.operational(relay):
                    ref = self.view.mapped_hex_reference(relay[1])
                    self.qm.addItem(f"{self.view.units[uid]['name']} ({ref})", uid)
                if relay[0] == "terminal" and relay[1] != key and graph.terminal(relay[1]) == uid:
                    source_profile = profile_at(self.view, nation, relay[1])
                    if source_profile and source_profile["payload"]["system"] in ("no_qm", "exception"):
                        ref = self.view.mapped_hex_reference(relay[1])
                        self.rsr_source.addItem(f"{self.view.units[uid]['name']} ({ref})", relay[1])
        self.corps.addItem("Direct from Army HQ (same hex)", None)
        self.army.setEnabled(distribution)
        self.corps.setEnabled(distribution)
        self.lp.setEnabled(operation in ("receipt", "convert"))
        self.gsp.setEnabled(operation == "receipt")
        self.target.setEnabled(headquarters or direct or emplacement)
        for uid, role in self.view.supply_logistics_targets(nation).items():
            unit = self.view.units[uid]
            ref = self.view.mapped_hex_reference(unit["hex_key"])
            label = f"{unit['name']} ({ref})"
            army_candidate = role.endswith(("Army HQ", "Army Group HQ"))
            local_work = unit["hex_key"] == key and (terminal_work and role == "Supply Terminal"
                                                      or qm_work and role in MOTORISED_QM_TYPES | {RIVER_QM_TYPE})
            if direct or headquarters and army_candidate or local_work:
                self.target.addItem(label, uid)
            if distribution and army_candidate:
                self.army.addItem(label, uid)
            if distribution and role.endswith("Corps HQ") and "Engineer" not in role:
                self.corps.addItem(label, uid)
            if headquarters and role.endswith("Army Group HQ"):
                self.army_group.addItem(label, uid)
            if headquarters and role in ("Quarter Master", "Motorised Quarter Master"):
                self.qm.addItem(label, uid)
        if previous is not None and self.target.findData(previous) >= 0:
            self.target.setCurrentIndex(self.target.findData(previous))
        if replacing:
            from game.supply_distribution import lost_logistics_counters

            quartermaster = operation == "qm_replace"
            for uid, (_, unit, definition) in lost_logistics_counters(self.view, nation, quartermaster=quartermaster).items():
                cost = (motorised_qm_replacement_cost(motorised_qm_rating(definition["ground"]))
                        if quartermaster else 1)
                self.target.addItem(f"{unit['name']} · {format_fraction(cost)} Armour SRP", uid)
                if uid == previous:
                    self.target.setCurrentIndex(self.target.count() - 1)
        self.refresh_terminal_pools()
        terminal_operation = headquarters or operation == "hq_offensive"
        preparing = self.initial and operation in ("gsp_offensive", "hq_offensive", "hq_gsp_offensive")
        for field, visible in (
            (self.target, headquarters or direct or emplacement), (self.national_source, terminal_operation or site_work),
            (self.rsr_source, overseas_site_route),
            (self.terminal_pool, replacing),
            (self.rail_gauge, terminal_operation or gsp_hq or site_work),
            (self.army_group, headquarters), (self.army_group_role, headquarters),
            (self.qm, headquarters or overseas_qm_route), (self.qm_evidence, headquarters),
            (self.army, distribution), (self.corps, distribution),
            (self.lp, operation in ("receipt", "convert")), (self.gsp, operation == "receipt"),
            (self.air_qualification, operation == "receipt"), (self.air_evidence, operation == "receipt"),
            (self.preparation, preparing), (self.preparation_evidence, preparing or site_work),
        ):
            self.form.setRowVisible(field, visible)
        self.form.labelForField(self.qm).setText("Supporting Quartermaster" if overseas_qm_route else "Motorised QM")
        self.preview.setVisible(terminal_operation)
        self.verify_terminal.setVisible(terminal_operation)
        self.preview.setEnabled(terminal_operation and key is not None)
        self.verify_terminal.setEnabled(terminal_operation and key is not None)
        self.national_source.setEnabled(terminal_operation or site_work)
        self.rail_gauge.setEnabled(terminal_operation or gsp_hq or site_work)
        self.terminal.setVisible(terminal_operation)
        self.terminal.setChecked(False)
        self.record.setEnabled(key is not None and nation is not None
                               and (not replacing or self.target.currentData() is not None and self.terminal_pool.count() > 0))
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
            "hq_gsp_general": "Select an Army HQ at the stockpile. Each eligible recipient costs one GSP per stacking point.",
            "hq_gsp_offensive": "Select an Army HQ at the stockpile. Offensive Supply costs another GSP per stacking point and applies to eligible stacks.",
            "st_start": "Begin at a qualifying hex on the ST transport face. Continental sites need a national rail connection.",
            "st_complete": "Recheck the site during Initial Administration after a full Game Turn has elapsed.",
            "st_pack": "Switch the terminal to the ST transport face or cancel work in progress.",
            "st_replace": "Spend one Armour SRP and one LP at a qualifying city. Then begin emplacement of the packed terminal.",
            "qm_replace": "Choose the replacement hex, lost motorised Quartermaster and paying theatre.",
            "qm_emplace": "Begin on the movement face. The Quartermaster must stay in this hex for one full Game Turn.",
            "qm_pack": "Begin on the OP face. The Quartermaster can distribute supply until packing is complete.",
            "qm_complete": "After one full Game Turn, complete the work and flip the Quartermaster during Initial Administration.",
        }
        note = notes[operation]
        if preparing:
            note += "\n\nRecord the reviewed airborne or amphibious operation under R16a 6.3.a.ii."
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
        distributing = self.operation.currentData() == "hq_offensive"
        army_id = self.army.currentData() if distributing else self.target.currentData()
        group_id = None if distributing else self.army_group.currentData()
        role = self.army_group_role.currentData() if group_id else None
        qm_id = self.qm.currentData() if role == "extended" else None
        if distributing:
            history = self.view.action_history
            allocation = next((entry["payload"] for entry in reversed(history["entries"][:history["cursor"]])
                               if entry["kind"] == "supply_logistics" and entry["payload"]["operation"] == "army_lp"
                               and entry["payload"]["army_id"] == army_id
                               and entry["payload"]["player_turn"] == self.view.movement_window()[:2]), {})
            group_id, role = allocation.get("army_group_id"), allocation.get("army_group_role")
            qm_id = allocation.get("qm_id")
        try:
            _, army, corps = self.view.trace_continental_hq(
                self.nation.currentData(), self.hex.currentData(), army_id,
                national_source=self.national_source.currentData(), require_terminal=True,
                rail_gauge=self.rail_gauge.currentData(), army_group_id=group_id, army_group_role=role, qm_id=qm_id,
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
            rail_gauge=self.rail_gauge.currentData(), allow_moving=True,
        )
        self.report.setPlainText(report.report)

    def refresh_terminal_pools(self):
        operation = self.operation.currentData()
        if operation not in ("st_replace", "qm_replace"):
            return
        from game.supply_distribution import lost_logistics_counters, terminal_replacement_pools

        nation, uid = self.nation.currentData(), self.target.currentData()
        selected = self.terminal_pool.currentData()
        self.terminal_pool.clear()
        quartermaster = operation == "qm_replace"
        if uid and (loss := lost_logistics_counters(self.view, nation, quartermaster=quartermaster).get(uid)):
            cost = (motorised_qm_replacement_cost(motorised_qm_rating(loss[2]["ground"]))
                    if quartermaster else 1)
            for scope, armour in sorted(terminal_replacement_pools(self.view, nation, loss[2], cost=cost).items()):
                self.terminal_pool.addItem(f"{scope[2].title()} · {scope[3].title()} · {format_fraction(armour)} Armour SRP", scope)
                if scope == selected:
                    self.terminal_pool.setCurrentIndex(self.terminal_pool.count() - 1)
        self.record.setEnabled(self.hex.currentData() is not None and self.terminal_pool.count() > 0)

    def record_operation(self):
        operation = self.operation.currentData()
        try:
            if operation == "qm_replace":
                from game.supply_distribution import replace_motorised_quartermaster

                message = replace_motorised_quartermaster(self.view, self.nation.currentData(), self.hex.currentData(),
                                                          self.target.currentData(), self.terminal_pool.currentData())
                self.refresh()
                self.report.setPlainText(message)
                return
            if operation == "st_replace":
                from game.supply_distribution import replace_supply_terminal

                message = replace_supply_terminal(self.view, self.nation.currentData(), self.hex.currentData(),
                                                  self.target.currentData(), self.terminal_pool.currentData(),
                                                  national_source=self.national_source.currentData(),
                                                  gauge=self.rail_gauge.currentData(), evidence=self.preparation_evidence.text(),
                                                  qm_feeder=self.qm.currentData(), rsr_source=self.rsr_source.currentData())
                self.refresh()
                self.report.setPlainText(message)
                return
            if operation.startswith("qm_"):
                from game.supply_distribution import manage_quartermaster

                message = manage_quartermaster(self.view, self.nation.currentData(), self.hex.currentData(),
                                               self.target.currentData(), operation.removeprefix("qm_"))
                self.refresh()
                self.report.setPlainText(message)
                return
            if operation.startswith("st_"):
                from game.supply_distribution import manage_terminal

                message = manage_terminal(self.view, self.nation.currentData(), self.hex.currentData(),
                                          self.target.currentData(), operation.removeprefix("st_"),
                                          national_source=self.national_source.currentData(), gauge=self.rail_gauge.currentData(),
                                          evidence=self.preparation_evidence.text(), qm_feeder=self.qm.currentData(),
                                          rsr_source=self.rsr_source.currentData())
                self.refresh()
                self.report.setPlainText(message)
                return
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
                army_group_id=self.army_group.currentData(),
                army_group_role=self.army_group_role.currentData() if self.army_group.currentData() else None,
                qm_id=self.qm.currentData(), qm_evidence=self.qm_evidence.text(),
                rail_gauge=self.rail_gauge.currentData(), air_qualification=air_qualification,
                offensive_purpose=(self.preparation.currentData() if self.initial and operation in
                                   ("gsp_offensive", "hq_offensive", "hq_gsp_offensive") else None), ruling=self.preparation_evidence.text(),
            )
        except ValueError as error:
            self.report.setPlainText(str(error))
            return
        self.refresh()
        self.report.setPlainText(message)
