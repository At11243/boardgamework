"""Review on-map airbase capacity, damage, engineer repairs, and capture."""
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox

from game.airbases import AirbaseOperations


class AirbaseOperationsDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Airbase Operations")
        self.model = AirbaseOperations(view, view.selected_hex_key)
        form = QFormLayout(self)
        state = self.model.initial()
        self.operation = QComboBox()
        if state is None:
            self.operation.addItem("Register reviewed airbase", "register")
        else:
            for text, value in (("Record resolved damage", "damage"), ("Repair hits", "repair"), ("Review capture", "capture")):
                self.operation.addItem(text, value)
        self.capacity, self.hits = QSpinBox(), QSpinBox()
        self.capacity.setRange(1, 99)
        self.capacity.setValue(state["capacity"] if state else 1)
        self.capacity.setEnabled(state is None)
        self.hits.setRange(0, 99)
        self.hits.setValue(1 if state else 0)
        self.engineer = QComboBox()
        for uid, unit in view.units.items():
            if unit["hex_key"] == self.model.site and not view.counter_housed(unit):
                self.engineer.addItem(unit["name"], uid)
        self.ruling, self.status = QLineEdit(), QLabel()
        self.status.setWordWrap(True)
        form.addRow("Operation", self.operation)
        form.addRow("Undamaged capacity", self.capacity)
        form.addRow("Hits or hit change", self.hits)
        form.addRow("Repair engineer", self.engineer)
        form.addRow("Facility or combat evidence", self.ruling)
        if state:
            form.addRow(QLabel(f"{state['side'].title()} · {state['hits']} damage hits"))
        form.addRow(self.status)
        apply = QPushButton("Record Airbase Operation")
        apply.clicked.connect(self.apply)
        form.addRow(apply)

    def apply(self):
        try:
            self.model.record(self.operation.currentData(), capacity=self.capacity.value(), amount=self.hits.value(),
                              engineer_id=self.engineer.currentData(), ruling=self.ruling.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
