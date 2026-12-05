"""Task-group reorganization and oiler controls."""
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QSpinBox)
from PySide6.QtCore import Qt
from game.naval_replenishment import NavalReplenishment
from rules.naval_ras import US_NAVY, US_OILER_CARRIER_CLASSES
from rules.naval_task_groups import ESCORT_GROUP, active_escort_groups, fuel_available, ship_fuel, ship_spent
from rules.sides import nationality_key


class NavalReorganizeDialog(QDialog):
    def __init__(self, model, group, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Reorganize Task Group")
        self.model, self.group = model, group
        self.join, self.ships, self.cargo = QComboBox(), QListWidget(), QListWidget()
        self.join.addItem("Detach selected ships to a new group", None)
        self.name, self.ruling, self.status = QLineEdit(), QLineEdit(), QLabel()
        view = model.view
        states = model.states()
        source = states[group]
        self.escort_divisions = active_escort_groups(source)
        for key, entry in self.escort_divisions.items():
            if set(entry["ships"]) < set(source["members"]):
                self.join.addItem(f"Detach {entry['name']} as an Escort/Support Group", key)
        sides = {row["group_id"]: row["side"] for row in model.entries()}
        for key, state in states.items():
            if (key != group and sides[key] == sides[group] and state["members"] and state["port"] == source["port"]
                    and (state["site"] == source["site"] if state["port"] else state["zone"].upper() == source["zone"].upper())):
                if state["kind"] == ESCORT_GROUP and "Convoy" in source["kind"]:
                    self.join.addItem(f"Attach {state['name']} to this convoy", key)
                elif source["kind"] != ESCORT_GROUP and state["kind"] != ESCORT_GROUP:
                    self.join.addItem(f"Recombine with {state['name']}", key)
        for uid in source["members"]:
            fuel, spent = ship_fuel(source, uid), ship_spent(source, uid, source["segment"])
            item = QListWidgetItem(f"{view.units[uid]['name']} · {fuel} SMA · {spent} SMP used")
            item.setData(Qt.ItemDataRole.UserRole, uid)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.ships.addItem(item)
        for number, (cid, load) in enumerate(source.get("cargo", {}).items(), 1):
            unit = view.units.get(load.get("unit_id"), {})
            label = unit.get("name") or f"{load.get('nation', '').title()} {load['kind'].replace('_', ' ')}"
            item = QListWidgetItem(f"{label.strip()} ({number})")
            item.setData(Qt.ItemDataRole.UserRole, cid)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.cargo.addItem(item)
        form = QFormLayout(self)
        form.addRow("Operation", self.join)
        form.addRow("Ships to detach", self.ships)
        form.addRow("Consignments to detach", self.cargo)
        form.addRow("New or combined group name", self.name)
        self.escort_refit = QCheckBox("Selected ships have a reviewed major upgrade next Game Turn")
        form.addRow(self.escort_refit)
        form.addRow("Reviewed action", self.ruling)
        self.status.setWordWrap(True)
        form.addRow(self.status)
        def show_split():
            splitting = self.join.currentData() is None
            form.setRowVisible(self.ships, splitting)
            form.setRowVisible(self.cargo, splitting and bool(self.cargo.count()))
            form.setRowVisible(self.escort_refit, splitting and source["kind"] == ESCORT_GROUP)

        self.join.currentIndexChanged.connect(show_split)
        show_split()
        button = QPushButton("Reorganize")
        button.clicked.connect(self.apply)
        form.addRow(button)

    def apply(self):
        join = self.join.currentData()
        named_escort = self.escort_divisions.get(join)
        detach = list(named_escort["ships"]) if named_escort else [] if join else [
            self.ships.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.ships.count())
                                  if self.ships.item(i).checkState() == Qt.CheckState.Checked]
        cargo = [self.cargo.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.cargo.count())
                 if self.cargo.item(i).checkState() == Qt.CheckState.Checked]
        try:
            self.model.reorganize(self.group, detach=detach, join=None if named_escort else join,
                                  name=self.name.text() or (named_escort["name"] if named_escort else ""), ruling=self.ruling.text(),
                                  detached_cargo=cargo or None,
                                  escort_refit_due=self.model.view.movement_window()[0] + 1
                                  if not join and self.escort_refit.isChecked() else None)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()


class NavalCapitalRasDialog(QDialog):
    def __init__(self, view, group, parent=None):
        super().__init__(parent)
        self.model, self.group = NavalReplenishment(view), group
        self.setWindowTitle("Refuel Escort from Capital Ship")
        states = self.model.groups.states()
        source = states[group]
        sides = {row["group_id"]: row["side"] for row in self.model.groups.entries()}
        self.escort, self.carrier_class, self.sea = QComboBox(), QComboBox(), QComboBox()
        self.carrier_class.addItem("Review U.S. carrier class", "")
        self.carrier_class.addItems(US_OILER_CARRIER_CLASSES)
        self.sea.addItems(("Choose reviewed conditions", "Calm", "Rough"))
        conditions = view.evaluate_hex_weather(tuple(source["site"])).get("value") or {}
        if sea := conditions.get("sea_condition"):
            if self.sea.findText(sea) < 0:
                self.sea.addItem(sea)
            self.sea.setCurrentText(sea)
            self.sea.setEnabled(False)
        for key, state in states.items():
            if (key == group or state["port"] or sides[key] != sides[group]
                    or state["zone"].upper() != source["zone"].upper()):
                continue
            try:
                profile = self.model.ship_profile(state)
            except ValueError:
                continue
            if profile["code"] == "DD":
                self.escort.addItem(f"{state['name']} · {fuel_available(state)} SMA", key)
        self.source_full, self.escort_full, self.target_fuel = (QSpinBox() for _ in range(3))
        for field in (self.source_full, self.escort_full, self.target_fuel):
            field.setRange(1, 9999)
        self.source_full.setValue(source.get("departure_fuel", max(1, source["fuel"])))
        self.ruling, self.status = QLineEdit(), QLabel()
        self.ruling.setPlaceholderText("Confirm escort assignment and cite the ship and fuel ratings")
        self.status.setWordWrap(True)
        form = QFormLayout(self)
        form.addRow("Supplying ship", QLabel(f"{source['name']} · {fuel_available(source)} SMA"))
        provider = self.model.ship_profile(source)
        self.review_class = provider["code"] == "CV" and nationality_key(provider["nation"]) in US_NAVY
        if self.review_class:
            form.addRow("Reviewed carrier class", self.carrier_class)
        form.addRow("Escorting destroyer", self.escort)
        form.addRow("Rendezvous sea conditions", self.sea)
        form.addRow("Supplying ship full-tank SMA", self.source_full)
        form.addRow("Destroyer full-tank SMA", self.escort_full)
        form.addRow("Destroyer SMA after transfer", self.target_fuel)
        form.addRow("Reviewed evidence", self.ruling)
        form.addRow(self.status)
        transfer = QPushButton("Transfer Fuel")
        transfer.setEnabled(bool(self.escort.count()))
        transfer.clicked.connect(self.apply)
        form.addRow(transfer)

    def apply(self):
        try:
            self.model.record_capital_transfer(
                self.group, self.escort.currentData(), ruling=self.ruling.text(), sea=self.sea.currentText(),
                source_full=self.source_full.value(), escort_full=self.escort_full.value(), target_fuel=self.target_fuel.value(),
                carrier_class=self.carrier_class.currentText() if self.review_class and self.carrier_class.currentIndex() > 0 else "",
            )
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()


class NavalRasDialog(QDialog):
    def __init__(self, view, group, parent=None):
        super().__init__(parent)
        self.model, self.group = NavalReplenishment(view), group
        states = self.model.groups.states()
        source = states[group]
        self.port = source["port"]
        self.setWindowTitle("Load Supply Ship Fuel" if self.port else "Replenish at Sea")
        form = QFormLayout(self)
        self.oiler, self.receiver, self.conditions = QComboBox(), QComboBox(), QComboBox()
        self.supply_kinds = {}
        self.supply_navies = {}
        for uid in source["members"]:
            try:
                unit, navy, kind = self.model.oiler(source, uid)
            except ValueError:
                continue
            stock = unit.get("naval_oiler")
            self.supply_kinds[uid] = kind
            self.supply_navies[uid] = navy
            label = f"{unit['name']} · {kind}"
            if stock:
                label += f" · {stock['fuel']} FP"
            self.oiler.addItem(label, uid)
        form.addRow("Supply ship", self.oiler)
        self.points, self.capacity, self.ruling, self.status = QLineEdit(), QLineEdit("1"), QLineEdit(), QLabel()
        self.reviewed_smp = QLineEdit()
        self.german_surface_review = QCheckBox("Confirm the table ruling allows this German surface transfer")
        self.named, self.supplied = QCheckBox("Named oiler"), QCheckBox("Confirm friendly port supply")
        self.torpedoes = QCheckBox("Replenish torpedoes on the receiving ships")
        self.aa = QCheckBox("Replenish AA ammunition on the receiving ships")
        self.provisions = QCheckBox("Restock provisions for the receiving group")
        self.fuel = QSpinBox()
        self.fuel.setRange(1, 9999)
        self.ship_fields = {}
        self.ship_fuel_list = QListWidget()
        self.ship_fuel_list.setMaximumHeight(145)
        if self.port:
            form.addRow(self.named)
            form.addRow("Reviewed oiler cargo capacity (CP)", self.capacity)
            form.addRow(self.supplied)
        else:
            sides = {row["group_id"]: row["side"] for row in self.model.groups.entries()}
            for key, state in states.items():
                if key != group and state["members"] and not state["port"] and sides[key] == sides[group] and state["zone"].upper() == source["zone"].upper():
                    self.receiver.addItem(f"{state['name']} · {state['fuel']} SMA", key)
            self.conditions.addItems(("Choose reviewed conditions", "Calm", "Rough"))
            form.addRow("Receiving group", self.receiver)
            form.addRow("Rendezvous sea conditions", self.conditions)
            form.addRow("Reviewed limiting SMA after transfer", self.fuel)
            form.addRow("Individual receiving SMA (optional)", self.ship_fuel_list)
            form.addRow("Reviewed German receiving SMP", self.reviewed_smp)
            form.addRow(self.german_surface_review)
            self.receiver.currentIndexChanged.connect(self.update_receiving_ships)
            self.update_receiving_ships()
            form.addRow(self.torpedoes)
            form.addRow(self.aa)
            form.addRow(self.provisions)
        form.addRow("Fuel Points", self.points)
        form.addRow("Capacity, conditions and transfer evidence", self.ruling)
        self.status.setWordWrap(True)
        form.addRow(self.status)
        button = QPushButton("Load Fuel" if self.port else "Transfer Fuel")
        button.setEnabled(bool(self.oiler.count() and (self.port or self.receiver.count())))
        button.clicked.connect(self.apply)
        form.addRow(button)
        self.oiler.currentIndexChanged.connect(self.update_supply_ship)
        self.update_supply_ship()

    def update_supply_ship(self, *_):
        uid = self.oiler.currentData()
        asr = self.supply_kinds.get(uid) == "ASR"
        if not self.port:
            german = self.supply_navies.get(uid) == "germany"
            self.layout().setRowVisible(self.reviewed_smp, german)
            self.layout().setRowVisible(self.german_surface_review, german)
            self.german_surface_review.setChecked(False)
        self.named.setEnabled(not asr)
        self.capacity.setEnabled(not asr)
        self.points.setPlaceholderText("Maximum 20 FP" if self.port and asr else "")
        self.torpedoes.setChecked(False)
        self.torpedoes.setEnabled(asr and not self.port)
        self.aa.setChecked(False)
        self.aa.setEnabled(asr and not self.port)
        self.provisions.setChecked(False)
        self.provisions.setEnabled(asr and not self.port)

    def update_receiving_ships(self):
        self.ship_fields.clear()
        self.ship_fuel_list.clear()
        group = self.model.groups.states().get(self.receiver.currentData())
        if group:
            for uid in group["members"]:
                unit = self.model.view.units[uid]
                item = QListWidgetItem()
                field = QLineEdit()
                field.setAccessibleName(f"{unit['name']} receiving SMA")
                field.setPlaceholderText(f"{unit['name']} · {ship_fuel(group, uid)} SMA currently")
                item.setSizeHint(field.sizeHint())
                self.ship_fuel_list.addItem(item)
                self.ship_fuel_list.setItemWidget(item, field)
                self.ship_fields[uid] = field
                field.textChanged.connect(self.update_fuel_entry)
        self.update_fuel_entry()

    def update_fuel_entry(self):
        self.fuel.setEnabled(not any(field.text().strip() for field in self.ship_fields.values()))

    def apply(self):
        uid = self.oiler.currentData()
        asr = self.supply_kinds.get(uid) == "ASR"
        balances = {uid: field.text().strip() for uid, field in self.ship_fields.items() if field.text().strip()}
        try:
            charge = self.reviewed_smp.text().strip() if not self.port and self.supply_navies.get(uid) == "germany" else ""
            if charge and not charge.isdecimal():
                raise ValueError("Enter a nonnegative whole SMP charge for German replenishment.")
            self.model.record(self.group, uid, ruling=self.ruling.text(),
                              target_id=self.receiver.currentData() if not self.port else None,
                              sea=self.conditions.currentText(), points=self.points.text(),
                              target_fuel=None if balances else self.fuel.value(), ship_fuel_after=balances or None,
                              named=not asr and self.named.isChecked(), capacity=1 if asr else self.capacity.text(),
                              supplied=self.supplied.isChecked(), rearm_torpedoes=asr and self.torpedoes.isChecked(),
                              rearm_aa=asr and self.aa.isChecked(),
                              restock_provisions=asr and self.provisions.isChecked(),
                              reviewed_smp=int(charge) if charge else None,
                              german_surface_review=not self.port and self.supply_navies.get(uid) == "germany"
                              and self.german_surface_review.isChecked())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
