"""Airbase review and payment for an additional summer sortie."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton

from game.arctic_sorties import record_turnaround, turnaround_candidates


class ArcticSortiesDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Arctic Summer Sortie")
        form = QFormLayout(self)
        self.aircraft = QListWidget()
        self.aircraft.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        for uid, (_, nation, code, wings) in turnaround_candidates(view).items():
            item = QListWidgetItem(f"{view.units[uid]['name']} · {nation} · {code} · {wings} wings", self.aircraft)
            item.setData(Qt.ItemDataRole.UserRole, uid)
        self.payment = QComboBox()
        self.payment.addItem("⅓ LP", "lp")
        self.payment.addItem("GSPs by aircraft role and size", "gsp")
        self.evidence = QLineEdit()
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        if not self.aircraft.count():
            self.feedback.setText("Select a summer airbase with aircraft that have completed one sortie.")
        form.addRow("Aircraft", self.aircraft)
        form.addRow("Payment", self.payment)
        form.addRow("Return and turnaround evidence", self.evidence)
        form.addRow(self.feedback)
        record = QPushButton("Fund Additional Sortie")
        form.addRow(record)
        record.clicked.connect(self.record)

    def record(self):
        selection = [item.data(Qt.ItemDataRole.UserRole) for item in self.aircraft.selectedItems()]
        try:
            record_turnaround(self.view, selection, payment=self.payment.currentData(), ruling=self.evidence.text())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()
