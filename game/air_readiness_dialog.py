"""Initial Phase availability review for an airbase's resident aircraft."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QSpinBox, QVBoxLayout,
)

from game.air_readiness import AirReadiness
from game.airbases import recorded_airbase
from rules.air_operations import operational_air_capacity
from rules.foundations import format_fraction


class AirReadinessDialog(QDialog):
    def __init__(self, view, parent=None, *, site=None, side=None):
        super().__init__(parent)
        self.setWindowTitle("Airbase Readiness")
        self.review = AirReadiness(view, view.selected_hex_key if site is None else site)
        self.aircraft = list(self.review.aircraft())
        self.airfield_capacity = sum(unit["airfield"]["capacity"] for unit in view.units.values()
                                     if unit["hex_key"] == self.review.key and unit.get("airfield"))
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(view.mapped_hex_reference(self.review.key)))
        form = QFormLayout()
        self.side = QComboBox()
        for allegiance in ("axis", "allied"):
            if any(row[2] == allegiance for row in self.aircraft):
                self.side.addItem(allegiance.title(), allegiance)
        if side is not None:
            self.side.setCurrentIndex(self.side.findData(side))
        form.addRow("Side", self.side)
        self.capacity = QSpinBox()
        self.capacity.setSpecialValueText("Review required")
        self.hits = QSpinBox()
        form.addRow("Reviewed total capacity", self.capacity)
        form.addRow("Existing damage hits", self.hits)
        self.supply = QComboBox()
        for label, status in (
            ("Unreviewed", None), ("In supply", "in_supply"),
            ("Continental, out of supply and unisolated", "continental_overextended"),
            ("Overseas, out of supply and unisolated (−1)", "overseas_overextended"),
            ("Out of supply and isolated (−2)", "out_and_isolated"), ("Airstrip (exempt)", "airstrip"),
        ):
            self.supply.addItem(label, status)
        form.addRow("Supply condition (15.I.2)", self.supply)
        self.rail_source = QLineEdit()
        form.addRow("Overseas supply terminal (optional)", self.rail_source)
        self.national_source = QLineEdit()
        form.addRow("Continental national source (optional)", self.national_source)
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
        self.supply.currentIndexChanged.connect(self.update_summary)
        self.load_side()

    def load_side(self):
        side = self.side.currentData()
        recorded = self.review.saved(side) or {}
        state = recorded_airbase(self.review.view, self.review.key)
        chosen = {row["unit_id"] for row in recorded.get("aircraft", ())}
        self.roster.clear()
        self.capacity.setValue((state or recorded).get("capacity", self.airfield_capacity))
        self.capacity.setSpecialValueText("No runway" if state and state.get("water_only") else "Review required")
        self.hits.setValue((state or recorded).get("hits", 0))
        self.capacity.setEnabled(state is None)
        self.hits.setEnabled(state is None)
        self.supply.setCurrentIndex(self.supply.findData(recorded.get("supply_status")))
        source = (recorded.get("qm_supply") or recorded.get("rail_supply") or {}).get("source")
        self.rail_source.setText(self.review.view.mapped_hex_reference(tuple(source)) if source else "")
        national_source = recorded.get("continental_supply", {}).get("source")
        self.national_source.setText(self.review.view.mapped_hex_reference(tuple(national_source)) if national_source else "")
        self.ruling.setText(recorded.get("ruling", ""))
        for uid, name, allegiance, size, winter_issue in self.aircraft:
            if allegiance == side or allegiance is None:
                detail = f"{format_fraction(size)} wing" if size and allegiance else "Review face, size or allegiance"
                if winter_issue:
                    detail += " · Grounded by Arctic winter"
                item = QListWidgetItem(f"{name} · {detail}")
                item.setData(Qt.ItemDataRole.UserRole, uid)
                if winter_issue:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                    item.setToolTip(winter_issue)
                elif size is not None and allegiance is not None:
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(Qt.CheckState.Checked if uid in chosen else Qt.CheckState.Unchecked)
                self.roster.addItem(item)
        self.update_summary()

    def checked_ids(self):
        return [item.data(Qt.ItemDataRole.UserRole) for index in range(self.roster.count())
                if (item := self.roster.item(index)).checkState() == Qt.CheckState.Checked]

    def update_summary(self, *_):
        from game.air_quartermaster import runway_reservation
        from game.airbases import available_engineered_air_capacity, floatplane_base, tender_capacity

        checked = set(self.checked_ids())
        view = self.review.view
        definitions = view.load_unit_definitions_lookup()
        used, water = 0, 0
        for uid, _, _, size, _ in self.aircraft:
            if uid not in checked:
                continue
            unit = view.units[uid]
            rating = definitions[unit["type_id"]].get("aircraft", {}).get(view.effective_unit_face(unit), {})
            issue, port = floatplane_base(view, self.review.key, rating)
            if issue:
                self.summary.setText(issue)
                return
            if port:
                water += size
            elif rating.get("aircraft_type_code") != "G":
                used += size
        try:
            state = recorded_airbase(view, self.review.key) or {}
            capacity = operational_air_capacity(self.capacity.value(), self.hits.value(), self.supply.currentData(),
                                                water_only=state.get("water_only", False))
        except ValueError:
            self.summary.setText("Enter the printed capacity and damage.")
            return
        if state.get("water_tender"):
            support = tender_capacity(view, self.review.key, self.side.currentData())
            self.summary.setText(f"Selected {format_fraction(water)} of {format_fraction(support)} wing supported by DAV tenders.")
        elif state.get("water_only"):
            self.summary.setText(f"Selected {format_fraction(water)} wing for water takeoff.")
        else:
            reserved = runway_reservation(view, self.review.key)
            if reserved and state:
                capacity = available_engineered_air_capacity(view, self.review.key, state, self.supply.currentData())
            reserved = min(reserved, capacity)
            available = format_fraction(capacity - reserved)
            note = f" · {format_fraction(reserved)} reserved by Air Quartermaster" if reserved else ""
            self.summary.setText(f"Selected {format_fraction(used)} of {available} wing launch capacity{note}")

    def record(self):
        from game.supply_graph_dialog import supply_hex

        try:
            reference = self.rail_source.text().strip()
            source = supply_hex(self.review.view, reference) if reference else None
            national_reference = self.national_source.text().strip()
            national_source = supply_hex(self.review.view, national_reference) if national_reference else None
            self.review.record(self.side.currentData(), self.checked_ids(), self.capacity.value(), self.hits.value(),
                               ruling=self.ruling.text(), supply_status=self.supply.currentData(), rail_source=source,
                               national_source=national_source)
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()
