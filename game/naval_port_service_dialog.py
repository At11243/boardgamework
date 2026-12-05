"""Port work controls for rearming and hull repairs."""
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton

from game.naval_port_service import NavalPortService
from rules.foundations import format_fraction
from rules.naval_service import (DOCKYARD_INITIAL, GAME_TURN_SERVICE, MAGAZINE_CHARGES, MAJOR_DOCKYARD_OWNERS,
                                 SERVICE_FACILITIES)
from rules.turn_sequence import phasing_side
from rules.sides import nationality_key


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
        self.sponsor = QComboBox()
        for nation in view.campaign_identity().nations_on(phasing_side(view.turn_state)):
            self.sponsor.addItem(nation["name"])
        self.nrp_amount, self.nrp_source = QLineEdit(), QLineEdit()
        self.barge_loss = QComboBox()
        form.addRow("Ship", self.ship)
        form.addRow("Condition", self.state)
        form.addRow("Port work", self.action)
        form.addRow("Reviewed facility", self.facility)
        form.addRow(self.supplied)
        form.addRow("Confirmed dockyard owner", self.owner)
        form.addRow(self.fp)
        form.addRow("Sponsoring nation", self.sponsor)
        form.addRow("Naval repair points", self.nrp_amount)
        form.addRow("Receipt source and entry", self.nrp_source)
        form.addRow("Civilian barge loss", self.barge_loss)
        form.addRow("Rule or scenario evidence", self.ruling)
        form.addRow(self.status)
        self.apply_button = QPushButton("Record Work")
        self.apply_button.clicked.connect(self.apply)
        form.addRow(self.apply_button)
        self.ship.currentIndexChanged.connect(self.refresh)
        self.action.currentIndexChanged.connect(self.refresh_operation)
        self.sponsor.currentTextChanged.connect(self.refresh_operation)
        self.refresh()

    def refresh_operation(self):
        operation = self.action.currentData()
        emergency = operation == "emergency_dockyard"
        restoring = operation == "nrp_restore_barge"
        administering = operation in ("nrp_receipt", "nrp_activation", "nrp_restore_barge")
        if restoring:
            self.barge_loss.clear()
            sponsor = nationality_key(self.sponsor.currentText())
            for reference, loss in self.model.nrp_accounts()[2].items():
                if loss["nation"] == sponsor and loss["side"] == phasing_side(self.model.view.turn_state):
                    self.barge_loss.addItem(f"{loss['name']} · {format_fraction(loss['points'])} NRP", reference)
        for field, visible in ((self.owner, emergency), (self.fp, emergency), (self.sponsor, administering),
                               (self.nrp_amount, operation == "nrp_receipt"), (self.nrp_source, operation == "nrp_receipt"),
                               (self.facility, not administering or operation == "nrp_activation"),
                               (self.supplied, not administering), (self.barge_loss, restoring)):
            self.layout().setRowVisible(field, visible)
        self.apply_button.setEnabled(operation is not None and (not restoring or self.barge_loss.count() > 0))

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
            if work.get("paid_calendar"):
                done, needed = self.model.paid_repair_progress(unit)
                state += f" · {min(done, needed)} of {needed} paid repair turns"
            else:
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
        if self.model.view.movement_window()[2] == DOCKYARD_INITIAL:
            self.action.addItem("Record an NRP receipt", "nrp_receipt")
            self.action.addItem("Activate facility for this month · ½ NRP", "nrp_activation")
            if self.model.nrp_accounts()[2]:
                self.action.addItem("Restore civilian barge capacity", "nrp_restore_barge")
        self.state.setText(state if unit else "No supported ships at this port.")
        self.refresh_operation()

    def apply(self):
        operation = self.action.currentData()
        try:
            nrp = {"nrp_receipt": "receipt", "nrp_activation": "activate", "nrp_restore_barge": "restore_barge"}
            if operation in nrp:
                loss = self.barge_loss.currentData()
                self.model.record_nrp(nrp[operation], self.sponsor.currentText(),
                                      ruling=self.ruling.text(), facility=self.facility.currentText(),
                                      reference=self.nrp_source.text(), points=self.nrp_amount.text(),
                                      loss=tuple(loss) if loss else None)
                self.accept()
                return
            work = self.model.record(self.ship.currentData(), operation, facility=self.facility.currentText(),
                                     supplied=self.supplied.isChecked(), ruling=self.ruling.text(),
                                     major_owner=self.owner.currentText(), fp_confirmed=self.fp.isChecked())
        except ValueError as error:
            self.status.setText(str(error))
            return
        if work and work.get("paid_calendar"):
            message = f"Dockyard work requires {work['ready'] - work['start'][0]} paid repair turns."
        elif work and work["kind"] in GAME_TURN_SERVICE:
            message = f"Dockyard work recorded through game turn {work['ready']}."
        elif work:
            message = "Port work recorded. The ship must spend a full naval segment in port."
        else:
            message = "Naval port work completed."
        self.model.view.window().statusBar().showMessage(message)
        self.accept()
