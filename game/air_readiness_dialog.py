"""Initial Phase availability review for an airbase's resident aircraft."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QSpinBox, QVBoxLayout,
)

from game.air_readiness import AirReadiness
from game.airbases import recorded_airbase
from rules.foundations import format_fraction


class AirReadinessDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Airbase Readiness")
        self.review = AirReadiness(view, view.selected_hex_key)
        self.aircraft = list(self.review.aircraft())
        self.airfield_capacity = sum(unit["airfield"]["capacity"] for unit in view.units.values()
                                     if unit["hex_key"] == self.review.key and unit.get("airfield"))
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(view.mapped_hex_reference(self.review.key)))
        form = QFormLayout()
        self.side = QComboBox()
        for side in ("axis", "allied"):
            if any(row[2] == side for row in self.aircraft):
                self.side.addItem(side.title(), side)
        form.addRow("Side", self.side)
        self.capacity = QSpinBox()
        self.capacity.setSpecialValueText("Review required")
        self.hits = QSpinBox()
        form.addRow("Reviewed total capacity", self.capacity)
        form.addRow("Existing damage hits", self.hits)
        self.ruling = QLineEdit()
        form.addRow("Control, Wing Allowance and operating conditions", self.ruling)
        layout.addLayout(form)
        self.roster = QListWidget()
        self.roster.setAccessibleName("Aircraft available for this Player Turn")
        layout.addWidget(self.roster)
        self.summary = QLabel()
        layout.addWidget(self.summary)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.record)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.side.currentIndexChanged.connect(self.load_side)
        self.roster.itemChanged.connect(self.update_summary)
        self.capacity.valueChanged.connect(self.update_summary)
        self.hits.valueChanged.connect(self.update_summary)
        self.load_side()

    def load_side(self):
        side = self.side.currentData()
        recorded = self.review.saved(side) or {}
        state = recorded_airbase(self.review.view, self.review.key)
        chosen = {row["unit_id"] for row in recorded.get("aircraft", ())}
        self.roster.clear()
        self.capacity.setValue((state or recorded).get("capacity", self.airfield_capacity))
        self.hits.setValue((state or recorded).get("hits", 0))
        self.capacity.setEnabled(state is None)
        self.hits.setEnabled(state is None)
        self.ruling.setText(recorded.get("ruling", ""))
        for uid, name, allegiance, size in self.aircraft:
            if allegiance == side or allegiance is None:
                detail = f"{format_fraction(size)} wing" if size and allegiance else "Review face, size or allegiance"
                item = QListWidgetItem(f"{name} · {detail}")
                item.setData(Qt.ItemDataRole.UserRole, uid)
                if size is not None and allegiance is not None:
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(Qt.CheckState.Checked if uid in chosen else Qt.CheckState.Unchecked)
                self.roster.addItem(item)
        self.update_summary()

    def checked_ids(self):
        return [item.data(Qt.ItemDataRole.UserRole) for index in range(self.roster.count())
                if (item := self.roster.item(index)).checkState() == Qt.CheckState.Checked]

    def update_summary(self, *_):
        checked = set(self.checked_ids())
        used = sum(size for uid, _, _, size in self.aircraft if uid in checked)
        capacity = max(0, self.capacity.value() - self.hits.value())
        self.summary.setText(f"Selected {format_fraction(used)} of {capacity} wing launch capacity")

    def record(self):
        try:
            self.review.record(self.side.currentData(), self.checked_ids(), self.capacity.value(), self.hits.value(),
                               ruling=self.ruling.text())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()
