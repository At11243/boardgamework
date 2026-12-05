"""Soviet interior transfers and factory evacuations."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSpinBox,
    QTabWidget, QVBoxLayout, QWidget,
)

from game.air_supply import AirSupply
from game.rail_work import RailNetwork
from game.soviet_rail import SovietRailOperations
from game.soviet_factory_reconstruction import SovietFactoryReconstruction
from rules.rail_capacity import CapacityLedger
from rules.soviet_factory_reconstruction import factory_duration
from rules.turn_sequence import phasing_side


class SovietRailDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view, self.rail = view, SovietRailOperations(view)
        self.setWindowTitle("Soviet Strategic Rail")
        self.resize(590, 310)
        layout = QVBoxLayout(self)
        ledger = CapacityLedger(RailNetwork(view).entries)
        gt = view.turn_state["game_turn"]
        layout.addWidget(QLabel(
            f"Game Turn {gt} · Rail SP available · On map {ledger.limit(gt, 'ussr_on_map') - ledger.spent(gt, 'ussr_on_map')}"
            f" · Off map {ledger.limit(gt, 'ussr_off_map') - ledger.spent(gt, 'ussr_off_map')}"
        ))
        tabs = QTabWidget()
        layout.addWidget(tabs)
        strategic, factories = QWidget(), QWidget()
        tabs.addTab(strategic, "Interior Transfer")
        tabs.addTab(factories, "Factory Evacuation")
        production, air_production, capture = QWidget(), QWidget(), QWidget()
        tabs.addTab(production, "Ground SRP Production")
        tabs.addTab(air_production, "Aircraft Production")
        tabs.addTab(capture, "Capture")
        reconstruction = QWidget()
        tabs.addTab(reconstruction, "Reconstruction")
        self.add_transfer(strategic)
        self.add_factories(factories)
        self.add_production(production)
        self.add_air_production(air_production)
        self.add_capture(capture)
        self.add_reconstruction(reconstruction)

    @staticmethod
    def status_label():
        label = QLabel()
        label.setWordWrap(True)
        return label

    def add_transfer(self, tab):
        form = QFormLayout(tab)
        self.unit = QComboBox()
        for uid, unit, _ in self.rail.soviet_counters("Ground unit"):
            site = unit["hex_key"]
            location = unit.get("off_map_location") or {}
            if site is None and location.get("kind") not in ("holding", "strategic") or site is not None and site != self.view.selected_hex_key:
                continue
            label = location.get("name") if site is None else self.view.mapped_hex_reference(site)
            self.unit.addItem(f"{unit['name']} · {label}", uid)
        self.rail_hex, self.transfer_evidence = QLineEdit(), QLineEdit()
        self.rail_hex.setPlaceholderText("Leave blank to use the selected map hex")
        self.points = QSpinBox()
        self.points.setRange(1, 10000)
        self.confirmed = QCheckBox("Confirm the OB transfer and the rail journey to or from the Soviet interior")
        self.transfer_status = self.status_label()
        form.addRow("Soviet unit", self.unit)
        form.addRow("On-map handoff hex", self.rail_hex)
        form.addRow("Reviewed rail points", self.points)
        form.addRow(self.confirmed)
        form.addRow("OB or strategic route evidence", self.transfer_evidence)
        form.addRow(self.transfer_status)
        button = QPushButton("Commit Rail Transfer")
        button.setEnabled(bool(self.unit.count()))
        button.clicked.connect(self.transfer)
        form.addRow(button)

    def add_factories(self, tab):
        form = QFormLayout(tab)
        self.factory_form = form
        self.factory_uid = QComboBox()
        self.factories = self.rail.factories()
        for uid, (unit, _) in self.factories.items():
            state = unit.get("soviet_factory_evacuation", {}).get("stage", "Available")
            place = (self.view.mapped_hex_reference(unit["hex_key"]) if unit["hex_key"] is not None
                     else (unit.get("off_map_location") or {}).get("name", "Soviet interior"))
            self.factory_uid.addItem(f"{unit['name']} · {place} · {state.replace('_', ' ')}", uid)
        self.factory_step = QComboBox()
        self.factory_destination, self.factory_evidence = QLineEdit(), QLineEdit()
        self.factory_destination.setPlaceholderText("Printed city or handoff hex, including region")
        self.interior_city = QLineEdit()
        self.interior_city.setPlaceholderText("Leave blank for an on-map destination")
        self.interior_points = QSpinBox()
        self.interior_points.setRange(0, 10000)
        self.factory_host = QComboBox()
        self.factory_engineers = QListWidget()
        self.factory_engineers.setMaximumHeight(92)
        self.armour_output = QLineEdit()
        self.factory_status = self.status_label()
        form.addRow("Factory", self.factory_uid)
        form.addRow("Operation", self.factory_step)
        form.addRow("On-map destination or handoff", self.factory_destination)
        form.addRow("Off-map city east of the Urals", self.interior_city)
        form.addRow("Reviewed off-map rail points", self.interior_points)
        form.addRow("Existing factory", self.factory_host)
        form.addRow("Engineer assignment", self.factory_engineers)
        form.addRow("Reviewed reduced Armour SRP output", self.armour_output)
        form.addRow("Rail and evacuation evidence", self.factory_evidence)
        form.addRow(self.factory_status)
        self.factory_button = QPushButton("Record Factory Evacuation")
        self.factory_button.clicked.connect(self.factory)
        form.addRow(self.factory_button)
        self.factory_uid.currentIndexChanged.connect(self.refresh_factories)
        self.factory_step.currentIndexChanged.connect(self.refresh_factory_controls)
        self.refresh_factories()

    def refresh_factories(self, *_):
        selected = self.factories.get(self.factory_uid.currentData())
        stage = (selected[0].get("soviet_factory_evacuation") or {}).get("stage") if selected else None
        self.factory_step.clear()
        self.factory_host.clear()
        self.factory_engineers.clear()
        if selected and stage is None:
            self.factory_step.addItem("Entraining · reserve 20 rail SP", "entrain")
        elif stage == "in_transit":
            self.factory_step.addItem("Move along the recorded route", "move")
            if selected[0]["hex_key"] is not None:
                self.factory_step.addItem("Cancel evacuation and end the reservation", "cancel")
        elif stage == "awaiting_commissioning":
            unit, definition = selected
            site = unit["hex_key"]
            hosts = self.rail.factory_hosts(unit["unit_id"], site, definition)
            if not hosts:
                self.factory_host.addItem("Standalone aircraft factory", None)
            for key, host in hosts.items():
                self.factory_host.addItem(host["name"], key)
            if hosts:
                for uid, points in self.rail.commissioning_engineers(site).items():
                    item = QListWidgetItem(f"{self.view.units[uid]['name']} · {points} SP")
                    item.setData(Qt.ItemDataRole.UserRole, uid)
                    item.setCheckState(Qt.CheckState.Unchecked)
                    self.factory_engineers.addItem(item)
            self.factory_step.addItem("Start factory commissioning", "commission")
        elif stage == "commissioning":
            ready = selected[0]["soviet_factory_evacuation"]["ready"]
            self.factory_step.addItem(f"Complete commissioning when ready · Game Turn {ready}", "finish")
            self.factory_step.addItem("Interrupt commissioning", "interrupt")
        self.refresh_factory_controls()

    def refresh_factory_controls(self, *_):
        operation = self.factory_step.currentData()
        selected = self.factories.get(self.factory_uid.currentData())
        self.factory_form.setRowVisible(self.factory_destination, operation == "entrain")
        self.factory_form.setRowVisible(self.interior_city, operation == "entrain")
        self.factory_form.setRowVisible(self.interior_points, operation == "entrain")
        self.factory_form.setRowVisible(self.factory_host, operation == "commission")
        self.factory_form.setRowVisible(self.factory_engineers, operation == "commission" and bool(self.factory_host.currentData()))
        self.factory_form.setRowVisible(
            self.armour_output, operation == "finish" and bool(selected) and selected[1]["unit_type"] == "Armour Factory",
        )
        self.factory_button.setEnabled(operation is not None)

    def add_production(self, tab):
        form = QFormLayout(tab)
        captured = phasing_side(self.view.turn_state) == "axis"
        self.producer = QComboBox()
        producers = self.rail.ground_producers()
        for uid, (unit, definition) in producers.items():
            place = ((unit.get("off_map_location") or {}).get("name") if unit["hex_key"] is None
                     else self.view.mapped_hex_reference(unit["hex_key"]))
            self.producer.addItem(f"{unit['name']} · {definition['unit_type']} · {place}", uid)
        self.production_basis, self.production_evidence = QLineEdit(), QLineEdit()
        self.production_basis.setPlaceholderText("Enter printed SRPs before turn modifiers")
        self.production_heavy = QComboBox()
        self.production_heavy.addItem("Ordinary production", None)
        self.production_heavy.addItem("Heavy Armour only (H)", "H")
        self.production_heavy.addItem("Armour and Heavy Armour (M/H)", "M/H")
        self.production_heavy_basis = QLineEdit()
        self.production_service = QLineEdit("German Army" if captured else "Red Army")
        self.production_theatre = QLineEdit("National pool" if captured else "")
        self.production_service.setReadOnly(captured)
        self.production_theatre.setReadOnly(captured)
        self.production_confirmed = QCheckBox("Confirm the active capacity and reviewed rail supply status")
        if captured:
            self.production_confirmed.setText("Confirm the live German supply link or the cut to the last connected route")
        self.production_isolated = QSpinBox()
        self.production_isolated.setRange(0, self.view.turn_state["game_turn"])
        self.production_isolated.setSpecialValueText("Connected to National Supply Source")
        self.production_status = self.status_label()
        form.addRow("Operating factory", self.producer)
        form.addRow("Reviewed SRP capacity", self.production_basis)
        form.addRow("Reviewed armour factory marks", self.production_heavy)
        form.addRow("Separate printed Heavy Armour SRPs", self.production_heavy_basis)
        form.addRow("Receiving service", self.production_service)
        form.addRow("Receiving theatre", self.production_theatre)
        form.addRow("Isolated since Game Turn", self.production_isolated)
        form.addRow(self.production_confirmed)
        form.addRow("Capacity and rail evidence", self.production_evidence)
        form.addRow(self.production_status)
        button = QPushButton("Post Factory Production")
        button.setEnabled(bool(self.producer.count()))
        button.clicked.connect(self.production)
        form.addRow(button)

        def refresh_mark():
            uid = self.producer.currentData()
            saved = self.rail.recorded_factory_mark(uid)
            armour = uid in producers and producers[uid][1]["unit_type"] == "Armour Factory"
            unit = producers[uid][0] if uid in producers else {}
            liberated = not captured and unit.get("hex_key") is not None and bool(unit.get("soviet_factory_capture"))
            if not captured:
                if liberated:
                    self.production_theatre.setText("National pool")
                elif self.production_theatre.isReadOnly():
                    self.production_theatre.clear()
                self.production_theatre.setReadOnly(liberated)
                self.production_confirmed.setText("Confirm the live Soviet supply link or the cut to the last connected route"
                                                  if liberated else "Confirm the active capacity and reviewed rail supply status")
            form.setRowVisible(self.production_heavy, armour)
            self.production_heavy.setCurrentIndex(max(0, self.production_heavy.findData(saved)))
            self.production_heavy.setEnabled(bool(armour and not saved))
            self.production_heavy_basis.clear()
            show_heavy_basis()

        def show_heavy_basis():
            form.setRowVisible(self.production_heavy_basis, self.production_heavy.currentData() == "M/H")

        self.production_heavy.currentIndexChanged.connect(show_heavy_basis)
        self.producer.currentIndexChanged.connect(refresh_mark)
        refresh_mark()

    def production(self):
        mark = self.production_heavy.currentData()
        try:
            row = self.rail.production(
                self.producer.currentData(), basis=self.production_basis.text(), service=self.production_service.text(),
                theatre=self.production_theatre.text(), confirmed=self.production_confirmed.isChecked(),
                ruling=self.production_evidence.text(), isolated_since=self.production_isolated.value() or None,
                factory_mark=mark, heavy_basis=self.production_heavy_basis.text() if mark == "M/H" else None,
            )
        except ValueError as error:
            self.production_status.setText(str(error))
            return
        don = " Don Basin Lend-Lease shortfall halved Armour output." if (
            row.get("don_shortfall") and row["factory_type"] == "Armour Factory"
        ) else ""
        destination = ("local factory stock" if row.get("isolated_since") else
                       "national pool" if row["theatre"] == "national pool" else "replacement pool")
        self.production_status.setText(f"Recorded {self.rail.ground_output_text(row)} for {destination}.{don}")
        if mark:
            self.production_heavy.setEnabled(False)
        self.production_confirmed.setChecked(False)

    def add_air_production(self, tab):
        form = QFormLayout(tab)
        self.air_producer = QComboBox()
        producers = self.rail.air_producers()
        for uid, (unit, _) in producers.items():
            place = ((unit.get("off_map_location") or {}).get("name") if unit["hex_key"] is None
                     else self.view.mapped_hex_reference(unit["hex_key"]))
            self.air_producer.addItem(f"{unit['name']} · {place}", uid)
        minimum = len(self.rail.connected_engine_factories(self.air_producer.currentData()))
        self.active_engines = QSpinBox()
        self.active_engines.setRange(minimum, max(20, minimum))
        self.active_engines.setToolTip("Confirm engines connected by rail or navigable waterways and in General Supply. Count Omsk only with a high-capacity rail connection.")
        self.air_model, self.air_service, self.air_theatre, self.air_evidence = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        self.air_confirmed = QCheckBox("Confirm factory operation, engine availability and the variant in the OB or OA")
        self.air_isolated = QSpinBox()
        self.air_isolated.setRange(0, self.view.turn_state["game_turn"])
        self.air_isolated.setSpecialValueText("Connected to National Supply Source")
        self.air_status = self.status_label()
        form.addRow("Aircraft factory", self.air_producer)
        form.addRow("Connected engines in General Supply", self.active_engines)
        form.addRow("Aircraft variant", self.air_model)
        form.addRow("Receiving service", self.air_service)
        form.addRow("Receiving theatre", self.air_theatre)
        form.addRow("Isolated since Game Turn", self.air_isolated)
        form.addRow(self.air_confirmed)
        form.addRow("OB or OA evidence", self.air_evidence)
        form.addRow(self.air_status)
        button = QPushButton("Post Aircraft Production")
        button.setEnabled(bool(self.air_producer.count()))
        button.clicked.connect(self.air_production)
        form.addRow(button)

        def refresh_air_producer():
            uid = self.air_producer.currentData()
            self.active_engines.setMinimum(len(self.rail.connected_engine_factories(uid)))
            unit = producers[uid][0] if uid in producers else {}
            recovered = unit.get("hex_key") is not None and bool(unit.get("soviet_factory_capture"))
            if recovered:
                self.air_theatre.setText("National pool")
            elif self.air_theatre.isReadOnly():
                self.air_theatre.clear()
            self.air_theatre.setReadOnly(recovered)

        self.air_producer.currentIndexChanged.connect(refresh_air_producer)
        refresh_air_producer()

    def air_production(self):
        try:
            row = self.rail.air_production(
                self.air_producer.currentData(), model=self.air_model.text(), service=self.air_service.text(),
                theatre=self.air_theatre.text(), engines=self.active_engines.value(), confirmed=self.air_confirmed.isChecked(),
                ruling=self.air_evidence.text(), isolated_since=self.air_isolated.value() or None,
            )
        except ValueError as error:
            self.air_status.setText(str(error))
            return
        don = " Don Basin Lend-Lease shortfall halved aircraft output." if row["don_shortfall"] else ""
        destination = "local factory stock" if row.get("isolated_since") else row["theatre"]
        self.air_status.setText(f"Recorded {row['amount']} ARP for {destination}.{don}")
        self.air_confirmed.setChecked(False)

    def add_capture(self, tab):
        form = QFormLayout(tab)
        self.captured_factory = QComboBox()
        for uid, (unit, _, side) in self.rail.capture_candidates().items():
            self.captured_factory.addItem(f"{unit['name']} · {self.view.mapped_hex_reference(unit['hex_key'])} · {side.title()}", uid)
        self.capture_isolation = QComboBox()
        self.capture_isolation.addItem("Review isolation at capture")
        self.capture_isolation.addItem("Un-isolated · 12 Game Turns", False)
        self.capture_isolation.addItem("Isolated · 18 Game Turns", True)
        self.capture_evidence = QLineEdit()
        self.capture_confirmed = QCheckBox("Confirm this capture happened during the current Game Turn")
        self.capture_status = self.status_label()
        form.addRow("Captured factory", self.captured_factory)
        form.addRow("Capture circumstances", self.capture_isolation)
        form.addRow(self.capture_confirmed)
        form.addRow("Ownership and isolation evidence", self.capture_evidence)
        form.addRow(self.capture_status)
        button = QPushButton("Record Factory Capture")
        button.setEnabled(bool(self.captured_factory.count()))
        button.clicked.connect(self.capture)
        form.addRow(button)

    def capture(self):
        try:
            self.rail.capture_factory(
                self.captured_factory.currentData(), isolated=self.capture_isolation.currentData(),
                confirmed=self.capture_confirmed.isChecked(), ruling=self.capture_evidence.text(),
            )
        except ValueError as error:
            self.capture_status.setText(str(error))
            return
        self.accept()

    def add_reconstruction(self, tab):
        self.reconstruction = SovietFactoryReconstruction(self.view)
        form = self.rebuild_form = QFormLayout(tab)
        self.rebuild_operation, self.rebuild_loss = QComboBox(), QComboBox()
        for code, label in (("credit", "Record construction resources"), ("plan", "Plan replacement of a lost factory"),
                            ("work", "Fund a construction turn")):
            self.rebuild_operation.addItem(label, code)
        self.rebuild_capacity, self.rebuild_site, self.rebuild_city = QLineEdit(), QLineEdit(), QLineEdit()
        self.rebuild_site.setPlaceholderText("Printed city hex, including region")
        self.rebuild_city.setPlaceholderText("Leave blank for an on-map project")
        self.rebuild_gcp, self.rebuild_gulag, self.rebuild_evidence = QLineEdit("0"), QLineEdit("0"), QLineEdit()
        self.rebuild_labour = QComboBox()
        self.rebuild_labour.addItem("2 Gulag worker points", "gulag")
        self.rebuild_labour.addItem("4 co-located construction engineer SP", "engineers")
        self.rebuild_engineers = QListWidget()
        self.rebuild_engineers.setMaximumHeight(90)
        self.rebuild_status = self.status_label()
        for label, widget in (
            ("Operation", self.rebuild_operation), ("Lost factory", self.rebuild_loss), ("Reviewed capacity", self.rebuild_capacity),
            ("On-map city", self.rebuild_site), ("Off-map Soviet city", self.rebuild_city),
            ("Lend-Lease general CP receipt", self.rebuild_gcp), ("Gulag points allocated this turn", self.rebuild_gulag),
            ("Labour for this turn", self.rebuild_labour), ("Engineer assignment", self.rebuild_engineers),
            ("Reconstruction evidence", self.rebuild_evidence),
        ):
            form.addRow(label, widget)
        form.addRow(self.rebuild_status)
        self.rebuild_button = QPushButton("Record Reconstruction")
        self.rebuild_button.clicked.connect(self.record_reconstruction)
        form.addRow(self.rebuild_button)
        self.rebuild_operation.currentIndexChanged.connect(self.refresh_reconstruction)
        self.rebuild_loss.currentIndexChanged.connect(self.refresh_rebuild_engineers)
        self.rebuild_labour.currentIndexChanged.connect(self.refresh_rebuild_engineers)
        self.refresh_reconstruction()

    def refresh_reconstruction(self, *_):
        ledger = self.reconstruction.ledger()
        turn = self.view.turn_state["game_turn"]
        operation = self.rebuild_operation.currentData()
        for kind, rows in (
            ("credit", (self.rebuild_gcp, self.rebuild_gulag)),
            ("plan", (self.rebuild_capacity, self.rebuild_site, self.rebuild_city)),
            ("work", (self.rebuild_labour,)),
        ):
            for row in rows:
                self.rebuild_form.setRowVisible(row, operation == kind)
        self.rebuild_form.setRowVisible(self.rebuild_loss, operation != "credit")
        self.rebuild_loss.clear()
        if operation == "plan":
            for loss_id, loss in ledger.losses.items():
                if loss_id not in ledger.projects:
                    self.rebuild_loss.addItem(loss["counter_changes"][0]["before"]["name"], loss_id)
        elif operation == "work":
            for loss_id, project in ledger.projects.items():
                if not project["completed"]:
                    unit = ledger.losses[loss_id]["counter_changes"][0]["before"]
                    self.rebuild_loss.addItem(f"{unit['name']} · starts GT {project['ready']} · "
                                              f"{project['elapsed']}/{factory_duration(project['capacity'])} funded", loss_id)
        self.rebuild_status.setText(f"{ledger.gcp} Lend-Lease general CP · {ledger.gulag[turn]} Gulag points available this turn")
        self.rebuild_button.setEnabled(operation == "credit" or self.rebuild_loss.count() > 0)
        self.refresh_rebuild_engineers()

    def refresh_rebuild_engineers(self, *_):
        active = self.rebuild_operation.currentData() == "work" and self.rebuild_labour.currentData() == "engineers"
        self.rebuild_form.setRowVisible(self.rebuild_engineers, active)
        self.rebuild_engineers.clear()
        if not active:
            return
        project = self.reconstruction.ledger().projects.get(self.rebuild_loss.currentData())
        if project:
            for uid, points in self.reconstruction.engineers(project).items():
                item = QListWidgetItem(f"{self.view.units[uid]['name']} · {points} SP")
                item.setData(Qt.ItemDataRole.UserRole, uid)
                item.setCheckState(Qt.CheckState.Unchecked)
                self.rebuild_engineers.addItem(item)

    def record_reconstruction(self):
        action = self.rebuild_operation.currentData()
        ruling = self.rebuild_evidence.text()
        loss = self.rebuild_loss.currentData()
        try:
            if action == "credit":
                self.reconstruction.credit(gcp=self.rebuild_gcp.text(), gulag=self.rebuild_gulag.text(), ruling=ruling)
            elif action == "plan":
                text = self.rebuild_site.text().strip()
                site = AirSupply(self.view).resolve_drop_reference(text) if text else None
                self.reconstruction.plan(loss, capacity=self.rebuild_capacity.text(), site=site,
                                         interior_city=self.rebuild_city.text(), ruling=ruling)
            else:
                engineers = [item.data(Qt.ItemDataRole.UserRole) for i in range(self.rebuild_engineers.count())
                             if (item := self.rebuild_engineers.item(i)).checkState() == Qt.CheckState.Checked]
                self.reconstruction.work(loss, labour=self.rebuild_labour.currentData(), engineers=engineers, ruling=ruling)
        except ValueError as error:
            self.rebuild_status.setText(str(error))
            return
        self.rebuild_evidence.clear()
        self.refresh_reconstruction()

    def transfer(self):
        try:
            reference = self.rail_hex.text().strip()
            site = AirSupply(self.view).resolve_drop_reference(reference) if reference else self.view.selected_hex_key
            self.rail.transfer(self.unit.currentData(), site, points=self.points.value(), ruling=self.transfer_evidence.text(),
                               confirmed=self.confirmed.isChecked())
        except ValueError as error:
            self.transfer_status.setText(str(error))
            return
        self.accept()

    def factory(self):
        try:
            operation = self.factory_step.currentData()
            uid, ruling = self.factory_uid.currentData(), self.factory_evidence.text()
            if operation in ("commission", "finish", "interrupt"):
                engineers = [item.data(Qt.ItemDataRole.UserRole) for index in range(self.factory_engineers.count())
                             if (item := self.factory_engineers.item(index)).checkState() == Qt.CheckState.Checked]
                self.rail.commission(uid, "start" if operation == "commission" else operation,
                                     host=self.factory_host.currentData(), engineers=engineers, ruling=ruling,
                                     reduced_sp=self.armour_output.text().strip() or None)
            else:
                goal = AirSupply(self.view).resolve_drop_reference(self.factory_destination.text()) if operation == "entrain" else None
                self.rail.factory(uid, operation, goal=goal, ruling=ruling,
                                  interior_city=self.interior_city.text(), interior_points=self.interior_points.value())
        except ValueError as error:
            self.factory_status.setText(str(error))
            return
        self.accept()
