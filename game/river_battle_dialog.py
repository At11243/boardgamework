"""Review ground-combat damage and river settlement repairs."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton

from game.river_battle import RiverBattle
from rules.river_battle import RIVER_GROUND_HITS, RIVER_REPAIR_PHASE
from rules.river_cargo import cargo_weight


class RiverBattleDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("River Flotilla Damage and Repair")
        self.view = view
        self.status = QLabel()
        self.status.setWordWrap(True)
        form = QFormLayout(self)
        try:
            self.battle = RiverBattle(view)
            self.repair = self.battle.window[2] == RIVER_REPAIR_PHASE
            if self.repair:
                repair = self.battle.repair_status()
            elif not (attacks := self.battle.damage_attacks()):
                raise ValueError("Select a defending flotilla during Ground Combat resolution, or a friendly flotilla in Initial Administration.")
        except ValueError as error:
            self.status.setText(str(error))
            form.addRow(self.status)
            close = QPushButton("Close")
            close.clicked.connect(self.reject)
            form.addRow(close)
            return

        form.addRow("Flotilla", QLabel(f"{self.battle.unit['name']} · {self.battle.hits} hull hits"))
        if self.repair:
            label = "Complete One-Hit Repair" if repair else "Start One-Turn Repair"
            if repair:
                self.status.setText(f"Started in Game Turn {repair['window'][0]}.")
        else:
            label = "Record Ground Combat Damage"
            self.attack, self.result = QComboBox(), QComboBox()
            for attack_id in attacks:
                self.attack.addItem(view.mapped_hex_reference(self.battle.site), attack_id)
            self.result.addItem("Choose a reviewed result", None)
            for result, hits in RIVER_GROUND_HITS.items():
                self.result.addItem(f"{result} · {hits} hull hits", result)
            form.addRow("Declared attack", self.attack)
            form.addRow("Result", self.result)
            self.losses = QListWidget()
            for uid, cargo in self.battle.cargo().items():
                item = QListWidgetItem(f"{view.units[uid]['name']} · {cargo_weight(cargo)} SP")
                item.setData(Qt.ItemDataRole.UserRole, uid)
                item.setCheckState(Qt.CheckState.Unchecked)
                self.losses.addItem(item)
            if self.losses.count():
                form.addRow("Reviewed cargo lost", self.losses)
        self.ruling = QLineEdit()
        form.addRow("Combat or repair evidence", self.ruling)
        form.addRow(self.status)
        submit = QPushButton(label)
        submit.clicked.connect(self.record)
        form.addRow(submit)

    def record(self):
        try:
            battle = RiverBattle(self.view)
            if (battle.uid, battle.site, battle.window) != (self.battle.uid, self.battle.site, self.battle.window):
                raise ValueError("The flotilla or phase changed. Reopen the review.")
            if self.repair:
                battle.record_repair(ruling=self.ruling.text())
            else:
                losses = [item.data(Qt.ItemDataRole.UserRole) for index in range(self.losses.count())
                          if (item := self.losses.item(index)).checkState() == Qt.CheckState.Checked]
                battle.record_damage(self.attack.currentData(), self.result.currentData(), losses, ruling=self.ruling.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
