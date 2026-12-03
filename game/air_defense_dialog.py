"""Target-hex day interception candidates and a recorded AA result."""
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QListWidget, QPushButton, QSpinBox, QVBoxLayout,
)

from game.air_defense import AirDefense
from game.soviet_recovery import soviet_food_effects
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
        self.form = form
        self.ruling = QLineEdit()
        form.addRow("Aircraft and combat ruling", self.ruling)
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
        self.refresh_acev()
        self.feedback.setText("Confirm the applicable attack and defence strengths and total DRM for this shot."
                              if air_to_air else "AA starts with reviewed light ground ratings. Confirm all applicable AA and modifiers before rolling.")

    def refresh_acev(self, *_):
        famine = self.method.currentIndex() == 1 and soviet_food_effects(self.review.view).famine
        adjusting = famine and self.soviet_role.currentData() is not None
        self.form.setRowVisible(self.soviet_role, famine)
        self.form.setRowVisible(self.printed_acev, adjusting)
        self.drm_label.setText("Total DRM using the printed ACEV" if adjusting else "Total combat DRM")

    def roll(self):
        try:
            result = self.review.roll(self.side.currentData(), self.aa.value(), self.drm.value(), self.ruling.text(),
                                      air_to_air=self.method.currentIndex() == 1, soviet_role=self.soviet_role.currentData(),
                                      printed_acev=self.printed_acev.value())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.feedback.setText(f"Adjusted roll {result['adjusted']} · Result {result['result']} · Apply the result to the aircraft in play.")
        self.resolve.setEnabled(False)
        self.side.setEnabled(False)
        self.method.setEnabled(False)
