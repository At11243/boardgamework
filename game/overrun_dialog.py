"""Rule 7.E overrun review and recorded dice inputs."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from game.ground_movement import MotorBreakdown
from game.overrun import GroundOverrun, overrun_strength_input
from game.soviet_opening import guided_invasion_turn
from game.window_style import rule_dialog_layout
from rules.antiaircraft import organic_ground_strength
from rules.foundations import format_fraction
from rules.overrun import OPENING_SHOCK_WINDOWS
from rules.turn_sequence import phasing_side


class GroundOverrunDialog(QDialog):
    def __init__(self, view, opportunities, parent=None):
        super().__init__(parent)
        self.view, self.opportunities = view, opportunities
        self.definitions = view.load_unit_definitions_lookup()
        self.plan = None
        self.crossing_checks = {}
        self.setWindowTitle("Ground Overrun")
        self.resize(700, 690)
        layout = rule_dialog_layout(self, "Ground overrun")
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        layout.addLayout(form)
        self.target = QComboBox()
        self.target.setAccessibleName("Defending hex")
        for key in opportunities:
            self.target.addItem(view.mapped_hex_reference(key), key)
        form.addRow("Defending hex", self.target)
        self.defence = QLineEdit()
        form.addRow("Adjusted counter defence strength", self.defence)
        self.organic_defence = QLabel()
        form.addRow("Organic AA ground defence", self.organic_defence)
        self.settlement = QComboBox()
        for label, value in (("Use verified map", None), ("No city or town", "None"), ("Town", "Town"),
                             ("Large Town", "Large Town"), ("City", "Small City")):
            self.settlement.addItem(label, value)
        form.addRow("Settlement", self.settlement)
        self.fort = QComboBox()
        for label, value in (("Pending review", None), ("No fortification", 0),
                             ("Level 1 or unimproved equivalent", 1), ("Level 2 or equivalent", 2),
                             ("Level 3/4 or improved equivalent", 3)):
            self.fort.addItem(label, value)
        form.addRow("Hex fortification", self.fort)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setMinimumHeight(120)
        section = QGroupBox("Participating counters and adjusted attack strength")
        box = QVBoxLayout(section)
        box.addWidget(self.scroll)
        hint = QLabel("Confirm Rule 10 factors, including CEV and national modifiers. Rule 7.E terrain and fortification adjustments are applied after these inputs.")
        hint.setWordWrap(True)
        box.addWidget(hint)
        layout.addWidget(section, 1)
        options = QVBoxLayout()
        self.line_usable = QCheckBox("Verified transport line is usable")
        self.road = QCheckBox("Use twice the road entry cost")
        self.hq = QCheckBox("Participating Offensive Supply HQ covers the other counters")
        self.blockade = QCheckBox("The 1:1–3:1 overrun qualifies to relieve a blockade")
        self.river = QCheckBox("Participating Special Forces scored S for the Major River crossing")
        self.retreat_first = QCheckBox("Defending player elects retreat before combat for the whole stack")
        self.retreat_first.setToolTip("Confirm every defending counter has the ability and has passed any required national or unit-specific check.")
        invasion = guided_invasion_turn(view)
        self.opening_shock = QCheckBox("Use a July Axis shock overrun · 3 ASE required" if invasion in (2, 3)
                                      else "Use an Axis opening shock stack · 2 ASE required")
        self.opening_shock.setVisible(invasion is not None and phasing_side(view.turn_state) == "axis"
                                      and view.movement_window()[2] in OPENING_SHOCK_WINDOWS)
        self.reviewed = QCheckBox("I confirmed the strength inputs and relevant national, airborne and retreat rulings")
        for field in (self.line_usable, self.road, self.hq, self.blockade, self.river,
                      self.retreat_first, self.opening_shock, self.reviewed):
            options.addWidget(field)
        layout.addLayout(options)
        dice = QFormLayout()
        self.river_drm = QSpinBox()
        self.river_drm.setRange(-20, 20)
        self.river_roll = QPushButton("Roll Major River Check")
        self.river_roll.clicked.connect(self.roll_river_check)
        river = QHBoxLayout()
        river.addWidget(self.river_drm)
        river.addWidget(self.river_roll)
        dice.addRow("Success Table DRM", river)
        self.faces = QLineEdit()
        self.faces.setMaxLength(2)
        self.faces.setPlaceholderText("Empty for automatic roll")
        dice.addRow("Manual die faces (two digits)", self.faces)
        layout.addLayout(dice)
        self.finding = QLabel()
        self.finding.setWordWrap(True)
        self.finding.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.finding)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.preview = buttons.addButton("Preview Overrun", QDialogButtonBox.ButtonRole.ActionRole)
        self.stage = buttons.addButton("Stage Overrun", QDialogButtonBox.ButtonRole.AcceptRole)
        self.preview.clicked.connect(self.preview_overrun)
        self.stage.clicked.connect(self.stage_overrun)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.target.currentIndexChanged.connect(self.load_target)
        self.load_target()

    def load_target(self, *_):
        target = self.target.currentData()
        from game.overrun import reviewed_overrun_fort

        recorded = reviewed_overrun_fort(self.view, target, self.definitions)
        self.fort.setCurrentIndex(self.fort.findData(min(recorded, 3)) if recorded else 0)
        body = QWidget()
        form = QFormLayout(body)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.attackers = {}
        self.airborne = {}
        for uid in self.opportunities[target]:
            unit = self.view.units[uid]
            choice = QCheckBox(unit["name"])
            choice.setChecked(uid == self.view.selected_unit_id or len(self.opportunities[target]) == 1)
            strength = QLineEdit()
            strength.setAccessibleName(f"Adjusted attack strength for {unit['name']}")
            try:
                value = overrun_strength_input(self.view, unit, self.definitions[unit["type_id"]], attacking=True)
            except ValueError:
                value = None
            if value is not None:
                strength.setText(format_fraction(value))
            restriction = QCheckBox("Airborne: stop afterward")
            restriction.setAccessibleName(f"Airborne movement stop for {unit['name']}")
            row = QHBoxLayout()
            row.addWidget(strength)
            row.addWidget(restriction)
            form.addRow(choice, row)
            self.attackers[uid] = (choice, strength)
            self.airborne[uid] = restriction
        self.scroll.setWidget(body)
        values = []
        for unit in self.view.units.values():
            definition = self.definitions.get(unit["type_id"], {})
            if unit["hex_key"] == target and definition.get("counter_category") == "Ground unit":
                try:
                    values.append(overrun_strength_input(self.view, unit, definition, attacking=False))
                except ValueError:
                    values.append(None)
        organic = organic_ground_strength(self.view.combat_organic_defence(target, definitions=self.definitions))
        self.organic_defence.setText(f"+{format_fraction(organic)} applied automatically" if organic else "None recorded")
        self.retreat_first.setEnabled(not organic)
        if organic:
            self.retreat_first.setChecked(False)
        self.defence.setText(format_fraction(sum(values)) if (values or organic) and None not in values else "")
        self.finding.clear()

    def build_plan(self, *, provisional_river=False):
        selected = {uid: strength.text() for uid, (choice, strength) in self.attackers.items() if choice.isChecked()}
        key = self.target.currentData(), tuple(selected)
        check = self.crossing_checks.get(key)
        success = self.river.isChecked() if check is None else check["roll"]["value"] + check["modifier"] > 6
        plan = GroundOverrun(
            self.view, self.target.currentData(), list(selected), attack_values=selected, defence=self.defence.text(),
            settlement=self.settlement.currentData(), fort=self.fort.currentData(),
            use_road=self.road.isChecked(), line_usable=self.line_usable.isChecked(),
            river_success=success or provisional_river, blockade=self.blockade.isChecked(), hq_supply=self.hq.isChecked(),
            exceptions_reviewed=self.reviewed.isChecked(),
            airborne_stop=[uid for uid in selected if self.airborne[uid].isChecked()],
            retreat_first=self.retreat_first.isChecked(),
            opening_shock=self.opening_shock.isChecked() and guided_invasion_turn(self.view) == 1,
            july_shock=self.opening_shock.isChecked() and guided_invasion_turn(self.view) in (2, 3),
        )
        if check and plan.river_required:
            plan.review["river_check"] = check
        return plan, key

    def roll_river_check(self):
        try:
            plan, key = self.build_plan(provisional_river=True)
            if not plan.river_required:
                raise ValueError("The selected crossing does not require a Major River Success Table roll.")
            if key in self.crossing_checks:
                raise ValueError("A Major River roll is already staged for this target and force.")
        except (ValueError, ZeroDivisionError) as error:
            self.finding.setText(str(error))
            return
        roll = self.view.dice_service.roll("1D10", purpose="Major River overrun Success Table")
        drm = self.river_drm.value()
        self.crossing_checks[key] = {"roll": roll, "modifier": drm}
        value = roll["value"] + drm
        label = "S (crossing allowed)" if value > 6 else "S* (overrun blocked)" if value >= 4 else "F (overrun blocked)"
        self.finding.setText(f"Major River check: {roll['value']} {drm:+d} = {value}, {label}.")

    def preview_overrun(self):
        self.plan = None
        try:
            plan, _ = self.build_plan()
        except (ValueError, ZeroDivisionError) as error:
            self.finding.setText(str(error))
            return
        self.plan = plan
        costs = "; ".join(
            f"{self.view.units[uid]['name']}: {format_fraction(cost['entry'])} entry + "
            f"{cost['surcharge']} overrun = {format_fraction(cost['total'])} MP"
            for uid, cost in plan.costs.items()
        )
        fate = ", movement ends" if plan.ends_movement else ""
        if plan.opening_shock:
            fate += ", opening shock · no attacker losses"
        elif plan.loss_odds != plan.odds:
            fate += " · Axis losses at 10:1"
            if plan.defenders_hold:
                fate += " · defending force of 2 SP or less holds"
        if plan.attack_id:
            costs = "Combat advance, half Pursuit allowance for survivors"
        dice = f"{plan.roll_type} roll" if plan.roll_type else "no attacker loss roll"
        self.finding.setText(f"{format_fraction(plan.odds)}:1 · {costs} · {dice}{fate}")

    def stage_overrun(self):
        self.preview_overrun()
        if self.plan is None:
            return
        digits = self.faces.text().strip()
        if digits and (not self.plan.roll_type or len(digits) != 2 or any(c not in "0123456789" for c in digits)):
            self.finding.setText("Enter two die digits for a required roll, or leave the field empty.")
            return
        breakdown = MotorBreakdown(self.view)
        try:
            for uid in self.plan.attackers:
                if not breakdown.confirm(self.view.units[uid]):
                    return
        except ValueError as error:
            self.finding.setText(str(error))
            return
        self.preview_overrun()
        if self.plan is None:
            return
        self.roll = (self.view.dice_service.roll(self.plan.roll_type, manual_faces=list(map(int, digits)) if digits else None,
                                                purpose="Ground overrun") if self.plan.roll_type else None)
        self.accept()
