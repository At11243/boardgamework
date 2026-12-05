"""Player controls for owning-phase formation changes and engineer work."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QSpinBox, QVBoxLayout)

from game.engineering_work import CONSTRUCTION_KINDS, EngineeringWork
from game.formation_changes import FormationChanges
from game.soviet_special_operations import special_forces
from rules.engineering import (BRIDGE_OPERATIONS, BRIDGE_SABOTAGE, FACILITY_WORK, FORMATION_EVENT, INDUSTRIAL_WORK, NAVAL_ENGINEERING_FACILITIES,
                               ROAD_STAGES, facility_remaining_capacity, naval_facility_works)
from rules.infrastructure_strike import port_damage_history
from rules.opening_setup import PORT_BASING_CAPACITY


class FormationDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Unit Breakdowns and Arko Assembly")
        self.changes = FormationChanges(view)
        self.operation = QComboBox()
        for label, value in (("Split division", "split"), ("Reassemble division", "reassemble"),
                             ("Assemble Arko", "assemble_arko"), ("Disassemble Arko", "disassemble_arko")):
            self.operation.addItem(label, value)
        self.formation = QComboBox()
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Designation, unit type, or catalog ID")
        self.components = QListWidget()
        self.components.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.fixed = QCheckBox("The OB names these specific components")
        self.ruling = QLineEdit()
        layout = QFormLayout(self)
        layout.addRow("Selected hex", QLabel(view.mapped_hex_reference(view.selected_hex_key) if view.selected_hex_key else "Select the formation hex on the map"))
        layout.addRow("Action", self.operation)
        layout.addRow("Division or Arko host", self.formation)
        layout.addRow("Find components", self.filter)
        layout.addRow("Select component counters", self.components)
        layout.addRow(self.fixed)
        layout.addRow("OB/P&E page and eligibility", self.ruling)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.filter.textChanged.connect(self.filter_components)
        self.refresh()

    def refresh(self):
        view = self.changes.view
        active = [unit for unit in view.units.values() if unit["hex_key"] is not None and unit["hex_key"] == view.selected_hex_key]
        self.formation.clear()
        self.components.clear()
        operation = self.operation.currentData()
        if operation == "reassemble":
            history = view.action_history
            ids = {entry["payload"]["formation"] for entry in history["entries"][:history["cursor"]]
                   if entry["kind"] == FORMATION_EVENT}
            for uid in sorted(ids):
                box = self.changes.box(uid, "split")
                if box:
                    parent = box["counter_changes"][0]["before"]
                    children = [view.units.get(change["unit_id"]) for change in box["counter_changes"][1:]]
                    if all(unit and unit["hex_key"] == view.selected_hex_key for unit in children):
                        self.formation.addItem(parent["name"], uid)
        else:
            for unit in active:
                self.formation.addItem(unit["name"], unit["unit_id"])
        if operation == "split":
            for uid, definition in self.changes.definitions.items():
                if (definition.get("review_status") == "Verified" and definition.get("counter_category") == "Ground unit"
                        and definition.get("unit_size") in ("Regiment", "Brigade")):
                    label = " · ".join(filter(None, (definition.get("designation"), definition.get("nationality"),
                                                     definition.get("unit_type"), uid)))
                    self.add_component(label, uid)
        elif operation == "assemble_arko":
            for unit in active:
                self.add_component(unit["name"], unit["unit_id"])
        self.components.sortItems()
        self.filter_components()
        self.fixed.setEnabled(operation == "split")

    def add_component(self, label, uid):
        item = QListWidgetItem(label, self.components)
        item.setData(Qt.ItemDataRole.UserRole, uid)

    def filter_components(self):
        query = self.filter.text().strip().casefold()
        for i in range(self.components.count()):
            item = self.components.item(i)
            item.setHidden(query not in item.text().casefold())

    def apply(self):
        operation, uid = self.operation.currentData(), self.formation.currentData()
        selected = [item.data(Qt.ItemDataRole.UserRole) for item in self.components.selectedItems()]
        ruling = self.ruling.text()
        try:
            if uid is None:
                raise ValueError("Choose a formation in the selected hex.")
            if operation == "split":
                self.changes.split(uid, selected, fixed=self.fixed.isChecked(), ruling=ruling)
            elif operation == "assemble_arko":
                self.changes.assemble_arko(uid, selected, ruling=ruling)
            else:
                getattr(self.changes, operation)(uid, ruling=ruling)
        except (ValueError, ZeroDivisionError) as error:
            QMessageBox.warning(self, "Formation Change", str(error))
            return
        self.accept()


class EngineeringDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Engineering Projects")
        self.work = EngineeringWork(view)
        self.fields = {}
        self.operation = QComboBox()
        for label, value in (("Build airfield", "build_airfield"), ("Build airstrip", "build_airstrip"),
                             ("Repair airbase hits", "repair_airbase"),
                             ("Record starting road stage", "register_road"), ("Upgrade road one stage", "upgrade_road"),
                             ("Record bridge condition", "review_bridge"), ("Repair bridge hit", "repair_bridge"),
                             ("Demolish bridge", "demolish_bridge"),
                             ("Special Forces bridge sabotage", BRIDGE_SABOTAGE),
                             ("Start or continue timed bridge rebuild", "rebuild_bridge"),
                             ("Reconnect railway across bridge", "reconnect_bridge"), ("Demolish port capacity", "demolish_port"),
                             ("Record resolved bombardment hits on port", "record_port_hits"),
                             ("Review naval facility condition", "review_naval_facility"),
                             ("Demolish naval facility capacity", "demolish_naval_facility"),
                             ("Record resolved hits on naval facility", "record_naval_facility_hits"),
                             ("Repair naval facility hit", "repair_naval_facility"),
                             ("Record factory production hits", "record_factory_hits"),
                             ("Repair factory production damage", "repair_factory"),
                             ("Repair River Quartermaster", "repair_river_qm")):
            self.operation.addItem(label, value)
        self.form = QFormLayout()
        layout = QVBoxLayout(self)
        layout.addLayout(self.form)
        site = self.work.site
        self.form.addRow("Selected hex", QLabel(view.mapped_hex_reference(site) if site else "Select an engineering site on the map"))
        self.form.addRow("Project", self.operation)
        self.end = QComboBox()
        self.end.addItem("No adjoining hex", None)
        if site in view.hexes:
            for end in self.work.rail.neighbors(site):
                if end in view.hexes:
                    self.end.addItem(view.mapped_hex_reference(end), end)
        self.form.addRow("Other end", self.end)
        self.combo("stage", "Road stage", ROAD_STAGES)
        self.combo("terrain", "Road terrain", ("Clear", "Hills", "Mountain", "Swamp"))
        self.combo("edge", "Hexside surcharge", ("None", "Hills", "Escarpment", "Mountain"))
        self.combo("vegetation", "Terrain vegetation", ("", "Woods", "Jungle"))
        self.combo("edge_vegetation", "Hexside vegetation", ("", "Woods", "Jungle"))
        self.combo("river", "River crossing", ("", "Minor River", "Major River"))
        self.checkbox("existing_bridge", "Use an existing bridge")
        self.combo("bridge_class", "Bridge class", ("minor", "major", "soviet_major"))
        self.hits = QSpinBox()
        self.hits.setRange(0, 3)
        self.form.addRow("Current bridge hits", self.hits)
        self.repair_hits = QSpinBox()
        self.repair_hits.setRange(1, 99)
        self.form.addRow("Airbase hits to repair", self.repair_hits)
        self.facility = QComboBox()
        self.facility.addItems(NAVAL_ENGINEERING_FACILITIES)
        self.form.addRow("Separate facility target", self.facility)
        self.combo("facility_damage_type", "Facility hit to repair", ("", "Ordinary", "Bombing"))
        self.facility_hits = QSpinBox()
        self.facility_hits.setRange(0, 99)
        self.form.addRow("Existing facility hits", self.facility_hits)
        self.facility_capacity = QComboBox()
        for repair, build in ((24, 24), (12, 12), (6, 6), (6, 1), (12, 0), (6, 0), (0, 0)):
            self.facility_capacity.addItem(f"{repair} repair / {build} build SP", (repair, build))
        self.form.addRow("Printed facility capacity", self.facility_capacity)
        self.available_capacity = QLabel()
        self.form.addRow("Current repair / build SP", self.available_capacity)
        self.port_capacity = QLabel()
        self.form.addRow("Current port capacity", self.port_capacity)
        self.factory, self.other_factory = QComboBox(), QComboBox()
        self.other_factory.addItem("No second factory", None)
        for uid, unit in self.work.local_factories().items():
            self.factory.addItem(unit["name"], uid)
            self.other_factory.addItem(unit["name"], uid)
        self.factory_hits = QSpinBox()
        self.factory_hits.setRange(1, 99)
        self.form.addRow("Factory", self.factory)
        self.form.addRow("Second co-located factory", self.other_factory)
        self.form.addRow("Adjudicated production hits", self.factory_hits)
        self.river_qm = QComboBox()
        for uid, (unit, _) in self.work.damaged_river_quartermasters().items():
            self.river_qm.addItem(unit["name"], uid)
        self.form.addRow("Damaged River Quartermaster", self.river_qm)
        self.bai = QSpinBox()
        self.bai.setRange(0, 4)
        self.form.addRow("Reviewed BAI level", self.bai)
        self.sabotage_drm = QSpinBox()
        self.sabotage_drm.setRange(-99, 99)
        self.form.addRow("Reviewed Success Table DRM", self.sabotage_drm)
        self.checkbox("disconnected", "The rail line needs reconnection")
        self.checkbox("long_rebuild", "Soviet high-capacity major bridge south of Kiev (40 turns)")
        self.combo("weather", "Reviewed weather if unknown", ("", "G", "P", "S"))
        self.combo("mud", "Reviewed ground if unknown", ("", "Dry", "Mud"))
        self.combo("axis", "Axis airbase restriction", ("", "Applies", "Exempt"))
        self.combo("labour", "Reviewed local labour", ("", "Civilian Labour", "Slave Labour"))
        self.checkbox("glider_strip", "Build immediately after a successful glider landing (7.G.9.c)")
        self.funding = QFormLayout()
        layout.addLayout(self.funding)
        self.ruling = QLineEdit()
        self.form.addRow("Rule and site evidence", self.ruling)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.end.currentIndexChanged.connect(self.refresh)
        self.facility.currentIndexChanged.connect(self.refresh)
        self.fields["glider_strip"].toggled.connect(self.refresh)
        self.refresh()

    def combo(self, name, label, choices):
        field = self.fields[name] = QComboBox()
        for value in choices:
            field.addItem(value or "Select if applicable", value)
        self.form.addRow(label, field)

    def checkbox(self, name, label):
        self.fields[name] = QCheckBox(label)
        self.form.addRow(self.fields[name])

    def refresh(self):
        operation = self.operation.currentData()
        road = operation in ("register_road", "upgrade_road")
        bridge = operation in BRIDGE_OPERATIONS
        self.form.setRowVisible(self.end, road or bridge or operation == "build_airstrip")
        self.form.setRowVisible(self.hits, operation == "review_bridge")
        self.form.setRowVisible(self.repair_hits, operation == "repair_airbase")
        self.form.setRowVisible(self.facility, operation in FACILITY_WORK)
        self.form.setRowVisible(self.facility_hits, operation in ("review_naval_facility", "record_naval_facility_hits", "record_port_hits"))
        self.form.setRowVisible(self.facility_capacity, operation == "review_naval_facility")
        self.form.setRowVisible(self.available_capacity, operation in FACILITY_WORK)
        self.form.setRowVisible(self.port_capacity, operation == "demolish_port")
        if operation == "demolish_port":
            props = self.work.view.map_definitions.get(self.work.site, {})
            port = (props.get("port") or {}).get("type")
            if port in PORT_BASING_CAPACITY:
                ledger = port_damage_history(self.work.entries)
                site, turn = self.work.site, self.work.window[0]
                basing = ledger.military_capacity(site, turn, PORT_BASING_CAPACITY[port])
                cargo = ledger.cargo_capacity(site, turn, port)
                self.port_capacity.setText(f"{basing} basing and military SP · {cargo} cargo CP")
            else:
                self.port_capacity.setText("Port type needs review")
        if operation in FACILITY_WORK:
            state = naval_facility_works(self.work.entries).get((self.work.site, self.facility.currentText()))
            if state:
                repair, build = facility_remaining_capacity(state, self.work.window[0])
                self.available_capacity.setText(f"{repair} / {build}")
            else:
                self.available_capacity.setText("Condition needs review")
        industrial = operation in INDUSTRIAL_WORK
        self.form.setRowVisible(self.factory, industrial)
        self.form.setRowVisible(self.other_factory, operation == "repair_factory")
        self.form.setRowVisible(self.factory_hits, operation == "record_factory_hits")
        self.form.setRowVisible(self.river_qm, operation == "repair_river_qm")
        review = operation in ("register_road", "review_bridge", "review_naval_facility", "record_factory_hits",
                               "record_naval_facility_hits", "record_port_hits",
                               BRIDGE_SABOTAGE)
        self.form.setRowVisible(self.sabotage_drm, operation == BRIDGE_SABOTAGE)
        self.form.setRowVisible(self.bai, not industrial and not review and operation not in ("rebuild_bridge", "demolish_bridge"))
        for name, field in self.fields.items():
            shown = {"stage": road, "bridge_class": operation in ("review_bridge", "demolish_bridge"), "disconnected": operation == "review_bridge",
                     "axis": operation == "build_airfield" and self.work.side == "axis",
                     "weather": not industrial and not review and operation not in ("reconnect_bridge", "rebuild_bridge", "demolish_bridge", "repair_river_qm"),
                     "mud": not industrial and not review and operation not in ("reconnect_bridge", "rebuild_bridge", "demolish_bridge", "repair_river_qm"),
                     "long_rebuild": operation == "rebuild_bridge",
                     "glider_strip": operation == "build_airstrip",
                     "labour": not industrial and not review and operation not in ("rebuild_bridge", "demolish_bridge", "reconnect_bridge", "repair_river_qm"),
                     "facility_damage_type": operation == "repair_naval_facility"}.get(name, operation == "upgrade_road")
            self.form.setRowVisible(field, shown)
        while self.funding.rowCount():
            self.funding.removeRow(0)
        self.contributions = {}
        if operation == BRIDGE_SABOTAGE:
            view = self.work.view
            ends = {self.work.site, self.end.currentData()} - {None}
            definitions = view.load_unit_definitions_lookup()
            for uid, unit in view.units.items():
                if unit["hex_key"] in ends and special_forces(view, unit, definitions.get(unit["type_id"], {})):
                    box = self.contributions[uid] = QCheckBox(f"Attempt with {unit['name']}")
                    self.funding.addRow(box)
            return
        if review:
            return
        end = self.end.currentData() if bridge or operation == "build_airstrip" else None
        if operation == "demolish_bridge":
            for uid, unit in self.work.view.units.items():
                if unit.get("hex_key") in {self.work.site, end} - {None}:
                    box = self.contributions[uid] = QCheckBox(f"Spend 1 MP from {unit['name']}")
                    self.funding.addRow(box)
            return
        timed = operation == "rebuild_bridge"
        glider_builders = self.work.glider_builders() if operation == "build_airstrip" and self.fields["glider_strip"].isChecked() else None
        for uid, (unit, kind, _, available) in self.work.builders([self.work.site, *([end] if end else [])],
                                                                 require_tactical=not timed,
                                                                 glider_engineers=glider_builders or ()).items():
            if glider_builders is not None and uid not in glider_builders:
                continue
            if operation == "repair_river_qm" and kind not in CONSTRUCTION_KINDS:
                continue
            if timed:
                field = self.contributions[uid] = QCheckBox(f"Assign {unit['name']} · {kind}")
                self.funding.addRow(field)
                continue
            if operation == "repair_factory":
                field = self.contributions[uid] = QCheckBox(f"Spend all MPs from {unit['name']} · {kind}")
                self.funding.addRow(field)
                continue
            field = self.contributions[uid] = QLineEdit()
            field.setPlaceholderText("Tactical MPs")
            field.setEnabled(available >= 1)
            self.funding.addRow(f"{unit['name']} · {kind} · {available} MP", field)

    def apply(self):
        values = {name: widget.isChecked() if isinstance(widget, QCheckBox) else widget.currentData()
                  for name, widget in self.fields.items()}
        factors = {name: values[name] for name in ("terrain", "edge", "vegetation", "edge_vegetation", "river", "existing_bridge")}
        operation = self.operation.currentData()
        hits = {"review_naval_facility": self.facility_hits.value(), "record_naval_facility_hits": self.facility_hits.value(),
                "record_port_hits": self.facility_hits.value(),
                "record_factory_hits": self.factory_hits.value()}.get(
            operation, self.hits.value())
        factories = [self.factory.currentData(), self.other_factory.currentData() if operation == "repair_factory" else None]
        try:
            if operation == BRIDGE_SABOTAGE:
                agents = [uid for uid, box in self.contributions.items() if box.isChecked()]
                if len(agents) != 1:
                    raise ValueError("Select one Special Forces counter at either end of the bridge.")
                result = self.work.sabotage_bridge(self.end.currentData(), agents[0], drm=self.sabotage_drm.value(),
                                                   ruling=self.ruling.text())
                QMessageBox.information(self, "Bridge Sabotage", "Bridge destroyed." if result["success"]
                                        else "The attempt failed. Bridge condition unchanged.")
                self.accept()
                return
            self.work.perform(operation, {
                              uid: int(box.isChecked()) if isinstance(box, QCheckBox) else box.text().strip() or "0"
                              for uid, box in self.contributions.items()},
                              ruling=self.ruling.text(), end=self.end.currentData(), stage=values["stage"],
                              bridge_class=values["bridge_class"], connected=not values["disconnected"],
                              hits=hits,
                              road_factors=factors, reviewed_weather={"weather": values["weather"],
                                                                     "mud": {"Dry": False, "Mud": True}.get(values["mud"])},
                              glider_strip=values["glider_strip"],
                              axis_restricted={"Applies": True, "Exempt": False}.get(values["axis"]),
                              long_soviet_rebuild=values["long_rebuild"], bai_level=self.bai.value(),
                              repair_hits=self.repair_hits.value(), facility=self.facility.currentText(),
                              damage_type=values["facility_damage_type"].lower() or None,
                              capacity=self.facility_capacity.currentData(), factory_ids=[uid for uid in factories if uid],
                              river_qm=self.river_qm.currentData(),
                              labour={"Civilian Labour": "civilian", "Slave Labour": "slave"}.get(values["labour"])
                              if operation != "repair_river_qm" else None)
        except (ValueError, ZeroDivisionError) as error:
            QMessageBox.warning(self, "Engineering Project", str(error))
            return
        self.accept()
