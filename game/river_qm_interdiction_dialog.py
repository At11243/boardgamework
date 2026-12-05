"""Record a naval surface interception against a River Quartermaster route."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QSpinBox)

from game.river_qm_interdiction import RiverQMInterdiction
from game.supply_graph_dialog import supply_hex
from rules.naval_service import MAGAZINE_CHARGES


class RiverQMInterdictionDialog(QDialog):
    def __init__(self, view, group, parent=None):
        super().__init__(parent)
        self.view = view
        self.group = group
        self.model = RiverQMInterdiction(view)
        self.setWindowTitle("Interdict River Quartermaster")
        form = QFormLayout(self)
        self.target, self.ships = QComboBox(), QListWidget()
        self.ships.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        for uid, unit in self.model.quartermasters(group).items():
            self.target.addItem(f"{unit['name']} · {view.mapped_hex_reference(unit['hex_key'])}", uid)
        for uid in self.model.groups.states()[group]["members"]:
            if view.units[uid].get("naval_ammo_spent", 0) >= MAGAZINE_CHARGES:
                continue
            item = QListWidgetItem(view.units[uid]["name"], self.ships)
            item.setData(Qt.ItemDataRole.UserRole, uid)
        if self.ships.count():
            self.ships.item(0).setSelected(True)
        self.destination, self.water_link, self.ruling = QLineEdit(), QLineEdit(), QLineEdit()
        self.destination.setPlaceholderText("Printed hex reference of the receiving port")
        self.water_link.setPlaceholderText("Printed sea-leg hexes, in order and separated by commas")
        self.ruling.setPlaceholderText("Confirm the operating route and applicable daylight combat conditions")
        self.radar = QCheckBox("Searching group uses reviewed radar")
        form.addRow("River Quartermaster", self.target)
        form.addRow("Receiving port", self.destination)
        form.addRow("Non-river stretch", self.water_link)
        form.addRow("Firing ships", self.ships)
        form.addRow(self.radar)
        self.drm = {}
        for key, label in (("spotting_drm", "Other spotting DRM"), ("gunnery_drm", "Gunnery DRM"),
                           ("critical_drm", "Critical DRM")):
            field = self.drm[key] = QSpinBox()
            field.setRange(-99, 99)
            form.addRow(label, field)
        form.addRow("Route and rule evidence", self.ruling)
        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.resolve = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.resolve.setText("Search and Engage")
        self.ships.itemSelectionChanged.connect(self.update_resolve)
        self.update_resolve()
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def update_resolve(self):
        self.resolve.setEnabled(bool(self.target.count() and self.ships.selectedItems()))

    def apply(self):
        try:
            destination = supply_hex(self.view, self.destination.text())
            water_link = [supply_hex(self.view, reference) for reference in self.water_link.text().split(",")
                          if reference.strip()]
            firing = [item.data(Qt.ItemDataRole.UserRole) for item in self.ships.selectedItems()]
            row = self.model.record(self.group, self.target.currentData(), destination, water_link,
                                    firing, radar=self.radar.isChecked(), ruling=self.ruling.text(),
                                    **{name: field.value() for name, field in self.drm.items()})
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.result_row = row
        self.accept()
