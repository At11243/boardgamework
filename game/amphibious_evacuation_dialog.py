"""Campaign entry point for declaring, embarking, and receiving evacuations."""

from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox

from game.amphibious_evacuation import AmphibiousEvacuation
from rules.amphibious_evacuation import EVACUATION_INITIAL
from rules.naval_task_groups import TASK_GROUP_WINDOWS


class AmphibiousEvacuationDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Amphibious Evacuation")
        self.view = view
        form = QFormLayout(self)
        self.status = QLabel()
        self.status.setWordWrap(True)
        try:
            self.evacuation = AmphibiousEvacuation(view)
        except ValueError as error:
            self.status.setText(str(error))
            form.addRow(self.status)
            close = QPushButton("Close")
            close.clicked.connect(self.reject)
            form.addRow(close)
            return
        self.operation, self.beach, self.group, self.cargo = (QComboBox() for _ in range(4))
        self.nation, self.service, self.theatre = QComboBox(), QLineEdit(), QLineEdit()
        self.ruling = QLineEdit()
        self.lc = QSpinBox()
        self.lc.setRange(0, 99)
        self.storm_throughput = QComboBox()
        self.storm_throughput.addItem("Choose the reviewed throughput", None)
        self.storm_throughput.addItem("Half beach throughput", "half")
        self.storm_throughput.addItem("Full shipping lift", "full")
        self.cost = {branch: QLineEdit() for branch in ("infantry", "armour", "artillery")}
        for control in self.cost.values():
            control.setPlaceholderText("Use the reviewed chart when blank")
        self.die = QSpinBox()
        self.die.setRange(0, 10)
        self.die.setSpecialValueText("Roll with campaign dice")
        phase = self.evacuation.window[2]
        if phase in EVACUATION_INITIAL:
            self.operation.addItem("Declare evacuation at selected beach", "declare")
            self.operation.addItem("Review abandoned enemy equipment", "capture")
        if phase in TASK_GROUP_WINDOWS:
            self.operation.addItem("Embark from a declared beach", "embark")
        if phase == "pursuit_movement":
            self.operation.addItem("Discharge survivors at friendly port", "arrive")
        for nation in view.campaign_identity().nations_on(self.evacuation.side):
            self.nation.addItem(nation["name"])
        self.rows = {}
        form.addRow("Operation", self.operation)
        fields = [("Declared beach", self.beach), ("Convoy", self.group), ("Counter or consignment", self.cargo),
                  ("LC capacity assigned to equipment rescue", self.lc), ("Stormy embarkation", self.storm_throughput),
                  *((f"Reviewed {branch.title()} SRP cost", widget) for branch, widget in self.cost.items()),
                  ("Capturing nation", self.nation), ("Capturing service", self.service), ("Replacement pool theatre", self.theatre),
                  ("Capture die", self.die), ("Beach, route, or equipment evidence", self.ruling)]
        for label, widget in fields:
            form.addRow(label, widget)
            self.rows[widget] = form.labelForField(widget)
        form.addRow(self.status)
        submit = QPushButton("Record Evacuation Operation" if self.operation.count() else "Close")
        submit.clicked.connect(self.record if self.operation.count() else self.reject)
        form.addRow(submit)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.beach.currentIndexChanged.connect(self.refresh_cargo)
        self.group.currentIndexChanged.connect(self.refresh_cargo)
        self.refresh()

    def refresh(self):
        operation = self.operation.currentData()
        embark, capture, arrive = (operation == name for name in ("embark", "capture", "arrive"))
        visible = {self.ruling} if operation else set()
        if embark:
            visible.update((self.beach, self.group, self.cargo, self.lc, *self.cost.values()))
        if capture:
            visible.update((self.cargo, self.nation, self.service, self.theatre, self.die))
        if arrive:
            visible.update((self.group, self.cargo, self.theatre))
        for widget, label in self.rows.items():
            widget.setVisible(widget in visible)
            label.setVisible(widget in visible)
        self.beach.clear()
        if embark:
            for site in sorted(self.evacuation.declarations()):
                self.beach.addItem(self.view.mapped_hex_reference(site), site)
        self.group.clear()
        if embark or arrive:
            for uid, group in self.evacuation.groups.states().items():
                if self.evacuation.groups.group_side(uid) == self.evacuation.side and group["port"] == arrive and group["members"]:
                    self.group.addItem(group["name"], uid)
        self.refresh_cargo()
        if embark:
            return
        if operation == "declare":
            selected = self.view.selected_hex_key
            self.status.setText(f"Beach: {self.view.mapped_hex_reference(selected)}" if selected else "Select a beach on the campaign map.")
        elif arrive:
            self.status.setText("Sail to a friendly port and choose the theatre that receives the surviving SRPs.")
        elif capture:
            self.status.setText("Confirm control of the beach and which friendly service captured the abandoned equipment.")
        else:
            self.status.setText("Use the Initial Phase to declare an evacuation and your naval segments to embark or discharge survivors.")

    def refresh_cargo(self):
        self.cargo.clear()
        operation = self.operation.currentData()
        if operation == "embark":
            if site := self.beach.currentData():
                for uid, unit in self.evacuation.ground_at(tuple(site)).items():
                    self.cargo.addItem(unit["name"], uid)
            group = self.evacuation.groups.states().get(self.group.currentData())
            sea = self.evacuation.sea_condition(group) if group else None
            for widget in (self.storm_throughput, self.rows[self.storm_throughput]):
                widget.setVisible(sea == "Stormy")
            if sea != "Stormy":
                self.storm_throughput.setCurrentIndex(0)
            guidance = "Sail the convoy to the adjacent water anchor in the first naval segment. Confirm the beach approach and any LC assignments."
            if sea == "Stormy":
                guidance = "Stormy seas. Record the player ruling for beach embarkation and throughput."
            elif sea == "Rough":
                guidance = f"Rough seas reduce beach cargo throughput by 10%. {guidance}"
            elif sea:
                guidance = f"{sea} seas. {guidance}"
            elif group:
                guidance = f"Sea conditions unrecorded. {guidance}"
            self.status.setText(guidance)
        elif operation == "arrive" and (group := self.group.currentData()):
            for uid, item in self.evacuation.groups.states()[group].get("cargo", {}).items():
                if item.get("evacuation"):
                    self.cargo.addItem(f"{item['nation']} · {item['sp']} SRP", uid)
        elif operation == "capture":
            for ref, row in self.evacuation.eligible_captures().items():
                site = self.view.mapped_hex_reference(tuple(row["site"]))
                self.cargo.addItem(f"{site} · {row['left']['armour']} Armour, {row['left']['artillery']} Artillery SRP", ref)

    def record(self):
        try:
            evacuation = AmphibiousEvacuation(self.view)
            if evacuation.window != self.evacuation.window:
                raise ValueError("The turn or phase has changed. Reopen this dialog.")
            operation, ruling = self.operation.currentData(), self.ruling.text()
            if operation == "declare":
                evacuation.declare(self.view.selected_hex_key, ruling)
            elif operation == "embark":
                basis = {branch: field.text().strip() for branch, field in self.cost.items()}
                reviewed = {**{branch: value or "0" for branch, value in basis.items()}, "heavy_armour": "0"}
                evacuation.embark(self.group.currentData(), tuple(self.beach.currentData() or ()), self.cargo.currentData(),
                                   landing_craft=self.lc.value(), ruling=ruling, basis=reviewed if any(basis.values()) else None,
                                   storm_throughput=self.storm_throughput.currentData())
            elif operation == "arrive":
                evacuation.arrive(self.group.currentData(), self.cargo.currentData(), self.theatre.text(), ruling)
            elif operation == "capture":
                evacuation.capture(self.cargo.currentData(), nation=self.nation.currentText(), service=self.service.text(),
                                    theatre=self.theatre.text(), ruling=ruling,
                                    manual_faces=[self.die.value() % 10] if self.die.value() else None)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
