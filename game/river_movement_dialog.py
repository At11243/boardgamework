"""Choose the next river edge and which of its banks the counter occupies."""

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QListWidget,
                               QPushButton)

from game.river_movement import RiverMovement, record_river_support, river_support_attacks
from rules.foundations import format_fraction
from rules.river_movement import RIVER_ALLOWANCE, WATER_REACHES


class RiverMovementDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("River Flotilla and RSP Movement")
        self.view = view
        self.itinerary = []
        form = QFormLayout(self)
        self.status = QLabel()
        self.status.setWordWrap(True)
        try:
            self.plan = RiverMovement(view)
        except ValueError as error:
            self.status.setText(str(error))
            form.addRow(self.status)
            close = QPushButton("Close")
            close.clicked.connect(self.reject)
            form.addRow(close)
            return
        self.review = QCheckBox("I reviewed navigation and water connections on the printed map")
        self.evidence = QLineEdit()
        self.edge = QComboBox()
        self.reach = QComboBox()
        self.reach.addItem("River or canal", None)
        for kind in WATER_REACHES:
            self.reach.addItem(kind, kind)
        self.route = QListWidget()
        self.add_step = QPushButton("Add Leg")
        self.remove_step = QPushButton("Remove Last Leg")
        self.finish = QPushButton("Move River Counter")
        self.review.toggled.connect(self.navigation_changed)
        self.reach.currentIndexChanged.connect(self.refresh)
        self.add_step.clicked.connect(self.add)
        self.remove_step.clicked.connect(self.remove)
        self.finish.clicked.connect(self.commit)
        form.addRow("Counter", QLabel(self.plan.unit["name"]))
        form.addRow("Starting bank", QLabel(view.mapped_hex_reference(self.plan.origin)))
        form.addRow(self.review)
        form.addRow("Evidence for connected water or distinct river mouths", self.evidence)
        form.addRow("Waterway", self.reach)
        form.addRow("Next leg and destination", self.edge)
        form.addRow(self.add_step)
        form.addRow("Planned route", self.route)
        form.addRow(self.remove_step)
        form.addRow(self.status)
        form.addRow(self.finish)
        self.refresh()

    def navigation_changed(self):
        self.itinerary.clear()
        self.refresh()

    def refresh(self):
        reviewed = self.review.isChecked()
        self.evidence.setEnabled(reviewed)
        kind = self.reach.currentData()
        self.edge.clear()
        self.route.clear()
        describe = self.view.mapped_hex_reference
        steps, spent, _, _ = self.plan.quote(self.itinerary, navigation_review=reviewed)
        for step in steps:
            self.route.addItem(f"{step['waterway']} · {describe(tuple(step['bank']))} bank · "
                               f"{format_fraction(step['cost'])} MP")
        for edge, bank, step in self.plan.choices(self.itinerary, navigation_review=reviewed, water_kind=kind):
            a, b = map(describe, edge)
            selection = (edge, bank, kind) if kind else (edge, bank)
            self.edge.addItem(f"{a} / {b} · to {describe(bank)} · {format_fraction(step['cost'])} MP", selection)
        self.add_step.setEnabled(self.edge.count() > 0)
        self.remove_step.setEnabled(bool(self.itinerary))
        self.finish.setEnabled(bool(steps) and steps[-1]["waterway"] not in ("Full Lake", "Partial Sea"))
        remaining = format_fraction(RIVER_ALLOWANCE - spent)
        suffix = "" if self.edge.count() else " No eligible crossing. Review water access, navigation, and weather."
        self.status.setText(f"{remaining} MP remaining.{suffix}")

    def add(self):
        edge, bank, *kind = self.edge.currentData()
        self.itinerary.append((tuple(map(tuple, edge)), tuple(bank), *kind))
        self.refresh()

    def remove(self):
        self.itinerary.pop()
        self.refresh()

    def commit(self):
        try:
            current = RiverMovement(self.view)
            if (current.uid, current.window, current.origin, current.spent) != (
                self.plan.uid, self.plan.window, self.plan.origin, self.plan.spent
            ):
                raise ValueError("The selected counter or its movement window changed. Reopen to plan again.")
            current.commit(self.itinerary, navigation_review=self.review.isChecked(), ruling=self.evidence.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()


class RiverFerryDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("River Flotilla and RSP Ferry Service")
        self.view = view
        form = QFormLayout(self)
        self.status = QLabel()
        self.status.setWordWrap(True)
        try:
            self.plan = RiverMovement(view)
        except ValueError as error:
            self.status.setText(str(error))
            form.addRow(self.status)
            close = QPushButton("Close")
            close.clicked.connect(self.reject)
            form.addRow(close)
            return
        self.unit, self.destination, self.kind = QComboBox(), QComboBox(), QComboBox()
        self.evidence = QLineEdit()
        self.kind.addItem("River hexside · waive river crossing MPs", "river")
        self.kind.addItem("Full lake hexside · +2 ground MPs, 18 ferry MPs", "lake")
        for uid, unit in self.plan.ferry_units().items():
            self.unit.addItem(f"{unit['name']} · {view.mapped_hex_reference(unit['hex_key'])}", uid)
        self.move_button = QPushButton("Ferry Ground Counter")
        self.move_button.clicked.connect(self.record)
        self.unit.currentIndexChanged.connect(self.refresh)
        form.addRow("Ferry station", QLabel(view.mapped_hex_reference(self.plan.origin)))
        form.addRow("Ground counter", self.unit)
        form.addRow("Destination bank", self.destination)
        form.addRow("Crossing", self.kind)
        form.addRow("Map evidence", self.evidence)
        form.addRow(self.status)
        form.addRow(self.move_button)
        self.refresh()

    def refresh(self):
        self.destination.clear()
        unit = self.view.units.get(self.unit.currentData())
        if unit is not None:
            origin = unit["hex_key"]
            sites = (self.plan.routes.rail.neighbors(origin) if origin == self.plan.origin else (self.plan.origin,))
            for site in sorted(sites):
                if self.view.hexes.get(site, {}).get("owner_side") == self.plan.side:
                    self.destination.addItem(self.view.mapped_hex_reference(site), site)
        self.move_button.setEnabled(self.destination.count() > 0)

    def record(self):
        try:
            current = RiverMovement(self.view)
            if current.uid != self.plan.uid or current.origin != self.plan.origin:
                raise ValueError("The ferry station changed. Reopen the dialog to review the crossing.")
            current.ferry(self.unit.currentData(), tuple(self.destination.currentData()), self.kind.currentData(),
                          ruling=self.evidence.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()


class RiverSupportDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("River Flotilla Artillery Support")
        self.view = view
        self.uid = view.selected_unit_id
        form = QFormLayout(self)
        self.attack = QComboBox()
        for attack_id, (target, _) in river_support_attacks(view, self.uid).items():
            self.attack.addItem(view.mapped_hex_reference(target), attack_id)
        self.review = QCheckBox("I reviewed navigation where the map has no recorded rating")
        self.evidence = QLineEdit()
        self.evidence.setEnabled(False)
        self.review.toggled.connect(self.evidence.setEnabled)
        self.status = QLabel()
        self.status.setWordWrap(True)
        if not self.attack.count():
            self.status.setText("Select an available flotilla stacked with a ground attacker in Declare All Attacks.")
        button = QPushButton("Assign Two Artillery Factors")
        button.setEnabled(self.attack.count() > 0)
        button.clicked.connect(self.record)
        form.addRow("Declared attack", self.attack)
        form.addRow(self.review)
        form.addRow("Navigation evidence", self.evidence)
        form.addRow(self.status)
        form.addRow(button)

    def record(self):
        try:
            record_river_support(self.view, self.uid, self.attack.currentData(),
                                 navigation_review=self.review.isChecked(), ruling=self.evidence.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
