"""Review the standalone Barbarossa VP ledger and registered objectives."""

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem

from game.air_supply import AirSupply
from game.barbarossa_victory import active_entries, current_score, record_victory
from rules.barbarossa_victory import AGREED_WINNERS, VICTORY_EVENT, VP_BONUSES, VP_GENERAL


class BarbarossaVictoryDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Standalone Barbarossa Victory")
        self.resize(690, 570)
        form = QFormLayout(self)
        self.operation, self.side, self.category, self.kind = QComboBox(), QComboBox(), QComboBox(), QComboBox()
        for label, key in (("View score", "view"), ("Review scoring objective", "objective"),
                           ("Register verified cities and ports in play", "objective_roster"),
                           ("Post reviewed VP award", "award"), ("Record final score", "final"),
                           ("Record mutually agreed result", "agreed")):
            self.operation.addItem(label, key)
        self.winner, self.terms = QComboBox(), QLineEdit()
        self.winner.addItem("Choose the agreed outcome…", None)
        for key, label in AGREED_WINNERS.items():
            self.winner.addItem(label, key)
        self.axis_accept = QCheckBox("Axis player accepts these terms and result")
        self.allied_accept = QCheckBox("Allied player accepts these terms and result")
        self.side.addItem("Axis", "axis")
        self.side.addItem("Allied / Soviet", "allied")
        for key, spec in (VP_GENERAL | VP_BONUSES).items():
            if key != "government_move":
                self.category.addItem(spec[0], key)
        self.kind.addItem("Reviewed major city or qualifying port", "city_port")
        self.kind.addItem("Existing named city footprint", "named")
        self.kind.addItem("Smolensk or Donbas capture footprint", "capture")
        self.name, self.sites, self.quantity, self.reference, self.award_date, self.ruling = (QLineEdit() for _ in range(6))
        self.sites.setPlaceholderText("Comma-separated printed references, or leave blank for the selected hex")
        self.award_date.setPlaceholderText("1942-01-I or leave blank for the current Game Turn")
        self.reference.setPlaceholderText("Use source:<action ID> for a recorded action")
        self.quantity.setText("1")
        self.confirmed = QCheckBox("Confirm the reviewed scoring evidence")
        self.summary, self.feedback = QLabel(), QLabel()
        for label in (self.summary, self.feedback):
            label.setWordWrap(True)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(("Objective or award", "Credit or control", "VP"))
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        form.addRow(self.summary)
        form.addRow(self.table)
        form.addRow("Operation", self.operation)
        form.addRow("Scoring side", self.side)
        form.addRow("Chart award", self.category)
        form.addRow("Quantity", self.quantity)
        form.addRow("Unique event reference", self.reference)
        form.addRow("Game Turn when earned", self.award_date)
        form.addRow("Objective class", self.kind)
        form.addRow("Objective name", self.name)
        form.addRow("Objective hexes", self.sites)
        form.addRow("Agreed result", self.winner)
        form.addRow("Agreed victory conditions", self.terms)
        form.addRow(self.axis_accept)
        form.addRow(self.allied_accept)
        form.addRow("Evidence", self.ruling)
        form.addRow(self.confirmed)
        self.button = QPushButton("Record Victory Review")
        form.addRow(self.button)
        form.addRow(self.feedback)
        self.button.clicked.connect(self.record)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self, *_):
        operation = self.operation.currentData()
        for widget in (self.side, self.category, self.quantity, self.reference, self.award_date):
            self.layout().setRowVisible(widget, operation == "award")
        for widget in (self.kind, self.name, self.sites):
            self.layout().setRowVisible(widget, operation == "objective")
        for widget in (self.winner, self.terms, self.axis_accept, self.allied_accept):
            self.layout().setRowVisible(widget, operation == "agreed")
        for widget in (self.ruling, self.confirmed):
            self.layout().setRowVisible(widget, operation != "view")
        self.button.setVisible(operation != "view")
        self.confirmed.setChecked(False)
        self.feedback.clear()
        score = current_score(self.view)
        final = next((entry["payload"] for entry in reversed(active_entries(self.view)) if entry["kind"] == VICTORY_EVENT
                      and entry["payload"]["operation"] == "final"), None)
        if final:
            if final.get("method") == "agreed":
                summary = f"{final['result']} · {final['terms']}\nChart points at agreement · Axis {final['axis']} · Allied {final['allied']} VP"
            else:
                summary = f"Recorded final score · Axis {final['axis']} · Allied {final['allied']} VP · {final['result']}"
                if "lines" not in final:
                    summary += "\nThis save recorded the final totals only."
        else:
            totals = score["totals"]
            summary = (f"Reviewed score · Axis {totals['axis']} · Allied {totals['allied']} VP · "
                       f"{score['result']} at current totals")
        if score["unresolved"] and not final:
            summary += "\nReview control at " + ", ".join(score["unresolved"])
        self.summary.setText(summary)
        self.table.setRowCount(len(score["lines"]))
        for index, line in enumerate(score["lines"]):
            for column, item in enumerate(line):
                self.table.setItem(index, column, QTableWidgetItem(str(item)))

    def record(self):
        operation = self.operation.currentData()
        options = {"confirmed": self.confirmed.isChecked(), "ruling": self.ruling.text()}
        try:
            if operation == "objective":
                references = [ref.strip() for ref in self.sites.text().split(",") if ref.strip()]
                sites = [AirSupply(self.view).resolve_drop_reference(ref) for ref in references]
                if not sites and self.view.selected_hex_key is not None:
                    sites = [self.view.selected_hex_key]
                options.update(name=self.name.text(), sites=sites, kind=self.kind.currentData())
            elif operation == "award":
                date = None
                if self.award_date.text().strip():
                    try:
                        year, month, half = self.award_date.text().strip().upper().split("-")
                        date = [int(year), int(month), half]
                    except ValueError as error:
                        raise ValueError("Enter a Game Turn such as 1942-01-I.") from error
                options.update(side=self.side.currentData(), category=self.category.currentData(),
                               quantity=self.quantity.text(), reference=self.reference.text(), award_date=date)
            elif operation == "agreed":
                operation = "final"
                options.update(agreed_winner=self.winner.currentData() or "", terms=self.terms.text(),
                               axis_accept=self.axis_accept.isChecked(), allied_accept=self.allied_accept.isChecked())
            record_victory(self.view, operation, **options)
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.refresh()
        self.feedback.setText("Victory review recorded.")
