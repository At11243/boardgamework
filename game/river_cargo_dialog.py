"""Review ground cargo handling and planned river amphibious landings."""

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox

from game.river_cargo import RiverCargo
from maps.mapping_fields import terrain_component_verified
from rules.foundations import format_fraction
from rules.river_cargo import cargo_weight


class RiverCargoDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("River Cargo and Amphibious Landing")
        self.view = view
        form = QFormLayout(self)
        self.status = QLabel()
        self.status.setWordWrap(True)
        try:
            self.cargo = RiverCargo(view)
        except ValueError as error:
            self.status.setText(str(error))
            form.addRow(self.status)
            close = QPushButton("Close")
            close.clicked.connect(self.reject)
            form.addRow(close)
            return
        self.operation, self.unit, self.target, self.follow = QComboBox(), QComboBox(), QComboBox(), QComboBox()
        self.nation, self.lp, self.gsp = QComboBox(), QSpinBox(), QLineEdit("0")
        self.lp.setRange(0, 3)
        for nation in view.campaign_identity().nations_on(self.cargo.side):
            self.nation.addItem(nation["name"])
        self.planned_turn = QSpinBox()
        self.planned_turn.setRange(1, self.cargo.window[0])
        self.planned_turn.setValue(max(1, self.cargo.window[0] - 6))
        self.ruling = QLineEdit()
        self.convert = QCheckBox("Convert arriving LP to GSP at a port without a terminal")
        if self.cargo.window[2] == "combat_resolution":
            self.operation.addItem("Withdraw tactical landing to its flotilla", ("withdraw", None))
        else:
            self.operation.addItem("Load ground counter", ("load", None))
            self.operation.addItem("Unload at friendly bank", ("unload", None))
            if self.cargo.flotilla:
                self.operation.addItem("Combat-load for a planned assault", ("load", "assault"))
                self.operation.addItem("Combat-load for a tactical landing", ("load", "tactical"))
                self.operation.addItem("Execute amphibious landing", ("land", None))
            else:
                self.operation.addItem("Load LP or GSP stockpile", ("load", "stock"))
                self.operation.addItem("Unload LP or GSP consignment", ("unload", "stock"))
        self.target.setEditable(True)
        self.target.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.target.addItem("Select an enemy landing hex", None)
        for site, record in sorted(view.hexes.items()):
            props = view.map_definitions.get(site, {})
            if (record.get("owner_side") in {"axis", "allied"} - {self.cargo.side}
                    and terrain_component_verified(props) and props.get("surface") in ("Land", "Mixed land/water")):
                self.target.addItem(view.mapped_hex_reference(site), site)
        submit = QPushButton("Record River Cargo Operation")
        submit.clicked.connect(self.record)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.target.currentIndexChanged.connect(self.refresh_follow)
        used = sum(map(cargo_weight, self.cargo.manifest.values()))
        form.addRow("Carrier", QLabel(self.cargo.plan.unit["name"]))
        form.addRow("Cargo aboard", QLabel(f"{format_fraction(used)} of {self.cargo.capacity} SP"))
        form.addRow("Operation", self.operation)
        form.addRow("Counter or consignment", self.unit)
        form.addRow("Landing hex", self.target)
        form.addRow("Adjacent ground attack", self.follow)
        form.addRow("Game Turn the plan was recorded", self.planned_turn)
        form.addRow("Stockpile nation", self.nation)
        form.addRow("LP thirds", self.lp)
        form.addRow("GSP", self.gsp)
        form.addRow("River, cargo, or assault evidence", self.ruling)
        form.addRow(self.convert)
        form.addRow(self.status)
        form.addRow(submit)
        self.refresh()

    def refresh(self):
        operation, kind = self.operation.currentData()
        self.unit.clear()
        if kind == "stock":
            for uid, item in self.cargo.manifest.items():
                if item.get("kind") == "stock":
                    self.unit.addItem(f"{item['nation']} · {item['lp_thirds']}/3 LP and {item['gsp']} GSP", uid)
        else:
            for uid, unit in self.cargo.candidates(operation).items():
                self.unit.addItem(unit["name"], uid)
        stock_loading = kind == "stock" and operation == "load"
        self.convert.setVisible(kind == "stock" and operation == "unload")
        self.unit.setEnabled(not stock_loading)
        for control in (self.nation, self.lp, self.gsp):
            control.setEnabled(stock_loading)
        self.target.setEnabled(kind in ("assault", "tactical"))
        self.follow.setEnabled(kind == "tactical")
        self.planned_turn.setEnabled(kind == "assault")
        self.refresh_follow()
        if kind == "assault":
            self.status.setText("Confirm the written plan, port, supply, and first-segment readiness in the evidence.")
        elif kind == "tactical":
            self.status.setText("Choose the adjacent hex additional friendly troops will attack this Combat Phase.")
        elif operation == "land":
            self.status.setText("Confirm the printed river or lake landing approach and that this is the start of Ground Movement.")
        else:
            self.status.clear()

    def refresh_follow(self):
        self.follow.clear()
        self.follow.addItem("Select the ground attack hex", None)
        if self.operation.currentData()[1] == "tactical" and (target := self.target.currentData()):
            enemies = self.view.enemy_ground_hexes(self.cargo.side, self.cargo.plan.definitions)
            for site in sorted(self.cargo.plan.routes.rail.neighbors(tuple(target)).keys() & enemies):
                self.follow.addItem(self.view.mapped_hex_reference(site), site)

    def record(self):
        try:
            cargo = RiverCargo(self.view)
            if cargo.carrier != self.cargo.carrier or cargo.site != self.cargo.site:
                raise ValueError("The carrier changed. Reopen the dialog to review the operation.")
            operation, kind = self.operation.currentData()
            if kind == "stock":
                cargo.record_stock(operation, stock_id=self.unit.currentData(), nation=self.nation.currentText(),
                                   lp_thirds=self.lp.value(), gsp=self.gsp.text(), ruling=self.ruling.text(),
                                   convert=operation == "unload" and self.convert.isChecked())
            else:
                assault = kind in ("assault", "tactical")
                target = self.target.currentData() if assault else None
                if assault and (target is None or self.target.currentText() != self.target.itemText(self.target.currentIndex())):
                    raise ValueError("Choose the enemy landing hex.")
                follow = self.follow.currentData() if kind == "tactical" else None
                if kind == "tactical" and follow is None:
                    raise ValueError("Choose the adjacent ground attack hex.")
                cargo.record(operation, self.unit.currentData(), ruling=self.ruling.text(),
                             target=tuple(target) if target else None, planned_turn=self.planned_turn.value(),
                             follow_through=tuple(follow) if follow else None)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
