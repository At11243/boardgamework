"""Port work controls for rearming and hull repairs."""
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton

from game.naval_port_service import NavalPortService
from rules.naval_service import DOCKYARD_INITIAL, GAME_TURN_SERVICE, MAGAZINE_CHARGES, MAJOR_DOCKYARD_OWNERS, SERVICE_FACILITIES


class NavalPortServiceDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Naval Port Service")
        self.model = NavalPortService(view)
        self.ships = {uid: unit for uid, unit, _, _ in self.model.candidates(view.selected_hex_key)}
        form = QFormLayout(self)
        self.ship, self.action, self.facility = QComboBox(), QComboBox(), QComboBox()
        for uid, unit in self.ships.items():
            self.ship.addItem(unit["name"], uid)
        self.facility.addItems(SERVICE_FACILITIES)
        self.facility.setEnabled((view.map_definitions.get(view.selected_hex_key, {}).get("port") or {}).get("facilities") == "Present")
        self.state, self.status = QLabel(), QLabel()
        self.status.setWordWrap(True)
        self.supplied = QCheckBox("Confirm port supply for rearming or dockyard work")
        self.owner = QComboBox()
        self.owner.addItems(("", *MAJOR_DOCKYARD_OWNERS))
        self.fp = QCheckBox("Spend 1 FP and use this turn's full port repair and new-build capacity")
        self.fp.setToolTip("Uses the dockyard owner's recorded port fuel stockpile when one exists. Otherwise confirm the tabletop payment.")
        self.ruling = QLineEdit()
        self.ruling.setPlaceholderText("Facility, supply, and any required NRP activation evidence")
        form.addRow("Ship", self.ship)
        form.addRow("Condition", self.state)
        form.addRow("Port work", self.action)
        form.addRow("Reviewed facility", self.facility)
        form.addRow(self.supplied)
        form.addRow("Confirmed dockyard owner", self.owner)
        form.addRow(self.fp)
        form.addRow("Rule or scenario evidence", self.ruling)
        form.addRow(self.status)
        self.apply_button = QPushButton("Record Work")
        self.apply_button.clicked.connect(self.apply)
        form.addRow(self.apply_button)
        self.ship.currentIndexChanged.connect(self.refresh)
        self.action.currentIndexChanged.connect(self.refresh_emergency_cost)
        self.refresh()

    def refresh_emergency_cost(self):
        emergency = self.action.currentData() == "emergency_dockyard"
        self.layout().setRowVisible(self.owner, emergency)
        self.layout().setRowVisible(self.fp, emergency)
        self.apply_button.setEnabled(self.action.currentData() is not None)

    def refresh(self, *_):
        unit = self.ships.get(self.ship.currentData(), {})
        state = f"{unit.get('naval_hits', 0)} hull hits · {MAGAZINE_CHARGES - unit.get('naval_ammo_spent', 0)} of {MAGAZINE_CHARGES} ammunition"
        if unit.get("naval_torpedo_spent"):
            state += f" · {unit['naval_torpedo_spent']} torpedoes spent"
        if unit.get("naval_asw_spent"):
            state += f" · {MAGAZINE_CHARGES - unit['naval_asw_spent']} ASW charges remaining"
        if unit.get("naval_aa_spent"):
            state += f" · {MAGAZINE_CHARGES - unit['naval_aa_spent']} AA charges remaining"
        if unit.get("naval_fuel_repair_turns"):
            state += f" · {unit['naval_fuel_repair_turns']} game turns of fuel damage repairs"
        if temporary := unit.get("naval_emergency_repair"):
            state += f" · 90% capability · return by Game Turn {temporary['return_by']}"
        work = unit.get("naval_port_work")
        self.action.clear()
        if work:
            state += (f" · ready game turn {work['ready']}" if work["kind"] in GAME_TURN_SERVICE
                      else " · ready after the recorded service segment")
            if (work["kind"] == "emergency_dockyard") == (self.model.view.movement_window()[2] == DOCKYARD_INITIAL):
                self.action.addItem("Complete recorded port work", "complete")
            if support := work.get("support"):
                tender = self.model.view.units.get(support["unit_id"], {})
                state += f" · supported by {tender.get('name', support['code'])}"
        elif self.model.view.movement_window()[2] == DOCKYARD_INITIAL:
            if unit.get("naval_hits") and not unit.get("naval_emergency_repair"):
                self.action.addItem("Begin emergency dockyard repair", "emergency_dockyard")
        elif unit:
            if unit.get("naval_aa_spent"):
                self.action.addItem("Replenish AA ammunition", "rearm_aa")
            for label, value in (("Rearm naval ammunition", "rearm"),
                                 ("Make the ship seaworthy", "seaworthy"), ("Begin full dockyard repair", "dockyard")):
                self.action.addItem(label, value)
            if unit.get("naval_fuel_repair_turns"):
                self.action.addItem("Repair damage from fuel-depleted sailing", "fuel_damage")
        self.state.setText(state if unit else "No supported ships at this port.")
        self.refresh_emergency_cost()

    def apply(self):
        try:
            work = self.model.record(self.ship.currentData(), self.action.currentData(), facility=self.facility.currentText(),
                                     supplied=self.supplied.isChecked(), ruling=self.ruling.text(),
                                     major_owner=self.owner.currentText(), fp_confirmed=self.fp.isChecked())
        except ValueError as error:
            self.status.setText(str(error))
            return
        if work and work["kind"] in GAME_TURN_SERVICE:
            message = f"Dockyard work recorded through game turn {work['ready']}."
        elif work:
            message = "Port work recorded. The ship must spend a full naval segment in port."
        else:
            message = "Naval port work completed."
        self.model.view.window().statusBar().showMessage(message)
        self.accept()
