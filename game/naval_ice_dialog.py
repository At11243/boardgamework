"""Player review for winter sea navigation and icebreaker replenishment."""

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton

from game.naval_ice import naval_ice_state, review_naval_ice


class NavalIceDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Naval Sea Ice")
        form = QFormLayout(self)
        self.operation = QComboBox()
        self.operation.addItem("Review active W-line at selected sea-zone anchor", "winter_line")
        self.operation.addItem("Station a replenished icebreaker at selected port", "station")
        self.operation.addItem("Complete icebreaker replenishment at selected port", "replenish")
        self.marker, self.evidence = QLineEdit(), QLineEdit()
        self.supplied = QCheckBox("The named marker is in port and fully replenished")
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        zones, markers = naval_ice_state(view)
        findings = ["W-line zones this Game Turn · " + (", ".join(sorted(zones)) or "None reviewed")]
        findings.extend(f"{name} · {view.mapped_hex_reference(tuple(row['site']))} · "
                        f"{'depleted' if row.get('depleted') else 'ready'}" for name, row in sorted(markers.items()))
        form.addRow(QLabel("\n".join(findings)))
        form.addRow("Operation", self.operation)
        form.addRow("Printed marker ID", self.marker)
        form.addRow(self.supplied)
        form.addRow("Map or replenishment evidence", self.evidence)
        form.addRow(self.feedback)
        button = QPushButton("Record Naval Ice Review")
        form.addRow(button)
        button.clicked.connect(self.record)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        operation = self.operation.currentData()
        marker = operation != "winter_line"
        self.layout().setRowVisible(self.marker, marker)
        self.layout().setRowVisible(self.supplied, marker)
        self.supplied.setText("The marker spent a complete naval segment in this supplied port" if operation == "replenish"
                              else "The named marker is in port and fully replenished")

    def record(self):
        try:
            review_naval_ice(self.view, self.operation.currentData(), marker=self.marker.text(),
                              supplied=self.supplied.isChecked(), evidence=self.evidence.text())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()
