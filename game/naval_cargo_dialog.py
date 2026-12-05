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
        self.nsp_shipment = QComboBox()
        self.lc = QComboBox()
        self.beach, self.sea, self.cliff = (QComboBox() for _ in range(3))
        for site in self.model.landing_beaches(state, side):
            self.beach.addItem(view.mapped_hex_reference(site), site)
        self.sea.addItem("Use recorded sea condition", None)
        for sea in ("Calm", "Rough", "Stormy"):
            self.sea.addItem(sea, sea)
        for label, cliff in (("Use reviewed shoreline", None), ("No coastal cliff", False), ("Coastal cliff", True)):
            self.cliff.addItem(label, cliff)
        self.terminal_handling = QComboBox()
        self.terminal_handling.addItem("Select reviewed handling", None)
        self.terminal_handling.addItem("Ordinary cargo", False)
        self.terminal_handling.addItem("Heavy equipment", True)
        self.terminals = set()
        self.lp, self.gsp, self.ruling, self.status = QSpinBox(), QLineEdit("0"), QLineEdit(), QLabel()
        self.fuel_points, self.base_nsp = QLineEdit(), QSpinBox()
        self.base_nsp.setRange(1, 99)
        self.theatre = QLineEdit("Barbarossa")
        self.convert = QCheckBox("Convert arriving LP to GSP at a port without a terminal")
        self.manifest = self.model.manifest(state) if state["port"] else self.model.landing_cargo(state)
        self.tender = QComboBox()
        self.barge = QComboBox()
        self.barge.addItem("Ordinary NSP lift", None)
        barges = self.model.barge_lift(state) if state["port"] else self.model.empty_barges(state)
        for uid, lift in barges.items():
            self.barge.addItem(f"{view.units[uid]['name']} · {lift} SP", uid)
        if "Convoy" in state["kind"]:
            self.tender.addItem("NSP tanker lift", None)
        for uid, ship in self.model.tanker_tenders(state).items():
            self.tender.addItem(f"{ship['name']} · Type ST (15 FP)", uid)
        self.lp.setRange(0, 999)
        self.status.setWordWrap(True)
        if state["port"]:
            if "Convoy" in state["kind"]:
                self.operation.addItem("Embark ground unit", "unit")
                self.operation.addItem("Load supplies", "stock")
            self.operation.addItem("Load tanker fuel", "fuel")
            if "Convoy" in state["kind"]:
                self.operation.addItem("Load dedicated naval base stores", "base_stores")
            self.operation.addItem("Unload a consignment", "unload")
        else:
            if self.manifest and self.beach.count():
                self.operation.addItem("Unload ground cargo at a friendly beach", "land")
            transfers = self.model.tranship_cargo(state)
            landing_craft = self.model.lc_lift(state)
            if transfers and barges:
                self.operation.addItem("Transfer ground cargo from NSPs to a barge", "tranship")
                self.barge.setCurrentIndex(1)
            if landing_craft and self.beach.count() and any(not cargo["heavy"] for cargo in transfers.values()):
                self.operation.addItem("Transfer and land light ground cargo using an LC", "land_lc")
                for uid, capacity in landing_craft.items():
                    self.lc.addItem(f"{view.units[uid]['name']} · {capacity} SP", uid)
            for reference, cargo in transfers.items():
                self.nsp_shipment.addItem(view.units[cargo["unit_id"]]["name"], reference)
        for uid, unit in view.units.items():
            if unit["hex_key"] != view.selected_hex_key:
                continue
            try:
                _, cargo, _ = self.model.ground_cargo(uid, side)
            except ValueError:
                continue
            if cargo.get("terminal"):
                self.terminals.add(uid)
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
            if carrier := cargo.get("landing_barge"):
                label += f" · aboard {view.units[carrier]['name']}"
            self.shipment.addItem(label, ref)
        for row in view.campaign_identity().nations_on(side):
            self.nation.addItem(row["name"])
        self.form = QFormLayout(self)
        for label, field in (("Action", self.operation), ("Ground unit or packed terminal", self.unit),
                             ("Terminal handling", self.terminal_handling), ("Aboard", self.shipment),
                             ("Aboard NSPs", self.nsp_shipment),
                             ("Supply nation", self.nation), ("LP thirds", self.lp), ("GSP", self.gsp), ("Replacement theatre", self.theatre),
                             ("Supply carrier", self.barge), ("Landing craft", self.lc), ("Tanker lift", self.tender),
                             ("Fuel Points", self.fuel_points),
                             ("NSPs of base stores", self.base_nsp), ("Beach", self.beach),
                             ("Sea condition", self.sea), ("Coastal cliff", self.cliff),
                             ("Cargo and site evidence", self.ruling)):
            self.form.addRow(label, field)
        self.form.addRow(self.status)
        self.form.addRow(self.convert)
        button = QPushButton("Record Cargo")
        button.clicked.connect(self.apply)
        self.form.addRow(button)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.unit.currentIndexChanged.connect(self.refresh)
        self.barge.currentIndexChanged.connect(self.refresh)
        self.shipment.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        kind = self.operation.currentData()
        for field, value in ((self.unit, "unit"), (self.lc, "land_lc"),
                             (self.gsp, "stock"), (self.fuel_points, "fuel"), (self.tender, "fuel"),
                             (self.base_nsp, "base_stores")):
            self.form.setRowVisible(field, kind == value)
        self.form.setRowVisible(self.shipment, kind in ("unload", "land"))
        self.form.setRowVisible(self.nsp_shipment, kind in ("tranship", "land_lc"))
        self.form.setRowVisible(self.beach, kind in ("land", "land_lc"))
        self.form.setRowVisible(self.cliff, kind in ("land", "land_lc"))
        self.form.setRowVisible(self.sea, kind in ("land", "land_lc", "tranship"))
        self.form.setRowVisible(self.terminal_handling, kind == "unit" and self.unit.currentData() in self.terminals)
        self.form.setRowVisible(self.barge, self.barge.count() > 1 and
                                (kind in ("stock", "tranship") or kind == "unit" and self.unit.currentData() not in self.terminals))
        self.form.setRowVisible(self.lp, kind == "stock")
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
            if kind == "land":
                self.model.land_ground(self.group, self.shipment.currentData(), self.beach.currentData(),
                                       ruling=self.ruling.text(), sea=self.sea.currentData(), cliff=self.cliff.currentData())
            elif kind == "land_lc":
                self.model.land_ground(self.group, self.nsp_shipment.currentData(), self.beach.currentData(),
                                       ruling=self.ruling.text(), sea=self.sea.currentData(), cliff=self.cliff.currentData(),
                                       landing_craft=self.lc.currentData())
            elif kind == "tranship":
                self.model.tranship_ground(self.group, self.nsp_shipment.currentData(), self.barge.currentData(),
                                          ruling=self.ruling.text(), sea=self.sea.currentData())
            else:
                self.model.record(self.group, operation="unload" if kind == "unload" else "load", ruling=self.ruling.text(),
                                  unit_id=uid, cargo_id=self.shipment.currentData(), nation=self.nation.currentText(),
                                  lp_thirds=self.lp.value(),
                                  gsp=self.gsp.text(), theatre=self.theatre.text(),
                                  fuel_points=self.fuel_points.text() if kind == "fuel" else None,
                                  tender_id=self.tender.currentData() if kind == "fuel" else None,
                                  base_nsp=self.base_nsp.value() if kind == "base_stores" else None,
                                  terminal_heavy=self.terminal_handling.currentData() if uid in self.terminals else None,
                                  barge_id=self.barge.currentData() if self.form.isRowVisible(self.barge) else None,
                                  convert=self.form.isRowVisible(self.convert) and self.convert.isChecked())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
