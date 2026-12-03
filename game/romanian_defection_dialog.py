"""Review the campaign's Romanian peace decision and its remaining orders."""

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QTextEdit

from game.air_supply import AirSupply
from game.romanian_defection import entries, record_romanian_instability, record_romanian_peace
from rules.romanian_defection import romanian_campaign_state


class RomanianDefectionDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Romanian Instability and Defection")
        self.resize(650, 530)
        form = QFormLayout(self)
        self.operation, self.basis, self.decision = QComboBox(), QComboBox(), QComboBox()
        self.operation.addItem("Review instability", "instability")
        self.operation.addItem("Resolve the Romanian peace offer", "peace")
        self.basis.addItem("Soviet-held Bucharest in full supply", "bucharest")
        self.basis.addItem("Seven other Soviet-held cities in full supply", "soviet_cities")
        self.basis.addItem("70 Western Allied ground combat factors in one Romanian hex", "western")
        self.decision.addItem("Accept surrender", "accept")
        self.decision.addItem("Demand defection and roll", "demand")
        self.romanian_cf, self.axis_sp, self.sites, self.ruling = (QLineEdit() for _ in range(4))
        self.romanian_cf.setText("0")
        self.axis_sp.setText("0")
        self.sites.setPlaceholderText("Separate reviewed printed hex references with commas")
        self.supplied = QCheckBox("Confirm Soviet ownership and full General Supply from reviewed Soviet sources")
        self.confirm = QCheckBox("Confirm the printed conditions and historical Romanian border evidence")
        self.status, self.feedback = QTextEdit(), QLabel()
        self.status.setReadOnly(True)
        self.feedback.setWordWrap(True)
        form.addRow(self.status)
        for label, widget in (("Action", self.operation), ("Romanian combat factors in or through the replacement pool", self.romanian_cf),
                              ("Axis SP eliminated while isolated and out of supply", self.axis_sp),
                              ("Peace provision", self.basis), ("Qualifying hexes", self.sites),
                              ("Allied decision", self.decision), ("Evidence", self.ruling)):
            form.addRow(label, widget)
        form.addRow(self.supplied)
        form.addRow(self.confirm)
        self.button = QPushButton("Record Romanian Decision")
        form.addRow(self.button)
        form.addRow(self.feedback)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.basis.currentIndexChanged.connect(self.refresh)
        self.button.clicked.connect(self.record)
        self.refresh()

    def refresh(self, *_):
        instability, outcome = romanian_campaign_state(entries(self.view))
        peace = self.operation.currentData() == "peace"
        basis = self.basis.currentData()
        for widget, visible in ((self.romanian_cf, not peace), (self.axis_sp, not peace), (self.basis, peace),
                                (self.decision, peace), (self.sites, peace and basis != "bucharest"),
                                (self.supplied, peace and basis != "western")):
            self.layout().setRowVisible(widget, visible)
        lines = ["Romania remains Axis.", "Instability recorded." if instability else "Instability has not been established."]
        if outcome:
            lines = [f"Peace result · {outcome['result'].replace('_', ' ')}"]
            names = {uid: unit["name"] for uid, unit in self.view.units.items()}
            for change in outcome["counter_changes"]:
                names[change["unit_id"]] = change["before"]["name"]
            lines.extend(f"{names.get(uid, uid)} · {item['result']}" for uid, item in outcome["dispositions"].items())
            if outcome["pending_sites"]:
                lines.append("Ownership review · " + ", ".join(self.view.mapped_hex_reference(tuple(site)) for site in outcome["pending_sites"]))
            for uid, order in outcome["pending_separation"].items():
                lines.append(f"Separation order · {names.get(uid, uid)} · {order.replace('_', ' ')}")
        self.status.setPlainText("\n".join(lines))
        self.button.setEnabled(not outcome and (bool(instability) if peace else not instability))

    def record(self):
        if not self.confirm.isChecked():
            self.feedback.setText("Confirm the reviewed conditions before recording the action.")
            return
        try:
            if self.operation.currentData() == "instability":
                record_romanian_instability(self.view, romanian_cf=self.romanian_cf.text(),
                                             axis_isolated_sp=self.axis_sp.text(), ruling=self.ruling.text())
                self.operation.setCurrentIndex(self.operation.findData("peace"))
            else:
                sites = () if self.basis.currentData() == "bucharest" else [
                    AirSupply(self.view).resolve_drop_reference(text.strip()) for text in self.sites.text().split(",") if text.strip()]
                record_romanian_peace(self.view, basis=self.basis.currentData(), decision=self.decision.currentData(),
                                      sites=sites, soviet_supply=self.supplied.isChecked(), ruling=self.ruling.text())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.confirm.setChecked(False)
        self.feedback.setText("Romanian decision recorded.")
        self.refresh()
