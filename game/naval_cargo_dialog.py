"""Load or unload a consignment through the selected convoy."""
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox
from game.naval_cargo import NavalCargo
from rules.turn_sequence import phasing_side


class NavalCargoDialog(QDialog):
    def __init__(self, view, group, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Convoy Cargo")
        self.model, self.group = NavalCargo(view), group
        side = phasing_side(view.turn_state)
        state = self.model.groups.states()[group]
        self.operation, self.unit, self.shipment, self.nation = (QComboBox() for _ in range(4))
        self.lp, self.gsp, self.ruling, self.status = QSpinBox(), QLineEdit("0"), QLineEdit(), QLabel()
        self.theatre = QLineEdit("Barbarossa")
        self.manifest = state.get("cargo", {})
        self.lp.setRange(0, 999)
        self.status.setWordWrap(True)
        self.operation.addItem("Embark ground unit", "unit")
        self.operation.addItem("Load supplies", "stock")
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
            else:
                label = f"{cargo['nation'].title()} · {cargo['lp_thirds']} LP thirds · {cargo['gsp']} GSP"
            self.shipment.addItem(label, ref)
        for row in view.player_setup["nations"]:
            if row["allegiance"] == side:
                self.nation.addItem(row["name"])
        self.form = QFormLayout(self)
        for label, field in (("Action", self.operation), ("Ground unit", self.unit), ("Aboard", self.shipment),
                             ("Supply nation", self.nation), ("LP thirds", self.lp), ("GSP", self.gsp), ("Replacement theatre", self.theatre),
                             ("Port, cargo and movement evidence", self.ruling)):
            self.form.addRow(label, field)
        self.form.addRow(self.status)
        button = QPushButton("Record Cargo")
        button.clicked.connect(self.apply)
        self.form.addRow(button)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.shipment.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        kind = self.operation.currentData()
        for field, value in ((self.unit, "unit"), (self.shipment, "unload"), (self.nation, "stock"),
                             (self.lp, "stock"), (self.gsp, "stock")):
            self.form.setRowVisible(field, kind == value)
        self.form.setRowVisible(self.theatre, kind == "unload" and self.manifest.get(self.shipment.currentData(), {}).get("kind") == "srp")

    def apply(self):
        kind = self.operation.currentData()
        uid = self.unit.currentData() if kind == "unit" else None
        if kind == "unit" and uid is None:
            self.status.setText("Choose an eligible ground unit at this port.")
            return
        try:
            self.model.record(self.group, operation="unload" if kind == "unload" else "load", ruling=self.ruling.text(),
                              unit_id=uid, cargo_id=self.shipment.currentData(), nation=self.nation.currentText(),
                              lp_thirds=self.lp.value(), gsp=self.gsp.text(), theatre=self.theatre.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
