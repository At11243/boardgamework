"""Target-hex day interception candidates and a recorded AA result."""
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QListWidget, QPushButton, QSpinBox, QVBoxLayout,
)

from game.air_defense import AirDefense
from game.soviet_recovery import soviet_food_effects
from game.target_aa import (aa_history, assign_heavy_aa, mode_candidates, mode_states, positional_aa_candidates,
                            record_organic_destruction, transfer_positional_aa)
from rules.turn_sequence import non_phasing_side


class AirDefenseDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.review = AirDefense(view, view.selected_hex_key)
        self.setWindowTitle("Review Air Defense")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(view.mapped_hex_reference(self.review.target)))
        self.side = QComboBox()
        for side in ("axis", "allied"):
            self.side.addItem(side.title(), side)
        self.side.setCurrentIndex(self.side.findData(non_phasing_side(view.turn_state)))
        form = QFormLayout()
        form.addRow("Defending side", self.side)
        self.interceptors = QListWidget()
        self.interceptors.setAccessibleName("Ready daytime interceptors in range")
        form.addRow("Day interceptors in range", self.interceptors)
        self.method = QComboBox()
        self.method.addItems(("Antiaircraft fire", "Air-to-air combat"))
        form.addRow("Combat table", self.method)
        self.aa = QSpinBox()
        self.aa.setRange(0, 999)
        self.strength_label = QLabel()
        form.addRow(self.strength_label, self.aa)
        self.drm = QSpinBox()
        self.drm.setRange(-99, 99)
        self.drm_label = QLabel("Total combat DRM")
        form.addRow(self.drm_label, self.drm)
        self.soviet_role = QComboBox()
        self.printed_acev = QSpinBox()
        self.printed_acev.setRange(-10, 10)
        form.addRow("Soviet famine adjustment", self.soviet_role)
        form.addRow("Printed Soviet ACEV", self.printed_acev)
        self.u3_controls = []
        for role in ("Firing", "Opposing"):
            aircraft, acev = QComboBox(), QSpinBox()
            acev.setRange(-10, 10)
            form.addRow(f"{role} U3 aircraft", aircraft)
            form.addRow(f"{role} ACEV included in DRM", acev)
            aircraft.currentIndexChanged.connect(self.refresh_acev)
            self.u3_controls.append((aircraft, acev))
        self.form = form
        self.ruling = QLineEdit()
        form.addRow("Aircraft and combat ruling", self.ruling)
        self.heavy_unit, self.heavy_mode = QComboBox(), QComboBox()
        self.heavy_mode.addItems(("AA", "AT"))
        self.deploy = QPushButton("Record Heavy AA deployment")
        self.deploy.clicked.connect(self.record_mode)
        form.addRow("Heavy AA unit", self.heavy_unit)
        form.addRow("Player Turn mode", self.heavy_mode)
        form.addRow(self.deploy)
        self.aa_donor, self.aa_recipient, self.aa_points = QComboBox(), QComboBox(), QSpinBox()
        self.aa_points.setRange(1, 999)
        self.redistribute = QPushButton("Redistribute positional AA points")
        self.redistribute.clicked.connect(self.record_redistribution)
        form.addRow("Positional AA donor", self.aa_donor)
        form.addRow("Positional AA recipient", self.aa_recipient)
        form.addRow("Points to transfer", self.aa_points)
        form.addRow(self.redistribute)
        self.destroyed = QPushButton("Record Organic AA Destruction")
        self.destroyed.clicked.connect(self.record_destruction)
        form.addRow(self.destroyed)
        layout.addLayout(form)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        self.resolve = QPushButton("Roll Combat")
        self.resolve.clicked.connect(self.roll)
        layout.addWidget(self.resolve)
        self.side.currentIndexChanged.connect(self.refresh_side)
        self.method.currentIndexChanged.connect(self.refresh_method)
        self.soviet_role.currentIndexChanged.connect(self.refresh_acev)
        self.refresh_side()

    def refresh_side(self, *_):
        side = self.side.currentData()
        self.interceptors.clear()
        for name, origin, distance, limit in self.review.interceptors(side):
            self.interceptors.addItem(f"{name} · {self.review.view.mapped_hex_reference(origin)} · {distance}/{limit} hexes")
        self.refresh_method()
        self.heavy_unit.clear()
        view = self.review.view
        modes = mode_states(aa_history(view), view.movement_window()[:2])
        for uid, name in mode_candidates(view, self.review.target, side).items():
            if uid not in modes:
                self.heavy_unit.addItem(name, uid)
        for widget in (self.heavy_unit, self.heavy_mode, self.deploy):
            self.form.setRowVisible(widget, bool(self.heavy_unit.count()))
        self.aa_donor.clear()
        self.aa_recipient.clear()
        self.aa_recipient.addItem("Split into a new counter", None)
        batteries = positional_aa_candidates(view, self.review.target)
        for uid, (unit, _, points) in batteries.items():
            label = f"{unit['name']} · {points} AA"
            self.aa_donor.addItem(label, uid)
            self.aa_recipient.addItem(label, uid)
        for widget in (self.aa_donor, self.aa_recipient, self.aa_points, self.redistribute):
            self.form.setRowVisible(widget, bool(batteries))

    def record_redistribution(self):
        try:
            transfer_positional_aa(self.review.view, self.review.target, self.aa_donor.currentData(),
                                   self.aa_recipient.currentData(), self.aa_points.value(), self.ruling.text())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.refresh_side()
        self.feedback.setText("Positional AA points redistributed.")

    def record_mode(self):
        try:
            assign_heavy_aa(self.review.view, self.review.target, self.heavy_unit.currentData(), self.side.currentData(),
                            self.heavy_mode.currentText(), self.ruling.text())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.refresh_side()
        self.feedback.setText("Heavy AA deployment recorded for this Player Turn.")

    def record_destruction(self):
        try:
            record_organic_destruction(self.review.view, self.review.target, self.side.currentData(), self.ruling.text())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.feedback.setText("Organic AA destruction recorded. Friendly reoccupation starts restoration.")

    def refresh_method(self, *_):
        air_to_air = self.method.currentIndex() == 1
        self.strength_label.setText("Adjusted attack minus defence" if air_to_air else "Confirmed AA for this aircraft")
        self.aa.setRange(-99 if air_to_air else 0, 999)
        self.aa.setValue(0 if air_to_air else self.review.reviewed_light_aa(self.side.currentData()))
        self.ruling.clear()
        side = self.side.currentData()
        self.soviet_role.clear()
        self.soviet_role.addItem("Use the reviewed total DRM", None)
        self.soviet_role.addItem("Apply to the Soviet shot" if side == "allied" else "Apply against a Soviet aircraft",
                                 "firing" if side == "allied" else "opposing")
        enemy = "allied" if side == "axis" else "axis"
        for (aircraft, _), allegiance in zip(self.u3_controls, (side, enemy)):
            aircraft.blockSignals(True)
            aircraft.clear()
            aircraft.addItem("No U3 aircraft selected", None)
            for uid, name in self.review.u3_aircraft(allegiance).items():
                aircraft.addItem(name, uid)
            aircraft.blockSignals(False)
        self.refresh_acev()
        self.feedback.setText("Confirm the applicable attack and defence strengths and total DRM for this shot."
                              if air_to_air else "AA starts with reviewed light ground ratings. Confirm all applicable AA and modifiers before rolling.")

    def refresh_acev(self, *_):
        air_to_air = self.method.currentIndex() == 1
        famine = air_to_air and soviet_food_effects(self.review.view).famine
        adjusting = famine and self.soviet_role.currentData() is not None
        self.form.setRowVisible(self.soviet_role, famine)
        self.form.setRowVisible(self.printed_acev, adjusting)
        supply_adjustment = False
        for aircraft, acev in self.u3_controls:
            visible = air_to_air and aircraft.count() > 1
            selected = visible and aircraft.currentData() is not None
            self.form.setRowVisible(aircraft, visible)
            self.form.setRowVisible(acev, selected)
            supply_adjustment |= selected
        self.drm_label.setText("DRM before selected ACEV adjustments" if adjusting or supply_adjustment else "Total combat DRM")

    def roll(self):
        try:
            firing, opposing = [(aircraft.currentData(), acev.value()) if aircraft.currentData() is not None else None
                                for aircraft, acev in self.u3_controls]
            result = self.review.roll(self.side.currentData(), self.aa.value(), self.drm.value(), self.ruling.text(),
                                      air_to_air=self.method.currentIndex() == 1, soviet_role=self.soviet_role.currentData(),
                                      printed_acev=self.printed_acev.value(), u3_firing=firing, u3_opposing=opposing)
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.feedback.setText(f"Adjusted roll {result['adjusted']} · Result {result['result']} · Apply the result to the aircraft in play.")
        self.resolve.setEnabled(False)
        self.side.setEnabled(False)
        self.method.setEnabled(False)
