"""Review on-map airbase capacity, damage, engineer repairs, and capture."""
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QWidget

from game.airbases import AirbaseOperations, based_aircraft_losses, tender_capacity, verified_floatplane_port
from game.engineer_support import EngineerSupport, support_entries
from rules.engineer_support import CONSTRUCTION, MUD_AIRBASE_SUPPORT, active_engineer_support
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
        self.commando, self.sabotage_target = QComboBox(), QComboBox()
        self.commando.addItem("Choose a commando", None)
        self.sabotage_target.addItem("Choose a grounded aircraft", None)
        self.sabotage_drm = QSpinBox()
        self.sabotage_drm.setRange(-99, 99)
        sabotage_panel = QWidget()
        sabotage_form = QFormLayout(sabotage_panel)
        sabotage_form.addRow("Special Forces", self.commando)
        sabotage_form.addRow("Sabotage target", self.sabotage_target)
        sabotage_form.addRow("Reviewed Success Table modifier", self.sabotage_drm)
        mud_panel = QWidget()
        mud_form = QFormLayout(mud_panel)
        self.mud_geography = QComboBox()
        self.mud_geography.addItem("Choose reviewed geography", None)
        self.mud_geography.addItem("Developed world", "developed")
        self.mud_geography.addItem("Outside developed world", "outside")
        self.mud_field_sizes = QLineEdit()
        self.mud_field_sizes.setPlaceholderText("Optional individual field capacities, separated with spaces")
        mud_form.addRow("Site geography", self.mud_geography)
        mud_form.addRow("Airfield capacities", self.mud_field_sizes)
        self.mud_engineer = QComboBox()
        self.mud_engineer.addItem("Choose a construction-capable engineer", None)
        for uid, member in EngineerSupport(view).engineers({self.model.site}):
            if member["kind"] in CONSTRUCTION:
                self.mud_engineer.addItem(view.units[uid]["name"], uid)
        current_orders = active_engineer_support(support_entries(view), {}, game_turn=view.turn_state["game_turn"])
        self.mud_assignment = next(
            (key for key, (_, row) in current_orders.items() if row["operation"] == MUD_AIRBASE_SUPPORT
             and tuple(row["site"]) == self.model.site and state and row["side"] == state["side"]), None)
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
                self.operation.addItem("Review muddy airbase geography and capacities", "review_mud")
                if self.mud_assignment:
                    self.operation.addItem("Release muddy-airbase engineer", "release_mud")
                elif self.mud_engineer.count() > 1:
                    self.operation.addItem("Assign engineer to keep airbase open in mud", "assign_mud")
            self.operation.addItem("Review capture", "capture")
            if self.model.commando_entry(state):
                self.operation.addItem("Seize unoccupied airbase with Special Forces", "commando_capture")
            agents, targets = self.model.sabotage_options()
            if agents and targets:
                self.operation.addItem("Sabotage grounded aircraft with Special Forces", "commando_sabotage")
                for uid in sorted(agents):
                    self.commando.addItem(view.units[uid]["name"], uid)
                for uid in sorted(targets):
                    self.sabotage_target.addItem(view.units[uid]["name"], uid)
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
        self.escape.setToolTip("Each wing must be able to fly from the captured base to the selected refuge. "
                               "Only night-capable wings can attempt the flight if either base is in polar darkness.")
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
        form.addRow(sabotage_panel)
        form.addRow(mud_panel)
        form.addRow("Muddy-airbase engineer", self.mud_engineer)
        self.operation.currentIndexChanged.connect(
            lambda: mud_panel.setVisible(self.operation.currentData() == "review_mud"))
        self.operation.currentIndexChanged.connect(
            lambda: form.setRowVisible(self.mud_engineer, self.operation.currentData() == "assign_mud"))
        mud_panel.hide()
        form.setRowVisible(self.mud_engineer, False)
        self.operation.currentIndexChanged.connect(
            lambda: assignment_panel.setVisible(self.operation.currentData() == "review_basing"))
        self.operation.currentIndexChanged.connect(
            lambda: sabotage_panel.setVisible(self.operation.currentData() == "commando_sabotage"))
        if state is None:
            self.facility.currentIndexChanged.connect(self.refresh_capacity)
        assignment_panel.hide()
        sabotage_panel.hide()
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
            operation = self.operation.currentData()
            if operation == "assign_mud":
                EngineerSupport(self.model.view).assign(MUD_AIRBASE_SUPPORT, self.model.site,
                                                        [self.mud_engineer.currentData()], ruling=self.ruling.text())
            elif operation == "release_mud":
                EngineerSupport(self.model.view).release(self.mud_assignment, ruling=self.ruling.text())
            elif operation == "commando_sabotage":
                self.model.sabotage_aircraft(self.commando.currentData(), self.sabotage_target.currentData(),
                                             self.ruling.text(), drm=self.sabotage_drm.value())
            else:
                sizes = None
                if operation == "review_mud" and self.mud_field_sizes.text().strip():
                    sizes = [int(size) for size in self.mud_field_sizes.text().split()]
                self.model.record(operation, capacity=self.capacity.value(), amount=self.hits.value(),
                                  ruling=self.ruling.text(), facility=self.facility.currentData(), escape_destination=escape,
                                  assignments={uid: choice.currentData() for uid, choice in self.assignments.items()},
                                  mud_geography=self.mud_geography.currentData(), mud_field_sizes=sizes)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()

    def repair(self):
        dialog = EngineeringDialog(self.model.view, self)
        dialog.operation.setCurrentIndex(dialog.operation.findData("repair_airbase"))
        if dialog.exec():
            self.accept()
