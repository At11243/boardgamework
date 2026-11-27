"""Read-only review of the opening order of battle."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QHeaderView, QLabel, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from rules.opening_setup import review_opening


class OpeningReviewDialog(QDialog):
    def __init__(self, opening, records, parent=None):
        super().__init__(parent)
        self.setWindowTitle(opening["opening"])
        self.resize(1000, 470)
        layout = QVBoxLayout(self)
        scope = QLabel(opening["scope"])
        scope.setWordWrap(True)
        layout.addWidget(scope)
        audit = review_opening(opening, records)
        table = QTableWidget(len(audit), 6, self)
        table.setHorizontalHeaderLabels(("Unit", "OB source", "Printed location", "Name candidates",
                                         "Reference candidates", "Status"))
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        for index, (placement, result) in enumerate(zip(opening["placements"], audit)):
            source = opening["sources"][placement["source"]]["file"]
            reference = " · ".join(filter(None, (placement.get("place"), placement.get("printed_hex"))))
            if placement.get("placement_choice"):
                reference += "\n" + placement["placement_choice"]
            candidates = [
                "\n".join(f"{board}, {region} ({column}, {row})" for board, region, column, row in result[field]) or "—"
                for field in ("name_candidates", "reference_candidates")
            ]
            status = "Location matched" if result["matched_hex"] else "Needs review"
            values = (placement["unit"], f"{source}\nPrinted p. {placement['printed_page']} · PDF p. {placement['pdf_page']}",
                      reference, *candidates, status)
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                table.setItem(index, column, item)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.resizeRowsToContents()
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
