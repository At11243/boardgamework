"""Evidence and dice for national campaign operations."""

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton

from game.air_supply import AirSupply
from game.national_rules import leningrad_war_aims, record_national_operation
from rules.national_operations import NATIONAL_OPERATION_RULES


OPERATIONS = {
    "withdrawal": (
        "Confirm a voluntary Eastern Front withdrawal toward Germany or the original Axis start line.",
        "R16a 17.C.4.e.xi · printed p146 / PDF p148",
    ),
    "army_fuel": (
        "Confirm the motorised stack belongs to the selected Eastern Front Army Group and any required withdrawal review is complete.",
        "R16a 17.C.4.e.xii · printed p146 / PDF p148",
    ),
    "leningrad": (
        "Confirm Axis ownership of the complete printed Leningrad city footprint at the start of the German Initial Phase. "
        "The app checks PG:2225, PG:2325 and PG:2324 plus any additional city hexes you list.",
        "R16a 17.C.3.e.ii.3 · printed p142 / PDF p144",
    ),
}


class NationalOperationsDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("National Operations Review")
        self.resize(550, 0)
        self.form = form = QFormLayout(self)
        self.rule, self.army_group = QComboBox(), QComboBox()
        for key, label in NATIONAL_OPERATION_RULES.items():
            self.rule.addItem(label, key)
        self.army_group.addItems(("Nord", "Mitte"))
        self.confirmed = QCheckBox("Confirm these conditions")
        self.breakthrough = QCheckBox("Soviet breakthrough within five hexes of all reviewed units")
        self.breakthrough_site = QLineEdit()
        self.breakthrough_site.setPlaceholderText("Printed map reference, including region")
        self.frozen = QCheckBox("Confirm prior Freezing in this zone from earlier records")
        self.evidence = QLineEdit()
        self.city_hexes = QLineEdit()
        self.city_hexes.setPlaceholderText("Additional printed hex references, separated by commas")
        self.help, self.source, self.status = QLabel(), QLabel(), QLabel()
        for label in (self.help, self.source, self.status):
            label.setWordWrap(True)
        self.apply_button = QPushButton("Record Review")
        self.apply_button.clicked.connect(self.apply)
        form.addRow("Rule", self.rule)
        form.addRow("Selected map hex", QLabel(view.mapped_hex_reference(view.selected_hex_key) if view.selected_hex_key else "None"))
        form.addRow(self.help)
        form.addRow(self.source)
        form.addRow(self.confirmed)
        form.addRow(self.frozen)
        form.addRow("Army Group", self.army_group)
        form.addRow(self.breakthrough)
        form.addRow("Breakthrough hex", self.breakthrough_site)
        form.addRow("Other Leningrad city hexes", self.city_hexes)
        form.addRow("Map, OB or campaign evidence", self.evidence)
        form.addRow(self.status)
        form.addRow(self.apply_button)
        self.rule.currentIndexChanged.connect(self.refresh)
        self.breakthrough.toggled.connect(self.breakthrough_site.setEnabled)
        self.breakthrough_site.setEnabled(False)
        self.refresh()

    def refresh(self):
        rule = self.rule.currentData()
        help_text, source = OPERATIONS[rule]
        self.help.setText(help_text)
        self.source.setText(source)
        self.form.setRowVisible(self.frozen, rule == "withdrawal")
        self.form.setRowVisible(self.army_group, rule == "army_fuel")
        self.form.setRowVisible(self.breakthrough, rule == "army_fuel")
        self.form.setRowVisible(self.breakthrough_site, rule == "army_fuel")
        self.form.setRowVisible(self.city_hexes, rule == "leningrad")
        self.confirmed.setChecked(False)
        self.evidence.clear()
        ruling = leningrad_war_aims(self.view) if rule == "leningrad" else None
        self.status.setText(ruling["outcome"] if ruling else "")
        self.apply_button.setEnabled(ruling is None)

    def apply(self):
        try:
            rule = self.rule.currentData()
            city_hexes = []
            breakthrough_site = None
            if rule == "leningrad":
                lookup = AirSupply(self.view)
                city_hexes = [lookup.resolve_drop_reference(reference.strip())
                              for reference in self.city_hexes.text().split(",") if reference.strip()]
            if rule == "army_fuel" and self.breakthrough.isChecked():
                breakthrough_site = AirSupply(self.view).resolve_drop_reference(self.breakthrough_site.text())
            row = record_national_operation(
                self.view, rule, evidence=self.evidence.text(), confirmed=self.confirmed.isChecked(), city_hexes=city_hexes,
                army_group=self.army_group.currentText(), breakthrough=self.breakthrough.isChecked(),
                prior_freezing=self.frozen.isChecked(), breakthrough_site=breakthrough_site,
            )
        except ValueError as error:
            self.status.setText(str(error))
            return
        roll = row["roll"]
        self.status.setText(f"D10 {roll['value']} · {row['outcome']}" if roll else row["outcome"])
        self.apply_button.setEnabled(False)
