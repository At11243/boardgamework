"""Player controls for submarine deployments, contact and combat."""

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox

from game.submarine_patrol import SubmarinePatrols, consolidations, patrol_book, submarine_intelligence
from rules.naval_task_groups import screened_escort_carriers


class SubmarinePatrolDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.patrols = SubmarinePatrols(view)
        self.setWindowTitle("Submarine Patrols")
        self.resize(550, 380)
        form = QFormLayout(self)
        self.ship, self.operation, self.mode, self.group, self.target, self.sea = (QComboBox() for _ in range(6))
        self.partner, self.loss = QComboBox(), QComboBox()
        for uid, unit in view.units.items():
            try:
                self.patrols.rating(uid)
            except ValueError:
                continue
            self.ship.addItem(unit["name"], uid)
        for uid, loss in consolidations(view).items():
            name = next(change["before"]["name"] for change in loss["counter_changes"] if change["unit_id"] == uid)
            self.ship.addItem(f"{name} · consolidation due GT {loss['window'][0] + 3}", uid)
        for caption, op in (("Deploy to selected hex", "deploy"), ("Return to selected port", "return"),
                            ("Receive consolidated flotilla at selected port", "consolidate"),
                            ("Replenish extended patrol at sea", "replenish"), ("Coordinate reduced flotillas", "coordinate"),
                            ("Flotilla attempts to spot task group", "spot"), ("Task group checks for submarine", "detect"),
                            ("Evade detected submarine", "evade"),
                            ("Shadow spotted convoy", "shadow"), ("Resolve naval ASW", "asw"), ("Fire torpedoes", "attack")):
            self.operation.addItem(caption, op)
        for caption, mode in (("Normal", "normal"), ("Forward tender base", "forward"),
                              ("Extended Supply", "extended_supply"), ("Extended Range", "extended_range")):
            self.mode.addItem(caption, mode)
        self.sea.addItem("Use recorded sea condition", None)
        for condition in ("Calm", "Rough", "Stormy"):
            self.sea.addItem(condition, condition)
        self.route, self.evidence, self.support = QLineEdit(), QLineEdit(), QComboBox()
        self.route.setPlaceholderText("Sea zones in order, separated by commas")
        self.support.addItem("None", None)
        for uid, unit in view.units.items():
            definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
            if any(face.get("ship_type") in ("ASR", "ST") for face in definition.get("naval", {}).values()):
                self.support.addItem(unit["name"], uid)
        self.reduced = QCheckBox("The selected submarine face is reduced strength")
        self.relocate = QCheckBox("On reduction, place the flotilla at the selected offshore anchor")
        self.modifier, self.critical, self.attempts = QSpinBox(), QSpinBox(), QSpinBox()
        self.modifier.setRange(-30, 30)
        self.critical.setRange(-30, 30)
        self.attempts.setRange(0, 99)
        self.attempts.setSpecialValueText("All available attempts")
        self.position, self.feedback = QLabel(), QLabel()
        self.feedback.setWordWrap(True)
        for label, widget in (("Submarine", self.ship), ("Patrol state", self.position), ("Operation", self.operation),
                              ("Second reduced flotilla", self.partner), ("Owner's choice for a paired loss", self.loss),
                              ("Deployment", self.mode), ("Reviewed sea route", self.route), ("Support vessel", self.support),
                              ("Opposing group", self.group), ("Target ship", self.target), ("Sea condition", self.sea),
                              ("Other chart modifiers", self.modifier), ("Critical hit DRM", self.critical),
                              ("Torpedo attempts", self.attempts), ("Reviewed orders or chart evidence", self.evidence)):
            form.addRow(label, widget)
        form.addRow(self.reduced)
        form.addRow(self.relocate)
        form.addRow(self.feedback)
        button = QPushButton("Commit Submarine Operation")
        form.addRow(button)
        button.clicked.connect(self.record)
        self.ship.currentIndexChanged.connect(self.refresh)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.group.currentIndexChanged.connect(self.fill_targets)
        self.refresh()

    def refresh(self, *_):
        uid = self.ship.currentData()
        op = self.operation.currentData()
        states, pairs = patrol_book(self.view)
        state = states.get(uid)
        peer = pairs.get(uid) or next((lead for lead, member in pairs.items() if member == uid), None)
        self.partner.clear()
        for other in self.patrols.coordination_options(uid) if op == "coordinate" else ():
            self.partner.addItem(self.view.units[other]["name"], other)
        self.loss.clear()
        self.loss.addItem("Choose the flotilla to lose if hit", None)
        if uid in pairs:
            for member in (uid, pairs[uid]):
                self.loss.addItem(self.view.units[member]["name"], member)
        escape = self.patrols.port_escape(uid)
        if escape:
            position = f"Escaped at sea · {escape['payload']['zone']}"
        elif state and state["active"]:
            position = f"On patrol · {state['zone']} · {state['mode'].replace('_', ' ')}"
        elif state:
            release = state["refit_release"]
            position = f"In port · Ready Game Turn {release[0]}, Player Turn {release[1] + 1}"
        else:
            position = "No deployment recorded"
        self.position.setText(position)
        if peer:
            self.position.setText(f"{self.position.text()} | Coordinated with {self.view.units[peer]['name']}")
        encounter = op not in ("deploy", "return", "consolidate", "replenish", "coordinate")
        for widget, visible in ((self.mode, op == "deploy"), (self.route, op in ("deploy", "return")),
                                (self.support, op == "replenish" or op == "deploy" and self.mode.currentData() in ("forward", "extended_supply")),
                                (self.reduced, op == "deploy"), (self.group, encounter),
                                (self.relocate, op == "asw" and not peer), (self.partner, op == "coordinate"),
                                (self.loss, op == "asw" and uid in pairs),
                                (self.sea, encounter and op != "evade"),
                                (self.modifier, op in ("spot", "detect", "asw", "attack")), (self.target, op == "attack"),
                                (self.critical, op == "attack"), (self.attempts, op == "attack")):
            self.layout().setRowVisible(widget, visible)
        previous = self.group.currentData()
        self.group.clear()
        intelligence = submarine_intelligence(self.view)
        window = self.view.movement_window()
        for group_id, group in self.patrols.targets(uid).items():
            contact = (state and group["zone"] == state["zone"] and intelligence.submarine_contact(
                window, self.patrols.groups.group_side(group_id), (uid, pairs.get(uid))))
            label = " | Intelligence contact" if contact else ""
            self.group.addItem(f"{group['name']} | {group['zone']}{label}", group_id)
        if previous:
            self.group.setCurrentIndex(max(0, self.group.findData(previous)))
        self.fill_targets()

    def fill_targets(self, *_):
        self.target.clear()
        group = self.patrols.groups.states().get(self.group.currentData(), {})
        screened = screened_escort_carriers(group) if group else set()
        for uid in group.get("members", ()):
            if uid in screened:
                continue
            self.target.addItem(self.view.units[uid]["name"], uid)

    def record(self):
        uid, op = self.ship.currentData(), self.operation.currentData()
        ruling = self.evidence.text()
        try:
            if op == "deploy":
                self.patrols.deploy(uid, self.view.selected_hex_key, self.route.text().split(","), self.mode.currentData(), ruling,
                                    support=self.support.currentData(), reduced=self.reduced.isChecked())
            elif op == "return":
                self.patrols.return_to_port(uid, self.view.selected_hex_key, self.route.text().split(","), ruling)
            elif op == "consolidate":
                self.patrols.consolidate(uid, self.view.selected_hex_key, ruling)
            elif op == "coordinate":
                self.patrols.coordinate(uid, self.partner.currentData(), ruling)
            elif op == "replenish":
                self.patrols.replenish(uid, self.support.currentData(), ruling)
            else:
                row = self.patrols.encounter(uid, self.group.currentData(), op, ruling, sea=self.sea.currentData(),
                                             modifier=self.modifier.value(), target=self.target.currentData(),
                                             attacks=self.attempts.value(), critical_drm=self.critical.value(),
                                             reduced_site=self.view.selected_hex_key if not self.relocate.isHidden() and self.relocate.isChecked() else None,
                                             loss_uid=self.loss.currentData())
                findings = str(row["result"]) if "result" in row else f"{row['torpedoes']['hits']} hits" if op == "attack" else "Recorded"
                self.feedback.setText(findings)
                self.refresh()
                return
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()
