"""Task-group reorganization and oiler controls."""
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QSpinBox)
from PySide6.QtCore import Qt
from game.naval_replenishment import NavalReplenishment
from rules.naval_ras import US_NAVY, US_OILER_CARRIER_CLASSES
from rules.naval_task_groups import fuel_available
from rules.sides import nationality_key


class NavalReorganizeDialog(QDialog):
    def __init__(self, model, group, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Reorganize Task Group")
        self.model, self.group = model, group
        self.join, self.ships = QComboBox(), QListWidget()
        self.join.addItem("Detach selected ships to a new group", None)
        self.name, self.ruling, self.status = QLineEdit(), QLineEdit(), QLabel()
        view = model.view
        states = model.states()
        source = states[group]
        sides = {row["group_id"]: row["side"] for row in model.entries()}
        for key, state in states.items():
            if (key != group and sides[key] == sides[group] and state["members"] and state["port"] == source["port"]
                    and (state["site"] == source["site"] if state["port"] else state["zone"].upper() == source["zone"].upper())):
                self.join.addItem(f"Recombine with {state['name']}", key)
        for uid in source["members"]:
            item = QListWidgetItem(view.units[uid]["name"])
            item.setData(Qt.ItemDataRole.UserRole, uid)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.ships.addItem(item)
        form = QFormLayout(self)
        form.addRow("Operation", self.join)
        form.addRow("Ships to detach", self.ships)
        form.addRow("New or combined group name", self.name)
        form.addRow("Reviewed action", self.ruling)
        self.status.setWordWrap(True)
        form.addRow(self.status)
        self.join.currentIndexChanged.connect(lambda: form.setRowVisible(self.ships, self.join.currentData() is None))
        button = QPushButton("Reorganize")
        button.clicked.connect(self.apply)
        form.addRow(button)

    def apply(self):
        join = self.join.currentData()
        detach = [] if join else [self.ships.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.ships.count())
                                  if self.ships.item(i).checkState() == Qt.CheckState.Checked]
        try:
            self.model.reorganize(self.group, detach=detach, join=join, name=self.name.text(), ruling=self.ruling.text())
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
        for uid in source["members"]:
            try:
                unit, _, kind = self.model.oiler(source, uid)
            except ValueError:
                continue
            stock = unit.get("naval_oiler")
            self.supply_kinds[uid] = kind
            label = f"{unit['name']} · {kind}"
            if stock:
                label += f" · {stock['fuel']} FP"
            self.oiler.addItem(label, uid)
        form.addRow("Supply ship", self.oiler)
        self.points, self.capacity, self.ruling, self.status = QLineEdit(), QLineEdit("1"), QLineEdit(), QLabel()
        self.named, self.supplied = QCheckBox("Named oiler"), QCheckBox("Confirm friendly port supply")
        self.torpedoes = QCheckBox("Replenish torpedoes on the receiving ships")
        self.fuel = QSpinBox()
        self.fuel.setRange(1, 9999)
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
            form.addRow(self.torpedoes)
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
        asr = self.supply_kinds.get(self.oiler.currentData()) == "ASR"
        self.named.setEnabled(not asr)
        self.capacity.setEnabled(not asr)
        self.points.setPlaceholderText("Maximum 20 FP" if self.port and asr else "")
        self.torpedoes.setChecked(False)
        self.torpedoes.setEnabled(asr and not self.port)

    def apply(self):
        asr = self.supply_kinds.get(self.oiler.currentData()) == "ASR"
        try:
            self.model.record(self.group, self.oiler.currentData(), ruling=self.ruling.text(),
                              target_id=self.receiver.currentData() if not self.port else None,
                              sea=self.conditions.currentText(), points=self.points.text(), target_fuel=self.fuel.value(),
                              named=not asr and self.named.isChecked(), capacity=1 if asr else self.capacity.text(),
                              supplied=self.supplied.isChecked(), rearm_torpedoes=asr and self.torpedoes.isChecked())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
