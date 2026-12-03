"""Allocate reviewed bombing factors to declared ground battles."""
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox,
                               QTableWidget, QTableWidgetItem)
from PySide6.QtCore import Qt

from game.close_air_support import CloseAirSupport
from game.airbase_strike import AirbaseStrike
from game.air_defense import AirDefense
from game.infrastructure_strike import InfrastructureStrike
from rules.turn_sequence import pending_ground_attacks, phasing_side

INFRASTRUCTURE_LABELS = {"port": "Port", "rail": "Rail line", "yard": "Rail marshalling yard"}


class CloseAirSupportDialog(QDialog):
    def __init__(self, view, parent=None, *, bombing=False, infrastructure=False):
        super().__init__(parent)
        self.setWindowTitle("Operational Bombing" if infrastructure else "Airbase Attack" if bombing else "Close Air Support")
        self.bombing = bombing or infrastructure
        self.infrastructure = infrastructure
        self.model = AirbaseStrike(view) if bombing else CloseAirSupport(view)
        self.target, self.side = QComboBox(), QComboBox()
        self.terrain, self.ruling, self.status = QLineEdit(), QLineEdit(), QLabel()
        self.status.setWordWrap(True)
        self.terrain.setPlaceholderText("Enter the reviewed multiplier, such as 1")
        if infrastructure:
            targets = ({"target_hex": view.selected_hex_key, "kind": kind} for kind in INFRASTRUCTURE_LABELS
                       if view.selected_hex_key is not None and InfrastructureStrike(view, kind).available())
        else:
            targets = ({"target_hex": key} for key in self.model.target_bases()) if bombing else pending_ground_attacks(view.turn_state)
        for row in targets:
            name = view.mapped_hex_reference(tuple(row["target_hex"]))
            if infrastructure:
                name += " · " + INFRASTRUCTURE_LABELS[row["kind"]]
            self.target.addItem(name, row)
        active = phasing_side(view.turn_state)
        for side in (active, "allied" if active == "axis" else "axis"):
            self.side.addItem(side.title(), side)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(("Aircraft", "Maximum factors", "Factors", "Enemy interceptor"))
        self.auto = QCheckBox("Resolve target interception and AA")
        self.auto.setChecked(self.bombing)
        self.auto.setVisible(not self.bombing)
        self.fire_back = QCheckBox("Attacking aircraft may return fire" if self.bombing else "CAS aircraft may return fire")
        self.aa, self.aa_drm, self.intercept, self.reply = (QSpinBox() for _ in range(4))
        self.functioning_yard = QCheckBox("Confirmed enemy rail supply line to this yard")
        self.aa.setRange(0, 99)
        for box in (self.aa_drm, self.intercept, self.reply):
            box.setRange(-30, 30)
        form = QFormLayout(self)
        form.addRow("Target" if self.bombing else "Declared attack", self.target)
        form.addRow("Attacking side" if self.bombing else "Side flying CAS", self.side)
        form.addRow(self.auto)
        form.addRow(self.table)
        form.addRow("Reviewed target AA", self.aa)
        form.addRow("AA DRM", self.aa_drm)
        form.addRow("Interception DRM", self.intercept)
        form.addRow(self.fire_back)
        form.addRow("Return fire DRM", self.reply)
        if not self.bombing:
            form.addRow("Attacker CAS terrain multiplier", self.terrain)
        form.addRow(self.functioning_yard)
        form.addRow("Operating conditions and resolved defenses", self.ruling)
        form.addRow(self.status)
        self.resolve_button = QPushButton("Resolve Bombing" if self.bombing else "Record CAS")
        self.resolve_button.clicked.connect(self.record)
        form.addRow(self.resolve_button)
        self.target.currentIndexChanged.connect(self.refresh)
        self.side.currentIndexChanged.connect(self.refresh)
        self.auto.toggled.connect(self.update_defense)
        self.refresh()
        self.update_defense()

    def update_defense(self):
        enabled = self.auto.isChecked()
        self.table.setColumnHidden(3, not enabled)
        self.table.horizontalHeaderItem(2).setText("Factors committed" if enabled else "Reviewed delivered factors")
        form = self.layout()
        for field in (self.aa, self.aa_drm, self.intercept, self.reply, self.fire_back):
            form.setRowVisible(field, enabled)

    def refresh(self, *_):
        attack = self.target.currentData()
        self.functioning_yard.setChecked(False)
        self.layout().setRowVisible(self.functioning_yard, bool(attack and attack.get("kind") == "yard"))
        self.terrain.setEnabled(self.side.currentData() == phasing_side(self.model.view.turn_state))
        self.ids = []
        self.table.setRowCount(0)
        self.resolve_button.setEnabled(False)
        if not attack:
            if self.infrastructure:
                self.status.setText("Select a target hex on the map before opening Operational Bombing.")
            return
        if self.infrastructure:
            self.model = InfrastructureStrike(self.model.view, attack["kind"])
            try:
                self.model.target_type(tuple(attack["target_hex"]), self.side.currentData())
            except ValueError as error:
                self.status.setText(str(error))
                return
        self.status.clear()
        enemy = "allied" if self.side.currentData() == "axis" else "axis"
        defense = AirDefense(self.model.view, tuple(attack["target_hex"]))
        candidates = defense.interceptors(enemy, include_ids=True, require_target_control=False)
        self.aa.setValue(defense.reviewed_light_aa(enemy))
        for uid in self.model.view.units:
            try:
                unit, side, rating = self.model.rating(uid, tuple(attack["target_hex"]))
            except ValueError:
                continue
            if side != self.side.currentData():
                continue
            index = len(self.ids)
            self.ids.append(uid)
            self.table.insertRow(index)
            for col, value in enumerate((unit["name"], rating["ceiling"], "")):
                item = QTableWidgetItem(value)
                if col < 2:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(index, col, item)
            fighter = QComboBox()
            fighter.addItem("None", None)
            for interceptor, name, *_ in candidates:
                fighter.addItem(name, interceptor)
            self.table.setCellWidget(index, 3, fighter)
        self.resolve_button.setEnabled(bool(self.ids))
        if self.infrastructure and not self.ids:
            self.status.setText("No ready aircraft can strike this target in the current substep.")

    def record(self):
        attack = self.target.currentData()
        if attack is None:
            return
        delivered = {uid: value for index, uid in enumerate(self.ids) if (value := self.table.item(index, 2).text().strip())}
        defenses = None
        if self.auto.isChecked():
            pairs = {uid: interceptor for index, uid in enumerate(self.ids)
                     if (interceptor := self.table.cellWidget(index, 3).currentData()) is not None}
            defenses = {"interceptions": pairs, "aa": self.aa.value(), "aa_drm": self.aa_drm.value(),
                        "intercept_drm": self.intercept.value(), "return_drm": self.reply.value(),
                        "return_fire": self.fire_back.isChecked()}
        try:
            if self.infrastructure:
                self.model.record(tuple(attack["target_hex"]), self.side.currentData(), delivered, ruling=self.ruling.text(),
                                  defense=defenses, functioning_yard=self.functioning_yard.isChecked())
            elif self.bombing:
                self.model.record(tuple(attack["target_hex"]), self.side.currentData(), delivered,
                                  ruling=self.ruling.text(), defense=defenses)
            else:
                self.model.record(attack["attack_id"], self.side.currentData(), delivered,
                                  terrain_multiplier=self.terrain.text(), ruling=self.ruling.text(), defense=defenses)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
