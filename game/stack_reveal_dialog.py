"""Read or record a ground stack's permitted Fog of War disclosure."""

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton

from game.air_supply import AirSupply
from game.ground_intelligence import available_searches, contact_ground_nim, search_ground_nim
from game.stack_reveal import record_stack_reveal, visible_stack_markers
from rules.ground_intelligence import GROUND_NIM_ROWS
from rules.turn_sequence import phasing_side


def report_text(report):
    def value(key):
        item = report[key]
        return "review required" if item is None else str(item)

    lines = [f"Printed combat strength · {value('strength')}", f"{report['points_kind']} points · {value('points')}",
             f"Motorised units · {value('motorised')}"]
    forts = report["fortifications"]
    if forts is not None:
        if "field_works" in forts:
            lines.append("Field works · " + ("Yes" if forts["field_works"] else "No"))
        else:
            lines.append("Fortification types · " + (", ".join(forts["types"]) if forts["types"] else "None recorded"))
    return "\n".join(lines)


class StackRevealDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Ground Stack Reveals")
        form = QFormLayout(self)
        self.operation, self.category = QComboBox(), QComboBox()
        self.operation.addItem("Read selected marker", "read")
        self.operation.addItem("Place hidden marker on friendly stack", "hide")
        self.operation.addItem("Spot adjacent enemy stack", "spot")
        self.operation.addItem("Roll Ground NIM search", "nim_search")
        self.operation.addItem("Examine selected H marker via Ground NIM", "nim_contact")
        self.category.addItems(("ASE", "ATE"))
        self.destination, self.ruling = QLineEdit(), QLineEdit()
        self.agency, self.search, self.estimate = QComboBox(), QComboBox(), QLineEdit()
        self.confirmed = QCheckBox("Confirm the reviewed stacking marker action")
        self.result = QLabel()
        self.result.setWordWrap(True)
        form.addRow("Operation", self.operation)
        form.addRow("Enemy hex reference", self.destination)
        form.addRow("Armour disclosure", self.category)
        form.addRow("Ground NIM row", self.agency)
        form.addRow("Available search", self.search)
        form.addRow("Owner's estimated stack strength", self.estimate)
        form.addRow("Evidence", self.ruling)
        form.addRow(self.confirmed)
        self.button = QPushButton("Record Ground Stack Action")
        form.addRow(self.button)
        form.addRow(self.result)
        self.button.clicked.connect(self.record)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self, *_):
        operation = self.operation.currentData()
        self.layout().setRowVisible(self.destination, operation == "spot")
        self.layout().setRowVisible(self.category, operation == "spot")
        self.layout().setRowVisible(self.agency, operation == "nim_search")
        self.layout().setRowVisible(self.search, operation == "nim_contact")
        self.layout().setRowVisible(self.estimate, operation == "nim_contact")
        self.layout().setRowVisible(self.ruling, operation != "read")
        self.layout().setRowVisible(self.confirmed, operation != "read")
        self.button.setVisible(operation != "read")
        self.confirmed.setChecked(False)
        self.agency.clear()
        self.search.clear()
        if operation == "nim_search":
            side = phasing_side(self.view.turn_state)
            for key, (label, observer, _, _) in GROUND_NIM_ROWS.items():
                if side == observer:
                    self.agency.addItem(label, key)
        if operation == "nim_contact":
            for key, (row, remaining) in available_searches(self.view).items():
                self.search.addItem(f"{GROUND_NIM_ROWS[row['agency']][0]} · {remaining} remaining", key)
        if operation == "read":
            marker = visible_stack_markers(self.view).get(self.view.selected_hex_key)
            self.result.setText(report_text(marker[1]) if marker and marker[1] else
                                "Hidden stack." if marker else "The selected hex has no recorded stacking marker.")
        else:
            self.result.clear()

    def record(self):
        action = self.operation.currentData()
        try:
            if not self.confirmed.isChecked():
                raise ValueError("Confirm the reviewed intelligence or stacking action.")
            if action == "nim_search":
                row = search_ground_nim(self.view, self.agency.currentData(), ruling=self.ruling.text())
                self.result.setText(f"Ground NIM can examine {row['allowance']} opposing H marker(s).")
                self.confirmed.setChecked(False)
                return
            if action == "nim_contact":
                report = contact_ground_nim(self.view, self.search.currentData(), self.view.selected_hex_key,
                                            estimate=self.estimate.text(), ruling=self.ruling.text())
                self.refresh()
                self.estimate.clear()
                self.result.setText(f"Initial Phase disclosure · {report['count']} units · One unit's strength {report['one_strength']} · "
                                    f"Owner's estimate {report['estimate']}")
                return
            destination = AirSupply(self.view).resolve_drop_reference(self.destination.text()) if action == "spot" else None
            row = record_stack_reveal(self.view, mode=action, destination=destination, category=self.category.currentText(),
                                      confirmed=self.confirmed.isChecked(), ruling=self.ruling.text())
        except ValueError as error:
            self.result.setText(str(error))
            return
        self.confirmed.setChecked(False)
        self.result.setText(report_text(row["report"]) if row["report"] else "Hidden stack marker recorded.")
