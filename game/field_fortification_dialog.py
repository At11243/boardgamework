"""Engineer construction and Initial Phase review in the normal campaign."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout,
                              QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                              QSpinBox, QVBoxLayout, QWidget)

from game.field_fortifications import FieldWorks
from rules.field_fortifications import FIELD_LEVELS, FIELD_PHASE
from rules.foundations import format_fraction, to_fraction


class FieldFortificationDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.site = view.selected_hex_key
        self.setWindowTitle("Field Fortifications")
        self.resize(660, 480)
        layout = QVBoxLayout(self)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.note = QLineEdit()
        self.note.setPlaceholderText("Record construction evidence or the basis for the player ruling")
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.contributions = {}
        if view.movement_window()[2] == FIELD_PHASE:
            self.make_maintenance(layout)
        else:
            self.make_construction(layout)
        layout.addWidget(self.error)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        layout.addWidget(close)

    def make_construction(self, layout):
        form = QFormLayout()
        layout.addLayout(form)
        self.levels = QSpinBox()
        self.levels.setRange(1, 2)
        self.supply = QComboBox()
        self.supply.addItem("Use recorded supply", None)
        self.supply.addItem("Ruling · Unrecorded engineers are in General Supply", "General")
        self.supply.addItem("Ruling · Unrecorded engineers are at E1", "E1")
        self.frozen = QCheckBox("Apply the optional freezing construction multiplier")
        self.bai = QSpinBox()
        self.bai.setRange(0, 4)
        self.labour = QComboBox()
        for label, code in (("No local labour", None), ("Civilian labour", "civilian"), ("Slave labour", "slave")):
            self.labour.addItem(label, code)
        self.rate = QLineEdit()
        self.rate.setPlaceholderText("Reviewed MP per level before BAI")
        form.addRow("Levels to complete", self.levels)
        form.addRow("Engineer supply", self.supply)
        form.addRow(self.frozen)
        form.addRow("Reviewed BAI level", self.bai)
        form.addRow("Reviewed local labour", self.labour)
        form.addRow("Reviewed MP per level", self.rate)
        self.builders_widget = QWidget()
        self.builders_form = QFormLayout(self.builders_widget)
        layout.addWidget(self.builders_widget)
        form.addRow("Player ruling / evidence", self.note)
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        layout.addWidget(self.preview)
        self.build_button = QPushButton("Complete Field Fortification Levels")
        layout.addWidget(self.build_button)
        self.supply.currentIndexChanged.connect(self.refresh_builders)
        self.levels.valueChanged.connect(self.update_preview)
        self.frozen.toggled.connect(self.update_preview)
        self.bai.valueChanged.connect(self.update_preview)
        self.labour.currentIndexChanged.connect(self.update_preview)
        self.rate.textChanged.connect(self.update_preview)
        self.build_button.clicked.connect(self.build)
        self.refresh_builders()

    def refresh_builders(self, *_):
        old = {uid: field.value() for uid, field in self.contributions.items()}
        self.contributions.clear()
        while self.builders_form.rowCount():
            self.builders_form.removeRow(0)
        works = FieldWorks(self.view)
        key = self.site
        level = works.level(key)
        used = works.ledger.built[(self.view.turn_state["game_turn"], key)]
        self.status.setText(f"{self.view.mapped_hex_reference(key)} · {FIELD_LEVELS[level]} · "
                            f"{used} of 2 levels built here this Game Turn")
        self.builder_data = works.builders(key, unresolved_supply=self.supply.currentData())
        for uid, (available, _, base, reason) in self.builder_data.items():
            field = QDoubleSpinBox()
            field.setDecimals(2)
            field.setSingleStep(0.5)
            field.setRange(0, float(available))
            field.setValue(min(old.get(uid, 0), float(available)))
            field.setEnabled(available >= 1)
            field.setToolTip(reason or f"{available} MP available · "
                             + (f"base rate {base} MP per level" if base is not None else "rate needs review"))
            field.valueChanged.connect(self.update_preview)
            self.builders_form.addRow(self.view.units[uid]["name"], field)
            self.contributions[uid] = field
        if not self.contributions:
            self.builders_form.addRow(QLabel("Select a hex containing eligible Construction or Combat Engineers."))
        self.build_button.setEnabled(self.view.movement_window()[2] == "movement_ground_and_air"
                                     and level < 4 and used < 2 and any(row[0] for row in self.builder_data.values()))
        self.update_preview()

    def update_preview(self, *_):
        contributions = {uid: to_fraction(field.value()) for uid, field in self.contributions.items() if field.value()}
        if not contributions:
            self.preview.setText("Enter at least 1 MP per contributing engineer.")
            return
        try:
            works = FieldWorks(self.view)
            rates = {uid: works.funded_rate(self.site, uid, self.builder_data[uid][2],
                                            reviewed=self.rate.text().strip() or None, optional_frozen=self.frozen.isChecked(),
                                            bai_level=self.bai.value(), labour=self.labour.currentData())[0]
                     for uid in contributions}
        except ValueError as error:
            self.preview.setText(str(error))
            return
        progress = sum(amount / rates[uid] for uid, amount in contributions.items())
        self.preview.setText(f"{sum(contributions.values())} MP assigned · "
                             f"{format_fraction(progress)} of {self.levels.value()} levels funded")

    def build(self):
        try:
            FieldWorks(self.view).build(
                self.site, self.levels.value(), {uid: field.value() for uid, field in self.contributions.items()},
                reviewed_rate=self.rate.text().strip() or None, optional_frozen=self.frozen.isChecked(),
                unresolved_supply=self.supply.currentData(), ruling=self.note.text(), bai_level=self.bai.value(),
                labour=self.labour.currentData(),
            )
        except ValueError as error:
            self.error.setText(str(error))
            return
        self.accept()

    def make_maintenance(self, layout):
        self.status.setText("Field Fortification Maintenance · Owning Initial Phase")
        self.findings = QListWidget()
        self.findings.setWordWrap(True)
        layout.addWidget(self.findings)
        form = QFormLayout()
        form.addRow("Player ruling / evidence", self.note)
        layout.addLayout(form)
        actions = QHBoxLayout()
        self.retain = QPushButton("Retain Pending Works")
        self.remove = QPushButton("Remove Pending Works")
        self.retain.clicked.connect(lambda: self.review(True))
        self.remove.clicked.connect(lambda: self.review(False))
        actions.addWidget(self.retain)
        actions.addWidget(self.remove)
        layout.addLayout(actions)
        existing = QFormLayout()
        self.existing_level = QSpinBox()
        self.existing_level.setRange(1, 4)
        self.existing_button = QPushButton("Record Starting Field Works")
        self.existing_button.clicked.connect(self.record_existing)
        existing.addRow("Reviewed starting level at selected hex", self.existing_level)
        existing.addRow(self.existing_button)
        layout.addLayout(existing)
        self.findings.currentItemChanged.connect(self.pending_selected)
        self.refresh_findings()

    def refresh_findings(self):
        self.findings.clear()
        works = FieldWorks(self.view)
        statuses = {"pending": "Player ruling needed", "retained": "Retained", "remove": "Lapses when Initial Phase advances"}
        for site, result in works.initial_findings().items():
            title = f"{self.view.mapped_hex_reference(site)} · Level {result['level']} · {statuses[result['status']]}"
            item = QListWidgetItem(f"{title}\n{result['reason']}")
            item.setData(Qt.ItemDataRole.UserRole, (site, result["status"]))
            self.findings.addItem(item)
        self.pending_selected(self.findings.currentItem())
        self.existing_button.setEnabled(self.site in self.view.hexes and self.site not in works.ledger.founded)

    def pending_selected(self, item, *_):
        ready = bool(item and item.data(Qt.ItemDataRole.UserRole)[1] == "pending")
        self.retain.setEnabled(ready)
        self.remove.setEnabled(ready)

    def review(self, retain):
        item = self.findings.currentItem()
        if not item:
            return
        site, _ = item.data(Qt.ItemDataRole.UserRole)
        try:
            FieldWorks(self.view).review(tuple(site), retain, self.note.text())
        except ValueError as error:
            self.error.setText(str(error))
            return
        self.note.clear()
        self.error.clear()
        self.refresh_findings()

    def record_existing(self):
        try:
            FieldWorks(self.view).record_existing(self.site, self.existing_level.value(), self.note.text())
        except ValueError as error:
            self.error.setText(str(error))
            return
        self.note.clear()
        self.error.clear()
        self.refresh_findings()
