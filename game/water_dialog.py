"""River and Ferry Transport from the normal Hex Stack dock."""

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                              QLineEdit, QPlainTextEdit, QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from game.water_transport import WaterRoutes, WaterTransport
from rules.foundations import to_fraction
from rules.rail import GAUGES
from rules.sides import nationality_key
from rules.turn_sequence import phasing_side
from rules.water_transport import RAIL_FERRIES, WATER_KINDS


class WaterTransportDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("River and Ferry Transport")
        self.resize(720, 530)
        self.view, self.transport = view, WaterTransport(view)
        self.routes = WaterRoutes(view)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"{view.mapped_hex_reference(view.selected_hex_key)} · R16a 7.F.6"))
        tabs = QTabWidget()
        layout.addWidget(tabs)
        use_tab, review_tab, damage_tab = QWidget(), QWidget(), QWidget()
        tabs.addTab(use_tab, "Transport")
        tabs.addTab(review_tab, "Service Review")
        tabs.addTab(damage_tab, "Damage and Repair")
        use, review, damage = (QFormLayout(tab) for tab in (use_tab, review_tab, damage_tab))
        self.service, self.cargo_type, self.nation, self.heavy = (QComboBox() for _ in range(4))
        self.cargo_type.addItem("Selected ground counter", False)
        self.cargo_type.addItem("LP / GSP from port stockpile", True)
        self.heavy.addItem("Review the load", None)
        self.heavy.addItem("No heavy equipment", False)
        self.heavy.addItem("Heavy equipment", True)
        side = phasing_side(view.turn_state)
        for nation in view.campaign_identity().nations_on(side):
            self.nation.addItem(nation["name"], nationality_key(nation["name"]))
        self.lp, self.gsp = QLineEdit("0"), QLineEdit("0")
        self.freight = QCheckBox("Confirm supplies are already loaded on a freight train")
        self.convert = QCheckBox("Convert arriving LP to GSP at a port without a terminal")
        self.start_ownership = QCheckBox("Confirm turn-start ownership where the rail history is incomplete")
        self.trip_note = QLineEdit()
        self.trip_note.setPlaceholderText("Record port access, safe passage, escort or any resolved interception")
        self.trip_report = QPlainTextEdit()
        self.trip_report.setReadOnly(True)
        self.trip_preview, self.trip_commit = QPushButton("Preview Transfer"), QPushButton("Commit Transfer")
        for label, field in (("Service", self.service), ("Load", self.cargo_type), ("Stockpile nation", self.nation),
                             ("LP in exact thirds", self.lp), ("GSP", self.gsp), ("Heavy equipment", self.heavy),
                             ("Player ruling / evidence", self.trip_note)):
            use.addRow(label, field)
        use.addRow(self.trip_preview)
        use.insertRow(6, self.freight)
        use.insertRow(7, self.start_ownership)
        use.insertRow(8, self.convert)
        use.addRow(self.trip_report)
        use.addRow(self.trip_commit)
        self.trip_preview.clicked.connect(self.preview_trip)
        self.trip_commit.clicked.connect(self.commit_trip)
        for field in (self.service, self.cargo_type, self.nation, self.heavy):
            field.currentIndexChanged.connect(self.invalidate_trip)
        for field in (self.lp, self.gsp):
            field.textChanged.connect(self.invalidate_trip)
        self.freight.toggled.connect(self.invalidate_trip)
        self.convert.toggled.connect(self.invalidate_trip)
        self.start_ownership.toggled.connect(self.invalidate_trip)

        self.service_kind, self.destination, self.gauge = QComboBox(), QComboBox(), QComboBox()
        for key, label in WATER_KINDS.items():
            self.service_kind.addItem(label, key)
        self.destination.addItem("Choose a reviewed friendly port", None)
        routes = self.route_index()
        for key in sorted(view.hexes):
            if key != view.selected_hex_key and view.hexes[key].get("owner_side") == side and routes.port(key):
                self.destination.addItem(view.mapped_hex_reference(key), key)
        self.gauge.addItem("Choose a gauge", None)
        for gauge in GAUGES:
            self.gauge.addItem(gauge.title(), gauge)
        self.theatre, self.group, self.service_note = QLineEdit(), QLineEdit(), QLineEdit()
        self.group.setPlaceholderText("Use the same group for every spur or port on the same stretch")
        self.navigation = QCheckBox("Confirm missing navigability from independent evidence")
        self.heavy_allowed = QCheckBox("Confirm this route may carry heavy equipment")
        self.derrick = QCheckBox("Confirm derricks or an applicable exception at Small Ports")
        self.continental = QCheckBox("Confirm this ferry can connect to a Continental LOC")
        self.service_note.setPlaceholderText("Record navigation, limits, permitted waters and service authority")
        self.service_report = QPlainTextEdit()
        self.service_report.setReadOnly(True)
        self.route_preview, self.service_commit = QPushButton("Preview Reviewed Route"), QPushButton("Record Service")
        self.service_commit.setEnabled(False)
        for label, field in (("Ferry type", self.service_kind), ("Arrival port", self.destination), ("Rail gauge", self.gauge),
                             ("Theatre", self.theatre), ("Route or navigable stretch", self.group),
                             ("Player ruling / evidence", self.service_note)):
            review.addRow(label, field)
        for field in (self.navigation, self.heavy_allowed, self.derrick, self.continental, self.route_preview, self.service_report,
                      self.service_commit):
            review.addRow(field)
        self.route_preview.clicked.connect(self.preview_service)
        self.service_commit.clicked.connect(self.commit_service)
        self.service_kind.currentIndexChanged.connect(self.invalidate_service)
        self.destination.currentIndexChanged.connect(self.invalidate_service)
        self.navigation.toggled.connect(self.invalidate_service)
        self.invalidate_service()

        self.damage_service, self.damage_action = QComboBox(), QComboBox()
        for label, operation in (("Record resolved hit", "hit"), ("Repair last hit · 1 NRP paid", "repair_last"),
                                 ("Order replacement · 2 NRPs paid", "order_replacement"),
                                 ("Confirm recovery and reopen", "restore_service")):
            self.damage_action.addItem(label, operation)
        self.hits, self.nms = QSpinBox(), QSpinBox()
        self.hits.setRange(1, 3)
        self.nms.setRange(1, 2)
        self.damage_note = QLineEdit()
        self.damage_note.setPlaceholderText("Record the resolved attack, repair payment, shipyard or supply evidence")
        self.damage_report = QLabel()
        self.damage_report.setWordWrap(True)
        self.damage_commit = QPushButton("Record Damage or Repair")
        for label, field in (("Ferry service", self.damage_service), ("Action", self.damage_action),
                             ("Naval movement segment", self.nms), ("Hits inflicted", self.hits),
                             ("Player ruling / evidence", self.damage_note)):
            damage.addRow(label, field)
        damage.addRow(self.damage_report)
        damage.addRow(self.damage_commit)
        self.damage_service.currentIndexChanged.connect(self.damage_status)
        self.damage_action.currentIndexChanged.connect(self.damage_status)
        self.damage_commit.clicked.connect(self.commit_damage)
        self.refresh()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def route_index(self):
        return self.routes

    def refresh(self):
        self.routes = WaterRoutes(self.view)
        route_index = self.routes
        for combo in (self.service, self.damage_service):
            previous = combo.currentData()
            combo.clear()
            combo.addItem("Choose a ferry service", None)
            for service, row in sorted(route_index.ledger.services.items()):
                ends = tuple(tuple(key) for key in row["ends"])
                if combo is self.service and self.view.selected_hex_key not in ends:
                    continue
                ports = " ↔ ".join(self.view.mapped_hex_reference(key) for key in ends)
                combo.addItem(f"{WATER_KINDS[row['kind']]} · {ports}", service)
            combo.setCurrentIndex(max(0, combo.findData(previous)))
        self.invalidate_trip()
        self.damage_status()

    def invalidate_trip(self, *_):
        cargo = bool(self.cargo_type.currentData())
        for field in (self.nation, self.lp, self.gsp):
            field.setEnabled(cargo)
        self.heavy.setEnabled(not cargo)
        service = self.route_index().ledger.services.get(self.service.currentData(), {})
        rail_ferry = service.get("kind") in RAIL_FERRIES
        self.freight.setVisible(cargo and rail_ferry)
        self.convert.setVisible(cargo)
        self.start_ownership.setVisible(rail_ferry)
        self.trip_commit.setEnabled(False)
        self.trip_report.setPlainText("Select a reviewed service and preview its MP and capacity costs.")

    def stock(self):
        if not self.cargo_type.currentData():
            return None
        lp = to_fraction(self.lp.text()) * 3
        if lp.denominator != 1:
            raise ValueError("LP must be a whole point or an exact third.")
        return {"nation": self.nation.currentData(), "lp_thirds": int(lp), "gsp": str(to_fraction(self.gsp.text())),
                "stock_entrained": self.freight.isChecked(), "convert_lp": self.convert.isChecked()}

    def preview_trip(self):
        try:
            row, left = self.transport.plan(self.service.currentData(), stock=self.stock(), heavy=self.heavy.currentData(),
                                            confirm_start=self.start_ownership.isChecked())
        except ValueError as error:
            self.trip_report.setPlainText(str(error))
            self.trip_commit.setEnabled(False)
            return
        text = f"Load · {row['ferry_sp']} SP"
        text += f" · {left} SP available" if left is not None else " · Uses the reviewed rail network"
        if "mp" in row:
            text += f"\nMovement · {row['mp']} MP"
            if row["mode_mp"] != row["mp"]:
                mode = row["counter_change"]["after"]["ground_movement"]["mode"]
                text += f" tactical ({row['mode_mp']} {mode} MP)"
            if row.get("bai_mp", "0") != "0":
                text += f" · Includes {row['bai_mp']} MP for sea-zone interdiction"
        if "river_sides" in row:
            text += f" · {row['river_sides']} navigable hexsides"
        if "capacity_charges" in row:
            text += f"\nRail capacity · {row['capacity_sp']} SP in each charged network · " + (
                ", ".join(row["capacity_charges"]) or "no additional charge"
            )
        self.trip_report.setPlainText(text)
        self.trip_commit.setEnabled(True)

    def commit_trip(self):
        try:
            self.transport.move(self.service.currentData(), stock=self.stock(), heavy=self.heavy.currentData(),
                                confirm_start=self.start_ownership.isChecked(),
                                ruling=self.trip_note.text())
        except ValueError as error:
            self.trip_report.appendPlainText(str(error))
            return
        self.accept()

    def invalidate_service(self, *_):
        kind = self.service_kind.currentData()
        self.gauge.setEnabled(kind in RAIL_FERRIES)
        self.navigation.setEnabled(kind == "river_general")
        self.derrick.setEnabled(kind.startswith("open_"))
        self.continental.setEnabled(kind != "river_general")
        self.service_commit.setEnabled(False)
        self.service_report.setPlainText("Preview the printed route or the connected river hexsides before recording.")

    def preview_service(self):
        end = self.destination.currentData()
        if end is None:
            self.service_report.setPlainText("Select a destination port.")
            return
        kind = self.service_kind.currentData()
        try:
            path = self.route_index().route(self.view.selected_hex_key, tuple(end), kind,
                                            navigation_review=self.navigation.isEnabled() and self.navigation.isChecked())
        except ValueError as error:
            self.service_report.setPlainText(str(error))
            return
        ref = self.view.mapped_hex_reference
        if kind == "river_general":
            text = f"{len(path)} river hexsides\n" + "\n".join(f"{ref(a)} ↔ {ref(b)}" for a, b in path)
        else:
            text = " → ".join(map(ref, path))
        self.service_report.setPlainText(text)
        self.service_commit.setEnabled(True)

    def commit_service(self):
        try:
            self.transport.register(
                self.service_kind.currentData(), tuple(self.destination.currentData()), theatre=self.theatre.text(),
                group=self.group.text(), gauge=self.gauge.currentData(), heavy_allowed=self.heavy_allowed.isChecked(),
                derrick=self.derrick.isEnabled() and self.derrick.isChecked(),
                navigation_review=self.navigation.isEnabled() and self.navigation.isChecked(),
                continental=self.continental.isEnabled() and self.continental.isChecked(), ruling=self.service_note.text(),
            )
        except ValueError as error:
            self.service_report.appendPlainText(str(error))
            return
        self.service_report.appendPlainText("Service recorded.")
        self.service_commit.setEnabled(False)
        self.refresh()

    def damage_status(self, *_):
        ledger = self.route_index().ledger
        service = ledger.services.get(self.damage_service.currentData())
        hit = self.damage_action.currentData() == "hit"
        self.nms.setEnabled(hit)
        self.hits.setEnabled(hit and service is not None and service["kind"] in RAIL_FERRIES)
        self.damage_commit.setEnabled(service is not None)
        if service:
            hits = ledger.hits(service)
            self.damage_report.setText(f"{hits} marked hit{'s' if hits != 1 else ''} · {service['group']}")
        else:
            self.damage_report.setText("Choose a reviewed ferry service.")

    def commit_damage(self):
        kind = self.route_index().ledger.services.get(self.damage_service.currentData(), {}).get("kind")
        try:
            self.transport.damage(self.damage_service.currentData(), self.damage_action.currentData(),
                                  nms=self.nms.value(), hits=self.hits.value() if kind in RAIL_FERRIES else 1,
                                  ruling=self.damage_note.text())
        except ValueError as error:
            self.damage_report.setText(str(error))
            return
        self.damage_note.clear()
        self.routes = WaterRoutes(self.view)
        self.damage_status()
