"""Review German Swedish transit and the July 1943 political cutoff."""

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox,
)

from game.national_rules import (
    current_swedish_concession, current_swedish_dominance, german_transit_remaining,
    norwegian_transit_origins, record_german_transit, record_swedish_concession, record_swedish_dominance,
)
from game.window_style import rule_dialog_layout
from rules.foundations import format_fraction, to_fraction
from rules.national_politics import campaign_month, swedish_concession_turn, swedish_transit_charge
from rules.turn_sequence import phasing_side, turn_label


class SwedishTransitDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("German Transit Through Sweden")
        layout = rule_dialog_layout(self, "German transit through Sweden")
        form = QFormLayout()
        layout.addLayout(form)
        self.origin = QComboBox()
        self.origin.addItem("Choose an Axis departure hex in Norway", None)
        for key in sorted(norwegian_transit_origins(view), key=view.mapped_hex_reference):
            self.origin.addItem(view.mapped_hex_reference(key), key)
        self.lp = QSpinBox()
        self.lp.setRange(0, 3)
        self.sp = QLineEdit("0")
        self.route = QCheckBox("Confirm Swedish neutrality, the rail route and the Tornio handoff")
        self.route.setToolTip("Confirm rail serviceability and that any troop movement is already resolved.")
        form.addRow("Norwegian departure", self.origin)
        form.addRow("LP thirds to transfer", self.lp)
        form.addRow("Troop SP already moved", self.sp)
        form.addRow(self.route)
        self.balance = QLabel()
        self.balance.setWordWrap(True)
        layout.addWidget(self.balance)
        self.record = QPushButton("Record Transit")
        self.record.clicked.connect(self.record_transit)
        layout.addWidget(self.record)
        self.political_status = QLabel()
        self.political_status.setWordWrap(True)
        layout.addWidget(self.political_status)
        concession = QPushButton("One-Turn Rail Concession…")
        concession.clicked.connect(lambda: SwedishRailConcessionDialog(view, self).exec())
        layout.addWidget(concession)
        self.invasion = QComboBox()
        self.surrender = QComboBox()
        for selection in (self.invasion, self.surrender):
            selection.addItem("Choose a confirmed answer", None)
            selection.addItem("Yes", True)
            selection.addItem("No", False)
        form = QFormLayout()
        layout.addLayout(form)
        form.addRow("Axis invaded the USSR", self.invasion)
        form.addRow("USSR surrendered by July I 1943", self.surrender)
        self.record_ruling = QPushButton("Record Swedish Dominance Ruling")
        self.record_ruling.clicked.connect(self.record_dominance)
        form.addRow(self.record_ruling)
        if campaign_month(view.turn_state) < (1943, 7):
            for field in (self.invasion, self.surrender, self.record_ruling):
                form.setRowVisible(field, False)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.origin.currentIndexChanged.connect(self.refresh)
        self.lp.valueChanged.connect(self.refresh)
        self.sp.textChanged.connect(self.refresh)
        self.route.toggled.connect(self.refresh)
        self.invasion.currentIndexChanged.connect(self.refresh)
        self.surrender.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        turn = self.view.turn_state
        remaining = german_transit_remaining(self.view)
        in_period = (1941, 7) <= campaign_month(turn) <= (1943, 7)
        self.balance.setText(
            f"{format_fraction(remaining)} of 5 SP-equivalent capacity remains this month. "
            "One LP uses 5 SP under the rail rule."
            if in_period else "The monthly allowance runs from July I 1941 through July II 1943."
        )
        try:
            charge = swedish_transit_charge({**turn, "lp_thirds": self.lp.value(), "sp": self.sp.text()})
        except ValueError:
            charge = 0
        self.record.setEnabled(bool(charge) and charge <= remaining and self.route.isChecked()
                               and self.origin.currentData() is not None
                               and phasing_side(turn) == "axis" and not turn["at_game_turn_start"])
        statuses = {
            "axis": "Axis domination of Sweden applies.",
            "review": "Confirm the July I 1943 conditions for Axis domination of Sweden.",
            "ended": "Axis domination of Sweden has ended. Its Luleå and special rail privileges expire.",
        }
        self.political_status.setText(statuses[current_swedish_dominance(self.view)])
        self.record_ruling.setEnabled(self.invasion.currentData() is not None and self.surrender.currentData() is not None)

    def record_transit(self):
        try:
            record_german_transit(self.view, self.origin.currentData(), self.lp.value(), to_fraction(self.sp.text()),
                                  route_confirmed=self.route.isChecked())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.route.setChecked(False)
        self.feedback.setText("Recorded the transit and transferred any LP to Tornio.")
        self.refresh()

    def record_dominance(self):
        try:
            record_swedish_dominance(self.view, axis_invaded_ussr=self.invasion.currentData(),
                                     soviet_surrender_by_deadline=self.surrender.currentData())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.feedback.setText("Recorded the Swedish dominance ruling in campaign history.")
        self.refresh()


class SwedishRailConcessionDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Swedish One-Turn Rail Concession")
        layout = rule_dialog_layout(self, "Swedish one-turn rail concession")
        intro = QLabel("Use confirmed Swedish rail capacity from your scenario. Enter the available capacity "
                       "after other traffic, and the rail load charged for the movement you confirmed.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        layout.addLayout(form)
        self.capacity = QLineEdit()
        self.capacity_evidence = QLineEdit()
        self.load = QLineEdit()
        self.route_evidence = QLineEdit()
        self.route_evidence.setPlaceholderText("Units and confirmed Swedish rail route")
        form.addRow("Available rail capacity (SP)", self.capacity)
        form.addRow("Capacity source or ruling", self.capacity_evidence)
        form.addRow("Rail capacity used (SP)", self.load)
        form.addRow("Confirmed movement", self.route_evidence)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        self.record = buttons.addButton("Record Rail Charge", QDialogButtonBox.ButtonRole.ActionRole)
        self.record.clicked.connect(self.record_load)
        layout.addWidget(buttons)
        for field in (self.capacity, self.capacity_evidence, self.load, self.route_evidence):
            field.textEdited.connect(self.refresh)
        self.refresh()

    def refresh(self):
        first, spent = current_swedish_concession(self.view)
        turn = self.view.turn_state
        self.capacity.setReadOnly(first is not None)
        self.capacity_evidence.setReadOnly(first is not None)
        available = True
        if first is not None:
            self.capacity.setText(first["capacity"])
            self.capacity_evidence.setText(first["capacity_evidence"])
        if current_swedish_dominance(self.view) != "axis":
            available = False
            note = "This concession requires confirmed Axis domination of Sweden."
        elif first is None:
            note = "The first recorded movement sets the Game Turn for the concession."
        elif swedish_concession_turn(first) != swedish_concession_turn(turn):
            available = False
            note = f"The concession was used in {turn_label(first)}."
        else:
            remaining = to_fraction(first["capacity"]) - spent
            note = f"{format_fraction(remaining)} SP remain for this Game Turn."
        self.summary.setText(note)
        self.record.setEnabled(available and phasing_side(turn) == "axis" and not turn["at_game_turn_start"]
                               and bool(self.capacity.text().strip()) and bool(self.capacity_evidence.text().strip())
                               and bool(self.load.text().strip()) and bool(self.route_evidence.text().strip()))

    def record_load(self):
        try:
            record_swedish_concession(
                self.view, to_fraction(self.capacity.text()), to_fraction(self.load.text()),
                capacity_evidence=self.capacity_evidence.text(), route_evidence=self.route_evidence.text(),
            )
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.load.clear()
        self.route_evidence.clear()
        self.feedback.setText("Recorded the rail charge in campaign history.")
        self.refresh()
