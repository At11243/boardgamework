"""Initial Phase reviews and construction dates for northern Soviet supply."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QTabWidget,
    QVBoxLayout, QWidget,
)

from game.soviet_northern_supply import SovietNorthernSupply
from rules.soviet_northern_supply import KOBONO, KOKKOREVO, ROAD_OF_LIFE_SITES, SYASSTROY, onega_project, road_of_life_leg


class SovietNorthernSupplyDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view, self.supply = view, SovietNorthernSupply(view)
        self.setWindowTitle("Northern Soviet Supply")
        self.resize(640, 510)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        barge, road, rail = (QWidget() for _ in range(3))
        tabs.addTab(barge, "Oranienbaum")
        tabs.addTab(road, "Road of Life")
        tabs.addTab(rail, "Onega Bay Railway")
        self.add_barge_tab(barge)
        self.add_road_tab(road)
        rail_status = onega_project(view.turn_state)
        rail_form = QFormLayout(rail)
        status = ("Open to rail traffic" if rail_status["ready"] else "Construction complete. Opens January II 1942"
                  if rail_status["complete"] else "Under construction")
        rail_form.addRow("Status", QLabel(status))
        if rail_status["railheads"]:
            heads = " and ".join(view.mapped_hex_reference(key) for key in rail_status["railheads"])
            rail_form.addRow("Railheads", QLabel(heads))
        rail_form.addRow(QLabel("Virma–Medvedevskaya · broad-gauge railway · R16a 17.C.10.d.vii"))

    @staticmethod
    def label(text=""):
        label = QLabel(text)
        label.setWordWrap(True)
        return label

    def add_barge_tab(self, tab):
        form = QFormLayout(tab)
        self.barge_units = QListWidget()
        for uid, (unit, definition) in self.supply.oranienbaum_candidates().items():
            try:
                points = self.view.combat_stacking_points(definition, self.view.effective_unit_face(unit), unit["name"])
                points = f"{points} SP"
            except ValueError:
                points = "Review SP"
            item = QListWidgetItem(f"{unit['name']} · {points}")
            item.setData(Qt.ItemDataRole.UserRole, uid)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.barge_units.addItem(item)
        self.barge_grade = QComboBox()
        self.barge_grade.addItem("General Supply · Leningrad can trace a LOC", "General")
        self.barge_grade.addItem("E1 · no LOC and General Supply was purchased at Leningrad", "E1")
        self.barge_confirmed = QCheckBox("Confirm Leningrad's current LOC status")
        self.barge_evidence, self.barge_status = QLineEdit(), self.label()
        form.addRow(self.label("Select up to 16 SP in Oranienbaum, including eligible Positional AA. R16a 17.C.10.d.vi."))
        form.addRow("Recipients", self.barge_units)
        form.addRow("Supply", self.barge_grade)
        form.addRow(self.barge_confirmed)
        form.addRow("LOC or spending evidence", self.barge_evidence)
        form.addRow(self.barge_status)
        button = QPushButton("Allocate Barge Supply")
        button.setEnabled(bool(self.barge_units.count()))
        button.clicked.connect(self.record_barge)
        form.addRow(button)

    def record_barge(self):
        units = [item.data(Qt.ItemDataRole.UserRole) for index in range(self.barge_units.count())
                 if (item := self.barge_units.item(index)).checkState() == Qt.CheckState.Checked]
        try:
            self.supply.supply_oranienbaum(units, status=self.barge_grade.currentData(),
                                          confirmed=self.barge_confirmed.isChecked(), ruling=self.barge_evidence.text())
        except ValueError as error:
            self.barge_status.setText(str(error))
            return
        self.accept()

    def add_road_tab(self, tab):
        form = QFormLayout(tab)
        self.qm, self.destination = QComboBox(), QComboBox()
        self.quartermasters = {uid: (unit, qm) for uid, unit, qm in self.supply.road_quartermasters()}
        for uid, (unit, qm) in self.quartermasters.items():
            self.qm.addItem(f"{qm} · {self.view.mapped_hex_reference(unit['hex_key'])}", uid)
        self.qm.currentIndexChanged.connect(self.refresh_road_destinations)
        self.road_points, self.road_sp, self.road_evidence = QLineEdit(), QLineEdit(), QLineEdit()
        self.road_confirmed = QCheckBox("Confirm Soviet-held Leningrad is cut off from ordinary supply")
        self.road_status = self.label()
        refs = [self.view.mapped_hex_reference(site) for site in (SYASSTROY, KOBONO, KOKKOREVO)]
        form.addRow(self.label(f"Review a land leg for LF1 or LF2. Review lake transport from {refs[0]} or {refs[1]} "
                               f"to Kokkorevo ({refs[2]}) separately. R16a 17.C.10.d.v."))
        form.addRow("Emplaced quartermaster", self.qm)
        form.addRow("End of land leg", self.destination)
        form.addRow("Reviewed QMSR cost", self.road_points)
        form.addRow("Stacking points allocated", self.road_sp)
        form.addRow(self.road_confirmed)
        form.addRow("Terrain, weather and route evidence", self.road_evidence)
        form.addRow(self.road_status)
        button = QPushButton("Record Road of Life Review")
        button.setEnabled(bool(self.quartermasters))
        button.clicked.connect(self.record_road)
        form.addRow(button)
        self.refresh_road_destinations()

    def refresh_road_destinations(self, *_):
        self.destination.clear()
        if offered := self.quartermasters.get(self.qm.currentData()):
            origin = offered[0]["hex_key"]
            for key in ROAD_OF_LIFE_SITES:
                if road_of_life_leg(origin, key):
                    self.destination.addItem(self.view.mapped_hex_reference(key), key)

    def record_road(self):
        destination = self.destination.currentData()
        try:
            self.supply.review_road_of_life(
                self.qm.currentData(), tuple(destination) if destination else None,
                points=self.road_points.text(), sp=self.road_sp.text(), confirmed=self.road_confirmed.isChecked(),
                ruling=self.road_evidence.text(),
            )
        except ValueError as error:
            self.road_status.setText(str(error))
            return
        self.accept()
