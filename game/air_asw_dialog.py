"""Code A sweep and convoy escort controls."""

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox

from game.air_asw import AirAntiSubmarine
from game.air_supply import AirSupply
from game.submarine_patrol import SubmarinePatrols, contact_patrols, patrol_book


class AirASWDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Air Anti-Submarine Warfare")
        self.view = view
        self.model = AirAntiSubmarine(view)
        self.patrols = SubmarinePatrols(view)
        self.aircraft, self.submarine, self.convoy, self.band, self.sea = (QComboBox() for _ in range(5))
        self.reduced_station, self.loss = QComboBox(), QComboBox()
        for uid, unit in view.units.items():
            try:
                _, side, _, _, _ = self.model.aircraft(uid)
            except ValueError:
                continue
            self.aircraft.addItem(unit["name"], (uid, side))
        self.band.addItem("Normal", "normal")
        self.band.addItem("Extended", "extended")
        self.sea.addItem("Use recorded sea condition", None)
        for condition in ("Calm", "Rough", "Stormy"):
            self.sea.addItem(condition, condition)
        self.distance, self.detection, self.attack = QSpinBox(), QSpinBox(), QSpinBox()
        self.distance.setRange(0, 999)
        self.centre = QLineEdit()
        self.centre.setPlaceholderText("Printed hex reference including map region")
        for box in (self.detection, self.attack):
            box.setRange(-99, 99)
        self.multi = QCheckBox("Reviewed multiengine aircraft for Extended range")
        self.radar = QCheckBox("Reviewed airborne radar fits this chart")
        self.evidence, self.feedback = QLineEdit(), QLabel()
        self.feedback.setWordWrap(True)
        form = QFormLayout(self)
        for label, widget in (("Ready Code A aircraft", self.aircraft), ("Opposing submarine patrol", self.submarine),
                              ("Mission", self.convoy), ("Range", self.band), ("Distance to printed zone center", self.distance),
                              ("Submarine owner's choice if reduced", self.reduced_station),
                              ("Submarine owner's choice for a paired loss", self.loss),
                              ("Printed sea-zone centre", self.centre),
                              ("Sea condition", self.sea), ("Reviewed detection DRM", self.detection),
                              ("ACEV or naval efficiency and other attack DRM", self.attack), ("Reviewed evidence", self.evidence)):
            form.addRow(label, widget)
        form.addRow(self.multi)
        form.addRow(self.radar)
        form.addRow(self.feedback)
        commit = QPushButton("Resolve Air ASW")
        commit.clicked.connect(self.record)
        form.addRow(commit)
        self.aircraft.currentIndexChanged.connect(self.refresh_submarines)
        self.submarine.currentIndexChanged.connect(self.refresh_convoys)
        self.refresh_submarines()

    def refresh_submarines(self, *_):
        self.submarine.clear()
        aircraft, side = self.aircraft.currentData() or (None, None)
        embarked = bool(self.view.units.get(aircraft, {}).get("naval_air_home"))
        self.layout().setRowVisible(self.centre, embarked)
        self.layout().setRowVisible(self.distance, not embarked)
        _, pairs = patrol_book(self.view)
        for uid, state in contact_patrols(self.view).items():
            if side and state["side"] != side and state["active"]:
                self.submarine.addItem(f"{self.view.units[uid]['name']} · {state['zone']}", uid)
        self.refresh_convoys()

    def refresh_convoys(self, *_):
        self.convoy.clear()
        self.convoy.addItem("Sweep the submarine's station zone", None)
        _, side = self.aircraft.currentData() or (None, None)
        for uid, group in self.patrols.targets(self.submarine.currentData()).items():
            if self.patrols.groups.group_side(uid) == side and "Convoy" in group["kind"]:
                self.convoy.addItem(f"Escort {group['name']} · {group['zone']}", uid)
        uid = self.submarine.currentData()
        states, pairs = patrol_book(self.view)
        patrol = states.get(uid)
        self.loss.clear()
        self.loss.addItem("Choose a flotilla", None)
        if uid in pairs:
            for member in (uid, pairs[uid]):
                self.loss.addItem(self.view.units[member]["name"], member)
        self.layout().setRowVisible(self.loss, uid in pairs)
        self.reduced_station.clear()
        self.reduced_station.addItem("Keep the original station", None)
        if patrol and not patrol["reduced"]:
            for site, zone in sorted(self.patrols.reduced_stations(patrol).items()):
                if site != tuple(patrol["site"]):
                    self.reduced_station.addItem(f"{zone} · {self.view.mapped_hex_reference(site)}", site)
        self.layout().setRowVisible(self.reduced_station, self.reduced_station.count() > 1)

    def record(self):
        uid, _ = self.aircraft.currentData() or (None, None)
        try:
            embarked = self.view.units.get(uid, {}).get("naval_air_home")
            centre = AirSupply(self.view).resolve_drop_reference(self.centre.text()) if embarked else None
            row = self.model.record(uid, self.submarine.currentData(), group_id=self.convoy.currentData(),
                                    band=self.band.currentData(), distance=self.distance.value(), ruling=self.evidence.text(), centre=centre,
                                    sea=self.sea.currentData(), multi_engine=self.multi.isChecked(),
                                    detection_drm=self.detection.value(), attack_drm=self.attack.value(), radar=self.radar.isChecked(),
                                    reduced_site=self.reduced_station.currentData(), loss_uid=self.loss.currentData())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        effect = row["effect"]
        result = ", ".join(effect["results"]) if effect["detected"] else "Submarine undetected"
        self.feedback.setText(result)
        self.refresh_submarines()
