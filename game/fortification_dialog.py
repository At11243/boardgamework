"""Record fortification effects from reviewed combat and supply evidence."""

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QSpinBox)

from game.engineering_work import EngineeringWork
from game.fortification_operations import FortificationOperations
from rules.fortification_state import CD_BOMBING


class FortificationDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.model = FortificationOperations(view)
        self.setWindowTitle("Coastal and Port Fortifications")
        self.form = QFormLayout(self)
        self.fort, self.operation, self.mission, self.engineer = (QComboBox() for _ in range(4))
        for uid, (unit, _, level) in self.model.batteries().items():
            self.fort.addItem(f"{unit['name']} · Level {level}", uid)
        for label, kind in (("Record naval bombardment hits", "naval_hits"), ("Record air bombing suppression", "bombing"),
                            ("Repair one bombardment hit", "repair"), ("Review isolated port fort", "port_supply"),
                            ("Remove battery on enemy occupation", "capture")):
            self.operation.addItem(label, kind)
        self.mission.addItem("Operational", "operational")
        self.mission.addItem("Strategic", "strategic")
        if self.model.site in view.hexes:
            for uid, (unit, kind, _, _) in EngineeringWork(view).builders([self.model.site]).items():
                if kind in ("Combat Engineer", "Construction Engineer"):
                    self.engineer.addItem(unit["name"], uid)
        self.amount = QSpinBox()
        self.amount.setRange(0, 999)
        self.delivered = QLineEdit()
        self.delivered.setPlaceholderText("e.g. 16 or 33/2")
        self.mission_rule = QLabel()
        self.mission_rule.setWordWrap(True)
        self.allocation = QLineEdit()
        self.allocation.setPlaceholderText("Counter names, separated by commas")
        self.ruling, self.feedback = QLineEdit(), QLabel()
        self.feedback.setWordWrap(True)
        self.condition = QLabel()
        self.condition.setWordWrap(True)
        self.isolated = QCheckBox("Confirmed loss of normal supply route")
        self.special = QCheckBox("Use the fort's special General Supply when available")
        self.special.setChecked(True)
        self.surrounded = QCheckBox("Full enemy ZOI from every adjacent land hex")
        self.bombed = QCheckBox("Attacked by code B in both this and the preceding Game Turn")
        self.adverse = QCheckBox("Poor weather or in an enemy division's ZOI")
        for label, field in (("Fortification", self.fort), ("Current condition", self.condition),
                             ("Operation", self.operation), ("Naval hits", self.amount),
                             ("Bombing mission", self.mission), ("Delivered bombing points", self.delivered),
                             ("Mission rule", self.mission_rule), ("Engineer", self.engineer),
                             ("Special supply recipients", self.allocation), ("Supply", self.isolated), ("", self.special),
                             ("Encirclement", self.surrounded),
                             ("Bombing DRM", self.bombed), ("Weather or enemy division DRM", self.adverse),
                             ("Reviewed evidence", self.ruling), ("", self.feedback)):
            self.form.addRow(label, field)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.apply)
        buttons.rejected.connect(self.reject)
        self.form.addRow(buttons)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.fort.currentIndexChanged.connect(self.refresh)
        self.mission.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        operation = self.operation.currentData()
        condition = self.model.condition(self.fort.currentData())
        if condition:
            hits, level, isolated = condition
            summary = f"{hits} unrepaired naval hits · effective naval gunnery Level {level}"
            if isolated:
                summary += f" · isolated since Game Turn {isolated}"
            self.condition.setText(summary)
        else:
            self.condition.setText("Select a hex with a reviewed coastal defense or port fort.")
        self.form.setRowVisible(self.amount, operation == "naval_hits")
        for field in (self.mission, self.delivered, self.mission_rule):
            self.form.setRowVisible(field, operation == "bombing")
        if operation == "bombing":
            points, source = CD_BOMBING[self.mission.currentData()]
            self.mission_rule.setText(f"{source}\n{points} points per hit. Two hits suppress one level for this Player Turn.")
        self.form.setRowVisible(self.engineer, operation == "repair")
        for field in (self.allocation, self.isolated, self.special, self.surrounded, self.bombed, self.adverse):
            self.form.setRowVisible(field, operation == "port_supply")

    def apply(self):
        names = [name.strip().casefold() for name in self.allocation.text().split(",") if name.strip()]
        residents = [(uid, unit["name"].casefold()) for uid, unit in self.model.view.units.items()
                     if unit.get("hex_key") == self.model.site]
        try:
            recipients = [uid for name in names for uid, label in residents if label == name]
            if any(sum(label == name for _, label in residents) != 1 for name in names):
                raise ValueError("Enter the exact, unambiguous counter names at this port fort.")
            operation = self.operation.currentData()
            amount = self.delivered.text().strip() if operation == "bombing" else self.amount.value()
            self.model.record(operation, self.fort.currentData(), ruling=self.ruling.text(),
                              amount=amount, mission=self.mission.currentData(),
                              engineer=self.engineer.currentData(), isolated=self.isolated.isChecked(), use_special=self.special.isChecked(),
                              allocations=recipients, all_full=self.surrounded.isChecked(), attacked_by_b=self.bombed.isChecked(),
                              adverse=self.adverse.isChecked())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()
