"""Review dated national rulings and the identity of selected forces and territory."""

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
                               QPlainTextEdit)

from rules.turn_sequence import turn_label


class CampaignIdentityDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Campaign Identity and Access")
        self.form = QFormLayout(self)
        self.key = view.selected_hex_key
        self.unit = view.units.get(view.selected_unit_id)
        self.identity = view.campaign_identity()
        details = QLabel(self.selection_details())
        details.setWordWrap(True)
        self.form.addRow(details)
        self.operation = self.choice("Ruling", (("National allegiance and controller", "allegiance"),
                                               ("Selected force’s contingent", "contingent"),
                                               ("Neutral hex access this Game Turn", "access")))
        self.nation = self.choice("Nation", sorted((row["name"], uid) for uid, row in self.identity.nations.items()))
        self.side = self.choice("Allegiance", (("Axis", "axis"), ("Allied", "allied"), ("Neutral", "neutral")))
        self.player = self.choice("Controller", ())
        self.mode = self.choice("Access", (("Ground entry", "ground"), ("Retreat", "retreat"), ("Overflight", "air")))
        self.permission = self.choice("Decision", (("Permit", True), ("Deny", False)))
        self.source = QLineEdit()
        self.form.addRow("Rule, OB or scenario source", self.source)
        self.ruling = QPlainTextEdit()
        self.ruling.setMaximumHeight(90)
        self.form.addRow("Reviewed ruling", self.ruling)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        self.form.addRow(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.record)
        buttons.rejected.connect(self.reject)
        self.form.addRow(buttons)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.side.currentIndexChanged.connect(self.refresh)
        self.nation.currentIndexChanged.connect(self.show_nation)
        self.show_nation()

    def choice(self, label, values):
        combo = QComboBox()
        for text, value in values:
            combo.addItem(text, value)
        self.form.addRow(label, combo)
        return combo

    def selection_details(self):
        view = self.view
        summary = [turn_label(view.turn_state)]
        if self.key is not None:
            territory = view.starting_nationality(self.key) or "Unknown"
            owner = view.hexes.get(self.key, {}).get("owner_side") or "Unknown"
            control, _ = view.assess_hex_occupation(self.key)
            summary.append(f"{view.mapped_hex_reference(self.key)} · printed territory {territory} · owner {owner.title()}")
            if control:
                summary.append(f"Temporary control {control.title()}")
        if self.unit:
            definition = view.load_unit_definitions_lookup().get(self.unit["type_id"], {})
            force = view.campaign_force(self.unit, definition)
            contingent = self.identity.nations.get(force.contingent, {}).get("name", "Unresolved")
            summary.append(f"{self.unit['name']} · {force.unit_type or 'Type unresolved'} · contingent {contingent}")
            player = next((row["name"] for row in view.player_setup["players"].get(force.side, ())
                           if row["player_id"] == force.player_id), "Unassigned")
            summary.append(f"Allegiance {(force.side or 'Unknown').title()} · controller {player}")
        return "\n".join(summary)

    def show_nation(self):
        uid = self.nation.currentData()
        side = self.identity.side(uid)
        idx = self.side.findData(side)
        if idx >= 0:
            self.side.setCurrentIndex(idx)
        self.refresh()

    def refresh(self):
        operation = self.operation.currentData()
        self.form.setRowVisible(self.side, operation == "allegiance")
        self.form.setRowVisible(self.player, operation == "allegiance" and self.side.currentData() != "neutral")
        self.form.setRowVisible(self.mode, operation == "access")
        self.form.setRowVisible(self.permission, operation == "access")
        self.player.clear()
        for player in self.view.player_setup["players"].get(self.side.currentData(), ()):
            self.player.addItem(player["name"], player["player_id"])
        current = self.player.findData(self.identity.controller(self.nation.currentData()))
        self.player.setCurrentIndex(current if current >= 0 else (0 if self.player.count() == 1 else -1))

    def record(self):
        operation = self.operation.currentData()
        details = {"allegiance": {"side": self.side.currentData(), "player_id": self.player.currentData()},
                   "contingent": {"unit_id": self.unit["unit_id"] if self.unit else None},
                   "access": {"key": self.key, "mode": self.mode.currentData(),
                              "allowed": self.permission.currentData()}}[operation]
        if operation == "access" and self.key is None:
            self.feedback.setText("Select the neutral hex on the map first.")
            return
        try:
            self.view.record_identity_review(operation, self.nation.currentData(), source=self.source.text(),
                                             ruling=self.ruling.toPlainText(), **details)
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()
