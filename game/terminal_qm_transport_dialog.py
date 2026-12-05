"""Controls for moving a Supply Terminal with Quartermasters."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton)

from game.terminal_qm_transport import TerminalQMTransport
from game.supply_graph_dialog import supply_hex
from rules.terminal_supply import TERMINAL_QM_CARRIAGE, TERMINAL_QM_RIVER

MOTOR_SOURCE = "R16a 15.K.1.d and 15.L.2.e, printed pp121–122 / PDF pp123–124."
RIVER_SOURCE = "R16a 15.K.1.d and 15.L.3.c, printed pp121–123 / PDF pp123–125."


class TerminalQMTransportDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.transport = TerminalQMTransport(view)
        self.setWindowTitle("Supply Terminal Transport")
        self.form = QFormLayout(self)
        self.terminal, self.destination = QComboBox(), QComboBox()
        self.method = QComboBox()
        self.method.addItem("Motorised Quartermasters", False)
        self.method.addItem("River Quartermasters", True)
        self.carriers = QListWidget()
        self.carriers.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        self.ruling = QLineEdit(MOTOR_SOURCE)
        self.water_link = QLineEdit()
        self.water_link.setPlaceholderText("Printed water-leg hexes in order. Record ice and interdiction in the evidence.")
        self.form.addRow("Packed terminal", self.terminal)
        self.form.addRow("Carrier type", self.method)
        self.form.addRow("Co-located Quartermasters", self.carriers)
        self.form.addRow("Next hex", self.destination)
        self.form.addRow("Reviewed sea or lake stretch", self.water_link)
        self.form.addRow("Transport evidence", self.ruling)
        self.load_button = QPushButton("Load · 5 Tactical MPs per carrier")
        self.move_button = QPushButton("Move One Hex")
        self.unload_button = QPushButton("Unload · 5 Tactical MPs per carrier")
        self.release_button = QPushButton("Release After Carrier Loss or Separation")
        for operation, button in (("load", self.load_button), ("move", self.move_button),
                                  ("unload", self.unload_button), ("release", self.release_button)):
            button.clicked.connect(lambda _checked=False, op=operation: self.apply(op))
            self.form.addRow(button)
        for uid, unit in self.transport.terminals().items():
            self.terminal.addItem(unit["name"], uid)
        self.terminal.currentIndexChanged.connect(self.refresh)
        self.method.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        transport = self.transport
        uid = self.terminal.currentData()
        terminal = transport.view.units.get(uid, {})
        manifest = terminal.get(TERMINAL_QM_CARRIAGE)
        interrupted = transport.interrupted_carriers(manifest)
        river = terminal.get(TERMINAL_QM_RIVER, False) if manifest else self.method.currentData()
        if self.ruling.text() in (MOTOR_SOURCE, RIVER_SOURCE):
            self.ruling.setText(RIVER_SOURCE if river else MOTOR_SOURCE)
        self.carriers.clear()
        self.destination.clear()
        rated = transport.carriers(terminal_id=uid, river=river)
        if manifest:
            present = transport.carriers(terminal_id=uid, river=river,
                                         unlimited=[carrier for carrier, rating in manifest.items() if rating is None])
            if all(uid in present and present[uid] == capacity for uid, capacity in manifest.items()):
                destinations = transport.river_destinations() if river else transport.step_quotes(manifest)
                for site in destinations:
                    self.destination.addItem(transport.view.mapped_hex_reference(site), site)
        else:
            for carrier, rating in rated.items():
                name = transport.view.units[carrier]["name"]
                item = QListWidgetItem(f"{name} · {rating + ' SP' if rating else 'Unlimited'}")
                item.setData(Qt.ItemDataRole.UserRole, carrier)
                self.carriers.addItem(item)
        self.form.setRowVisible(self.carriers, not manifest)
        self.form.setRowVisible(self.method, not manifest)
        self.form.setRowVisible(self.destination, bool(manifest and not interrupted))
        self.form.setRowVisible(self.water_link, bool(river and manifest and not interrupted))
        self.form.setRowVisible(self.load_button, not manifest)
        self.form.setRowVisible(self.move_button, bool(manifest and not interrupted))
        self.form.setRowVisible(self.unload_button, bool(manifest and not interrupted))
        self.form.setRowVisible(self.release_button, bool(interrupted))
        self.load_button.setText("Load at Port" if river else "Load · 5 Tactical MPs per carrier")
        self.move_button.setText("Move to River Port" if river else "Move One Hex")
        self.unload_button.setText("Unload at Port" if river else "Unload · 5 Tactical MPs per carrier")
        self.load_button.setEnabled(bool(rated and uid))
        self.move_button.setEnabled(bool(self.destination.count()))

    def apply(self, operation):
        try:
            water_link = ()
            if operation == "move" and self.form.isRowVisible(self.water_link):
                water_link = [supply_hex(self.transport.view, ref) for ref in self.water_link.text().split(",") if ref.strip()]
            result = self.transport.perform(
                self.terminal.currentData(), operation, destination=self.destination.currentData(),
                carrier_ids=[item.data(Qt.ItemDataRole.UserRole) for item in self.carriers.selectedItems()],
                river=self.method.currentData(), water_link=water_link, ruling=self.ruling.text(),
            )
        except ValueError as error:
            QMessageBox.warning(self, "Supply Terminal Transport", str(error))
            return
        if result:
            self.accept()
