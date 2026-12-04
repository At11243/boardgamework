"""Stock balances, national issues, capture, and rail freight."""

from fractions import Fraction

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem)

from game.resource_logistics import ResourceLogistics
from game.supply_graph_dialog import supply_hex
from rules.foundations import format_fraction, to_fraction
from rules.rail import GAUGES
from rules.resources import INITIAL, NAVAL_BASE_NSP, NAVAL_WINDOWS, RAIL_WINDOW, german_lp_issue, german_lp_pool
from rules.sides import nationality_key
from rules.turn_sequence import phasing_side


class ResourceLogisticsDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view, self.model = view, ResourceLogistics(view)
        self.setWindowTitle("Resource Ledger")
        self.resize(680, 420)
        self.form = QFormLayout(self)
        self.operation, self.nation, self.recipient, self.gauge, self.authority = (QComboBox() for _ in range(5))
        self.carrier, self.service, self.command = QComboBox(), QComboBox(), QComboBox()
        self.site, self.destination, self.lp, self.gsp, self.evidence = (QLineEdit() for _ in range(5))
        self.fuel_points, self.water_link = QLineEdit(), QLineEdit()
        self.water_link.setPlaceholderText("Printed hexes in travel order, separated by commas")
        self.naval_supplied = QCheckBox("The port is unisolated and in General Supply")
        self.naval_system = QComboBox()
        self.naval_system.addItem("Continental", "continental")
        self.naval_system.addItem("Overseas", "overseas")
        self.convert_river_lp = QCheckBox("Convert arriving LP at a port without a Supply Terminal")
        self.confirm_start = QCheckBox("Confirm turn-start railway ownership")
        self.external = QCheckBox("Use the off-map source and receipt hex cited in the OB")
        self.isolated = QCheckBox("The selected airbase or port is isolated")
        self.isolated.setChecked(True)
        self.active_operations = QCheckBox("Confirm active Bulgarian combat operations")
        self.units = QListWidget()
        self.units.setMaximumHeight(136)
        self.balance, self.feedback = QLabel(), QLabel()
        self.balance.setWordWrap(True)
        self.feedback.setWordWrap(True)
        self.lp.setText("0")
        self.gsp.setText("0")
        self.site.setPlaceholderText("Printed hex reference, including map region")
        self.destination.setPlaceholderText("Printed hex reference, including map region")
        if view.selected_hex_key:
            self.site.setText(view.mapped_hex_reference(view.selected_hex_key))
        phase = view.movement_window()[2]
        if phase in INITIAL:
            for label, operation in (("Generate National GSP", "produce"), ("Record scenario LP allowance", "allowance"),
                                     ("Resolve captured stockpile", "capture"), ("Transfer authorized Allied GSP", "aid"),
                                     ("Receive authorized Fuel Points", "fuel_receipt")):
                self.operation.addItem(label, operation)
        if phase == RAIL_WINDOW:
            self.operation.addItem("Deliver rail freight", "rail")
            self.operation.addItem("Load Quartermaster freight", "qm_load")
            self.operation.addItem("Unload Quartermaster freight", "qm_unload")
            self.operation.addItem("Deliver River Quartermaster freight", "rqm")
        if phase in (*INITIAL, *NAVAL_WINDOWS):
            self.operation.addItem("Review port and naval facility supply", "naval_supply_review")
            self.operation.addItem("Review isolated base or port", "service_review")
            self.operation.addItem("Spend GSP on provisions", "provision")
        if phase in INITIAL:
            self.service.addItem("Airbase", "air")
        self.service.addItem("Naval port", "naval")
        side = phasing_side(view.turn_state)
        for item in view.campaign_identity().nations_on(side):
            for widget in (self.nation, self.recipient):
                widget.addItem(item["name"], nationality_key(item["name"]))
        self.gauge.addItem("Reviewed national gauge", None)
        for gauge in GAUGES:
            self.gauge.addItem(gauge.title(), gauge)
        self.authority.addItem("Free Allied recipient", "free_allied")
        self.authority.addItem("Lend Lease recipient", "lend_lease")
        when = view.turn_state["year"], view.turn_state["month"], view.turn_state["half"]
        northern_command = "Norwegen/Lappland · 20th Army" if when <= (1941, 10, "I") else "Norwegen/Lappland"
        for title, code in (("Army Group North", "nord"), ("Army Group Centre", "mitte"), ("Army Group South", "sud"),
                            (northern_command, "norwegen")):
            self.command.addItem(title, code)
        for title, field in (("Transaction", self.operation), ("Nation", self.nation), ("Stockpile hex", self.site),
                             ("Destination or Overseas source", self.destination), ("LP in exact thirds", self.lp),
                             ("GSP", self.gsp), ("Receiving nation", self.recipient), ("Aid authority", self.authority),
                             ("Rail gauge", self.gauge), ("Quartermaster", self.carrier),
                             ("Provisions for", self.service), ("Eligible counters", self.units), ("German command", self.command),
                             ("Fuel Points", self.fuel_points), ("Reviewed sea or lake stretch", self.water_link),
                             ("Port supply system", self.naval_system),
                             ("Rule, route or scenario evidence", self.evidence)):
            self.form.addRow(title, field)
        for widget in (self.confirm_start, self.external, self.isolated, self.naval_supplied, self.convert_river_lp,
                       self.active_operations, self.balance, self.feedback):
            self.form.addRow(widget)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.record = buttons.addButton("Record Transaction", QDialogButtonBox.ButtonRole.ActionRole)
        preview = buttons.addButton("Check Rail Freight", QDialogButtonBox.ButtonRole.ActionRole)
        preview.setVisible(phase == RAIL_WINDOW)
        buttons.rejected.connect(self.reject)
        self.record.clicked.connect(self.apply)
        preview.clicked.connect(self.preview_rail)
        self.form.addRow(buttons)
        self.nation.currentIndexChanged.connect(self.refresh)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.service.currentIndexChanged.connect(self.refresh)
        self.naval_system.currentIndexChanged.connect(self.refresh)
        self.command.currentIndexChanged.connect(self.refresh_balance)
        self.site.editingFinished.connect(self.refresh)
        self.refresh()

    def refresh_balance(self):
        try:
            site = supply_hex(self.view, self.site.text())
            ledger = self.model.stock()
            key = phasing_side(self.view.turn_state), self.nation.currentData(), site
            lp, gsp = ledger.stock.get(key, (0, 0))
            waiting = sum(amount for (_, owner), amount in ledger.holds.items() if owner == key)
            seized = [amount for (_, owner), amount in ledger.captured.items() if owner == key]
            text = f"Available here · {format_fraction(Fraction(lp, 3))} LP · {format_fraction(gsp)} GSP"
            if self.view.map_definitions.get(site, {}).get("port"):
                text += f" · {format_fraction(ledger.fuel.get(key, 0))} FP"
            fuel_held = sum(amount for (_, owner), amount in ledger.fuel_held.items() if owner == key)
            if fuel_held:
                text += f"\nCaptured and held · {format_fraction(fuel_held)} FP"
            turn = self.view.turn_state
            month = turn["year"], turn["month"]
            if (review := ledger.naval_reviews.get((key[0], site))) and not review["supplied"] and review["facility"]:
                count = ledger.base_stores.get((key[0], site, month), 0)
                text += f"\nDedicated naval stores this month · {count}/{NAVAL_BASE_NSP[review['port_type']]} NSP"
            if self.operation.currentData() == "allowance" and key[1] == "germany":
                command, half = self.command.currentData(), turn["half"]
                pool = german_lp_pool(*month, half, command)
                left = german_lp_issue(*month, half, command) - ledger.claims.get(("allowance", "germany", month, half, pool), 0)
                label = "Shared Nord, Mitte and Süd" if pool == "nord_mitte_sud" else "Selected command"
                text += f"\n{label} · {format_fraction(Fraction(left, 3))} LP available this Game Turn"
            if waiting:
                text += f"\nHeld until next owning turn · {format_fraction(Fraction(waiting, 3))} LP"
            if seized:
                text += (f"\nCaptured and held · {format_fraction(Fraction(sum(q[0] for q in seized), 3))} LP"
                         f" · {format_fraction(sum(q[1] for q in seized))} GSP")
            opposing = ledger.enemy_stock(key[0], site)
            if opposing or ledger.enemy_fuel(key[0], site):
                text += "\nUnresolved opposing stock at this hex"
            self.balance.setText(text)
        except ValueError as error:
            self.balance.setText(str(error))

    def refresh(self):
        op = self.operation.currentData()
        for widget, visible in ((self.destination, op in ("rail", "rqm", "produce", "naval_supply_review")), (self.lp, op in ("rail", "rqm", "allowance", "qm_load")),
                                (self.gsp, op in ("rail", "rqm", "produce", "aid", "qm_load")), (self.gauge, op == "rail"),
                                (self.confirm_start, op == "rail"), (self.units, op in ("produce", "provision")),
                                (self.external, op == "produce"), (self.recipient, op == "aid"),
                                (self.authority, op == "aid"), (self.carrier, op in ("qm_load", "qm_unload", "rqm")),
                                (self.command, op == "allowance" and self.nation.currentData() == "germany"),
                                (self.active_operations, op == "allowance" and self.nation.currentData() == "bulgaria"),
                                (self.service, op in ("provision", "service_review")), (self.isolated, op == "service_review"),
                                (self.naval_supplied, op == "naval_supply_review"), (self.naval_system, op == "naval_supply_review"),
                                (self.fuel_points, op == "fuel_receipt"),
                                (self.water_link, op == "rqm"), (self.convert_river_lp, op == "rqm")):
            self.form.setRowVisible(widget, visible)
        self.form.setRowVisible(self.operation, op is not None)
        self.form.labelForField(self.destination).setText("Supplying ST, if applicable" if op == "naval_supply_review"
                                                         else "Destination or Overseas source")
        self.form.setRowVisible(self.evidence, op is not None)
        self.record.setEnabled(op is not None)
        self.units.clear()
        self.carrier.clear()
        nation = self.nation.currentData()
        try:
            site = supply_hex(self.view, self.site.text())
        except ValueError:
            site = None
        if op == "naval_supply_review":
            props = self.view.map_definitions.get(site, {}).get("port") or {}
            if self.naval_system.currentData() == "continental":
                route = "LOC" if props.get("facilities") == "Present" else "LOS"
                self.naval_supplied.setText(f"Confirm a {route} from the National Supply Source")
            else:
                self.naval_supplied.setText("Confirm General Supply from the Overseas supply chain")
        if op == "produce":
            self.fill_units(self.model.isolated_candidates(nation))
        elif site and op == "provision":
            self.fill_units(uid for uid, _ in self.model.service_candidates(nation, site, self.service.currentData()))
        elif site and op in ("qm_load", "qm_unload"):
            cargo = self.model.stock().qm_cargo
            for uid in self.model.qm_candidates(nation, site):
                if (uid in cargo) == (op == "qm_unload"):
                    self.carrier.addItem(self.view.units[uid]["name"], uid)
        elif site and op == "rqm":
            for uid in self.model.river_qm_candidates(nation, site):
                self.carrier.addItem(self.view.units[uid]["name"], uid)
        self.refresh_balance()

    def fill_units(self, units):
        for uid in units:
            unit = self.view.units[uid]
            item = QListWidgetItem(f"{unit['name']} · {self.view.mapped_hex_reference(unit['hex_key'])}")
            item.setData(Qt.ItemDataRole.UserRole, uid)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.units.addItem(item)

    def selected_units(self):
        return [item.data(Qt.ItemDataRole.UserRole) for i in range(self.units.count())
                if (item := self.units.item(i)).checkState() == Qt.CheckState.Checked]

    def rail_inputs(self):
        return (self.nation.currentData(), supply_hex(self.view, self.site.text()),
                supply_hex(self.view, self.destination.text()), self.lp_thirds(), to_fraction(self.gsp.text()),
                self.evidence.text())

    def lp_thirds(self):
        thirds = to_fraction(self.lp.text()) * 3
        if thirds.denominator != 1:
            raise ValueError("Enter LP in exact thirds, such as 2/3.")
        return int(thirds)

    def preview_rail(self):
        try:
            row = self.model.rail_quote(*self.rail_inputs(), gauge=self.gauge.currentData(),
                                        confirm_start=self.confirm_start.isChecked())
            route = " → ".join(self.view.mapped_hex_reference(tuple(site)) for site in row["path"])
            text = f"{row['capacity_sp']} rail SP · {route}"
            if row["delay_lp"]:
                text += "\nLP cannot be spent until the next owning turn."
            self.feedback.setText(text)
        except ValueError as error:
            self.feedback.setText(str(error))

    def apply(self):
        op, nation, ruling = self.operation.currentData(), self.nation.currentData(), self.evidence.text()
        try:
            site = supply_hex(self.view, self.site.text())
            if op == "rail":
                note = self.model.rail(*self.rail_inputs(), gauge=self.gauge.currentData(),
                                       confirm_start=self.confirm_start.isChecked())
            elif op == "produce":
                note = self.model.production(nation, site, supply_hex(self.view, self.destination.text()), self.selected_units(),
                                             self.gsp.text(), ruling, external_source=self.external.isChecked())
            elif op == "allowance":
                note = self.model.allowance(nation, site, self.lp_thirds(), ruling, command=self.command.currentData(),
                                            active_operations=self.active_operations.isChecked())
            elif op == "capture":
                note = self.model.capture(nation, site, ruling)
            elif op == "provision":
                note = self.model.provision(nation, site, self.service.currentData(), self.selected_units(), ruling)
            elif op == "service_review":
                note = self.model.service_review(nation, site, self.service.currentData(), self.isolated.isChecked(), ruling)
            elif op == "naval_supply_review":
                source = supply_hex(self.view, self.destination.text()) if self.naval_system.currentData() == "overseas" and (
                    self.naval_supplied.isChecked() and self.destination.text().strip()) else None
                note = self.model.naval_supply(nation, site, ruling, supplied=self.naval_supplied.isChecked(),
                                               system=self.naval_system.currentData(), source=source)
            elif op == "fuel_receipt":
                note = self.model.receive_fuel(nation, site, int(self.fuel_points.text()), ruling)
            elif op in ("qm_load", "qm_unload"):
                note = self.model.qm(nation, site, self.carrier.currentData(), op, ruling=ruling,
                                     lp=self.lp_thirds() if op == "qm_load" else 0, gsp=self.gsp.text())
            elif op == "rqm":
                crossing = tuple(supply_hex(self.view, ref) for ref in self.water_link.text().split(",")) if self.water_link.text().strip() else ()
                note = self.model.river_qm(nation, site, supply_hex(self.view, self.destination.text()),
                                           self.carrier.currentData(), self.lp_thirds(), self.gsp.text(), ruling,
                                           water_link=crossing, convert=self.convert_river_lp.isChecked())
            else:
                note = self.model.aid(nation, site, self.recipient.currentData(), self.gsp.text(),
                                      self.authority.currentData(), ruling)
            self.refresh()
            self.feedback.setText(note)
        except ValueError as error:
            self.feedback.setText(str(error))
