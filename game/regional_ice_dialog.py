"""Turn Sequence controls for regional rolls and reviewed map markers."""

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit,
                               QMessageBox, QPlainTextEdit, QPushButton)

from game.regional_ice import pending_regional_rolls, regional_entries, regional_markers, review_regional_markers, roll_regional_ice
from rules.sea_ice import REGIONAL_ICE_NAMES
from maps.sea_geometry import sea_geometry


class RegionalIceDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Regional Sea Ice")
        self.resize(630, 390)
        form = QFormLayout(self)
        self.region = QComboBox()
        for key, name in REGIONAL_ICE_NAMES.items():
            self.region.addItem(name, key)
        self.direction = QComboBox()
        self.direction.addItem("Advance", "advance")
        self.direction.addItem("Retreat", "retreat")
        props = view.map_definitions.get(view.selected_hex_key, {})
        self.climate = QLineEdit(props.get("weather_zone") or "")
        self.climate.setToolTip("For Arctic snow, use the printed boundary's numbered subzone if present. "
                                "Roll its local weather in Turn Sequence before recording the ice roll.")
        self.arctic_boundary = QComboBox()
        self.arctic_boundary.addItem("Choose the reviewed advance boundary", None)
        self.arctic_boundary.addItem("Printed summer line or Kara Sea on the displayed map", "on_map")
        self.arctic_boundary.addItem("Summer line off the displayed map", "off_map")
        self.arctic = QCheckBox("Ice first reached the Barents winter line last Game Turn")
        self.ruling = QLineEdit()
        self.ruling.setPlaceholderText("Printed W/S boundary and reviewed front evidence")
        self.dice = QLineEdit()
        self.dice.setPlaceholderText("Leave blank to roll, or enter die digits separated by spaces")
        self.roll = QPushButton("Record Regional Roll")
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.markers = QPlainTextEdit()
        self.markers.setFixedHeight(125)
        self.suggest = QPushButton("Insert Verified Taganrog Pilot Cells")
        self.suggest.clicked.connect(self.insert_reviewed_cells)
        self.remainder = QLineEdit()
        self.remainder.setPlaceholderText("Required if the reviewed map front supports fewer markers or rows")
        self.apply = QPushButton("Apply Reviewed Markers")
        for label, control in (("Region", self.region), ("Operation", self.direction), ("Boundary climate zone", self.climate),
                               ("Arctic advance boundary", self.arctic_boundary), ("", self.arctic),
                               ("Dice", self.dice), ("Map evidence", self.ruling), ("", self.roll),
                               ("", self.status), ("Markers", self.markers), ("", self.suggest), ("Unused allowance", self.remainder),
                               ("", self.apply)):
            form.addRow(label, control)
        self.region.currentIndexChanged.connect(self.refresh)
        self.direction.currentIndexChanged.connect(self.refresh)
        self.arctic_boundary.currentIndexChanged.connect(self.refresh)
        self.roll.clicked.connect(self.record_roll)
        self.apply.clicked.connect(self.apply_markers)
        self.refresh()

    def pending(self):
        return pending_regional_rolls(regional_entries(self.view), self.view.turn_state["game_turn"]).get(self.region.currentData())

    def refresh(self, *_):
        region = self.region.currentData()
        pending = self.pending()
        active = regional_markers(regional_entries(self.view))[region]
        self.roll.setEnabled(pending is None)
        self.apply.setEnabled(pending is not None)
        arctic_advance = region == "arctic" and self.direction.currentData() == "advance" and pending is None
        self.arctic_boundary.setVisible(arctic_advance)
        form = self.layout()
        form.labelForField(self.arctic_boundary).setVisible(arctic_advance)
        self.arctic.setVisible(arctic_advance and self.arctic_boundary.currentData() == "off_map")
        self.suggest.setVisible(region == "azov" and self.direction.currentData() == "advance")
        self.direction.setEnabled(pending is None)
        if pending:
            self.direction.setCurrentIndex(self.direction.findData(pending["direction"]))
        self.markers.setPlaceholderText(
            "One marker name per line, starting at the printed retreat front."
            if self.direction.currentData() == "retreat" else
            "One line per printed marker: name | row if required | FB-QF:0123=full, FB-QF:0124=edge\n"
            "Use coastal for mixed land/water. Enter markers in the order of the printed advance front."
        )
        summary = f"Active markers: {', '.join(active) or 'none'}."
        if pending:
            summary = f"Rolled allowance: {pending['allowance']} {pending['unit']}. {summary}"
        self.status.setText(summary)

    def insert_reviewed_cells(self, *_):
        zone = next(row for row in sea_geometry()["zones"] if row["region"] == "azov")
        self.climate.setText(zone["climate"])
        self.ruling.setText(zone["source"])
        self.markers.appendPlainText(f"{zone['name']} | | " + ", ".join(f"{site['reference']}=coastal" for site in zone["sites"]))
        self.status.setText("The inserted cells are reviewed. Finish checking the remaining marker coverage before applying it.")

    def record_roll(self):
        try:
            dice = [int(face) for face in self.dice.text().split()] or None
            region, direction = self.region.currentData(), self.direction.currentData()
            boundary = self.arctic_boundary.currentData() if region == "arctic" and direction == "advance" else None
            roll_regional_ice(self.view, region, direction, self.climate.text(), self.ruling.text(), arctic_entry=boundary,
                              arctic_entry_confirmed=boundary == "off_map" and self.arctic.isChecked(), manual_faces=dice)
        except ValueError as error:
            QMessageBox.warning(self, "Cannot Record Sea Ice Roll", str(error))
        else:
            self.refresh()

    def advance_markers(self, lines):
        groups, references = [], set()
        for line in lines:
            parts = [part.strip() for part in line.split("|")]
            if len(parts) != 3 or not parts[2]:
                raise ValueError("Enter a marker name, its row if required, and printed hex references.")
            sites = []
            for item in parts[2].split(","):
                reference, separator, condition = item.strip().partition("=")
                if not separator or ":" not in reference:
                    raise ValueError("Enter each printed hex as region:number=condition.")
                reference = reference.strip().upper()
                references.add(reference)
                sites.append((reference, condition.strip().lower()))
            groups.append((parts[0], parts[1], sites))
        regions = {reference.split(":")[0] for reference in references}
        found = {}
        for site, props in self.view.map_definitions.items():
            if site[1].upper() not in regions or props.get("surface") not in ("Water", "Mixed land/water"):
                continue
            reference = self.view.mapped_hex_reference(site).upper()
            if reference in references:
                found.setdefault(reference, set()).add(self.view.canonical_hex_key(site))
        missing = sorted(reference for reference in references if len(found.get(reference, ())) != 1)
        if missing:
            raise ValueError(f"Verify the campaign sea or coastal locations for {', '.join(missing)}.")
        return [(name, band, [(next(iter(found[reference])), condition) for reference, condition in sites])
                for name, band, sites in groups]

    def apply_markers(self):
        try:
            pending = self.pending()
            if pending is None:
                raise ValueError("Record the regional roll first.")
            lines = [line.strip() for line in self.markers.toPlainText().splitlines() if line.strip()]
            markers = self.advance_markers(lines) if pending["direction"] == "advance" else lines
            review_regional_markers(self.view, self.region.currentData(), markers, self.ruling.text(),
                                    remainder_reason=self.remainder.text())
        except ValueError as error:
            QMessageBox.warning(self, "Cannot Apply Regional Sea Ice", str(error))
        else:
            self.accept()
