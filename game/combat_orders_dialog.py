"""Guide the current Combat substep without changing the existing result dialogs."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QInputDialog, QLabel, QLineEdit, QPushButton, QTableWidget,
)

from game.carpet_bombing import CarpetBombing, carpet_status, record_carpet_review
from game.close_air_support import CloseAirSupport
from game.close_air_support_dialog import CloseAirSupportDialog
from game.combat_sequence import attack_for, isolation_subjects, orders, prepared_ngs, record_order, verified_replacement_routes
from rules.combat_sequence import DECLARE, ISOLATION, RESOLVE, SUPPORT
from rules.turn_sequence import pending_ground_attacks


class CombatOrdersDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Combat Orders")
        self.resize(650, 460)
        self.view = view
        self.phase = view.movement_window()[2]
        self.attack, self.side, self.mission = QComboBox(), QComboBox(), QComboBox()
        self.findings = QTableWidget(0, 1)
        self.findings.setHorizontalHeaderLabels(["Finding"])
        self.findings.horizontalHeader().setStretchLastSection(True)
        self.ruling, self.status, self.notice = QLineEdit(), QLabel(), QLabel()
        self.status.setWordWrap(True)
        self.notice.setWordWrap(True)
        self.form = QFormLayout(self)
        self.form.addRow(self.notice)
        self.form.addRow("Ground attack", self.attack)
        self.form.addRow("Side", self.side)
        self.form.addRow("Air mission", self.mission)
        self.form.addRow(self.findings)
        self.form.addRow("Evidence or ruling", self.ruling)
        self.buttons = {}
        for key, title, callback in (
            ("confirm", "Confirm This Attack Review", self.confirm),
            ("cas", "Declare CAS…", lambda: self.declare(carpet=False)),
            ("carpet", "Declare Carpet Bombing…", lambda: self.declare(carpet=True)),
            ("seal", "Complete This Side's Air Declarations", self.seal),
            ("heads", "Call Heads and Toss", lambda: self.coin("heads")),
            ("tails", "Call Tails and Toss", lambda: self.coin("tails")),
            ("launch", "Launch Selected Mission", self.launch),
            ("resolve", "Resolve Selected Mission…", self.resolve),
            ("grounded", "Record Grounded Mission", self.grounded),
        ):
            button = QPushButton(title)
            self.form.addRow(button)
            button.clicked.connect(lambda checked=False, fn=callback: self.run(fn))
            self.buttons[key] = button
        self.buttons["los"] = QPushButton("Trace Line of Supply…")
        self.buttons["los"].clicked.connect(self.open_los)
        self.form.addRow(self.buttons["los"])
        self.buttons["verified_los"] = QPushButton("Find Verified Replacement LOS")
        self.buttons["verified_los"].clicked.connect(self.fill_verified_los)
        self.form.addRow(self.buttons["verified_los"])
        self.buttons["profile_supply"] = QPushButton("Profiled Offensive Supply…")
        self.buttons["profile_supply"].clicked.connect(self.open_profile_supply)
        self.form.addRow(self.buttons["profile_supply"])
        self.form.addRow(self.status)
        for attack in pending_ground_attacks(view.turn_state):
            self.attack.addItem(view.mapped_hex_reference(tuple(attack["target_hex"])), attack["attack_id"])
        for side in orders(view).sides:
            self.side.addItem(side.title(), side)
        self.attack.currentIndexChanged.connect(self.refresh_findings)
        self.side.currentIndexChanged.connect(self.refresh_findings)
        self.mission.currentIndexChanged.connect(self.refresh_buttons)
        self.refresh()

    def run(self, callback):
        try:
            callback()
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.status.clear()
        self.refresh()

    def refresh(self):
        self.state = orders(self.view)
        selected = self.mission.currentData()
        self.mission.blockSignals(True)
        self.mission.clear()
        for mid, row in self.state.missions.items():
            if mid not in self.state.finished:
                target = attack_for(self.view, row["attack_id"])["target_hex"]
                self.mission.addItem(f"{row['side'].title()} · {row['mission_kind'].upper()} · "
                                     f"{self.view.mapped_hex_reference(tuple(target))}", mid)
        if self.mission.findData(selected) >= 0:
            self.mission.setCurrentIndex(self.mission.findData(selected))
        self.mission.blockSignals(False)
        if self.phase == SUPPORT:
            if self.state.declaring:
                self.notice.setText(f"{self.state.declaring.title()} declares all missions. Review opposing interceptions with each declaration.")
            elif self.state.next_flyer:
                self.notice.setText(f"{self.state.next_flyer.title()} flies next.")
            elif self.state.random and not self.state.winner and self.state.missions:
                self.notice.setText("Both sides have declared. The phasing player calls the coin toss.")
            else:
                self.notice.setText("The phasing player chooses the order of air resolution. Finish all missions before advancing.")
        else:
            self.notice.setText({
                DECLARE: "Assign Offensive Supply from Supply Logistics, then confirm the final statuses here.",
                ISOLATION: "Review both sides' replacement LOS for participating units and hexes.",
                RESOLVE: "Review naval gunnery before rolling the selected ground combat.",
            }[self.phase])
        self.form.setRowVisible(self.side, self.phase == ISOLATION)
        self.form.setRowVisible(self.mission, self.phase == SUPPORT)
        self.form.setRowVisible(self.findings, self.phase in (ISOLATION, RESOLVE))
        self.form.setRowVisible(self.ruling, True)
        self.refresh_findings()

    def refresh_findings(self, *_):
        if not hasattr(self, "state"):
            return
        attack_id = self.attack.currentData()
        side = self.side.currentData()
        self.choices = {}
        self.los_paths = {}
        self.findings.setRowCount(0)
        if attack_id and self.phase in (ISOLATION, RESOLVE):
            attack = attack_for(self.view, attack_id)
            if self.phase == ISOLATION:
                subjects = isolation_subjects(self.view, attack, side, self.state.phasing)
                review = self.state.isolation.get((attack_id, side), {})
                prior = review.get("findings", {})
                self.los_paths = dict(review.get("los_paths", {}))
                values = ("LOS", "Isolated", "Air LOS", "Unknown")
            else:
                subjects = {mid: f"{row['side'].title()} · {row['strength']} factors" for mid, row in prepared_ngs(self.view, attack).items()}
                prior = self.state.ngs.get(attack_id, {}).get("findings", {})
                values = ("Apply", "Withhold")
            self.findings.setRowCount(len(subjects))
            self.findings.setVerticalHeaderLabels(list(subjects.values()))
            for index, key in enumerate(subjects):
                field = QComboBox()
                field.addItem("Select a finding", None)
                for value in values:
                    field.addItem(value, value)
                field.setCurrentIndex(max(0, field.findData(prior.get(key))))
                self.findings.setCellWidget(index, 0, field)
                self.choices[key] = field
                if key in self.los_paths:
                    field.setToolTip(self.los_path_label(self.los_paths[key]))
                if self.phase == ISOLATION:
                    field.currentIndexChanged.connect(lambda _, key=key: self.clear_los_evidence(key))
        self.refresh_buttons()

    def refresh_buttons(self, *_):
        state = self.state
        active = self.phase == SUPPORT
        mid = self.mission.currentData()
        selected = state.missions.get(mid, {})
        declared = active and state.declaring is not None
        coin = active and state.random and not state.winner and not state.declaring and bool(state.missions)
        for key, visible in {
            "confirm": not active and self.attack.currentData() is not None,
            "los": self.phase == ISOLATION and self.attack.currentData() is not None,
            "verified_los": self.phase == ISOLATION and self.attack.currentData() is not None,
            "profile_supply": self.phase == DECLARE and self.attack.currentData() is not None,
            "cas": declared and self.attack.currentData() is not None,
            "carpet": declared and state.declaring == state.phasing == "allied" and self.attack.currentData() is not None,
            "seal": declared, "heads": coin, "tails": coin,
            "launch": active and bool(mid) and mid not in state.launched and selected["side"] == state.next_flyer,
            "resolve": active and mid in state.launched and len(state.launched) == len(state.missions),
            "grounded": active and mid in state.launched and len(state.launched) == len(state.missions),
        }.items():
            self.form.setRowVisible(self.buttons[key], visible)

    def confirm(self):
        op = {DECLARE: "supply", ISOLATION: "isolation", RESOLVE: "ngs"}[self.phase]
        side = self.side.currentData() if op == "isolation" else self.state.phasing
        evidence = {"los_paths": self.los_paths} if self.phase == ISOLATION and self.los_paths else {}
        record_order(self.view, op, side, attack_id=self.attack.currentData(), ruling=self.ruling.text(),
                     findings={key: box.currentData() for key, box in self.choices.items()}, **evidence)

    def clear_los_evidence(self, key):
        self.los_paths.pop(key, None)
        self.choices[key].setToolTip("")

    def los_path_label(self, route):
        return " → ".join(self.view.mapped_hex_reference(tuple(site)) for site in route)

    def fill_verified_los(self):
        attack = attack_for(self.view, self.attack.currentData())
        unresolved = {key for key, box in self.choices.items() if box.currentData() in (None, "Unknown")}
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            routes = verified_replacement_routes(self.view, attack, self.side.currentData(), self.state.phasing, unresolved)
        finally:
            QApplication.restoreOverrideCursor()
        for key, path in routes.items():
            field = self.choices[key]
            field.setCurrentIndex(field.findData("LOS"))
            self.los_paths[key] = path
            field.setToolTip(self.los_path_label(path))
        if routes and not self.ruling.text().strip():
            self.ruling.setText("Verified replacement LOS under R16a 15.A.30 and 15.H.1.b. Other findings reviewed separately.")
        remaining = sum(key.startswith("unit:") and key not in routes for key in unresolved)
        self.status.setText(f"{len(routes)} counter(s) traced. {remaining} unresolved counter(s). Review the battle hexes separately.")

    def open_los(self):
        from game.supply_review import SupplyReviewDialog

        dialog = SupplyReviewDialog(self.view, self, recording=False)
        participant = next((key[5:] for key in self.choices if key.startswith("unit:")), None)
        if participant in dialog.rows:
            dialog.units.setCurrentItem(dialog.rows[participant])
        dialog.exec()

    def open_profile_supply(self):
        from game.supply_graph_dialog import SupplyRouteDialog

        attack = attack_for(self.view, self.attack.currentData())
        ids = attack["attacker_ids"]
        labels = [f"{self.view.units[uid]['name']} · {index + 1}" for index, uid in enumerate(ids)]
        label, accepted = QInputDialog.getItem(self, "Profiled Offensive Supply", "Ground attacker", labels, editable=False)
        if accepted:
            SupplyRouteDialog(self.view, ids[labels.index(label)], None, None, self, status="Offensive").exec()
            self.refresh()

    def declare(self, *, carpet):
        CloseAirSupportDialog(self.view, self, combat_declaration=(self.attack.currentData(), self.state.declaring),
                              carpet=carpet).exec()

    def seal(self):
        record_order(self.view, "seal", self.state.declaring)

    def coin(self, call):
        record_order(self.view, "coin", self.state.phasing, call=call)

    def launch(self):
        mid = self.mission.currentData()
        record_order(self.view, "launch", self.state.missions[mid]["side"], mission=mid)

    def grounded(self):
        record_order(self.view, "grounded", self.state.phasing, mission=self.mission.currentData(), ruling=self.ruling.text())

    def resolve(self):
        mid = self.mission.currentData()
        row = self.state.require_resolution(mid, self.state.phasing)
        if row["mission_kind"] == "cas":
            CloseAirSupport(self.view).record(row["attack_id"], row["side"], row["loads"],
                                              terrain_multiplier=row["terrain_multiplier"], ruling=row["ruling"],
                                              defense=row["defense"], mission_id=mid)
            return
        model = CarpetBombing(self.view)
        short = self.state.short_bombing.get(mid) or model.roll_short(mid)
        casualties = {}
        if short["loss"]:
            dialog = QDialog(self)
            dialog.setWindowTitle("Apply Short Bombing Losses")
            layout = QFormLayout(dialog)
            layout.addRow(QLabel(f"Allocate {short['loss']['value']} attacking combat factors of losses."))
            fields = {}
            for option in model.casualty_options(attack_for(self.view, row["attack_id"])):
                box = QComboBox()
                box.addItem("Keep", None)
                if option.reduction_loss is not None:
                    box.addItem(f"Reduce · {option.reduction_loss} CF", "reduce")
                box.addItem(f"Eliminate · {option.full_loss} CF", "eliminate")
                fields[option.unit_id] = box
                layout.addRow(option.name, box)
            controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            controls.accepted.connect(dialog.accept)
            controls.rejected.connect(dialog.reject)
            layout.addRow(controls)
            if not dialog.exec():
                return
            casualties = {uid: box.currentData() for uid, box in fields.items() if box.currentData()}
        cev, accepted = QInputDialog.getText(self, "Axis Combat Effectiveness",
                                             "Enter the reviewed Axis CEV after other modifiers, before carpet bombing.")
        if accepted:
            model.record(mid, casualties, axis_cev=cev)


class CarpetReviewDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Short Bombing Policy Review")
        form = QFormLayout(self)
        self.fields = {}
        for key, row in carpet_status(view)[0].items():
            field = QComboBox()
            field.addItem("Review the national contingent", None)
            field.addItem("Same national contingent (+2)", 2)
            field.addItem("Other national contingent (+5)", 5)
            self.fields[key] = field
            form.addRow(view.mapped_hex_reference(tuple(row["site"])), field)
        self.ruling = QLineEdit()
        form.addRow("National contingent evidence", self.ruling)
        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)
        button = QPushButton("Record Policy Roll")
        form.addRow(button)
        button.clicked.connect(self.record)

    def record(self):
        try:
            row = record_carpet_review(self.view, {key: field.currentData() for key, field in self.fields.items()},
                                       self.ruling.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        result = "Carpet bombing suspended" if row["suspended"] else "Carpet bombing may continue"
        self.status.setText(f"{row['roll']['value']} on percentile dice · {result}")
        self.sender().setEnabled(False)
