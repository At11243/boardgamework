"""Player controls for engineer-supported routes and supply landings."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QSpinBox)

from game.engineer_support import EngineerSupport, live_engineer_support, support_entries
from game.naval_cargo import NavalCargo
from game.naval_task_groups import NavalTaskGroups
from game.river_engineer_hq import RiverEngineerHQ
from game.water_transport import WaterRoutes
from rules.engineer_support import active_engineer_support, river_hq_records
from rules.rail import RailState
from rules.turn_sequence import phasing_side


class EngineerSupportDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Engineer Support for Bridges and Beaches")
        self.view, self.site = view, view.selected_hex_key
        self.model = EngineerSupport(view)
        self.groups = NavalTaskGroups(view)
        self.form = QFormLayout(self)
        self.operation = QComboBox()
        for title, code in (("Support supply across a destroyed Soviet bridge", "support_bridge_loc"),
                            ("Assign engineers to land beach supplies", "support_beach_supply"),
                            ("Assign engineers to base landing craft", "base_beach_craft"),
                            ("Land GSPs from an offshore convoy", "land_gsp"),
                            ("Base a landing-craft group at the beach", "base_group"),
                            ("Release an engineer assignment", "release")):
            self.operation.addItem(title, code)
        self.form.addRow("Site", QLabel(view.mapped_hex_reference(self.site) if self.site else "Select a site on the map"))
        self.form.addRow("Action", self.operation)
        self.end = QComboBox()
        if self.site in view.hexes:
            for end, _ in view.movement_neighbors(self.site, {}):
                if end in view.hexes:
                    self.end.addItem(view.mapped_hex_reference(end), end)
        self.form.addRow("Other bridge bank", self.end)
        self.routine = QCheckBox("The 40-turn Soviet bridge exception does not apply")
        self.form.addRow(self.routine)
        self.engineers = QListWidget()
        self.engineers.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        self.form.addRow("Engineer counters", self.engineers)
        self.group, self.cargo, self.kind, self.assignment = QComboBox(), QComboBox(), QComboBox(), QComboBox()
        self.kind.addItem("Landing craft (LC)", "LC")
        self.kind.addItem("Landing barges (LB)", "LB")
        self.sea = QComboBox()
        self.sea.addItem("Use recorded sea state", None)
        for condition in ("Calm", "Rough", "Stormy"):
            self.sea.addItem(condition, condition)
        self.quantity = QSpinBox()
        self.quantity.setRange(1, 99)
        for label, field in (("Offshore task group", self.group), ("Embarked GSP stock", self.cargo),
                             ("Transhipment craft", self.kind), ("Whole GSPs to land", self.quantity),
                             ("Sea condition", self.sea),
                             ("Existing assignment", self.assignment)):
            self.form.addRow(label, field)
        self.ruling, self.status = QLineEdit(), QLabel()
        self.status.setWordWrap(True)
        self.form.addRow("Rule and site evidence", self.ruling)
        self.form.addRow(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        self.form.addRow(buttons)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.end.currentIndexChanged.connect(self.refresh_engineers)
        self.group.currentIndexChanged.connect(self.refresh_cargo)
        self.refresh()

    def refresh(self):
        operation = self.operation.currentData()
        self.form.setRowVisible(self.end, operation == "support_bridge_loc")
        self.form.setRowVisible(self.routine, operation == "support_bridge_loc")
        self.form.setRowVisible(self.engineers, operation in ("support_bridge_loc", "support_beach_supply", "base_beach_craft"))
        self.form.setRowVisible(self.group, operation in ("land_gsp", "base_group"))
        for field in (self.cargo, self.quantity, self.kind, self.sea):
            self.form.setRowVisible(field, operation == "land_gsp")
        self.form.setRowVisible(self.assignment, operation == "release")
        self.refresh_engineers()
        self.group.clear()
        self.assignment.clear()
        if not self.site:
            return
        side = phasing_side(self.view.turn_state)
        if operation in ("land_gsp", "base_group"):
            adjacent = {end for end, _ in self.view.movement_neighbors(self.site, {})}
            for uid, group in self.groups.states().items():
                if not group["port"] and tuple(group["site"]) in adjacent and self.groups.group_side(uid) == side:
                    self.group.addItem(group["name"], uid)
        if operation == "release":
            entries = support_entries(self.view)
            active = active_engineer_support(entries, RailState(entries, self.view.turn_state).turn_starts,
                                             game_turn=self.view.turn_state["game_turn"])
            for uid, (_, row) in active.items():
                if row["side"] == side and tuple(row["site"]) == self.site:
                    self.assignment.addItem(row["operation"].replace("_", " "), uid)
        self.refresh_cargo()

    def refresh_engineers(self):
        self.engineers.clear()
        end = self.end.currentData() if self.operation.currentData() == "support_bridge_loc" else None
        for uid, row in self.model.engineers({self.site, end} - {None}):
            site = self.view.mapped_hex_reference(tuple(row["site"]))
            item = QListWidgetItem(f"{self.view.units[uid]['name']} · {row['sp']} SP · {site}", self.engineers)
            item.setData(Qt.ItemDataRole.UserRole, uid)

    def refresh_cargo(self):
        self.cargo.clear()
        state = self.groups.states().get(self.group.currentData(), {})
        for uid, cargo in state.get("cargo", {}).items():
            if cargo["kind"] == "stock" and cargo["gsp"] != "0":
                self.cargo.addItem(f"{cargo['nation']} · {cargo['gsp']} GSP", uid)

    def apply(self):
        operation, ruling = self.operation.currentData(), self.ruling.text()
        try:
            if operation == "release":
                self.model.release(self.assignment.currentData(), ruling=ruling)
            elif operation == "land_gsp":
                NavalCargo(self.view).land_beach_supply(self.group.currentData(), self.cargo.currentData(), self.site,
                                                        self.quantity.value(), craft_kind=self.kind.currentData(), ruling=ruling,
                                                        sea=self.sea.currentData())
            elif operation == "base_group":
                side = phasing_side(self.view.turn_state)
                support = next((uid for uid, row in live_engineer_support(self.view).items()
                                if tuple(row["site"]) == self.site and row["side"] == side and row["operation"] == "base_beach_craft"), None)
                if not support:
                    raise ValueError("Assign construction or port engineers to base craft at this beach first.")
                self.groups.hold(self.group.currentData(), ruling, beach_support=support)
            else:
                self.model.assign(operation, self.site,
                                  [item.data(Qt.ItemDataRole.UserRole) for item in self.engineers.selectedItems()],
                                  end=self.end.currentData(), ruling=ruling, routine_soviet_bridge=self.routine.isChecked())
        except (ValueError, ZeroDivisionError) as error:
            self.status.setText(str(error))
            return
        self.accept()


class RiverEngineerHQDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Scenario River Engineer HQ")
        self.view, self.site = view, view.selected_hex_key
        self.model = RiverEngineerHQ(view)
        self.form = QFormLayout(self)
        self.form.addRow(QLabel("Use only when the scenario source identifies a River Engineer HQ."))
        self.form.addRow("Selected port", QLabel(view.mapped_hex_reference(self.site) if self.site else "Select a port"))
        self.operation = QComboBox()
        for title, code in (("Review the scenario requirement", "review_river_hq"), ("Start emplacement", "start_river_hq"),
                            ("Complete emplacement", "complete_river_hq"), ("Pack the HQ", "pack_river_hq")):
            self.operation.addItem(title, code)
        self.river, self.ruling = QLineEdit(), QLineEdit()
        self.existing, self.end, self.hq = QComboBox(), QComboBox(), QComboBox()
        definitions = view.load_unit_definitions_lookup()
        routes = WaterRoutes(view)
        for key in view.hexes:
            if key != self.site and routes.port(key):
                self.end.addItem(view.mapped_hex_reference(key), key)
        for authority, _ in river_hq_records(support_entries(view)).values():
            if tuple(authority["site"]) == self.site:
                self.existing.addItem(authority["river"], authority["river"])
        for uid, unit in view.units.items():
            if unit["hex_key"] == self.site and (definition := definitions.get(unit["type_id"], {})).get("back_appearance") == "Printed image":
                if definition.get("counter_category") == "Ground unit" and any(
                        key in (definition.get("unit_type") or "") for key in ("Engineer", "HQ")):
                    self.hq.addItem(unit["name"], uid)
        for label, field in (("Action", self.operation), ("Named river", self.river), ("Last port on reviewed river reach", self.end),
                             ("Recorded river", self.existing), ("Reviewed HQ counter", self.hq),
                             ("Scenario authority and site evidence", self.ruling)):
            self.form.addRow(label, field)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.form.addRow(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        self.form.addRow(buttons)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        operation = self.operation.currentData()
        review = operation == "review_river_hq"
        self.form.setRowVisible(self.river, review)
        self.form.setRowVisible(self.end, review)
        self.form.setRowVisible(self.existing, not review)
        self.form.setRowVisible(self.hq, operation == "start_river_hq")

    def apply(self):
        operation, ruling = self.operation.currentData(), self.ruling.text()
        try:
            if operation == "review_river_hq":
                self.model.review(self.site, self.end.currentData(), self.river.text(), ruling=ruling)
            else:
                river = self.existing.currentData()
                if not river:
                    raise ValueError("Select a recorded scenario river.")
                self.model.deploy(operation, river, self.hq.currentData(), ruling=ruling)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
