"""Dated Guards conversions and named special unit actions."""
from calendar import month_abbr

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSpinBox

from game.air_supply import AirSupply
from game.soviet_guards import convert_guards, convert_guards_formation, formation_candidates
from game.soviet_special_operations import special_action
from rules.air_replacements import air_steps
from rules.soviet_guards import (GUARDS_AIR, GUARDS_AIR_COSTS, GUARDS_FIXED_RIFLE, GUARDS_FIXED_RIFLE_SCHEDULE,
                                  GUARDS_RIFLE, SOVIET_FORMATIONS)


class SovietSpecialDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Soviet Guards and Special Operations")
        form = QFormLayout(self)
        self.operation, self.target = QComboBox(), QComboBox()
        self.aircraft = QComboBox()
        self.sources = QListWidget()
        self.sources.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.sources.setMaximumHeight(130)
        for label, key in (
            ("Convert to a Guards Rifle Division", "ground"),
            ("Upgrade to Guards Aviation", "air"),
            ("Convert Soviet formations", "formation"),
            ("Retreat before a declared attack", "retreat"),
            ("Spot with Dovator", "recon"),
        ):
            self.operation.addItem(label, key)
        self.historical = QCheckBox("Use the printed historical pairing")
        self.historical.setChecked(True)
        self.theatre, self.destination, self.ruling = QLineEdit("Barbarossa"), QLineEdit(), QLineEdit()
        self.drm = QSpinBox()
        self.drm.setRange(-15, 15)
        self.confirmed = QCheckBox("Confirm the selected unit and reviewed action")
        self.prompt, self.result = QLabel(), QLabel()
        for label in (self.prompt, self.result):
            label.setWordWrap(True)
        form.addRow("Operation", self.operation)
        form.addRow(self.prompt)
        form.addRow("Guards conversion", self.target)
        form.addRow("Based aircraft", self.aircraft)
        form.addRow("Source formations", self.sources)
        form.addRow(self.historical)
        form.addRow("Replacement theatre", self.theatre)
        form.addRow("Adjacent hex reference", self.destination)
        form.addRow("Other Success Table modifiers", self.drm)
        form.addRow("Evidence", self.ruling)
        form.addRow(self.confirmed)
        button = QPushButton("Record Soviet Action")
        form.addRow(button)
        form.addRow(self.result)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.target.currentIndexChanged.connect(self.refresh_aircraft)
        self.target.currentIndexChanged.connect(self.refresh_formations)
        button.clicked.connect(self.record)
        self.refresh()

    def refresh(self, *_):
        operation = self.operation.currentData()
        self.target.clear()
        if operation == "ground":
            self.target.addItem("1M Guards Motor Rifle Division · 1 Moskva", "1M")
            for number, (_, source) in GUARDS_RIFLE.items():
                self.target.addItem(f"{number} Guards Rifle Division · historical source {source}", number)
            for number, (_, _, _, source, _) in GUARDS_FIXED_RIFLE.items():
                (year, month, half), _ = GUARDS_FIXED_RIFLE_SCHEDULE[number]
                self.target.addItem(f"{number} Guards · {month_abbr[month]} {('I', 'II')[half - 1]} {year} · {source}", number)
        elif operation == "air":
            for model, (_, _, arp_type) in GUARDS_AIR.items():
                self.target.addItem(f"Guards {model} · {GUARDS_AIR_COSTS.get(model, 2)} Type {arp_type} ARP", model)
        elif operation == "formation":
            for key, line in SOVIET_FORMATIONS.items():
                self.target.addItem(line["label"], key)
        self.layout().setRowVisible(self.target, operation in ("ground", "air", "formation"))
        self.layout().setRowVisible(self.aircraft, operation == "air")
        self.layout().setRowVisible(self.sources, operation == "formation")
        self.layout().setRowVisible(self.historical, operation == "ground")
        self.layout().setRowVisible(self.theatre, operation in ("ground", "air", "formation"))
        self.layout().setRowVisible(self.destination, operation in ("retreat", "recon"))
        self.layout().setRowVisible(self.drm, operation == "retreat")
        self.prompt.setText({
                "ground": "Select the printed source counter for the dated Guards conversion.",
                "air": "Choose a matching reduced aircraft from the airbase roster and apply its December I or II upgrade.",
            "formation": "Select the printed source formations at the required assembly hex.",
            "retreat": "Select the defending OMSBON or Dovator counter and an adjacent legal retreat hex before rolling on the CRT.",
            "recon": "Select Dovator after Tactical Movement and enter the hex of an adjacent enemy stack.",
        }[operation])
        self.confirmed.setChecked(False)
        self.result.clear()

    def refresh_formations(self, *_):
        self.sources.clear()
        if self.operation.currentData() != "formation":
            return
        for uid, unit in formation_candidates(self.view, self.target.currentData()).items():
            item = QListWidgetItem(f"{unit['name']} · {self.view.mapped_hex_reference(unit['hex_key'])}")
            item.setData(Qt.ItemDataRole.UserRole, uid)
            self.sources.addItem(item)

    def refresh_aircraft(self, *_):
        self.aircraft.clear()
        if self.operation.currentData() != "air" or self.target.currentData() not in GUARDS_AIR:
            return
        source_id = GUARDS_AIR[self.target.currentData()][0]
        definition = self.view.load_unit_definitions_lookup().get(source_id, {})
        for uid, unit in self.view.units.items():
            site, base = unit["hex_key"], unit.get("air_base") or {}
            if (unit["type_id"] == source_id and site is not None and base.get("kind") == "airbase"
                    and tuple(base.get("hex_key") or ()) == site and air_steps(definition, self.view.effective_unit_face(unit)) == 1):
                self.aircraft.addItem(f"{unit['name']} · {self.view.mapped_hex_reference(site)}", uid)

    def record(self):
        operation = self.operation.currentData()
        review = {"confirmed": self.confirmed.isChecked(), "ruling": self.ruling.text()}
        try:
            if operation in ("ground", "air"):
                convert_guards(self.view, self.target.currentData(), historical=self.historical.isChecked(),
                               theatre=self.theatre.text(), uid=self.aircraft.currentData() if operation == "air" else None, **review)
                self.refresh_aircraft()
            elif operation == "formation":
                selected = [item.data(Qt.ItemDataRole.UserRole) for item in self.sources.selectedItems()]
                convert_guards_formation(self.view, self.target.currentData(), selected, theatre=self.theatre.text(), **review)
                self.refresh_formations()
            else:
                destination = AirSupply(self.view).resolve_drop_reference(self.destination.text())
                special_action(self.view, destination, recon=operation == "recon", base_drm=self.drm.value(), **review)
        except ValueError as error:
            self.result.setText(str(error))
            return
        self.confirmed.setChecked(False)
        self.result.setText(self.view.action_history["entries"][self.view.action_history["cursor"] - 1]["description"])
