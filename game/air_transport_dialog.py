"""Review a ground unit, Type T transport, and destination before flying."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout,
)

from game.air_transport import AirTransport


class AirTransportDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.transport = AirTransport(view)
        self.setWindowTitle("Airlift Ground Unit")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.aircraft = QListWidget()
        self.aircraft.setAccessibleName("Select the transports for this airlift")
        self.cargo, self.destination = QComboBox(), QComboBox()
        definitions = view.load_unit_definitions_lookup()
        for uid, unit in view.units.items():
            if unit["hex_key"] != view.selected_hex_key:
                continue
            if (unit.get("air_base") or {}).get("kind") == "airbase":
                definition = definitions.get(unit["type_id"], {})
                face = definition.get("aircraft", {}).get(view.effective_unit_face(unit), {})
                if (face.get("aircraft_type_code") or "").strip().upper() == "T":
                    item = QListWidgetItem(unit["name"])
                    item.setData(Qt.ItemDataRole.UserRole, uid)
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(Qt.CheckState.Checked if self.aircraft.count() == 0 else Qt.CheckState.Unchecked)
                    self.aircraft.addItem(item)
            elif definitions.get(unit["type_id"], {}).get("counter_category") == "Ground unit":
                self.cargo.addItem(unit["name"], uid)
        if self.cargo.findData(view.selected_unit_id) >= 0:
            self.cargo.setCurrentIndex(self.cargo.findData(view.selected_unit_id))
        form.addRow("Transport aircraft", self.aircraft)
        form.addRow("Ground counter", self.cargo)
        form.addRow("Destination airbase", self.destination)
        self.ruling = QLineEdit()
        form.addRow("Reviewed operating and route conditions", self.ruling)
        layout.addLayout(form)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        self.fly_button = buttons.button(QDialogButtonBox.StandardButton.Apply)
        self.fly_button.setText("Fly Airlift")
        self.fly_button.clicked.connect(self.fly)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.quotes = {}
        self.aircraft.itemChanged.connect(self.load_destinations)
        self.cargo.currentIndexChanged.connect(self.load_destinations)
        self.destination.currentIndexChanged.connect(self.show_quote)
        self.load_destinations()

    def aircraft_ids(self):
        return [item.data(Qt.ItemDataRole.UserRole) for index in range(self.aircraft.count())
                if (item := self.aircraft.item(index)).checkState() == Qt.CheckState.Checked]

    def load_destinations(self, *_):
        self.quotes = {}
        self.destination.clear()
        self.fly_button.setEnabled(False)
        try:
            self.quotes = self.transport.destinations(self.aircraft_ids(), self.cargo.currentData())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        for key, (base, distance, _) in sorted(self.quotes.items(), key=lambda item: (item[1][1], item[1][0]["name"])):
            reference = self.transport.view.mapped_hex_reference(key)
            self.destination.addItem(f"{base['name']} · {reference} · {distance} hexes", key)
        self.show_quote()

    def show_quote(self, *_):
        choice = self.quotes.get(self.destination.currentData())
        if not choice:
            self.feedback.setText("No known friendly owned airbase within range of all selected aircraft.")
            self.fly_button.setEnabled(False)
            return
        _, _, quote = choice
        if isinstance(quote, str):
            self.feedback.setText(quote)
            self.fly_button.setEnabled(False)
            return
        cold = " · Freezing at destination" if quote["freezing"] else ""
        self.feedback.setText(f"{quote['band']} Range · {quote['capacity']} SP capacity · {quote['mode_mp']} {quote['mode']} MP{cold}")
        self.fly_button.setEnabled(True)

    def fly(self):
        try:
            self.transport.fly(self.aircraft_ids(), self.cargo.currentData(), self.destination.currentData(),
                               ruling=self.ruling.text())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()
