"""Load or unload a consignment through the selected convoy."""
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox
from game.naval_cargo import NavalCargo


class NavalCargoDialog(QDialog):
    def __init__(self, view, group, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Convoy Cargo")
        self.model, self.group = NavalCargo(view), group
        side = self.model.groups.group_side(group)
        state = self.model.groups.states()[group]
        self.operation, self.unit, self.shipment, self.nation = (QComboBox() for _ in range(4))
        self.lp, self.gsp, self.ruling, self.status = QSpinBox(), QLineEdit("0"), QLineEdit(), QLabel()
        self.fuel_points, self.base_nsp = QLineEdit(), QSpinBox()
        self.base_nsp.setRange(1, 99)
        self.theatre = QLineEdit("Barbarossa")
        self.convert = QCheckBox("Convert arriving LP to GSP at a port without a terminal")
        self.manifest = self.model.manifest(state)
        self.tender = QComboBox()
        if "Convoy" in state["kind"]:
            self.tender.addItem("NSP tanker lift", None)
        for uid, ship in self.model.tanker_tenders(state).items():
            self.tender.addItem(f"{ship['name']} · Type ST (15 FP)", uid)
        self.lp.setRange(0, 999)
        self.status.setWordWrap(True)
        if "Convoy" in state["kind"]:
            self.operation.addItem("Embark ground unit", "unit")
            self.operation.addItem("Load supplies", "stock")
        self.operation.addItem("Load tanker fuel", "fuel")
        if "Convoy" in state["kind"]:
            self.operation.addItem("Load dedicated naval base stores", "base_stores")
        self.operation.addItem("Unload a consignment", "unload")
        for uid, unit in view.units.items():
            if unit["hex_key"] != view.selected_hex_key:
                continue
            try:
                self.model.ground_cargo(uid, side)
            except ValueError:
                continue
            self.unit.addItem(unit["name"], uid)
        for ref, cargo in self.manifest.items():
            if cargo["kind"] == "unit":
                label = view.units[cargo["unit_id"]]["name"]
            elif cargo["kind"] == "srp":
                label = f"{cargo['nation'].title()} · {cargo['service']} · {cargo['sp']} surviving SRPs"
            elif cargo["kind"] == "fuel":
                label = f"{cargo['nation'].title()} · {cargo['fuel_points']} FP"
            elif cargo["kind"] == "base_stores":
                label = f"Dedicated naval base stores · {cargo['nsp']} NSP"
            else:
                label = f"{cargo['nation'].title()} · {cargo['lp_thirds']} LP thirds · {cargo['gsp']} GSP"
            self.shipment.addItem(label, ref)
        for row in view.campaign_identity().nations_on(side):
            self.nation.addItem(row["name"])
        self.form = QFormLayout(self)
        for label, field in (("Action", self.operation), ("Ground unit", self.unit), ("Aboard", self.shipment),
                             ("Supply nation", self.nation), ("LP thirds", self.lp), ("GSP", self.gsp), ("Replacement theatre", self.theatre),
                             ("Tanker lift", self.tender), ("Fuel Points", self.fuel_points), ("NSPs of base stores", self.base_nsp),
                             ("Port, cargo and movement evidence", self.ruling)):
            self.form.addRow(label, field)
        self.form.addRow(self.status)
        self.form.addRow(self.convert)
        button = QPushButton("Record Cargo")
        button.clicked.connect(self.apply)
        self.form.addRow(button)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.shipment.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        kind = self.operation.currentData()
        for field, value in ((self.unit, "unit"), (self.shipment, "unload"),
                             (self.lp, "stock"), (self.gsp, "stock"), (self.fuel_points, "fuel"), (self.tender, "fuel"),
                             (self.base_nsp, "base_stores")):
            self.form.setRowVisible(field, kind == value)
        self.form.setRowVisible(self.nation, kind in ("stock", "fuel", "base_stores"))
        cargo = self.manifest.get(self.shipment.currentData(), {})
        self.form.setRowVisible(self.theatre, kind == "unload" and cargo.get("kind") == "srp")
        self.form.setRowVisible(self.convert, kind == "unload" and bool(cargo.get("lp_thirds")))

    def apply(self):
        kind = self.operation.currentData()
        uid = self.unit.currentData() if kind == "unit" else None
        if kind == "unit" and uid is None:
            self.status.setText("Choose an eligible ground unit at this port.")
            return
        try:
            self.model.record(self.group, operation="unload" if kind == "unload" else "load", ruling=self.ruling.text(),
                              unit_id=uid, cargo_id=self.shipment.currentData(), nation=self.nation.currentText(),
                              lp_thirds=self.lp.value(), gsp=self.gsp.text(), theatre=self.theatre.text(),
                              fuel_points=self.fuel_points.text() if kind == "fuel" else None,
                              tender_id=self.tender.currentData() if kind == "fuel" else None,
                              base_nsp=self.base_nsp.value() if kind == "base_stores" else None,
                              convert=self.form.isRowVisible(self.convert) and self.convert.isChecked())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
