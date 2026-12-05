"""Review and hand off an Initial Phase substep with its rule evidence."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton)

from game.air_readiness_dialog import AirReadinessDialog
from game.air_replacements_dialog import AirReplacementsDialog
from game.airbase_operations_dialog import AirbaseOperationsDialog
from game.initial_phase import (NavalAirAssignments, initial_airbases, initial_pending, naval_air_role)
from game.logistics_dialog import LogisticsDialog
from game.naval_intelligence_dialog import NavalIntelligenceDialog
from game.naval_port_service_dialog import NavalPortServiceDialog
from game.replacements_dialog import GroundReplacementsDialog
from game.stack_reveal_dialog import StackRevealDialog
from game.soviet_recovery_dialog import SovietRecoveryDialog
from game.supply_review import SupplyReviewDialog
from game.window_style import rule_dialog_layout
from rules.initial_phase import INITIAL_ADMIN, INITIAL_AIR, INITIAL_SUPPLY, INITIAL_TASKS, SPOTTING_BANDS
from rules.turn_sequence import current_substep, phasing_side


class NavalAirAssignmentsDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.model = NavalAirAssignments(view)
        self.setWindowTitle("Naval Cooperation Assignments")
        layout = rule_dialog_layout(self, "Naval Cooperation assignments")
        form = QFormLayout()
        self.aircraft, self.role, self.range_band, self.ship = (QComboBox() for _ in range(4))
        self.ruling = QLineEdit()
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self._populate_aircraft()
        for label, role in (("Naval Cooperation", "cooperation"), ("Naval Area Spotting", "area_spotting"),
                            ("Carrier Combat Air Patrol", "cap"), ("Ship-borne Gunnery Spotting", "gunnery_spotting"),
                            ("Escort carrier convoy protection", "convoy_protection"),
                            ("Release voluntary assignment", "ordinary")):
            self.role.addItem(label, role)
        self.range_band.addItems(SPOTTING_BANDS)
        self.ship.addItem("Select a ship", None)
        for uid, (side, ship, zone, _) in self.model.ships(include_port=True).items():
            zone = zone or "In port"
            self.ship.addItem(f"{side.title()} · {ship['name']} · {zone}", uid)
        for label, field in (("Aircraft", self.aircraft), ("Commitment", self.role), ("Spotting range", self.range_band),
                             ("Ship", self.ship), ("Reviewed assignment evidence", self.ruling)):
            form.addRow(label, field)
        layout.addLayout(form)
        layout.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.record = buttons.addButton("Record Assignment", QDialogButtonBox.ButtonRole.ActionRole)
        self.record.clicked.connect(self.apply)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.role.currentIndexChanged.connect(self.show_fields)
        self.aircraft.currentIndexChanged.connect(self.show_fields)
        self.show_fields()

    def _populate_aircraft(self):
        view = self.model.view
        selected = self.aircraft.currentData()
        self.aircraft.clear()
        definitions = view.load_unit_definitions_lookup()
        for uid, unit in view.units.items():
            definition = definitions.get(unit["type_id"], {})
            side = view.campaign_unit_side(definition)
            if ((unit["hex_key"] is not None or unit.get("naval_air_home")) and side in ("axis", "allied")
                    and definition.get("counter_category") == "Air unit" and definition.get("review_status") == "Verified"):
                role = naval_air_role(view, unit, definition, view.effective_unit_face(unit)).replace("_", " ")
                self.aircraft.addItem(f"{side.title()} · {unit['name']} · {role}", uid)
        if selected is not None:
            self.aircraft.setCurrentIndex(self.aircraft.findData(selected))

    def show_fields(self):
        role = self.role.currentData()
        self.range_band.setEnabled(role == "area_spotting")
        self.ship.setEnabled(role in ("cap", "gunnery_spotting", "convoy_protection"))
        if role in ("cap", "convoy_protection"):
            ship = self.model.view.units.get(self.aircraft.currentData(), {}).get("naval_air_home")
            self.ship.setCurrentIndex(max(0, self.ship.findData(ship)))
        self.record.setEnabled(self.aircraft.count() > 0)

    def apply(self):
        role = self.role.currentData()
        try:
            row = self.model.record(self.aircraft.currentData(), role, ruling=self.ruling.text(),
                                    range_band=self.range_band.currentText() if role == "area_spotting" else None,
                                    carrier=self.ship.currentData() if role in ("cap", "gunnery_spotting", "convoy_protection") else None)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self._populate_aircraft()
        if role == "convoy_protection":
            self.status.setText("Convoy protection recorded for this Game Turn.")
        else:
            self.status.setText(f"Assignment recorded for this Player Turn{(' in sea zone ' + row['zone']) if row['zone'] else ''}.")


class InitialPhaseDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        substep = current_substep(view.turn_state)
        self.phase = substep["substep_id"]
        self.setWindowTitle("Initial Phase Review")
        layout = rule_dialog_layout(self, "Initial Phase review")
        source = QLabel(f"{phasing_side(view.turn_state).title()} phasing · R16a {substep['rule']} · printed p34 / PDF p36")
        layout.addWidget(source)
        form = QFormLayout()
        self.tasks = {}
        for key, title in INITIAL_TASKS[self.phase]:
            choice, evidence = QComboBox(), QLineEdit()
            choice.addItem("Review required", None)
            choice.addItem("Completed", "completed")
            choice.addItem("Nothing due", "none_due")
            choice.setAccessibleName(title)
            evidence.setPlaceholderText("Record the outcome or any player ruling")
            evidence.setAccessibleName(f"Evidence for {title}")
            row = QHBoxLayout()
            row.addWidget(choice)
            row.addWidget(evidence, 1)
            form.addRow(title, row)
            self.tasks[key] = choice, evidence
            choice.currentIndexChanged.connect(self.refresh)
            evidence.textChanged.connect(self.refresh)
        layout.addLayout(form)
        if self.phase == INITIAL_SUPPLY:
            tools = (("Ground Supply", SupplyReviewDialog), ("LP and GSP Spending", LogisticsDialog),
                     ("Convert ARPs to Infantry SRPs", AirReplacementsDialog))
        elif self.phase == INITIAL_ADMIN:
            tools = (("Ground Replacements", GroundReplacementsDialog), ("Airbase Repairs", AirbaseOperationsDialog),
                     ("Naval Repairs", NavalPortServiceDialog), ("Ground NIM", StackRevealDialog),
                     ("Naval NIM", NavalIntelligenceDialog), ("Offensive Supply", LogisticsDialog),
                     ("Convert ARPs to Infantry SRPs", AirReplacementsDialog))
            if phasing_side(view.turn_state) == "allied":
                tools = (("Soviet Production and Recovery", SovietRecoveryDialog), *tools)
        else:
            tools = (("Air Replacements and Allowances", AirReplacementsDialog),
                     ("Naval Cooperation Assignments", NavalAirAssignmentsDialog))
            self.bases = QComboBox()
            for site, side in initial_airbases(view):
                self.bases.addItem(f"{side.title()} · {view.mapped_hex_reference(site)}", (site, side))
            basing = QHBoxLayout()
            basing.addWidget(self.bases, 1)
            readiness = QPushButton("Review Airbase Readiness")
            readiness.setEnabled(bool(self.bases.count()))
            readiness.clicked.connect(self.review_base)
            basing.addWidget(readiness)
            layout.addLayout(basing)
        for name, dialog in tools:
            button = QPushButton(name)
            if dialog in (AirbaseOperationsDialog, NavalPortServiceDialog):
                button.setEnabled(view.selected_hex_key in view.hexes)
            button.clicked.connect(lambda _checked=False, dialog=dialog: self.open_tool(dialog))
            layout.addWidget(button)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.advance = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.advance.setText("Record Review and Advance")
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.refresh()

    def open_tool(self, dialog):
        dialog(self.view, self).exec()
        self.refresh()

    def review_base(self):
        site, side = self.bases.currentData()
        AirReadinessDialog(self.view, self, site=site, side=side).exec()
        self.refresh()

    def refresh(self, *_):
        pending = initial_pending(self.view, self.phase)
        self.status.setText("Review required for " + ", ".join(pending[:5])
                            + (f" and {len(pending) - 5} more." if len(pending) > 5 else ".") if pending else "")
        self.advance.setEnabled(not pending and all(choice.currentData() and (
            choice.currentData() != "completed" or evidence.text().strip()) for choice, evidence in self.tasks.values()))

    def apply(self):
        rows = [{"task": key, "finding": choice.currentData(), "evidence": evidence.text().strip()}
                for key, (choice, evidence) in self.tasks.items()]
        try:
            self.view.advance_turn_phase(initial_review=rows)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
