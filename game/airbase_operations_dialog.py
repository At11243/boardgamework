"""Review on-map airbase capacity, damage, engineer repairs, and capture."""
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QWidget

from game.airbases import AirbaseOperations, based_aircraft_losses, tender_capacity, verified_floatplane_port
from game.engineering_dialog import EngineeringDialog
from rules.air_operations import basing_facilities


class AirbaseOperationsDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Airbase Operations")
        self.model = AirbaseOperations(view, view.selected_hex_key)
        form = QFormLayout(self)
        state = self.model.initial()
        self.operation = QComboBox()
        self.facility = QComboBox()
        self.assignments = {}
        assignment_panel = QWidget()
        assignment_form = QFormLayout(assignment_panel)
        for text, value in (("Reviewed aggregate", None), ("Airfield", "airfield"), ("Airstrip", "airstrip")):
            self.facility.addItem(text, value)
        if state is None:
            self.operation.addItem("Register reviewed airbase", "register")
            if verified_floatplane_port(view, view.selected_hex_key):
                self.facility.addItem("Port-only floatplane base", "floatplane_port")
            owner = view.hexes.get(view.selected_hex_key, {}).get("owner_side")
            if owner and tender_capacity(view, view.selected_hex_key, owner):
                self.facility.addItem("DAV-supported floatplane base", "floatplane_tender")
        else:
            if not state.get("water_only"):
                self.operation.addItem("Record resolved damage", "damage")
            self.operation.addItem("Review capture", "capture")
            if state.get("field_capacity"):
                self.operation.addItem("Remove empty airfields", "remove_airfields")
            facilities = basing_facilities(state)
            if len(facilities) > 1:
                for change in based_aircraft_losses(view, view.selected_hex_key, state["side"]):
                    aircraft = change["before"]
                    choice = QComboBox()
                    choice.addItem("Select reviewed facility", None)
                    for facility in sorted(facilities):
                        choice.addItem(facility.capitalize(), facility)
                    choice.setCurrentIndex(max(0, choice.findData(aircraft["air_base"].get("facility"))))
                    self.assignments[change["unit_id"]] = choice
                    assignment_form.addRow(aircraft["name"], choice)
                if self.assignments:
                    self.operation.addItem("Review aircraft basing at mixed facilities", "review_basing")
        self.capacity, self.hits = QSpinBox(), QSpinBox()
        self.capacity.setRange(0 if state and state.get("water_only") else 1, 99)
        self.capacity.setValue(state["capacity"] if state else 1)
        self.capacity.setEnabled(state is None)
        self.hits.setRange(0, 99)
        self.hits.setValue(1 if state and not state.get("water_only") else 0)
        self.ruling, self.status = QLineEdit(), QLabel()
        self.escape = QLineEdit()
        self.escape.setPlaceholderText("Optional printed reference for eligible national escape attempts")
        self.status.setWordWrap(True)
        form.addRow("Operation", self.operation)
        form.addRow("Undamaged capacity", self.capacity)
        if state is None:
            form.addRow("Facility type", self.facility)
        form.addRow("Hits or hit change", self.hits)
        form.addRow("Facility or combat evidence", self.ruling)
        if state:
            form.addRow("Air escape destination", self.escape)
            form.addRow(QLabel(f"{state['side'].title()} · {state['hits']} damage hits"))
            if not state.get("water_only"):
                repair = QPushButton("Open Engineering Repairs")
                repair.clicked.connect(self.repair)
                form.addRow(repair)
        form.addRow(self.status)
        form.addRow(assignment_panel)
        self.operation.currentIndexChanged.connect(
            lambda: assignment_panel.setVisible(self.operation.currentData() == "review_basing"))
        if state is None:
            self.facility.currentIndexChanged.connect(self.refresh_capacity)
        assignment_panel.hide()
        apply = QPushButton("Record Airbase Operation")
        apply.clicked.connect(self.apply)
        form.addRow(apply)

    def refresh_capacity(self, *_):
        water_only = self.facility.currentData() in ("floatplane_port", "floatplane_tender")
        self.capacity.setMinimum(0 if water_only else 1)
        if water_only:
            self.capacity.setValue(0)
            self.hits.setValue(0)
        self.capacity.setEnabled(not water_only)
        self.hits.setEnabled(not water_only)

    def apply(self):
        try:
            escape = None
            if self.operation.currentData() == "capture" and self.escape.text().strip():
                from game.air_supply import AirSupply

                escape = AirSupply(self.model.view).resolve_drop_reference(self.escape.text())
            self.model.record(self.operation.currentData(), capacity=self.capacity.value(), amount=self.hits.value(),
                              ruling=self.ruling.text(), facility=self.facility.currentData(), escape_destination=escape,
                              assignments={uid: choice.currentData() for uid, choice in self.assignments.items()})
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()

    def repair(self):
        dialog = EngineeringDialog(self.model.view, self)
        dialog.operation.setCurrentIndex(dialog.operation.findData("repair_airbase"))
        if dialog.exec():
            self.accept()
