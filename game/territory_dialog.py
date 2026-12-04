"""Player review for R16a ownership transfers outside occupation."""
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QSpinBox, QVBoxLayout, QWidget,
)

from game.territory import OPPOSING_SIDE, TerritoryReview


class TerritoryDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.key = view.selected_hex_key
        self.review = TerritoryReview(view)
        self.territory = view.starting_nationality(self.key) or ""
        self.setWindowTitle("Review Hex Ownership")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(view.mapped_hex_reference(self.key)))
        self.method = QComboBox()
        self.method.addItems(("Uncontested Full ZOI", "LOC isolation", "Surrender or exile"))
        layout.addWidget(self.method)
        self.zoi = QCheckBox("I confirmed the hex has no airbase.")
        layout.addWidget(self.zoi)

        self.isolation = QWidget()
        supply = QFormLayout(self.isolation)
        self.isolated_owner = QCheckBox("The owner has no LOC to a friendly owned hex in General Supply.")
        self.loc = QLineEdit()
        self.claimant_link = QCheckBox("The claimant can trace an LOC to this friendly owned hex in General Supply.")
        supply.addRow(self.isolated_owner)
        supply.addRow("Claimant's LOC endpoint", self.loc)
        supply.addRow(self.claimant_link)
        layout.addWidget(self.isolation)

        self.surrender = QWidget()
        national = QFormLayout(self.surrender)
        national.addRow("Mapped territory", QLabel(self.territory or "No starting nation assigned to this hex"))
        self.conqueror = QComboBox()
        self.conqueror.addItem("Choose the conquering nation", None)
        identity = view.campaign_identity()
        for row in identity.nations.values():
            if row.get("kind", "nation") == "nation" and identity.side(row["nation_id"]) in OPPOSING_SIDE:
                self.conqueror.addItem(row["name"], row["nation_id"])
        self.outcome = QComboBox()
        self.outcome.addItems(("Surrender", "Exile"))
        self.last_turn = QSpinBox()
        self.last_turn.setRange(1, view.turn_state["game_turn"])
        self.last_player = QComboBox()
        self.last_player.addItems(("First Player Turn", "Second Player Turn"))
        self.complete = QCheckBox("I checked the starting nationality assignments and the last loyal regular unit's departure or removal.")
        national.addRow("Conqueror", self.conqueror)
        national.addRow("National outcome", self.outcome)
        national.addRow("Last loyal unit's Game Turn", self.last_turn)
        national.addRow("Within that Game Turn", self.last_player)
        scope = QLabel("Transfers hexes assigned to this territory, including enclosed water with inherited nationality.")
        scope.setWordWrap(True)
        national.addRow(scope)
        national.addRow(self.complete)
        layout.addWidget(self.surrender)

        form = QFormLayout()
        self.ruling = QLineEdit()
        form.addRow("Ruling and evidence", self.ruling)
        layout.addLayout(form)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.apply)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.method.currentIndexChanged.connect(self.show_method)
        self.show_method()

    def show_method(self):
        index = self.method.currentIndex()
        for pos, widget in enumerate((self.zoi, self.isolation, self.surrender)):
            widget.setVisible(pos == index)
        self.feedback.clear()
        self.adjustSize()

    def apply(self):
        ruling = self.ruling.text()
        try:
            index = self.method.currentIndex()
            if index == 0:
                if not self.zoi.isChecked():
                    raise ValueError("Confirm the hex has no airbase.")
                self.review.apply_zoi(self.key, ruling=ruling)
            elif index == 1:
                if not self.claimant_link.isChecked():
                    raise ValueError("Confirm the claimant has a qualifying LOC. Ownership stays put if neither side can trace.")
                self.review.apply_isolation(self.key, owner_can_trace=not self.isolated_owner.isChecked(),
                                            claimant_endpoint=self.loc.text(), ruling=ruling)
            else:
                if not self.complete.isChecked():
                    raise ValueError("Confirm the territory and last loyal unit before transferring ownership.")
                turn = self.last_turn.value(), self.last_player.currentIndex()
                self.review.apply_surrender(self.territory, self.conqueror.currentData(), self.outcome.currentText(), turn,
                                            ruling=ruling)
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()
