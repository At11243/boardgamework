"""Review a surface intelligence roll and spend the recorded allowances."""
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton

from game.naval_intelligence import NavalIntelligence
from rules.naval_intelligence import NIM_KINDS, nim_quota
from rules.turn_sequence import phasing_side


class NavalIntelligenceDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Naval Intelligence")
        self.view, self.model = view, NavalIntelligence(view)
        self.agency, self.category, self.target = QComboBox(), QComboBox(), QComboBox()
        for key, label in self.model.agencies().items():
            self.agency.addItem(label, key)
        self.ruling, self.result, self.status = QLineEdit(), QLabel(), QLabel()
        self.ruling.setPlaceholderText("Record the scope of the search or assignment")
        self.status.setWordWrap(True)
        self.roll, self.assign = QPushButton("Roll for Intelligence"), QPushButton("Assign Contact")
        self.roll.clicked.connect(self.roll_search)
        self.assign.clicked.connect(self.assign_contact)
        form = QFormLayout(self)
        form.addRow("Intelligence service", self.agency)
        form.addRow("Recorded result", self.result)
        form.addRow("Contact type", self.category)
        form.addRow("Target or port watch", self.target)
        form.addRow("Reviewed evidence", self.ruling)
        form.addRow(self.status)
        form.addRow(self.roll, self.assign)
        self.agency.currentIndexChanged.connect(self.refresh)
        self.category.currentIndexChanged.connect(self.refresh_targets)
        self.refresh()

    def refresh(self, *_):
        search_id, row = self.model.current_searches().get(self.agency.currentData(), (None, {}))
        self.search_id = search_id
        self.roll.setEnabled(self.agency.count() > 0 and search_id is None)
        self.result.setText(f"D10 {row['roll']['value']}, DRM {row['drm']:+d} · {row['result']}" if row else "Awaiting roll")
        previous = self.category.currentData()
        self.category.blockSignals(True)
        self.category.clear()
        used = self.model.ledger().used
        for key in NIM_KINDS if row else ():
            allowance = nim_quota(row, key)
            remaining = "All" if allowance == "all" else allowance - used.get((search_id, key), 0)
            if remaining:
                self.category.addItem(f"{NIM_KINDS[key]} · {remaining} available", key)
        selected = self.category.findData(previous)
        if selected >= 0:
            self.category.setCurrentIndex(selected)
        self.category.blockSignals(False)
        self.refresh_targets()

    def refresh_targets(self, *_):
        self.target.clear()
        category, side = self.category.currentData(), phasing_side(self.view.turn_state)
        if category:
            targets = self.model.targets(category, side)
            for uid, state in targets.items():
                self.target.addItem(state["name"], uid)
            site = self.view.selected_hex_key
            enemy = "axis" if side == "allied" else "allied"
            if category != "submarine" and not targets and self.model.groups.verified_port(site, enemy):
                self.target.addItem(f"Watch port {self.view.mapped_hex_reference(site)}", None)
        self.assign.setEnabled(self.target.count() > 0)

    def roll_search(self):
        try:
            self.model.search(self.agency.currentData(), ruling=self.ruling.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.status.clear()
        self.refresh()

    def assign_contact(self):
        try:
            self.model.assign(self.search_id, self.category.currentData(), ruling=self.ruling.text(),
                              group=self.target.currentData(), site=self.view.selected_hex_key)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.status.clear()
        self.refresh()
