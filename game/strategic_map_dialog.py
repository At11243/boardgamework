"""Native strategic board, evidence review, and base-to-base operations."""
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QGraphicsScene,
                               QGraphicsView, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from game.strategic_map import StrategicMap
from rules.rail import GAUGES
from rules.rail_capacity import CHART_NETWORKS
from rules.strategic_map import STRATEGIC_SOURCE


class StrategicMapDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Strategic Map")
        self.resize(960, 690)
        self.campaign = StrategicMap(view)
        self.xy = None
        self.art = QPixmap()
        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs)
        board, mapping, movement = QWidget(), QWidget(), QWidget()
        tabs.addTab(board, "Strategic board")
        tabs.addTab(mapping, "Review bases and corridors")
        tabs.addTab(movement, "Counters and departures")
        board_layout = QVBoxLayout(board)
        toolbar = QHBoxLayout()
        board_layout.addLayout(toolbar)
        for label, action in (("Open Original Board…", self.choose_artwork), ("Fit", self.fit),
                              ("Zoom In", lambda: self.map.scale(1.5, 1.5)),
                              ("Zoom Out", lambda: self.map.scale(2 / 3, 2 / 3))):
            button = QPushButton(label)
            button.clicked.connect(action)
            toolbar.addWidget(button)
        toolbar.addStretch()
        self.scene = QGraphicsScene(self)
        self.map = QGraphicsView(self.scene)
        self.map.viewport().installEventFilter(self)
        board_layout.addWidget(self.map)
        self.coordinate = QLabel("Open the original FBSZ board or its Maps - MBBHAB extension to review printed geography.")
        self.coordinate.setWordWrap(True)
        board_layout.addWidget(self.coordinate)

        review = QFormLayout(mapping)
        self.base_id, self.name, self.zone, self.reference, self.off_map_id, self.base_ruling = (QLineEdit() for _ in range(6))
        self.naval_exit = QLineEdit()
        self.page = QSpinBox()
        self.page.setRange(1, 2)
        self.tactical = QCheckBox("Use the selected tactical hex")
        self.tactical.setChecked(True)
        self.services = {key: QCheckBox(label) for key, label in (
            ("ground", "Ground holding or rail base"), ("air", "Airbase"), ("naval", "Port"))}
        self.services["ground"].setChecked(True)
        for label, widget in (("Base ID", self.base_id), ("Printed base name", self.name), ("Printed SZ / SAZ", self.zone),
                              ("Map segment number", self.page), ("Printed base reference", self.reference),
                              ("Existing off-map location ID (if any)", self.off_map_id),
                              ("Port exit sea zone (printed red arrow)", self.naval_exit), ("Base evidence", self.base_ruling)):
            review.addRow(label, widget)
        review.addRow(self.tactical)
        for box in self.services.values():
            review.addRow(box)
        self.existing = QComboBox()
        self.existing.addItem("Choose an existing off-map location to link…", None)
        known = {}
        for unit in view.units.values():
            if location := unit.get("off_map_location"):
                known[location["id"]] = location
        for location in sorted(known.values(), key=lambda item: item["name"]):
            self.existing.addItem(f"{location['name']} · {location['id']}", location)
        self.existing.currentIndexChanged.connect(self.choose_existing)
        review.addRow(self.existing)
        self.add_button(review, "Record Base", self.record_base)
        self.approach_port = QComboBox()
        self.approach_evidence = QLineEdit()
        review.addRow("Reviewed tactical port", self.approach_port)
        review.addRow("Printed approach hazard evidence", self.approach_evidence)
        self.add_button(review, "Record Approach Hazard", self.record_approach)

        self.origin, self.end, self.gauge, self.network = (QComboBox() for _ in range(4))
        self.gauge.addItems(GAUGES)
        self.network.setEditable(True)
        self.network.addItems(CHART_NETWORKS)
        self.high, self.low = QSpinBox(), QSpinBox()
        for field in (self.high, self.low):
            field.setRange(0, 999)
        self.route_ruling = QLineEdit()
        for label, widget in (("Rail origin", self.origin), ("Rail destination", self.end), ("Gauge", self.gauge),
                              ("Rail capacity network ID", self.network), ("High-capacity strategic hexes entered", self.high),
                              ("Low-capacity strategic hexes entered", self.low), ("Printed corridor evidence", self.route_ruling)):
            review.addRow(label, widget)
        self.add_button(review, "Record Rail Corridor", self.record_corridor)

        actions = QFormLayout(movement)
        self.units, self.destination, self.move_gauge = QComboBox(), QComboBox(), QComboBox()
        self.move_gauge.addItems(GAUGES)
        self.move_ruling = QLineEdit()
        for label, widget in (("Counter at a reviewed base", self.units), ("Strategic rail destination", self.destination),
                              ("Rail gauge", self.move_gauge), ("Route or notification evidence", self.move_ruling)):
            actions.addRow(label, widget)
        self.add_button(actions, "Move by Strategic Rail", self.rail)
        self.add_button(actions, "Switch Display and Record Notification", lambda: self.switch(True))
        self.add_button(actions, "Resolve Unnotified Map Switch…", lambda: self.switch(False))
        self.status = QLabel()
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.refresh()
        artwork = view.counter_project_dir / "assets" / "maps" / STRATEGIC_SOURCE["file"]
        if artwork.is_file():
            self.handle(lambda: self.load_artwork(artwork))

    def add_button(self, form, label, action):
        button = QPushButton(label)
        button.clicked.connect(lambda: self.handle(action))
        form.addRow(button)

    def handle(self, operation):
        try:
            operation()
        except (ValueError, OSError, BadZipFile, KeyError) as issue:
            self.status.setText(str(issue))

    def choose_artwork(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open Original FBSZ Board", "", "Strategic board (*.png *.vmdx *.zip)")
        if path:
            self.handle(lambda: self.load_artwork(Path(path)))

    def load_artwork(self, path):
        if path.suffix.lower() == ".png":
            if path.name != STRATEGIC_SOURCE["file"]:
                raise ValueError("Select the original FBSZ PNG.")
            artwork = QPixmap(str(path))
        else:
            with ZipFile(path) as archive:
                data = archive.read(f"images/{STRATEGIC_SOURCE['file']}")
            artwork = QPixmap()
            artwork.loadFromData(data)
        if artwork.isNull():
            raise ValueError("The original strategic board could not be opened.")
        self.art = artwork
        self.refresh_board()
        self.fit()
        self.coordinate.setText("Click the printed base to save a board reference with its review.")

    def refresh_board(self):
        self.scene.clear()
        if self.art.isNull():
            return
        self.scene.addPixmap(self.art)
        for base in self.campaign.reviewed()[0].values():
            if base["xy"] is None:
                continue
            x, y = base["xy"]
            dot = self.scene.addEllipse(x - 16, y - 16, 32, 32)
            dot.setBrush(QColor("#f4c542"))
            dot.setToolTip(base["location"]["name"])

    def fit(self):
        if not self.art.isNull():
            self.map.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def eventFilter(self, watched, event):
        if watched is self.map.viewport() and event.type() == QEvent.Type.MouseButtonPress and not self.art.isNull():
            point = self.map.mapToScene(event.position().toPoint())
            if 0 <= point.x() < self.art.width() and 0 <= point.y() < self.art.height():
                self.xy = (int(point.x()), int(point.y()))
                self.coordinate.setText(f"Selected artwork point {self.xy[0]}, {self.xy[1]}")
        return super().eventFilter(watched, event)

    def choose_existing(self):
        if location := self.existing.currentData():
            self.tactical.setChecked(False)
            self.off_map_id.setText(location["id"])
            self.name.setText(location["name"])
            self.reference.setText(location["reference"])

    def refresh(self):
        bases, _ = self.campaign.reviewed()
        for combo in (self.origin, self.end, self.destination, self.units, self.approach_port):
            combo.clear()
        for key, base in bases.items():
            if "naval" in base["services"] and base["location"]["hex_key"] is not None and not base.get("navigation_hazard"):
                self.approach_port.addItem(base["location"]["name"], key)
            if "ground" in base["services"]:
                for combo in (self.origin, self.end, self.destination):
                    combo.addItem(base["location"]["name"], key)
        if self.destination.count() > 1:
            self.destination.setCurrentIndex(1)
            self.end.setCurrentIndex(1)
        for uid, unit in self.campaign.view.units.items():
            if base := self.campaign.base_for(unit, bases):
                display = "Strategic" if unit.get("strategic_display") == base["id"] or unit["hex_key"] is None else "Tactical"
                self.units.addItem(f"{unit['name']} · {base['location']['name']} · {display}", uid)
        self.refresh_board()

    def record_base(self):
        self.campaign.register_base(self.base_id.text(), self.name.text(), self.zone.text(),
                                    [key for key, box in self.services.items() if box.isChecked()],
                                    reference=self.reference.text(), page=self.page.value(), ruling=self.base_ruling.text(),
                                    tactical=self.tactical.isChecked(), off_map_id=self.off_map_id.text(), xy=self.xy,
                                    naval_exit=self.naval_exit.text())
        self.xy = None
        self.refresh()
        self.status.setText("Recorded strategic base.")

    def record_approach(self):
        self.campaign.register_port_approach(self.approach_port.currentData(), ruling=self.approach_evidence.text())
        self.approach_evidence.clear()
        self.refresh()
        self.status.setText("Recorded strategic port approach hazard.")

    def record_corridor(self):
        self.campaign.register_rail(self.origin.currentData(), self.end.currentData(), self.gauge.currentText(),
                                    self.network.currentText(), self.high.value(), self.low.value(),
                                    ruling=self.route_ruling.text())
        self.status.setText("Recorded strategic rail corridor.")

    def rail(self):
        row = self.campaign.rail_move(self.units.currentData(), self.destination.currentData(),
                                      self.move_gauge.currentText(), ruling=self.move_ruling.text())
        self.refresh()
        self.status.setText(f"Moved · {row['mode_mp']} MP · {row['capacity_sp']} SP on charged networks.")

    def switch(self, notified):
        uid = self.units.currentData()
        unit = self.campaign.view.units.get(uid)
        if not unit:
            raise ValueError("Choose a counter at a reviewed base.")
        if not notified and QMessageBox.question(
                self, "Unnotified Switch", "Rule 18.A.5.a.iv removes the counter from play. Record the loss?"
        ) != QMessageBox.StandardButton.Yes:
            return
        base = self.campaign.base_for(unit, self.campaign.reviewed()[0])
        self.campaign.switch(uid, to_strategic=unit.get("strategic_display") != base["id"],
                             notified=notified, ruling=self.move_ruling.text())
        self.refresh()
        self.status.setText("Recorded map switch." if notified else "Recorded loss from unnotified switch.")
