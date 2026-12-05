"""Guided Turn Sequence dock widget, Weather Roll UI, and Optional Rules dialog."""
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from fractions import Fraction
from functools import partial
from game.close_air_support_dialog import CloseAirSupportDialog
from game.carpet_bombing import carpet_review_due
from game.combat_orders_dialog import CarpetReviewDialog, CombatOrdersDialog
from game.combat_sequence import orders as combat_orders, require_attack_resolution
from game.movement_orders_dialog import MovementOrdersDialog
from game.turn_handoff import AirRecovery, handoff
from game.turn_handoff_dialog import AirRecoveryDialog, EndTurnDialog
from game.movement_sequence import orders as movement_orders
from game.airborne import airborne_surprise_options, amphibious_surprise_options, resolve_airborne_surprise
from game.tactical_surprise import ground_surprise_plan, recorded_tactical_surprise, resolve_ground_surprise
from game.ground_reconnaissance import recce_combat, resolve_recce
from game.airborne_dialog import AirborneDialog
from rules.airborne import AIRBORNE_PLANNING, CRASH_WINDOWS
from typing import Callable
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from rules.foundations import (OPTIONAL_RULES_REGISTRY, format_fraction, optional_rule_blocker,
                               optional_rule_notices, to_fraction)
from rules.combat_modifiers import GroundCombatFactors
from game.dice_dialog import show_dice_reveal
from rules.dice import roll_dice
from rules.combat_odds import (
    DECISIVE_GROUND_RESULTS, GROUND_COMBAT_LOSS_RESULTS, GROUND_CRT_COLUMNS,
    concentric_attack_modifier,
    ground_combat_losses,
    ground_combat_odds,
    ground_combat_row,
    ground_combat_result,
    ice_adjusted_loss_requirement,
    validate_combat_loss_selection,
)
from game.turn_progress import acting_label, record_reminder, reminder_rows
from rules.turn_sequence import (
    GROUND_SUPPLY_STATES,
    PLAYER_TURN_SUBSTEPS,
    StackingReviewRequired,
    can_choose_fog,
    current_substep,
    initiative_required,
    initiative_rule,
    non_phasing_side,
    phasing_side,
    pending_ground_attacks,
    turn_label,
)
from game.soviet_politics import politics_history, recorded_combat_withdrawal
from game.stavka_combat import StavkaCombat
from rules.soviet_politics import active_order_227, active_order_270
from rules.weather import AMPHIBIOUS_LANDING_CONDITIONS, TEMPERATURE_LABELS, WEATHER_LABELS
from game.supply_review import SupplyReviewDialog
from game.combat_retreat import CombatRetreatPlan
from game.overrun_dialog import GroundOverrunDialog
from game.logistics_dialog import LogisticsDialog
from game.initial_phase_dialog import InitialPhaseDialog
from game.initial_phase import naval_air_status
from rules.initial_phase import INITIAL_TASKS
from game.replacements_dialog import GroundReplacementsDialog
from game.field_fortifications import FieldWorks
from game.field_fortification_dialog import FieldFortificationDialog
from game.window_style import rule_dialog_layout
from rules.overrun import OVERRUN_WINDOWS
from rules.field_fortifications import FIELD_PHASE, field_contribution


class OptionalRulesDialog(QDialog):
    """Configure campaign rules profile and optional rules (F01, F06)."""

    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.profile = deepcopy(view.turn_state["rules_profile"])
        self.setWindowTitle("Campaign Rules Profile & Optional Rules")
        self.resize(620, 540)

        layout = QVBoxLayout(self)
        header = QLabel(
            f"Governing Rulebook: TSWW v{self.profile['governing_edition']} | "
            f"Charts: v{self.profile['charts_edition']}\n"
            "Combat Declaration Policy: Declare all attacks before resolving any (SRC-02).\n"
            "Fraction Policy: Retain exact fractions unless a mechanic specifies otherwise (Rule 2.A)."
        )
        header.setWordWrap(True)
        layout.addWidget(header)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        body = QWidget(scroll)
        form = QFormLayout(body)
        scroll.setWidget(body)
        layout.addWidget(scroll)
        self.controls = {}
        self.option_status = {}

        for key, spec in OPTIONAL_RULES_REGISTRY.items():
            current_val = self.profile["options"].get(key, spec["default"])
            row = QWidget(body)
            controls = QHBoxLayout(row)
            controls.setContentsMargins(0, 0, 0, 0)
            if "modes" in spec:
                combo = QComboBox()
                for mode in spec["modes"]:
                    combo.addItem(mode.replace("_", " ").title(), mode)
                combo.setCurrentIndex(spec["modes"].index(current_val))
                self.controls[key] = ("modes", combo)
                combo.currentIndexChanged.connect(self.refresh_availability)
                controls.addWidget(combo)
            else:
                checkbox = QCheckBox()
                checkbox.setChecked(bool(current_val))
                checkbox.setAccessibleName(spec["name"])
                self.controls[key] = ("bool", checkbox)
                checkbox.toggled.connect(self.refresh_availability)
                controls.addWidget(checkbox)
            status = QLabel()
            self.option_status[key] = status
            controls.addWidget(status)
            controls.addStretch()
            form.addRow(f"{spec['name']} ({spec['source']['rule']})", row)

        self.option_notice = QLabel()
        self.option_notice.setWordWrap(True)
        self.option_notice.setTextFormat(Qt.TextFormat.PlainText)
        form.addRow(self.option_notice)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.save_profile)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.refresh_availability()

    def option_choices(self):
        return {key: widget.currentData() if kind == "modes" else widget.isChecked()
                for key, (kind, widget) in self.controls.items()}

    def refresh_availability(self, *_):
        options = {**self.profile["options"], **self.option_choices()}
        for key, spec in OPTIONAL_RULES_REGISTRY.items():
            _, widget = self.controls[key]
            status = self.option_status[key]
            chosen = options[key] != spec["default"]
            blocked = optional_rule_blocker(options, key)
            locked = key == "fog_of_war" and not can_choose_fog(self.view.turn_state)
            src = spec["source"]
            citation = f"{src['document']} {src['rule']} · printed p{src['printed_page']} / PDF p{src['pdf_page']}"
            if locked:
                label, reason = "Opening choice locked", "Choose the Fog of War level at the start of play."
            elif blocked:
                label, reason = ("Saved, inactive" if chosen else "Unavailable"), blocked
            else:
                label, reason = ("Partial support" if spec.get("support") == "partial" else "Available"), spec["coverage"]
            status.setText(label)
            status.setToolTip(f"{citation}\n{reason}")
            widget.setToolTip(status.toolTip())
            widget.setEnabled(not locked and (not blocked or chosen))
        notices = optional_rule_notices(options)
        self.option_notice.setText("\n".join(notices))
        self.option_notice.setVisible(bool(notices))

    def save_profile(self):
        updates = {key: value for key, value in self.option_choices().items() if value != self.profile["options"].get(key)}
        try:
            self.view.set_optional_rules(updates)
        except ValueError as error:
            QMessageBox.warning(self, "Invalid Rules Profile", str(error))
            return
        self.accept()


class ManualWeatherDiceDialog(QDialog):
    """Enter physical 2D10 dice for Rule 3.A.4 (tens=Temperature, ones=Weather)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Enter Turn Weather Dice (Rule 3.A.4)")
        layout = QVBoxLayout(self)
        note = QLabel("Enter physical 2D10 digits (0 means 10):")
        note.setWordWrap(True)
        layout.addWidget(note)

        form = QFormLayout()
        layout.addLayout(form)
        self.temp_die = QSpinBox()
        self.temp_die.setRange(0, 9)
        self.weather_die = QSpinBox()
        self.weather_die.setRange(0, 9)
        form.addRow("Tens die — Temperature (0 = 10)", self.temp_die)
        form.addRow("Ones die — Weather (0 = 10)", self.weather_die)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def faces(self):
        return [self.temp_die.value(), self.weather_die.value()]


class InitiativeReviewDialog(QDialog):
    def __init__(self, rule, side, evidence, parent=None):
        super().__init__(parent)
        self.rule = rule
        self.evidence = evidence
        self.setWindowTitle("Review Initiative")
        layout = rule_dialog_layout(self, "Initiative location review")
        intro = QLabel(f"Rule {rule} · {side.title()} ownership · R16a printed p8 / PDF p10")
        layout.addWidget(intro)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        form = QFormLayout(body)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.findings = []
        for item in evidence:
            row = QVBoxLayout()
            choice = QComboBox()
            choice.setAccessibleName(item["location"])
            for label, value in (("Pending evidence", "pending"), (f"Owned by {side.title()}", "owned"),
                                 (f"Not owned by {side.title()}", "not_owned"),
                                 ("Outside this scenario", "outside")):
                choice.addItem(label, value)
            choice.setCurrentIndex(choice.findData(item["status"]))
            choice.currentIndexChanged.connect(self.refresh)
            row.addWidget(choice)
            detail = QLabel(item["detail"])
            detail.setWordWrap(True)
            row.addWidget(detail)
            form.addRow(item["location"], row)
            self.findings.append(choice)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.manual_roll = QSpinBox()
        self.manual_roll.setRange(0, 100)
        self.manual_roll.setSpecialValueText("Roll automatically")
        roll_form = QFormLayout()
        roll_form.addRow("Percentile result (1–100)", self.manual_roll)
        layout.addLayout(roll_form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.confirm = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.confirm.setProperty("primary", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.resize(590, 550)
        self.refresh()

    def confirmed_evidence(self):
        evidence = []
        for item, choice in zip(self.evidence, self.findings):
            status = choice.currentData()
            detail = item["detail"]
            if status != item["status"]:
                detail = f"Player ruling: {choice.currentText()}. Map evidence: {detail}"
            evidence.append({**item, "status": status, "detail": detail})
        return evidence

    def refresh(self, *_):
        required = initiative_required(self.rule, self.confirmed_evidence())
        self.manual_roll.setEnabled(required is True)
        self.confirm.setEnabled(required is not None)
        self.confirm.setText("Confirm and Roll" if required else "Confirm No Roll")
        if required is None:
            self.summary.setText("Pending. Confirm scope and ownership for the remaining locations.")
        elif required:
            self.summary.setText("At least one applicable location is confirmed as unowned by the current first side. "
                                 "A result of 46–100 reverses the order.")
        else:
            self.summary.setText("All applicable locations are owned. Keep the current turn order.")

    def manual_faces(self):
        value = self.manual_roll.value()
        return list(divmod(value % 100, 10)) if self.manual_roll.isEnabled() and value else None


class StackingReviewDialog(QDialog):
    def __init__(self, findings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Review Phase-End Stacking")
        self.resize(610, 390)
        layout = rule_dialog_layout(self, "Phase-end stacking review")
        prompt = QLabel("Check each stack you have confirmed is within its limit under Rule 5.A.7–8. "
                        "Cancel to correct a stack or verify missing evidence on the map.")
        prompt.setWordWrap(True)
        layout.addWidget(prompt)
        self.stacks = QListWidget()
        self.stacks.setAccessibleName("Stacks requiring player confirmation")
        self.stacks.setWordWrap(True)
        self.stacks.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.stacks.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for finding in findings:
            item = QListWidgetItem(f"{finding['reference']}\n{finding['explanation']}")
            item.setCheckState(Qt.CheckState.Unchecked)
            self.stacks.addItem(item)
        layout.addWidget(self.stacks)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.confirm = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.confirm.setText("Confirm Stacks and Advance")
        self.confirm.setProperty("primary", True)
        self.confirm.setEnabled(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.stacks.itemChanged.connect(self.refresh_confirmation)
        layout.addWidget(buttons)

    def refresh_confirmation(self, *_):
        self.confirm.setEnabled(all(self.stacks.item(i).checkState() == Qt.CheckState.Checked
                                    for i in range(self.stacks.count())))


@dataclass(frozen=True)
class DeclaredCombatTarget:
    label: str
    hexsides: set[int] | None
    supply_statuses: tuple[str | None, ...]
    factors: GroundCombatFactors | None = None
    previously_retreated: Fraction | None = Fraction(0)
    defending_points: Fraction | None = None
    full_supply_factors: GroundCombatFactors | None = None
    attack_id: str | None = None
    retreat_warning: Callable[[Fraction], str] | None = None
    field_level: int = 0
    combined_factors: Callable[..., GroundCombatFactors] | None = None
    recompute_factors: Callable[..., GroundCombatFactors] | None = None
    contingent_names: dict | None = None


class GroundCombatOddsDialog(QDialog):
    """Preview the chart cell and proportional losses from player inputs."""

    def __init__(self, parent=None, *, declared_targets=()):
        super().__init__(parent)
        self.setWindowTitle("Ground Combat Chart Preview")
        self.resize(880, 580)
        layout = rule_dialog_layout(self, "Ground combat chart preview")
        panels = QHBoxLayout()
        layout.addLayout(panels, 1)
        chart = QGroupBox("Attack inputs")
        chart_layout = QVBoxLayout(chart)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.attack = QLineEdit()
        self.defence = QLineEdit()
        self.assume_supply = QCheckBox("Assume full supply where unrecorded")
        self.assume_supply.setToolTip("Preview only. Recorded statuses still apply.")
        self.round_down = QCheckBox("Round down the odds")
        self.round_down.setToolTip("General Supply rounding, R16a 15.J.2.c, printed p120 / PDF p122.")
        self.percentile = QLineEdit()
        self.die_face = QLineEdit()
        self.crt_column = None
        self.crt_row = None
        self.crt_drm = None
        self.calculated_result = None
        self.retreat_warnings = {}
        self.fortification_rulings = {}
        self.factor_rulings = {}
        self.factor_cache = {}
        self.modifier = QLineEdit()
        self.modifier_label = QLabel("Total die roll modifier")
        self.target_choice = QComboBox()
        self.target_choice.addItem("Enter all modifiers manually")
        for target in declared_targets:
            self.target_choice.addItem(target.label, target)
        self.target_note = QLabel()
        self.target_note.setWordWrap(True)
        self.factor_details = QPushButton("View Combat Factors")
        self.load_factors = QPushButton("Use Strength Subtotals")
        self.review_fortification = QPushButton("Review Combined Fortifications")
        self.review_factors = QPushButton("Review Combat Rulings")
        self.review_factors.clicked.connect(self.review_factor_inputs)
        self.review_fortification.clicked.connect(self.review_combination)
        self.factor_details.clicked.connect(self.show_factors)
        self.load_factors.clicked.connect(self.copy_factors)
        self.attack.setPlaceholderText("After modifiers, e.g. 34")
        self.defence.setPlaceholderText("After modifiers, e.g. 9")
        self.modifier.setPlaceholderText("0")
        if declared_targets:
            target_form = QFormLayout()
            target_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            target_form.addRow("Declared target", self.target_choice)
            chart_layout.addLayout(target_form)
            chart_layout.addWidget(self.target_note)
            factor_buttons = QHBoxLayout()
            factor_buttons.addWidget(self.factor_details)
            factor_buttons.addWidget(self.load_factors)
            factor_buttons.addWidget(self.review_fortification)
            chart_layout.addLayout(factor_buttons)
            chart_layout.addWidget(self.review_factors)
        else:
            for button in (self.factor_details, self.load_factors, self.review_fortification, self.review_factors):
                button.hide()
                button.setParent(self)
        chart_layout.addLayout(form)
        form.addRow("Adjusted attack strength", self.attack)
        form.addRow("Adjusted defence strength", self.defence)
        if declared_targets:
            form.addRow(self.assume_supply)
        form.addRow("Supply odds", self.round_down)
        self.percentile_roll = self.add_roll_input(form, "Percentile roll (1–100, if needed)", self.percentile, "percentile")
        self.add_roll_input(form, "CRT die face (0–9)", self.die_face, "1D10")
        form.addRow(self.modifier_label, self.modifier)
        chart_layout.addStretch()
        panels.addWidget(chart, 1)
        results = QVBoxLayout()
        panels.addLayout(results, 1)
        resolution = QGroupBox("Chart lookup")
        resolution_layout = QVBoxLayout(resolution)
        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        self.result.setProperty("ruleResult", True)
        self.row_result = QLabel()
        self.row_result.setWordWrap(True)
        self.row_result.setTextFormat(Qt.TextFormat.PlainText)
        self.row_result.setProperty("ruleResult", True)
        resolution_layout.addWidget(self.result)
        self.manual_column = QComboBox()
        self.manual_column.setAccessibleName("Player ruling for CRT column")
        self.manual_column.hide()
        self.manual_column.currentIndexChanged.connect(self.refresh_manual_column)
        resolution_layout.addWidget(self.manual_column)
        resolution_layout.addWidget(self.row_result)
        citation = QLabel(
            "General Charts v1.6, p3. Under the written rounding rule (R16a 10.B.3, printed p73 / PDF p75), "
            "34 / 9 rounds to 3.78. The example prints 3.77."
        )
        citation.setWordWrap(True)
        resolution_layout.addWidget(citation)
        results.addWidget(resolution)

        losses = QGroupBox("Losses and retreat")
        loss_layout = QVBoxLayout(losses)
        loss_form = QFormLayout()
        loss_layout.addLayout(loss_form)
        loss_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.defending_points = QLineEdit()
        self.retreated_points = QLineEdit()
        self.retreated_points.setPlaceholderText("0")
        self.retreated_points.setToolTip("Include only SP that retreated into this hex earlier in this combat phase.")
        self.loss_code = QComboBox()
        self.loss_code.addItem("Select chart result", None)
        for result in GROUND_COMBAT_LOSS_RESULTS:
            self.loss_code.addItem(result, (result, False))
        self.defender_holds = QCheckBox("Defender holds the hex")
        self.defender_holds.setToolTip("Leave unchecked to preview the retreat option. Holding increases the defender's losses.")
        self.defender_holds.toggled.connect(self.refresh_losses)
        self.loss_result = QLabel()
        self.loss_result.setWordWrap(True)
        self.loss_result.setTextFormat(Qt.TextFormat.PlainText)
        self.loss_result.setProperty("ruleResult", True)
        loss_form.addRow("Result printed in CRT cell", self.loss_code)
        loss_form.addRow(self.defender_holds)
        loss_form.addRow("Total defending ground SP", self.defending_points)
        loss_form.addRow("Of that, SP retreated here", self.retreated_points)
        loss_layout.addWidget(self.loss_result)
        results.addWidget(losses)
        results.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.apply_result = buttons.addButton("Resolve Result", QDialogButtonBox.ButtonRole.AcceptRole)
        self.apply_result.setProperty("primary", True)
        self.apply_result.clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        for entry in (self.attack, self.defence, self.percentile):
            entry.textChanged.connect(self.refresh_odds)
        self.round_down.toggled.connect(self.refresh_odds)
        for entry in (self.die_face, self.modifier):
            entry.textChanged.connect(self.refresh_row)
        self.target_choice.currentIndexChanged.connect(self.refresh_target)
        self.assume_supply.toggled.connect(self.refresh_target)
        self.defending_points.textChanged.connect(self.refresh_losses)
        self.retreated_points.textChanged.connect(self.refresh_losses)
        self.loss_code.currentIndexChanged.connect(self.refresh_losses)
        if self.target_choice.count() == 2:
            self.target_choice.setCurrentIndex(1)
        else:
            self.refresh_target()
        self.refresh_losses()

    @staticmethod
    def add_roll_input(form, label, field, roll_type):
        row = QHBoxLayout()
        row.addWidget(field)
        button = QPushButton("Roll")
        button.setAccessibleName(f"Roll {label}")
        def roll_into_field():
            roll = roll_dice(roll_type, purpose="Ground combat preview")
            show_dice_reveal(field, roll)
            field.setText(str(roll["value"] if roll_type == "percentile" else roll["faces"][0]))
        button.clicked.connect(roll_into_field)
        row.addWidget(button)
        form.addRow(label, row)
        return button

    def refresh_odds(self):
        self.crt_column = None
        self.manual_column.hide()
        self.manual_column.blockSignals(True)
        self.manual_column.clear()
        self.manual_column.blockSignals(False)
        round_down = self.round_down.isChecked()
        self.percentile.setEnabled(not round_down)
        self.percentile_roll.setEnabled(not round_down)
        if not self.attack.text().strip() or not self.defence.text().strip():
            self.result.setText("Enter both adjusted strengths.")
            self.refresh_crt_result()
            return
        try:
            attack, defence = to_fraction(self.attack.text()), to_fraction(self.defence.text())
            if min(attack, defence) == 0:
                self.show_manual_columns(GROUND_CRT_COLUMNS)
                self.result.setText("An adjusted strength is zero. Choose the CRT column using your ruling.")
                self.refresh_crt_result()
                return
            die = "" if round_down else self.percentile.text().strip()
            odds = ground_combat_odds(
                self.attack.text(), self.defence.text(), int(die) if die else None, round_down=round_down,
            )
        except (ValueError, ZeroDivisionError) as error:
            self.result.setText(str(error))
            self.refresh_crt_result()
            return
        lower = self.column_label(odds.lower)
        messages = [f"Exact attack-to-defence ratio {odds.ratio} to 1."]
        if odds.upper is not None:
            upper = self.column_label(odds.upper)
            if odds.threshold is None:
                messages.append(f"Choose between {lower} and {upper} using an agreed ruling.")
                self.show_manual_columns((odds.lower, odds.upper))
            else:
                messages.append(f"A percentile roll of {odds.threshold} or less uses {upper}. Higher rolls use {lower}.")
        if odds.column is not None:
            messages.insert(0, f"Use CRT column {self.column_label(odds.column)}.")
        self.result.setText(" ".join(messages))
        self.crt_column = odds.column
        self.refresh_crt_result()

    def show_manual_columns(self, columns):
        self.percentile.setEnabled(False)
        self.percentile_roll.setEnabled(False)
        self.manual_column.blockSignals(True)
        self.manual_column.addItem("Choose a CRT column", None)
        for column in columns:
            label = self.column_label(column)
            self.manual_column.addItem(label, label)
        self.manual_column.blockSignals(False)
        self.manual_column.show()

    def refresh_manual_column(self, *_):
        label = self.manual_column.currentData()
        self.crt_column = Fraction(label.replace(":", "/")) if label else None
        self.refresh_crt_result()

    def chart_record(self):
        row = {
            "column": self.column_label(self.crt_column), "die_face": int(self.die_face.text()),
            "modifier": self.crt_drm, "row": self.crt_row, "result": self.calculated_result,
            "manual_column": self.manual_column.currentData() is not None,
        }
        target = self.target_choice.currentData()
        if target and target.attack_id in self.fortification_rulings:
            other, note, _, _ = self.fortification_rulings[target.attack_id]
            row["field_fortification"] = {"level": target.field_level, "other_equivalent": other,
                                          "applied": field_contribution(target.field_level, other), "ruling": note}
        factors = self.current_factors(target)
        if target and target.recompute_factors and factors:
            rulings = self.factor_rulings.get(target.attack_id, {})
            die = self.percentile.text().strip() if self.percentile.isEnabled() else ""
            row["factors"] = {
                "attack": format_fraction(to_fraction(self.attack.text())),
                "defence": format_fraction(to_fraction(self.defence.text())),
                "calculated_attack": format_fraction(factors.attack) if factors.attack is not None else None,
                "calculated_defence": format_fraction(factors.defence) if factors.defence is not None else None,
                "attack_adjustments_complete": factors.attack_crossings_known,
                "manual_drm": int(self.modifier.text().strip() or "0"),
                "concentric_drm": concentric_attack_modifier(target.hexsides or ()),
                "modifiers": [list(pair) for pair in factors.modifiers],
                "round_down": self.round_down.isChecked(), "percentile": int(die) if die else None,
                "assume_full_supply": self.assume_supply.isChecked(),
                "contingent_leads": rulings.get("contingent_leads", {}),
                "bai": rulings.get("bai", {}), "bai_source": rulings.get("bai_source", ""),
                "heavy_aa": rulings.get("heavy_aa", []),
                "ade_ready": rulings.get("ade_ready", []), "ade_source": rulings.get("ade_source", ""),
                "at_terrain_scale": rulings.get("at_terrain_scale"), "at_terrain_source": rulings.get("at_terrain_source", ""),
            }
            if (factors.isolated_coastal_fire and factors.defence == to_fraction(self.defence.text())
                    and not row["manual_column"] and not self.assume_supply.isChecked()):
                row["coastal_ammunition"] = dict(factors.isolated_coastal_fire)
        return row

    @staticmethod
    def column_label(odds):
        return f"{odds.numerator}:{odds.denominator}"

    def current_factors(self, target):
        if target is None:
            return None
        if target.recompute_factors and target.attack_id in self.factor_rulings:
            key = target.attack_id, self.assume_supply.isChecked()
            if key not in self.factor_cache:
                rulings = self.factor_rulings[target.attack_id]
                other = self.fortification_rulings.get(target.attack_id)
                self.factor_cache[key] = target.recompute_factors(
                    contingent_leads=rulings["contingent_leads"], bai=rulings["bai"],
                    other_fortification_level=other[0] if other else None, assume_full_supply=key[1],
                    heavy_aa=rulings["heavy_aa"],
                    ade_ready=rulings["ade_ready"],
                    at_terrain_scale=(to_fraction(rulings["at_terrain_scale"])
                                      if rulings["at_terrain_scale"] is not None else None),
                )
            return self.factor_cache[key]
        if target.attack_id in self.fortification_rulings:
            _, _, checked, full = self.fortification_rulings[target.attack_id]
            return full if self.assume_supply.isChecked() else checked
        if self.assume_supply.isChecked() and target.full_supply_factors is not None:
            return target.full_supply_factors
        return target.factors

    def set_factor_rulings(self, target, leads, bai, source, *, heavy_aa=(), ade_ready=(), ade_source="",
                           at_terrain_scale=None, at_terrain_source=""):
        eligible = dict(target.factors.ground_units)
        choices = dict(target.factors.contingent_choices)
        if any(label not in choices or nation not in choices[label] for label, nation in leads.items()):
            raise ValueError("Choose a tied contingent for its side of the combat.")
        if any(uid not in eligible or not levels or any(type(level) is not int or level not in (1, 2, 3, 4) for level in levels)
               for uid, levels in bai.items()):
            raise ValueError("Assign BAI levels 1–4 to participating counters.")
        if bai and not source.strip():
            raise ValueError("Record the mission or route evidence for BAI.")
        if len(set(heavy_aa)) != len(heavy_aa) or set(heavy_aa) - dict(target.factors.heavy_aa_candidates).keys():
            raise ValueError("Choose reviewed defending Heavy AA counters.")
        if (len(set(ade_ready)) != len(ade_ready) or set(ade_ready) - dict(target.factors.ade_candidates).keys()
                or ade_ready and not ade_source.strip()):
            raise ValueError("Choose the eligible defending armour and record its national rule evidence.")
        if at_terrain_scale is not None:
            scale = to_fraction(at_terrain_scale)
            if scale < 0 or not at_terrain_source.strip():
                raise ValueError("Enter a nonnegative AT terrain factor and record the ruling.")
            at_terrain_scale = format_fraction(scale)
        self.factor_rulings[target.attack_id] = {
            "contingent_leads": dict(leads), "bai": {uid: list(levels) for uid, levels in bai.items()},
            "bai_source": source.strip(),
            "heavy_aa": list(heavy_aa),
            "ade_ready": list(ade_ready), "ade_source": ade_source.strip(),
            "at_terrain_scale": at_terrain_scale, "at_terrain_source": at_terrain_source.strip(),
        }
        self.factor_cache.clear()
        self.refresh_target()

    def review_factor_inputs(self):
        target = self.target_choice.currentData()
        if not target or not target.recompute_factors or not target.factors:
            return
        previous = self.factor_rulings.get(target.attack_id, {})
        dialog = QDialog(self)
        dialog.setWindowTitle("Combat Factor Rulings")
        dialog.resize(590, 430)
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        layout.addLayout(form)
        nations, counters = {}, {}
        for side, choices in target.factors.contingent_choices:
            choice = QComboBox()
            choice.addItem("Choose the full-strength contingent", None)
            for nation in choices:
                choice.addItem((target.contingent_names or {}).get(nation, nation), nation)
            choice.setCurrentIndex(max(0, choice.findData(previous.get("contingent_leads", {}).get(side))))
            nations[side] = choice
            form.addRow(side, choice)
        note = QLabel("Enter the effective BAI level of each distinct applicable zone, separated by commas. "
                      "Use the overlap level for a single area. Leave unaffected counters blank.")
        note.setWordWrap(True)
        layout.addWidget(note)
        area = QScrollArea()
        area.setWidgetResizable(True)
        body = QWidget()
        entries = QFormLayout(body)
        area.setWidget(body)
        layout.addWidget(area, 1)
        for uid, name in target.factors.ground_units:
            field = QLineEdit(",".join(map(str, previous.get("bai", {}).get(uid, ()))))
            counters[uid] = field
            entries.addRow(name, field)
        source = QLineEdit(previous.get("bai_source", ""))
        entries.addRow("Mission or route evidence", source)
        deployments = {}
        for uid, name in target.factors.heavy_aa_candidates:
            box = QCheckBox("Deploy as anti-tank")
            box.setChecked(uid in previous.get("heavy_aa", ()))
            deployments[uid] = box
            entries.addRow(name, box)
        armour = {}
        eligibility = QLineEdit(previous.get("ade_source", ""))
        for uid, name in target.factors.ade_candidates:
            box = QCheckBox("National armour defence requirement met")
            box.setChecked(uid in previous.get("ade_ready", ()))
            armour[uid] = box
            entries.addRow(name, box)
        if armour:
            entries.addRow("National rule and qualifying evidence", eligibility)
        else:
            eligibility.hide()
        at_scale = QLineEdit(previous.get("at_terrain_scale") or "")
        at_scale.setPlaceholderText("Leave blank unless a rule adjusts defending AT")
        at_source = QLineEdit(previous.get("at_terrain_source", ""))
        entries.addRow("Defending AT terrain factor", at_scale)
        entries.addRow("AT terrain ruling", at_source)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        while dialog.exec():
            try:
                self.set_factor_rulings(
                    target, {side: box.currentData() for side, box in nations.items() if box.currentData()},
                    {uid: [int(level) for level in field.text().split(",")] for uid, field in counters.items()
                     if field.text().strip()}, source.text(),
                    heavy_aa=[uid for uid, box in deployments.items() if box.isChecked()],
                    ade_ready=[uid for uid, box in armour.items() if box.isChecked()], ade_source=eligibility.text(),
                    at_terrain_scale=at_scale.text().strip() or None, at_terrain_source=at_source.text(),
                )
            except ValueError as error:
                QMessageBox.warning(dialog, "Combat Factor Rulings", str(error))
            else:
                break

    def review_combination(self):
        target = self.target_choice.currentData()
        if not target or target.combined_factors is None:
            return
        other, accepted = QInputDialog.getInt(
            self, "Combined Fortifications", "Effective levels contributed by other defenses from these directions",
            0, 0, 4, 1,
        )
        if not accepted:
            return
        note, accepted = QInputDialog.getText(self, "Combined Fortifications", "Record the map, counter or rule evidence")
        if not accepted or not note.strip():
            return
        checked = target.combined_factors(other_fortification_level=other)
        full = target.combined_factors(other_fortification_level=other, assume_full_supply=True)
        self.fortification_rulings[target.attack_id] = other, note.strip(), checked, full
        self.factor_cache.clear()
        self.refresh_target()

    def refresh_target(self):
        target = self.target_choice.currentData()
        self.assume_supply.setEnabled(target is not None and target.full_supply_factors is not None)
        factors = self.current_factors(target)
        self.review_fortification.setVisible(bool(target and target.combined_factors))
        self.review_factors.setVisible(bool(target and target.recompute_factors))
        self.factor_details.setEnabled(factors is not None)
        self.load_factors.setEnabled(factors is not None and factors.attack is not None and factors.defence is not None)
        self.load_factors.setText("Use Partial Subtotals" if factors and not factors.attack_crossings_known
                                  else "Use Strength Subtotals")
        retreated = target.previously_retreated if target else None
        defending_points = target.defending_points if target else None
        self.retreated_points.setText(format_fraction(retreated) if retreated is not None else "")
        self.defending_points.setText(format_fraction(defending_points) if defending_points is not None else "")
        adjusted_attack = factors.attack if factors and factors.attack_crossings_known else None
        adjusted_defence = factors.defence if factors else None
        self.attack.setText(format_fraction(adjusted_attack) if adjusted_attack is not None else "")
        self.defence.setText(format_fraction(adjusted_defence) if adjusted_defence is not None else "")
        for field, raw in ((self.attack, factors.printed_attack if factors else None),
                           (self.defence, factors.printed_defence if factors else None)):
            field.setPlaceholderText(f"Printed {format_fraction(raw)} · enter adjusted" if raw is not None
                                     else "Enter adjusted strength")
        supply_statuses = set(factors.supply_statuses if factors and factors.supply_statuses is not None
                              else target.supply_statuses if target else ())
        if self.assume_supply.isEnabled() and self.assume_supply.isChecked() and None in supply_statuses:
            supply_statuses = (supply_statuses - {None}) | {"Offensive"}
        round_down_statuses = set(GROUND_SUPPLY_STATES) - {"Offensive"}
        if target is None:
            self.target_note.clear()
        else:
            if target.hexsides is None:
                direction = "Attack direction uncertain. Enter any concentric bonus manually."
            else:
                concentric = concentric_attack_modifier(target.hexsides)
                direction = f"Concentric modifier {concentric:+d} from declared attacker positions (10.K.1)."
            counts = Counter(status or "unrecorded" for status in target.supply_statuses)
            supply = ", ".join(f"{count} {status}" for status, count in counts.items())
            notes = [direction, f"Recorded attacker supply: {supply}."]
            if target.combined_factors:
                if target.attack_id in self.fortification_rulings:
                    other = self.fortification_rulings[target.attack_id][0]
                    notes.append(f"Combined fortifications · {field_contribution(target.field_level, other)} field levels "
                                 f"+ {other} other levels. Check the breakdown for calculated effects and any remaining rulings.")
                else:
                    notes.append("Review the other fortifications and the combined Level 4 cap before resolving.")
            if self.assume_supply.isEnabled() and self.assume_supply.isChecked():
                notes.append("Full supply assumed for units with no recorded status.")
            if factors is not None:
                if factors.contingent_choices:
                    notes.append("The owning player must choose the full-strength contingent for each tied side.")
                printed_attack = format_fraction(factors.printed_attack) if factors.printed_attack is not None else "unknown"
                printed_defence = format_fraction(factors.printed_defence) if factors.printed_defence is not None else "unknown"
                notes.append(f"Printed strengths · attack {printed_attack}, defence {printed_defence}.")
                attack = format_fraction(factors.attack) if factors.attack is not None else "needs review"
                defence = format_fraction(factors.defence) if factors.defence is not None else "needs review"
                notes.append(f"Subtotals: attack {attack}, defence {defence}. Apply remaining adjustments separately.")
                auto = ", ".join(f"{label} {drm:+d}" for label, drm in factors.modifiers if drm)
                if auto:
                    notes.append(f"Other calculated die modifiers: {auto}.")
            if target.previously_retreated:
                points = format_fraction(target.previously_retreated)
                notes.append(f"Exclude the {points} SP that retreated here from adjusted defence strength.")
            elif target.previously_retreated is None:
                notes.append("Previously retreated SP need review before calculating losses.")
            if None in supply_statuses or ("Offensive" in supply_statuses and supply_statuses & round_down_statuses):
                notes.append("Confirm whether supply rounding applies before using the column.")
            self.target_note.setText("\n".join(notes))
        required_rounding = bool(supply_statuses) and supply_statuses <= round_down_statuses
        self.round_down.setChecked(required_rounding)
        self.round_down.setEnabled(not required_rounding)
        self.refresh_odds()
        self.refresh_row()

    def show_factors(self, *_):
        target = self.target_choice.currentData()
        factors = self.current_factors(target)
        if factors:
            dialog = QMessageBox(self)
            dialog.setWindowTitle("Combat Factor Breakdown")
            dialog.setTextFormat(Qt.TextFormat.PlainText)
            dialog.setText("\n".join(factors.details))
            dialog.exec()

    def copy_factors(self, *_):
        target = self.target_choice.currentData()
        factors = self.current_factors(target)
        if factors and factors.attack is not None and factors.defence is not None:
            self.attack.setText(format_fraction(factors.attack))
            self.defence.setText(format_fraction(factors.defence))

    def refresh_row(self):
        self.crt_row = None
        target = self.target_choice.currentData()
        sides = target.hexsides if target is not None else None
        concentric = 0 if sides is None else concentric_attack_modifier(sides)
        factors = self.current_factors(target)
        calculated = factors.modifiers if factors else ()
        self.modifier_label.setText("Other die roll modifiers" if sides is not None or calculated else "Total die roll modifier")
        face = self.die_face.text().strip()
        try:
            modifier = int(self.modifier.text().strip() or "0") + concentric + sum(value for _, value in calculated)
            if not face:
                self.row_result.setText(f"Combined DRM {modifier:+d}. Enter the combat die face to find the CRT row.")
                self.refresh_crt_result()
                return
            adjusted, row = ground_combat_row(int(face), modifier)
        except ValueError:
            self.row_result.setText("Enter a die face from 0 to 9 and an integer modifier.")
            self.refresh_crt_result()
            return
        message = f"Combined DRM {modifier:+d}. Use CRT row {row}."
        if adjusted != row:
            message += f" Adjusted die roll {adjusted} is outside the table."
        self.crt_row = row
        self.crt_drm = modifier
        self.refresh_crt_result(message)

    def refresh_crt_result(self, row_message=None):
        code = None
        placeholder = "Waiting for CRT column and row"
        if self.crt_row is not None:
            message = row_message or f"Use CRT row {self.crt_row}."
            if self.crt_column is not None:
                code = ground_combat_result(self.crt_column, self.crt_row)
                message += f" {self.column_label(self.crt_column)}, row {self.crt_row} → {code}."
                if code == "HQ":
                    placeholder = "HQ — choose hold or retreat"
                    message += " Choose whether the defender holds or retreats."
                elif code in DECISIVE_GROUND_RESULTS:
                    placeholder = f"{code} — stage losses and resolve"
                elif code not in GROUND_COMBAT_LOSS_RESULTS:
                    placeholder = f"{code} — apply manually"
                    message += " Apply this result manually."
            else:
                placeholder = "Waiting for CRT column"
            self.row_result.setText(message)
        elif self.crt_column is not None:
            placeholder = "Waiting for combat die"

        self.calculated_result = code
        self.loss_code.setItemText(0, placeholder)
        index = next((i for i in range(1, self.loss_code.count())
                      if self.loss_code.itemData(i) == (code, False)), 0)
        self.loss_code.setCurrentIndex(index)
        self.refresh_losses()

    def refresh_losses(self):
        result = self.loss_code.currentData()
        self.apply_result.setEnabled(False)
        self.apply_result.setText("Resolve Result")
        is_hq = result is not None and result[0] == "HQ"
        self.defender_holds.setVisible(is_hq)
        if not is_hq and self.defender_holds.isChecked():
            self.defender_holds.setChecked(False)
        points = self.defending_points.text().strip()
        retreated = self.retreated_points.text().strip()
        target = self.target_choice.currentData()
        factors = self.current_factors(target)
        if factors and factors.contingent_choices:
            self.loss_result.setText("Record the tied contingent choice before committing this result.")
            return
        if target and target.combined_factors and target.attack_id not in self.fortification_rulings:
            self.loss_result.setText("Review combined fortifications before committing this result.")
            return
        if self.calculated_result in DECISIVE_GROUND_RESULTS:
            self.apply_result.setEnabled(bool(target and target.attack_id))
            self.loss_result.setText("Review the affected forces and stage casualties before committing this result.")
            return
        if self.calculated_result and self.calculated_result not in GROUND_COMBAT_LOSS_RESULTS:
            self.apply_result.setText("Record Manual Result")
            self.apply_result.setEnabled(bool(target and target.attack_id))
            self.loss_result.setText(f"Apply {self.calculated_result} manually before recording the result.")
            return
        if target is not None and target.previously_retreated is None and not retreated:
            self.loss_result.setText("Enter the previously retreated stacking points before calculating losses.")
            return
        if result is None:
            self.loss_result.setText(self.loss_code.itemText(0) + ".")
            return
        if not points:
            self.loss_result.setText("Enter the total defending stacking points.")
            return
        try:
            code, _ = result
            attacker, defender, retreat = ground_combat_losses(
                code, points, retreated or "0", hold=is_hq and self.defender_holds.isChecked(),
                political_police=bool(factors and factors.political_police),
            )
        except (ValueError, ZeroDivisionError) as error:
            self.loss_result.setText(str(error))
            return
        self.apply_result.setEnabled(bool(target and target.attack_id and code == self.calculated_result))
        instruction = "Defender must retreat." if retreat else "Defender holds the hex."
        ice_note = ""
        if target and target.factors:
            factors = target.factors
            if factors.all_attackers_on_ice:
                attacker *= 2
            elif factors.sea_ice_attackers:
                ice_note = " Double losses apply to the attacking counters on ice."
            if factors.sea_ice_defenders:
                defender *= 2
            if factors.all_attackers_on_ice or factors.sea_ice_defenders:
                ice_note = " Ice losses are limited to the strength available."
        message = f"Minimum losses: attacker {attacker} SP, defender {defender} SP. {instruction}{ice_note}"
        if is_hq and retreat and target and target.retreat_warning is not None:
            basis = to_fraction(retreated or "0")
            key = (target.attack_id, basis)
            if key not in self.retreat_warnings:
                self.retreat_warnings[key] = target.retreat_warning(basis)
            if warning := self.retreat_warnings[key]:
                message += f" {warning}"
        self.loss_result.setText(message)


class DecisiveCasualtyDialog(QDialog):
    def __init__(self, result, summary, options, parent=None, *, required=None):
        super().__init__(parent)
        self.options = options
        self.required = required
        self.setWindowTitle(f"{result} Combat Losses")
        self.resize(510, 380)
        layout = rule_dialog_layout(self, f"{result} combat losses")
        intro = QLabel(summary)
        intro.setWordWrap(True)
        layout.addWidget(intro)
        area = QScrollArea()
        area.setWidgetResizable(True)
        body = QWidget()
        form = QFormLayout(body)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.choices = {}
        for option in options:
            choice = QComboBox()
            choice.setAccessibleName(option.name)
            if required is not None:
                choice.addItem("No loss", None)
            elif option.reduction_loss is not None:
                choice.addItem("Choose loss", None)
            if option.reduction_loss is not None:
                choice.addItem(f"Reduce · {format_fraction(option.reduction_loss)} SP", "reduce")
            choice.addItem(f"Eliminate · {format_fraction(option.full_loss)} SP", "eliminate")
            self.choices[option.unit_id] = choice
            form.addRow(option.name, choice)
            choice.currentIndexChanged.connect(self.refresh)
        area.setWidget(body)
        layout.addWidget(area, 1)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.confirm = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.confirm.setText("Stage Losses")
        self.confirm.setProperty("primary", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.refresh()

    def selections(self):
        return {uid: choice.currentData() for uid, choice in self.choices.items() if choice.currentData()}

    def refresh(self, *_):
        selected = self.selections()
        if self.required is None:
            self.confirm.setEnabled(len(selected) == len(self.options))
            self.summary.setText("Choose a loss for each counter in the affected force.")
            return
        actual = sum((item.reduction_loss if selected[item.unit_id] == "reduce" else item.full_loss) / item.loss_scale
                     for item in self.options if item.unit_id in selected)
        note = f"Selected {format_fraction(actual)} SP of {format_fraction(self.required)} SP required."
        try:
            validate_combat_loss_selection(self.required, actual, (item.possible_losses for item in self.options))
        except ValueError as error:
            self.confirm.setEnabled(False)
            self.summary.setText(f"{note} {error}")
        else:
            self.confirm.setEnabled(True)
            self.summary.setText(note)


class GroundCombatLossDialog(QDialog):
    def __init__(self, reference, defending_points, options, parent=None, *, result="AH", previously_retreated=0,
                 defender_options=(), hold=False, political_police=False):
        super().__init__(parent)
        self.result_code = result
        self.hold = hold
        self.political_police = political_police
        self.previously_retreated = previously_retreated
        attacker_quarters, _, retreat = GROUND_COMBAT_LOSS_RESULTS[result]
        defence = "The defender must retreat" if retreat and not hold else "The defender holds"
        self.setWindowTitle(f"{result} at {reference}")
        self.resize(490, 430)
        self.defending_points = defending_points
        self.options = options
        self.defender_options = defender_options
        layout = rule_dialog_layout(self, f"{result} · {reference}")
        info = QLabel(
            f"{defence} and has {format_fraction(defending_points)} SP. "
            f"Attacker losses are {attacker_quarters}/4 of contributing defending SP, rounded down to the nearest half SP."
        )
        info.setWordWrap(True)
        layout.addWidget(info)
        basis_form = QFormLayout()
        basis_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.retreated = QLineEdit(format_fraction(previously_retreated))
        self.retreated.setToolTip("SP that retreated into the target earlier this combat phase.")
        basis_form.addRow("Of that total, SP previously retreated in", self.retreated)
        layout.addLayout(basis_form)

        choices_box = QGroupBox("Attacking counters")
        choices_layout = QVBoxLayout(choices_box)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        list_widget = QWidget()
        choices_form = QFormLayout(list_widget)
        choices_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.choices = {}
        self.defender_choices = {}
        for label, group, choices in (
            ("Attackers", options, self.choices), ("Defenders", defender_options, self.defender_choices)
        ):
            if group:
                choices_form.addRow(QLabel(label))
            for option in group:
                combo = QComboBox()
                combo.addItem("Keep", None)
                if option.reduction_loss is not None:
                    combo.addItem(f"Reduce ({format_fraction(option.reduction_loss)} SP)", "reduce")
                combo.addItem(f"Eliminate ({format_fraction(option.full_loss)} SP)", "eliminate")
                label = QLabel(f"{option.name} · double losses on sea ice" if option.loss_scale == 2 else option.name)
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setWordWrap(True)
                choices_form.addRow(label, combo)
                choices[option.unit_id] = combo
        scroll.setWidget(list_widget)
        choices_layout.addWidget(scroll)
        layout.addWidget(choices_box, 1)
        self.confirmed = QCheckBox("I checked which units participated and any required losses.")
        self.confirmed.setToolTip("Includes special capabilities, penal units and national contingents "
                                  "(R16a 10.E.7 and 10.J).")
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setProperty("ruleResult", True)
        layout.addWidget(self.summary)
        layout.addWidget(self.confirmed)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText("Stage Losses and Continue" if retreat and not hold else f"Apply {result}")
        self.apply_button.setProperty("primary", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.retreated.textChanged.connect(self.refresh)
        self.confirmed.toggled.connect(self.refresh)
        for combo in (*self.choices.values(), *self.defender_choices.values()):
            combo.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def selections(self):
        return {uid: combo.currentData() for uid, combo in self.choices.items() if combo.currentData()}

    def defender_selections(self):
        return {uid: combo.currentData() for uid, combo in self.defender_choices.items() if combo.currentData()}

    def refresh(self):
        selected = self.selections()
        actual = sum(
            (option.reduction_loss if selected[option.unit_id] == "reduce" else option.full_loss) / option.loss_scale
            for option in self.options if option.unit_id in selected
        )
        self.apply_button.setEnabled(False)
        try:
            retreated = to_fraction(self.retreated.text())
            if retreated < self.previously_retreated:
                raise ValueError("Previously retreated SP cannot be below the recorded total.")
            required, defender_required, _ = ground_combat_losses(
                self.result_code, self.defending_points, retreated, hold=self.hold, political_police=self.political_police)
            required = ice_adjusted_loss_requirement(required, self.options)
            defender_required = ice_adjusted_loss_requirement(defender_required, self.defender_options)
        except (ValueError, ZeroDivisionError) as error:
            self.summary.setText(str(error))
            return
        message = f"Required {format_fraction(required)} SP. Selected {format_fraction(actual)} SP."
        if any(option.loss_scale == 2 for option in (*self.options, *self.defender_options)):
            message += " Each point lost by an ice-exposed counter counts as half toward this requirement."
        try:
            validate_combat_loss_selection(required, actual, (option.possible_losses for option in self.options))
            if self.result_code in ("QH", "HQ", "DQ", "DH"):
                choices = self.defender_selections()
                defender_loss = sum(
                    (option.reduction_loss if choices[option.unit_id] == "reduce" else option.full_loss) / option.loss_scale
                    for option in self.defender_options if option.unit_id in choices
                )
                message += f" Defender required {defender_required} SP, selected {format_fraction(defender_loss)} SP."
                validate_combat_loss_selection(defender_required, defender_loss,
                                              (option.possible_losses for option in self.defender_options))
        except ValueError as error:
            message += f" {error}"
        else:
            self.apply_button.setEnabled(self.confirmed.isChecked())
        self.summary.setText(message)


class CombatAdvanceChoices(QGroupBox):
    def __init__(self, view, attack_id, *, units=None, organic_cleared=False, parent=None):
        super().__init__("Advance After Combat (Optional)", parent)
        self.view, self.attack_id, self.units = view, attack_id, units
        self.organic_cleared = organic_cleared
        layout = QVBoxLayout(self)
        self.choices = QListWidget()
        self.choices.setMaximumHeight(130)
        layout.addWidget(self.choices)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.note)
        self.initialized = False

    def populate(self):
        if self.initialized:
            return
        self.initialized = True
        try:
            target, options, issue = self.view.combat_advance_options(
                self.attack_id, units=self.units, organic_cleared=self.organic_cleared)
        except ValueError as error:
            target, options, issue = None, {}, str(error)
        units = self.view.units if self.units is None else self.units
        required = self.view.ice_advance_candidates(target, options, units) if options else set()
        if required:
            self.setTitle("Advance After Combat")
        for uid, reason in options.items():
            unit = units[uid]
            text = f"{unit['name']} ({self.view.mapped_hex_reference(unit['hex_key'])})"
            item = QListWidgetItem(f"{text} · {reason}" if reason else text)
            item.setData(Qt.ItemDataRole.UserRole, uid)
            if reason:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            else:
                item.setCheckState(Qt.CheckState.Checked if uid in required else Qt.CheckState.Unchecked)
            self.choices.addItem(item)
        self.choices.setVisible(bool(options))
        self.note.setText(issue or ("Attackers on full sea ice must advance if they fit ashore."
                                    if required else "Select participating counters to enter the attacked hex. Leave all unchecked to decline."))

    def selected_ids(self):
        return [self.choices.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.choices.count())
                if self.choices.item(i).checkState() == Qt.CheckState.Checked]

    def validate_selection(self):
        try:
            changes, ownership = self.view.prepare_combat_advance(
                self.attack_id, self.selected_ids(), units=self.units, organic_cleared=self.organic_cleared)
        except ValueError as error:
            self.note.setText(str(error))
            return False
        if changes:
            suffix = " Ownership changes." if ownership else ""
            self.note.setText(f"{len(changes)} advancing counter(s) fit in the attacked hex.{suffix}")
        elif self.choices.count():
            self.note.setText("No advance selected.")
        return True


class GroundCombatRetreatDialog(QDialog):
    def __init__(self, plan, parent=None):
        super().__init__(parent)
        self.plan = plan
        title = "Combat Resolution" if plan.result in DECISIVE_GROUND_RESULTS else "Defender Retreat"
        self.setWindowTitle(f"{plan.result} {title}")
        self.resize(550, 420)
        layout = rule_dialog_layout(self, f"{plan.result} · {title}")
        info = QLabel("Choose retreat order under Rule 10.G.2. Then confirm the staged combat result."
                      if plan.pending else "Review the staged changes and any permitted advance before applying the result.")
        info.setWordWrap(True)
        layout.addWidget(info)
        self.confirmed = QCheckBox("I checked the applicable national retreat restrictions.")
        self.confirmed.setToolTip("Resolve any required national die roll or exception before using the general retreat rules.")
        layout.addWidget(self.confirmed)
        self.allow_ezoi = QCheckBox("This counter’s national rules allow retreat into enemy ZOI.")
        self.allow_ezoi.setVisible(bool(plan.pending))
        layout.addWidget(self.allow_ezoi)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.defender = QComboBox()
        self.destination = QComboBox()
        form.addRow("Retreating counter", self.defender)
        form.addRow("Retreat choice", self.destination)
        layout.addLayout(form)
        self.stage = QPushButton("Stage Retreat Step")
        layout.addWidget(self.stage)
        self.escort = QPushButton("Stage Commando Escort…")
        self.escort.setVisible(plan.allows_escorts)
        layout.addWidget(self.escort)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setProperty("ruleResult", True)
        layout.addWidget(self.summary)
        self.advance = CombatAdvanceChoices(plan.view, plan.attack_id, units=plan.units,
                                            organic_cleared=plan.clears_organic_defence(), parent=self)
        self.advance.setVisible(False)
        layout.addWidget(self.advance)
        layout.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText(f"Apply {plan.result}")
        self.apply_button.setProperty("primary", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.defender.currentIndexChanged.connect(self.counter_changed)
        self.allow_ezoi.toggled.connect(self.refresh_destinations)
        self.confirmed.toggled.connect(self.refresh_destinations)
        self.stage.clicked.connect(self.stage_choice)
        self.escort.clicked.connect(self.stage_escort)
        self.advance.choices.itemChanged.connect(self.refresh_apply)
        if plan.result in DECISIVE_GROUND_RESULTS:
            self.confirmed.setText("I checked required losses and any applicable retreat exceptions."
                                   if plan.pending else "I checked required losses and confirm the staged outcome.")
        self.refresh_defenders()

    def refresh_defenders(self, *, keep_permission=False):
        self.defender.blockSignals(True)
        self.defender.clear()
        for uid in ([self.plan.current] if self.plan.current is not None else self.plan.pending):
            self.defender.addItem(self.plan.units[uid]["name"], uid)
        self.defender.blockSignals(False)
        if not keep_permission:
            self.allow_ezoi.setChecked(False)
        self.refresh_destinations()

    def counter_changed(self):
        self.allow_ezoi.setChecked(False)
        self.refresh_destinations()

    def refresh_destinations(self):
        uid = self.defender.currentData()
        remaining = len(self.plan.pending)
        self.destination.clear()
        self.stage.setEnabled(False)
        self.escort.setEnabled(self.confirmed.isChecked() and bool(self.plan.escort_members(uid)))
        self.refresh_apply()
        if not remaining:
            summary = f"All counters accounted for. Apply {self.plan.result} to commit the result."
            if self.plan.clears_organic_defence() and self.plan.view.combat_organic_defence(
                    self.plan.target, definitions=self.plan.definitions):
                summary += " The fixed organic AA is destroyed and yields no SRPs."
            self.summary.setText(summary)
            self.advance.setVisible(self.plan.advance_allowed)
            if self.plan.advance_allowed:
                self.advance.populate()
            return
        if not self.confirmed.isChecked():
            self.summary.setText("Confirm national restrictions before staging a retreat.")
            return
        try:
            choices = self.plan.choices(uid, allow_ezoi=self.allow_ezoi.isChecked())
        except ValueError as error:
            self.summary.setText(str(error))
            return
        for choice in choices:
            effect = choice.effect
            if choice.continues:
                effect += ", then continue due to stacking"
            if choice.river_banks:
                via = ", ".join(self.plan.view.mapped_hex_reference(bank) for bank in choice.river_banks)
                effect += f", via {via}"
            label = ("Eliminate (no legal retreat)" if choice.destination is None
                     else f"{self.plan.view.mapped_hex_reference(choice.destination)} ({effect})")
            self.destination.addItem(label, choice)
        self.stage.setEnabled(bool(choices))
        self.summary.setText(f"{remaining} counter(s) still to resolve.")

    def refresh_apply(self):
        self.apply_button.setEnabled(not self.plan.pending and self.confirmed.isChecked()
                                     and (not self.plan.advance_allowed or self.advance.validate_selection()))

    def stage_choice(self):
        choice = self.destination.currentData()
        if choice is None or not self.confirmed.isChecked():
            return
        try:
            self.plan.choose(self.defender.currentData(), choice, allow_ezoi=self.allow_ezoi.isChecked())
        except ValueError as error:
            self.summary.setText(str(error))
            return
        self.refresh_defenders(keep_permission=choice.continues)

    def stage_escort(self):
        leader = self.defender.currentData()
        candidates = self.plan.escort_members(leader)
        if not self.confirmed.isChecked() or not candidates:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Commando Escort")
        layout = rule_dialog_layout(dialog, "Choose the counters the commando will escort")
        companions = QListWidget(dialog)
        for uid in candidates:
            item = QListWidgetItem(self.plan.units[uid]["name"])
            item.setData(Qt.ItemDataRole.UserRole, uid)
            item.setCheckState(Qt.CheckState.Checked)
            companions.addItem(item)
        layout.addWidget(companions)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        members = [companions.item(i).data(Qt.ItemDataRole.UserRole) for i in range(companions.count())
                   if companions.item(i).checkState() == Qt.CheckState.Checked]
        try:
            sites = {self.plan.view.mapped_hex_reference(key): key for key in self.plan.escort_destinations(leader, members)}
            if not sites:
                raise ValueError("No eligible enemy-ZOI destination fits the selected group.")
            label, accepted = QInputDialog.getItem(self, "Commando Escort", "Retreat destination", list(sites), editable=False)
            if not accepted:
                return
            names = {uid: self.plan.units[uid]["name"] for uid in members}
            rolls = self.plan.stage_escort(leader, members, sites[label])
        except ValueError as error:
            self.summary.setText(str(error))
            return
        self.refresh_defenders()
        results = "\n".join(f"{names[uid]} rolled {row['roll']['value']} · {row['effect']}" for uid, row in rolls.items())
        self.summary.setText(self.summary.text() + "\n" + results)


class TurnPanel(QWidget):
    """Dock widget displaying calendar turn, weather, phasing side, substep, and reminders."""

    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view

        self.setObjectName("turn-panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(9)

        self.calendar_label = QLabel()
        self.calendar_label.setObjectName("turn-calendar")
        self.calendar_label.setWordWrap(True)
        layout.addWidget(self.calendar_label)
        self.sides_label = QLabel()
        self.sides_label.setObjectName("turn-metadata")
        self.sides_label.setWordWrap(True)
        layout.addWidget(self.sides_label)

        self.phase_box = QFrame()
        self.phase_box.setObjectName("turn-current")
        phase_layout = QVBoxLayout(self.phase_box)
        phase_layout.setContentsMargins(12, 9, 9, 9)
        phase_layout.setSpacing(4)
        self.phase_title = QLabel()
        self.phase_title.setObjectName("turn-phase")
        self.substep_title = QLabel()
        self.substep_title.setObjectName("turn-step")
        self.acting_label = QLabel()
        self.citation_label = QLabel()
        self.citation_label.setObjectName("turn-metadata")
        for label in (self.phase_title, self.substep_title, self.acting_label, self.citation_label):
            label.setWordWrap(True)
            phase_layout.addWidget(label)
        layout.addWidget(self.phase_box)

        self.roll_weather_button = QPushButton("Roll Weather (2D10)")
        self.manual_weather_button = QPushButton("Enter Weather Dice…")
        self.local_weather_button = QPushButton("Roll Subzone Weather…")
        self.regional_ice_button = QPushButton("Regional Sea Ice…")
        self.initiative_button = QPushButton("Review Initiative")
        self.initiative_label = QLabel()
        self.initiative_label.setWordWrap(True)
        self.supply_review_button = QPushButton("Review Supply for Both Sides")
        self.logistics_button = QPushButton("Continental Supply and Spending")
        self.replacements_button = QPushButton("Ground Replacements")
        self.field_maintenance = QPushButton("Field Fortification Maintenance")
        self.declare_button = QPushButton("Declare Attack")
        self.combat_odds_button = QPushButton("Preview Combat Chart")
        self.surprise_button = QPushButton("Attempt Tactical Surprise…")
        self.surprise_button.clicked.connect(self.roll_tactical_surprise)
        self.amphibious_surprise_button = QPushButton("Review Amphibious Surprise…")
        self.amphibious_surprise_button.clicked.connect(self.roll_reviewed_amphibious_surprise)
        self.recce_button = QPushButton("Resolve Ground Reconnaissance…")
        self.recce_button.clicked.connect(self.roll_ground_recce)
        self.carpet_review_button = QPushButton("Short Bombing Policy Review…")
        self.carpet_review_button.clicked.connect(lambda: CarpetReviewDialog(self.view, self).exec())
        self.combat_orders_button = QPushButton("Combat Orders…")
        self.combat_orders_button.clicked.connect(lambda: CombatOrdersDialog(self.view, self).exec())
        self.cas_button = QPushButton("Record Close Air Support…")
        self.cas_button.clicked.connect(lambda: CloseAirSupportDialog(self.view, self).exec())
        self.movement_orders_button = QPushButton("Movement Orders…")
        self.movement_orders_button.clicked.connect(lambda: MovementOrdersDialog(self.view, self).exec())
        self.airbase_strike_button = QPushButton("Resolve Airbase Attack…")
        self.airbase_strike_button.clicked.connect(lambda: CloseAirSupportDialog(self.view, self, bombing=True).exec())
        self.infrastructure_strike_button = QPushButton("Operational Bombing…")
        self.infrastructure_strike_button.clicked.connect(lambda: CloseAirSupportDialog(self.view, self, infrastructure=True).exec())
        self.airborne_button = QPushButton("Airborne Landing…")
        self.airborne_button.clicked.connect(lambda: AirborneDialog(self.view, self).exec())
        self.air_qm_fighters_button = QPushButton("Intercept Air QM Supply…")
        self.air_qm_fighters_button.clicked.connect(self.open_air_qm_fighters)
        self.air_return_button = QPushButton("Air Return…")
        self.air_return_button.clicked.connect(lambda: AirRecoveryDialog(self.view, self).exec())
        self.end_turn_button = QPushButton("End Player Turn Review…")
        self.end_turn_button.clicked.connect(lambda: EndTurnDialog(self.view, self).exec())
        self.advance_button = QPushButton("Advance Substep (F9)")
        self.overrun_button = QPushButton("Record Cleared Overrun")
        self.resolve_overrun_button = QPushButton("Resolve Ground Overrun")
        self.active_primary = None
        for widget in (
            self.roll_weather_button, self.manual_weather_button, self.local_weather_button, self.regional_ice_button, self.initiative_label,
            self.initiative_button, self.supply_review_button,
            self.logistics_button, self.replacements_button, self.field_maintenance,
            self.resolve_overrun_button, self.overrun_button,
            self.declare_button,
            self.carpet_review_button, self.combat_orders_button, self.cas_button, self.movement_orders_button, self.airbase_strike_button, self.infrastructure_strike_button, self.airborne_button,
            self.surprise_button, self.amphibious_surprise_button, self.recce_button, self.combat_odds_button,
            self.air_qm_fighters_button, self.air_return_button, self.end_turn_button, self.advance_button,
        ):
            layout.addWidget(widget)
        self.next_label = QLabel()
        self.next_label.setObjectName("turn-metadata")
        self.next_label.setWordWrap(True)
        layout.addWidget(self.next_label)

        self.combat_box = QGroupBox("Ground combat")
        combat_layout = QVBoxLayout(self.combat_box)
        self.combat_summary = QLabel()
        self.combat_summary.setWordWrap(True)
        self.combat_summary.setTextFormat(Qt.TextFormat.PlainText)
        combat_layout.addWidget(self.combat_summary)
        self.complete_combat_button = QPushButton("Record Manual Outcome")
        self.apply_ah_button = QPushButton("Apply AH Losses")
        self.apply_aq_button = QPushButton("Apply AQ Losses")
        self.apply_dr_button = QPushButton("Defender Retreat")
        self.apply_qr_button = QPushButton("Quarter Retreat")
        self.apply_hr_button = QPushButton("Halved Retreat")
        self.apply_qh_button = QPushButton("Apply QH")
        self.decisive_result_button = QPushButton("Apply AE, EX, HX, DE or DA")
        self.combat_result_buttons = (
            self.apply_ah_button, self.apply_aq_button, self.apply_dr_button, self.apply_qr_button,
            self.apply_hr_button, self.apply_qh_button, self.decisive_result_button, self.complete_combat_button,
        )
        results = QGridLayout()
        results.setContentsMargins(0, 0, 0, 0)
        for index, button in enumerate(self.combat_result_buttons[:-2]):
            results.addWidget(button, index // 2, index % 2)
        results.addWidget(self.decisive_result_button, 3, 0, 1, 2)
        results.addWidget(self.complete_combat_button, 4, 0, 1, 2)
        combat_layout.addLayout(results)
        layout.addWidget(self.combat_box)

        reminder_heading = QLabel("Manual checklist")
        reminder_heading.setObjectName("turn-phase")
        layout.addWidget(reminder_heading)
        self.reminders_list = QListWidget()
        self.reminders_list.setObjectName("turn-reminders")
        self.reminders_list.setAccessibleName("Manual substep checklist")
        self.reminders_list.setWordWrap(True)
        self.reminders_list.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.reminders_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.reminders_list.setMinimumHeight(86)
        self.reminders_list.setMaximumHeight(136)
        self.reminders_list.itemChanged.connect(self.record_reminder)
        layout.addWidget(self.reminders_list)

        self.weather_box = QGroupBox("Weather")
        weather_layout = QVBoxLayout(self.weather_box)
        self.hex_weather_label = QLabel()
        self.hex_weather_label.setWordWrap(True)
        self.hex_weather_label.setTextFormat(Qt.TextFormat.PlainText)
        weather_layout.addWidget(self.hex_weather_label)
        self.weather_toggle = QToolButton()
        self.weather_toggle.setText("Game turn weather details")
        self.weather_toggle.setCheckable(True)
        self.weather_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.weather_toggle.setArrowType(Qt.ArrowType.RightArrow)
        weather_layout.addWidget(self.weather_toggle)
        self.weather_summary = QLabel()
        self.weather_summary.setWordWrap(True)
        self.weather_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.weather_summary.hide()
        weather_layout.addWidget(self.weather_summary)
        self.weather_toggle.toggled.connect(self.weather_summary.setVisible)
        self.weather_toggle.toggled.connect(lambda expanded: self.weather_toggle.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow))
        layout.addWidget(self.weather_box)

        self.stacking_audit_label = QLabel()
        self.stacking_audit_label.setObjectName("turn-metadata")
        self.stacking_audit_label.setWordWrap(True)
        layout.addWidget(self.stacking_audit_label)
        self.options_button = QPushButton("Optional Rules…")
        layout.addWidget(self.options_button)
        self.options_notice = QLabel()
        self.options_notice.setWordWrap(True)
        layout.addWidget(self.options_notice)
        self.naval_air_notice = QLabel()
        self.naval_air_notice.setWordWrap(True)
        self.naval_air_notice.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.naval_air_notice)
        layout.addStretch()

        self.roll_weather_button.clicked.connect(self.roll_weather_auto)
        self.manual_weather_button.clicked.connect(self.roll_weather_manual)
        self.local_weather_button.clicked.connect(self.roll_weather_subzone)
        self.regional_ice_button.clicked.connect(self.open_regional_ice)
        self.initiative_button.clicked.connect(self.record_initiative)
        self.advance_button.clicked.connect(self.advance_clicked)
        self.overrun_button.clicked.connect(self.record_overrun)
        self.resolve_overrun_button.clicked.connect(self.resolve_overrun)
        self.options_button.clicked.connect(self.open_options)
        self.declare_button.clicked.connect(self.declare_attack)
        self.complete_combat_button.clicked.connect(self.record_combat)
        self.apply_ah_button.clicked.connect(lambda: self.apply_attacker_losses("AH"))
        self.apply_aq_button.clicked.connect(lambda: self.apply_attacker_losses("AQ"))
        self.apply_dr_button.clicked.connect(self.apply_defender_retreat)
        self.apply_qr_button.clicked.connect(lambda: self.apply_attacker_losses("QR"))
        self.apply_qh_button.clicked.connect(lambda: self.apply_attacker_losses("QH"))
        self.decisive_result_button.clicked.connect(self.choose_decisive_result)
        self.apply_hr_button.clicked.connect(lambda: self.apply_attacker_losses("HR"))
        self.combat_odds_button.clicked.connect(self.open_combat_preview)
        self.supply_review_button.clicked.connect(self.open_supply_review)
        self.logistics_button.clicked.connect(lambda: LogisticsDialog(self.view, self).exec())
        self.replacements_button.clicked.connect(lambda: GroundReplacementsDialog(self.view, self).exec())
        self.field_maintenance.clicked.connect(lambda: FieldFortificationDialog(self.view, self).exec())

        view.turn_changed.connect(self.refresh)
        view.stack_changed.connect(self.refresh_controls)
        view.history_changed.connect(self.refresh)
        view.hex_selected.connect(self.refresh)
        self.refresh()

    def refresh_controls(self):
        ready = bool(self.view.board_records) and not self.view.history_blocked()
        state = self.view.turn_state
        can_roll_weather = (
            ready
            and bool(state.get("at_game_turn_start"))
            and not bool(state.get("weather_determined"))
        )
        self.roll_weather_button.setEnabled(can_roll_weather)
        self.manual_weather_button.setEnabled(can_roll_weather)
        can_check = ready and bool(initiative_rule(state)) and state["weather_determined"] and "initiative_check" not in state
        self.initiative_button.setEnabled(can_check)
        self.advance_button.setEnabled(ready)
        self.options_button.setEnabled(ready)
        substep = current_substep(state)["substep_id"]
        self.advance_button.setText("Review and Advance (F9)" if substep in INITIAL_TASKS else "Advance Substep (F9)")
        movement = substep == "movement_ground_and_air"
        self.overrun_button.setVisible(movement)
        self.overrun_button.setEnabled(ready and movement and self.view.selected_hex_key in self.view.hexes)
        self.resolve_overrun_button.setVisible(substep in OVERRUN_WINDOWS)
        self.resolve_overrun_button.setEnabled(ready and substep in OVERRUN_WINDOWS and bool(self.view.overrun_opportunities()))
        initial_supply = substep == "initial_supply_and_events"
        self.supply_review_button.setVisible(initial_supply)
        self.supply_review_button.setEnabled(ready and initial_supply)
        logistics_phase = initial_supply or substep in ("initial_administration", "combat_declare_all_attacks")
        self.logistics_button.setVisible(logistics_phase)
        self.logistics_button.setEnabled(ready and logistics_phase)
        replacements_phase = substep == "initial_administration"
        self.replacements_button.setVisible(replacements_phase)
        self.replacements_button.setEnabled(ready and replacements_phase)
        self.field_maintenance.setVisible(substep == FIELD_PHASE)
        self.field_maintenance.setEnabled(ready and substep == FIELD_PHASE)
        declaring = substep == "combat_declare_all_attacks"
        self.declare_button.setText("Cancel Target Selection" if self.view.attack_target_items else "Declare Attack")
        self.declare_button.setEnabled(ready and declaring and bool(self.view.ground_attack_findings()))
        can_resolve = ready and substep == "combat_resolution" and bool(pending_ground_attacks(state))
        self.combat_odds_button.setEnabled(can_resolve)
        self.surprise_button.setEnabled(can_resolve and bool(self.surprise_targets()))
        self.amphibious_surprise_button.setEnabled(can_resolve and bool(self.surprise_targets()))
        self.recce_button.setEnabled(can_resolve and bool(self.recce_targets()))
        for button in self.combat_result_buttons:
            button.setEnabled(can_resolve)
        if can_roll_weather:
            primary = self.roll_weather_button
        elif can_check:
            primary = self.initiative_button
        elif ready and substep == "air_return" and AirRecovery(self.view).pending():
            primary = self.air_return_button
        elif ready and substep == "end_player_turn" and self.end_turn_button.isEnabled() and handoff(self.view)[1] is None:
            primary = self.end_turn_button
        elif initial_supply and ready:
            primary = self.supply_review_button
        elif ready and (orders := movement_orders(self.view)) is not None and orders.current is not None:
            primary = self.movement_orders_button
        elif self.declare_button.isEnabled():
            primary = self.declare_button
        elif can_resolve:
            primary = self.combat_odds_button
        else:
            primary = self.advance_button
        if primary is not self.active_primary:
            for button, active in ((self.active_primary, False), (primary, True)):
                if button is not None:
                    button.setProperty("primary", active)
                    button.style().unpolish(button)
                    button.style().polish(button)
                    button.update()
            self.active_primary = primary

    def refresh(self, *_):
        state = self.view.turn_state
        sub = current_substep(state)
        notices = optional_rule_notices(state["rules_profile"]["options"])
        self.options_button.setToolTip("\n".join(notices))
        self.options_notice.setText(f"{len(notices)} optional-rule notices · see Optional Rules")
        self.options_notice.setVisible(bool(notices))
        naval_air = naval_air_status(self.view)
        self.naval_air_notice.setText("\n".join(naval_air[:4]))
        self.naval_air_notice.setToolTip("\n".join(naval_air))
        self.naval_air_notice.setVisible(bool(naval_air))
        phasing = phasing_side(state).title()
        non_phasing = non_phasing_side(state).title()

        self.calendar_label.setText(turn_label(state).split(" (GT ", 1)[0])
        game_turn = f"Game turn {state['game_turn']}"
        if state.get("at_game_turn_start"):
            self.sides_label.setText(
                f"{game_turn} · Order: {phasing}, then {non_phasing}"
            )
        else:
            player_num = state["player_turn_index"] + 1
            self.sides_label.setText(
                f"{game_turn} · Player turn {player_num} of 2 · {phasing} phasing"
            )

        check = state.get("initiative_check")
        initiative = initiative_rule(state)
        weather_needed = state["at_game_turn_start"] and not state["weather_determined"]
        initiative_pending = state["at_game_turn_start"] and state["weather_determined"] and initiative and not check
        self.roll_weather_button.setVisible(weather_needed)
        self.manual_weather_button.setVisible(weather_needed)
        self.local_weather_button.setVisible(state["weather_determined"])
        self.local_weather_button.setEnabled(bool(self.view.board_records) and not self.view.history_blocked())
        self.regional_ice_button.setVisible(state["at_game_turn_start"] and state["weather_determined"])
        self.regional_ice_button.setEnabled(bool(self.view.board_records) and not self.view.history_blocked())
        self.initiative_button.setVisible(bool(initiative_pending))
        self.initiative_label.setVisible(state["at_game_turn_start"] and bool(check or initiative_pending))
        if check:
            result = check["percentile"]
            self.initiative_label.setText(
                f"{check['rule']}: {result if result is not None else 'no roll required'}. {phasing} moves first."
            )
        elif initiative:
            self.initiative_label.setText(
                f"Review the location and ownership evidence for Rule {initiative}."
            )

        ws = state["weather_state"]
        if not ws.get("zones"):
            self.weather_summary.setText(
                "Weather not rolled yet for this Game Turn. Roll 2D10 before starting Player Turn 1."
            )
        else:
            last = ws.get("last_roll") or {}
            lines = [
                f"Rolled Temp={last.get('temperature_die', '?')}, Weather={last.get('weather_die', '?')}:"
            ]
            for code in ("A", "SA", "CC", "GP", "ST", "HC"):
                rec = ws["zones"].get(code)
                if not rec:
                    continue
                extras = []
                if rec["snow"]:
                    extras.append("Snow")
                if rec["mud"]:
                    extras.append("Mud")
                if rec["flooding"]:
                    extras.append("Flood")
                if rec["frozen_tier"] == 1:
                    extras.append("Swamps Frozen")
                elif rec["frozen_tier"] >= 2:
                    extras.append("Rivers/Lakes Frozen")
                suffix = f" [{'/'.join(extras)}]" if extras else ""
                lines.append(
                    f"  {code}: {WEATHER_LABELS[rec['weather']]} / {TEMPERATURE_LABELS[rec['temperature']]} ({rec['sea_condition']}){suffix}"
                )
            self.weather_summary.setText("\n".join(lines))

        if self.view.selected_hex_key is not None:
            hex_res = self.view.evaluate_hex_weather(self.view.selected_hex_key)
            self.hex_weather_label.setText(f"Selected Hex: {hex_res['explanation']}")
        else:
            self.hex_weather_label.setText("")
        self.hex_weather_label.setVisible(self.view.selected_hex_key is not None)

        self.phase_title.setText(sub["phase"])
        self.substep_title.setText(self.step_title(sub))
        self.acting_label.setText(f"Acting · {acting_label(self.view)}")
        self.citation_label.setText(
            f"R16a {sub['rule']} · printed p{sub['printed_page']} / PDF p{sub['pdf_page']}"
        )
        if sub["substep_id"] == "reaction_movement":
            self.citation_label.setText(
                self.citation_label.text() + "\nChoose a cleared combat or recorded overrun hex and confirm the counter is un-isolated."
            )
        if sub["substep_id"] == "pursuit_movement":
            self.citation_label.setText(
                self.citation_label.text() + "\nEligible counters can select Road Pursuit in the stack inspector."
            )
        substep = sub["substep_id"]
        declaring = substep == "combat_declare_all_attacks"
        resolving = substep == "combat_resolution"
        self.combat_box.setVisible(sub["phase"] == "Combat Phase")
        self.declare_button.setVisible(declaring)
        self.combat_odds_button.setVisible(resolving)
        self.surprise_button.setVisible(resolving and bool(self.surprise_targets()))
        self.amphibious_surprise_button.setVisible(resolving and bool(self.surprise_targets()))
        self.recce_button.setVisible(resolving and bool(self.recce_targets()))
        self.carpet_review_button.setVisible(substep == "initial_air_and_naval_coop" and carpet_review_due(self.view))
        self.carpet_review_button.setEnabled(not self.view.history_blocked())
        end_active = substep in ("air_return", "end_player_turn") and bool(self.view.board_records)
        self.air_return_button.setVisible(end_active and substep == "air_return")
        self.air_return_button.setEnabled(end_active and not self.view.history_blocked())
        self.end_turn_button.setVisible(end_active and substep == "end_player_turn")
        self.end_turn_button.setEnabled(end_active and not self.view.history_blocked())
        guided_combat = combat_orders(self.view) is not None
        self.combat_orders_button.setVisible(guided_combat and bool(pending_ground_attacks(self.view.turn_state)))
        self.combat_orders_button.setEnabled(not self.view.history_blocked())
        self.cas_button.setVisible(substep == "combat_cas_and_carpet_bombing" and not guided_combat)
        guided_movement = movement_orders(self.view) is not None
        self.air_qm_fighters_button.setVisible(self.can_intercept_air_qm(substep))
        self.air_qm_fighters_button.setEnabled(not self.view.history_blocked())
        self.movement_orders_button.setText("Pursuit Orders…" if substep == "pursuit_movement" else "Movement Orders…")
        self.movement_orders_button.setVisible(guided_movement)
        self.movement_orders_button.setEnabled(not self.view.history_blocked())
        self.airbase_strike_button.setVisible(substep == "movement_pre_airbase_attacks" and not guided_movement)
        self.infrastructure_strike_button.setVisible(substep in ("movement_naval_segments", "movement_ground_and_air")
                                                    or substep == "pursuit_movement" and (
                                                        not guided_movement or movement_orders(self.view).current is not None))
        self.infrastructure_strike_button.setEnabled(not self.view.history_blocked())
        self.airborne_button.setVisible(substep in (*AIRBORNE_PLANNING, *CRASH_WINDOWS))
        self.airborne_button.setEnabled(not self.view.history_blocked())
        self.airbase_strike_button.setEnabled(not self.view.history_blocked())
        self.cas_button.setEnabled(bool(pending_ground_attacks(self.view.turn_state)) and not self.view.history_blocked())
        for button in self.combat_result_buttons:
            button.setVisible(resolving)
        if state["at_game_turn_start"]:
            following = f"Player turn 1 · {self.step_title(PLAYER_TURN_SUBSTEPS[0])}"
        elif state["substep_index"] + 1 < len(PLAYER_TURN_SUBSTEPS):
            following = self.step_title(PLAYER_TURN_SUBSTEPS[state["substep_index"] + 1])
        elif state["player_turn_index"] == 0:
            following = f"{non_phasing} player turn · {self.step_title(PLAYER_TURN_SUBSTEPS[0])}"
        else:
            following = "Game Turn Start"
        self.next_label.setText(f"Next · {following}")
        if sub["phase"] == "Combat Phase":
            declared = len(state["declared_attacks"])
            pending = len(pending_ground_attacks(state))
            instructions = (
                "Check attack eligibility in the rules, then select and declare each attacking counter before advancing." if declaring
                else "Resolve combat using the rulebook, then record each outcome." if resolving
                else "Attack declarations are closed."
            )
            self.combat_summary.setText(f"{declared} targets declared · {pending} awaiting resolution\n{instructions}")

        soviet_breakout = False
        if substep == "movement_ground_and_air" and phasing == "Allied":
            records = politics_history(self.view)
            soviet_breakout = bool(active_order_227(records) or active_order_270(records, state["game_turn"]))
        rows = reminder_rows(self.view, sub, soviet_breakout)
        existing = [(item.data(Qt.ItemDataRole.UserRole), item.text(), item.checkState() == Qt.CheckState.Checked)
                    for index in range(self.reminders_list.count()) if (item := self.reminders_list.item(index))]
        if existing != rows:
            self.reminders_list.blockSignals(True)
            self.reminders_list.clear()
            for key, reminder, checked in rows:
                item = QListWidgetItem(reminder)
                item.setData(Qt.ItemDataRole.UserRole, key)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
                self.reminders_list.addItem(item)
            self.reminders_list.blockSignals(False)

        overstacked, unknown = self.view.audit_campaign_stacking()
        if overstacked:
            self.stacking_audit_label.setText(
                f"Stacking Warning: {len(overstacked)} hex(es) exceed phase-end limits "
                f"({', '.join(overstacked[:4])})."
            )
        elif unknown:
            self.stacking_audit_label.setText(
                f"Stacking Note: {len(unknown)} occupied hex(es) have unverified terrain/counters."
            )
        else:
            self.stacking_audit_label.setText(
                "Stacking Status: All occupied verified hexes are within limits."
            )

        self.refresh_controls()

    def record_reminder(self, item):
        key, text = item.data(Qt.ItemDataRole.UserRole), item.text()
        if not record_reminder(self.view, key, text, item.checkState() == Qt.CheckState.Checked):
            self.refresh()

    @staticmethod
    def step_title(substep):
        title = re.sub(r"^\d[\da-z.-]*(?: & [\da-z.-]+)?\s+", "", substep["title"])
        return title.removesuffix(" (Both Sides)")

    def roll_weather_auto(self, *_):
        try:
            self.view.roll_turn_weather()
        except ValueError as error:
            QMessageBox.warning(self, "Cannot Roll Weather", str(error))

    def record_initiative(self, *_):
        rule = initiative_rule(self.view.turn_state)
        if rule is None:
            return
        dialog = InitiativeReviewDialog(rule, phasing_side(self.view.turn_state),
                                        self.view.initiative_location_evidence(), self)
        if not dialog.exec():
            return
        try:
            self.view.record_turn_initiative(dialog.confirmed_evidence(), manual_faces=dialog.manual_faces())
        except ValueError as error:
            QMessageBox.warning(self, "Cannot Check Initiative", str(error))

    def roll_weather_manual(self, *_):
        dialog = ManualWeatherDiceDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.view.roll_turn_weather(manual_faces=dialog.faces())
        except ValueError as error:
            QMessageBox.warning(self, "Cannot Record Weather Dice", str(error))

    def roll_weather_subzone(self, *_):
        from rules.weather import parse_climate_zone_parts

        props = self.view.map_definitions.get(self.view.selected_hex_key, {})
        _, current = parse_climate_zone_parts(props.get("weather_zone", ""))
        code, accepted = QInputDialog.getText(self, "Subzone Weather", "Numbered climate subzone", text=current or "")
        if accepted:
            try:
                self.view.roll_local_weather(code)
            except ValueError as error:
                QMessageBox.warning(self, "Cannot Roll Subzone Weather", str(error))

    def open_regional_ice(self, *_):
        from game.regional_ice_dialog import RegionalIceDialog

        RegionalIceDialog(self.view, self).exec()

    def advance_clicked(self, *_):
        if not self.view.board_records:
            if self.view.window() and self.view.window().statusBar():
                self.view.window().statusBar().showMessage("Load the campaign before advancing the phase.")
            return
        if self.view.history_blocked():
            if self.view.window() and self.view.window().statusBar():
                self.view.window().statusBar().showMessage("Finish counter movement or turn off mapping tools before advancing the phase.")
            return
        if current_substep(self.view.turn_state)["substep_id"] in INITIAL_TASKS:
            InitialPhaseDialog(self.view, self).exec()
            return
        try:
            self.view.advance_turn_phase()
        except StackingReviewRequired as review:
            if StackingReviewDialog(review.findings, self).exec():
                try:
                    self.view.advance_turn_phase(stacking_review=review.findings)
                except ValueError as error:
                    QMessageBox.warning(self, "Cannot Advance Phase", str(error))
        except ValueError as error:
            QMessageBox.warning(self, "Cannot Advance Phase", str(error))

    def declare_attack(self, *_):
        if self.view.attack_target_items:
            self.view.cancel_ground_attack_selection()
            self.view.window().statusBar().showMessage("Attack selection cancelled.")
        else:
            self.view.begin_ground_attack_selection()

    def record_overrun(self, *_):
        key = self.view.selected_hex_key
        if key is None:
            return
        ref = self.view.mapped_hex_reference(key)
        if QMessageBox.question(self, "Record Cleared Overrun",
                                f"Confirm an overrun in this Movement Phase cleared {ref} under Rule 7.E.") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.view.record_selected_cleared_overrun()
        except ValueError as error:
            QMessageBox.warning(self, "Cannot Record Overrun", str(error))

    def resolve_overrun(self, *_):
        opportunities = self.view.overrun_opportunities()
        if not opportunities:
            return
        dialog = GroundOverrunDialog(self.view, opportunities, self)
        if not dialog.exec():
            return
        plan, roll = dialog.plan, dialog.roll
        try:
            required, annihilate = plan.losses(roll)
            retreat = None
            selections = {}
            if plan.retreat_first:
                retreat = CombatRetreatPlan(
                    self.view, plan.attack_id, plan.target, non_phasing_side(plan.turn),
                    plan.definitions, plan.defenders, losses={"counter_changes": []}, allows_escorts=False,
                )
                retreat.advance_allowed = False
                movement = GroundCombatRetreatDialog(retreat, self)
                movement.setWindowTitle("Retreat Before Overrun")
                if not movement.exec():
                    return
            elif required and required < plan.attacking_sp:
                candidates = self.view.combat_casualty_options(
                    plan.attackers, plan.definitions, decisive=True, annihilated=annihilate,
                )
                casualties = DecisiveCasualtyDialog(
                    "Overrun", f"Roll {roll['value']}. Choose {format_fraction(required)} SP of attacker losses.",
                    [option for option in candidates if option.full_loss], self, required=required,
                )
                if not casualties.exec():
                    return
                selections = casualties.selections()
            result = (f"Roll {roll['value']}. Attacker losses: {format_fraction(required)} SP." if roll
                      else "No attacker loss roll required.")
            defenders = ("The defenders retain the hex without losses." if plan.defenders_hold else
                         "The defenders retreat before combat." if retreat else "The defending force is annihilated.")
            if QMessageBox.question(self, "Apply Ground Overrun", f"{result} {defenders} Apply this overrun?",
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                                    QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
                return
            self.view.apply_ground_overrun(plan, roll, selections, retreat=retreat)
        except (ValueError, ZeroDivisionError) as error:
            QMessageBox.warning(self, "Cannot Apply Ground Overrun", str(error))

    def choose_ground_attack(self, attacks=None):
        if attacks is None:
            attacks = pending_ground_attacks(self.view.turn_state)
        if not attacks:
            return None
        if len(attacks) == 1:
            return attacks[0]
        choices = [f"{i}. {self.view.hex_reference(tuple(a['target_hex']))} ({a['target_hex'][0]})"
                   for i, a in enumerate(attacks, 1)]
        choice, accepted = QInputDialog.getItem(self, "Resolve Declared Target", "Target hex", choices, editable=False)
        return attacks[choices.index(choice)] if accepted else None

    def surprise_targets(self):
        return [attack for attack in pending_ground_attacks(self.view.turn_state)
                if not recorded_tactical_surprise(self.view, attack)]

    def roll_tactical_surprise(self):
        attack = self.choose_ground_attack(self.surprise_targets())
        if attack is None:
            return
        try:
            airborne = airborne_surprise_options(self.view, attack)
            if airborne or amphibious_surprise_options(self.view, attack):
                row = resolve_airborne_surprise(self.view, attack["attack_id"])
            else:
                commandos, _, modifier = ground_surprise_plan(self.view, attack)
                summary = (f"Commando attempt at {modifier:+d} on the Success Table. Failure costs 0 combat DRM."
                           if commandos else "Regular ground attempt. Failure applies −4 combat DRM.")
                if QMessageBox.question(self, "Attempt Tactical Surprise", f"{summary}\nRoll now?",
                                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                        QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                    return
                row = resolve_ground_surprise(self.view, attack["attack_id"])
        except ValueError as error:
            QMessageBox.warning(self, "Cannot Roll Tactical Surprise", str(error))
            return
        QMessageBox.information(self, "Tactical Surprise",
                                f"D10 {row['roll']['value']} {row['modifier']:+d}. "
                                f"Combat DRM {row['combat_drm']:+d}.")

    def recce_targets(self):
        return [attack for attack in pending_ground_attacks(self.view.turn_state)
                if (review := recce_combat(self.view, attack)) and review["outcome"] == "contested"]

    def roll_reviewed_amphibious_surprise(self):
        attack = self.choose_ground_attack(self.surprise_targets())
        if not attack:
            return
        definitions = ("Assault", "Raid", "Tactical landing")
        kind, accepted = QInputDialog.getItem(self, "Amphibious Surprise", "Reviewed landing type",
                                              definitions, editable=False)
        if not accepted:
            return
        counters = {f"{self.view.units[uid]['name']} ({index})": uid
                    for index, uid in enumerate(attack["attacker_ids"], 1) if uid in self.view.units}
        if not counters:
            return
        unit, accepted = QInputDialog.getItem(self, "Amphibious Surprise", "Participating landing counter",
                                              list(counters), editable=False)
        if not accepted:
            return
        conditions, accepted = QInputDialog.getItem(
            self, "Amphibious Surprise", "Water and sea condition at the time of landing",
            ("Select conditions", *AMPHIBIOUS_LANDING_CONDITIONS), editable=False)
        if not accepted:
            return
        source, accepted = QInputDialog.getText(self, "Amphibious Surprise", "Evidence for the same-turn landing")
        if not accepted:
            return
        try:
            row = resolve_airborne_surprise(self.view, attack["attack_id"], reviewed_landing=(
                counters[unit], {"Assault": "assault", "Raid": "raid", "Tactical landing": "tactical"}[kind], source),
                landing_conditions=conditions)
        except ValueError as error:
            QMessageBox.warning(self, "Cannot Roll Amphibious Surprise", str(error))
            return
        QMessageBox.information(self, "Amphibious Surprise",
                                f"D10 {row['roll']['value']} {row['modifier']:+d}. Combat DRM {row['combat_drm']:+d}.")

    def roll_ground_recce(self):
        attack = self.choose_ground_attack(self.recce_targets())
        if attack is None:
            return
        try:
            row = resolve_recce(self.view, attack["attack_id"])
        except ValueError as error:
            QMessageBox.warning(self, "Ground Reconnaissance", str(error))
            return
        outcome = {
            "attacker": "Attacker CEV +0.1.", "defender": "Attacker CEV −0.2.",
            "losses": f"Removed {len(row['counter_changes'])} standalone recce counters. Recalculate with the remaining force.",
            "none": "No combat effect.",
        }[row["outcome"]]
        QMessageBox.information(self, "Ground Reconnaissance", f"D10 {row['roll']['value']} · {outcome}")

    def record_combat(self, *_, attack=None, chart=None):
        attack = attack or self.choose_ground_attack()
        if attack is None:
            return
        outcome, accepted = QInputDialog.getText(
            self, "Record Manual Outcome", "Enter the result after applying losses and retreats.",
            text=chart["result"] if chart else "",
        )
        if accepted:
            try:
                attack_id = attack["attack_id"]
                advance_ids = []
                defender_retreated = False
                _, options, issue = self.view.combat_advance_options(attack_id)
                if not issue and any(not reason for reason in options.values()):
                    dialog = QDialog(self)
                    dialog.setWindowTitle("Finish Combat Result")
                    layout = QVBoxLayout(dialog)
                    advance = CombatAdvanceChoices(self.view, attack_id, parent=dialog)
                    advance.populate()
                    layout.addWidget(advance)
                    retreat = QCheckBox("Combat forced a defending retreat. Reduce printed works if an attacker advances.")
                    layout.addWidget(retreat)
                    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
                    buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Record Result")
                    buttons.accepted.connect(dialog.accept)
                    buttons.rejected.connect(dialog.reject)
                    advance.choices.itemChanged.connect(
                        lambda *_: buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(advance.validate_selection())
                    )
                    layout.addWidget(buttons)
                    if not dialog.exec():
                        return
                    advance_ids = advance.selected_ids()
                    defender_retreated = retreat.isChecked()
                self.view.complete_manual_ground_combat(attack_id, outcome, advance_ids=advance_ids, chart=chart,
                                                        defender_retreated=defender_retreated)
            except ValueError as error:
                QMessageBox.warning(self, "Cannot Record Combat", str(error))

    def apply_attacker_losses(self, result, *, attack=None, hold=False, retreated_points=None, chart=None):
        attack = attack or self.choose_ground_attack()
        if attack is None:
            return
        attack_id = attack["attack_id"]
        if result in ("QR", "HR", "QH", "HQ", "DQ", "DH") and self.resolve_stavka_if_denied(
            attack_id, result, chart=chart, retreated_points=retreated_points,
        ):
            return
        try:
            target, _, defending_points, options = self.view.combat_attacker_loss_context(attack_id)
            defenders = []
            political_police = False
            if result in ("QH", "HQ", "DQ", "DH"):
                _, _, definitions, defending_ids = self.view.combat_retreat_context(attack_id)
                defenders = self.view.combat_casualty_options(defending_ids, definitions, battle_hex=target)
                political_police = self.view.combat_political_police(attack_id, definitions, defending_ids)
            dialog = GroundCombatLossDialog(self.view.hex_reference(target), defending_points, options, self,
                                            result=result, previously_retreated=self.view.recorded_retreat_sp(target),
                                            defender_options=defenders, hold=hold, political_police=political_police)
            if retreated_points is not None:
                dialog.retreated.setText(retreated_points)
            if not dialog.exec():
                return
            if result in ("QR", "HR", "QH", "HQ", "DQ", "DH"):
                plan = self.view.plan_combat_retreat(attack_id, result=result,
                                                    retreated_points=dialog.retreated.text(), selections=dialog.selections(),
                                                    defender_selections=dialog.defender_selections(), hold=hold)
                if hold:
                    self.view.apply_combat_retreat(plan, chart=chart)
                else:
                    self.resolve_retreat_plan(plan, chart=chart)
            else:
                self.view.apply_combat_attacker_losses(attack_id, result, dialog.retreated.text(),
                                                      dialog.selections(), chart=chart)
        except (ValueError, ZeroDivisionError) as error:
            QMessageBox.warning(self, f"Cannot Apply {result} Losses", str(error))

    def apply_defender_retreat(self, *_, attack=None, chart=None):
        attack = attack or self.choose_ground_attack()
        if attack is None:
            return
        if self.resolve_stavka_if_denied(attack["attack_id"], "DR", chart=chart):
            return
        try:
            plan = self.view.plan_combat_retreat(attack["attack_id"])
            self.resolve_retreat_plan(plan, chart=chart)
        except ValueError as error:
            QMessageBox.warning(self, "Cannot Apply Defender Retreat", str(error))

    def resolve_retreat_plan(self, plan, *, chart=None):
        dialog = GroundCombatRetreatDialog(plan, self)
        if dialog.exec():
            self.view.apply_combat_retreat(plan, advance_ids=dialog.advance.selected_ids(), chart=chart)

    def resolve_stavka_if_denied(self, attack_id, result, *, chart=None, retreated_points=None, decisive=None):
        record = recorded_combat_withdrawal(self.view, attack_id)
        if record is None or record["roll"]["value"] < 4:
            return False
        labels = {
            "axis_crt": "Ordinary Axis losses", "soviet_crt": "Ordinary Soviet losses",
            "axis_order": "Additional Axis losses among non-artillery, non-support units",
            "soviet_order": "Additional Soviet losses",
        }
        try:
            plan = StavkaCombat(self.view, attack_id, result, retreated_points, decisive=decisive)
            for _ in plan.requirements:
                stage, required, options = plan.choices()
                selections = {}
                if required:
                    dialog = DecisiveCasualtyDialog("Order No. 270", labels[stage], options, self, required=required)
                    if not dialog.exec():
                        return True
                    selections = dialog.selections()
                plan.stage(selections)
            advance_ids = []
            if all(uid not in plan.units for uid in plan.defenders):
                dialog = QDialog(self)
                dialog.setWindowTitle("Order No. 270 · Resolve Advance")
                layout = QVBoxLayout(dialog)
                advance = CombatAdvanceChoices(self.view, attack_id, units=plan.units, parent=dialog)
                advance.populate()
                layout.addWidget(advance)
                buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
                layout.addWidget(buttons)
                buttons.accepted.connect(dialog.accept)
                buttons.rejected.connect(dialog.reject)
                confirm = buttons.button(QDialogButtonBox.StandardButton.Ok)
                confirm.setEnabled(advance.validate_selection())
                advance.choices.itemChanged.connect(lambda *_: confirm.setEnabled(advance.validate_selection()))
                if not dialog.exec():
                    return True
                advance_ids = advance.selected_ids()
            plan.commit(advance_ids=advance_ids, chart=chart)
        except ValueError as error:
            QMessageBox.warning(self, "Cannot Apply Order No. 270", str(error))
        return True

    def choose_decisive_result(self, *_):
        attack = self.choose_ground_attack()
        if attack is None:
            return
        result, accepted = QInputDialog.getItem(self, "Choose Combat Result", "Recorded CRT result",
                                               DECISIVE_GROUND_RESULTS, editable=False)
        if accepted:
            self.resolve_decisive_result(result, attack=attack)

    def resolve_decisive_result(self, result, *, attack, chart=None):
        try:
            plan = self.view.plan_decisive_combat(attack["attack_id"], result)
            decision = plan.decisive
            loser = decision["loss_side"]
            sides = ("attacker", "defender") if loser == "both" else (loser,)
            options = [self.view.ice_initial_casualty(option) for side in sides for option in plan.forces[side]]
            force = "Both forces" if loser == "both" else f"The {loser}"
            summary = (f"Attacker {format_fraction(decision['attacking_sp'])} SP. "
                       f"Contributing defender {format_fraction(decision['contributing_defending_sp'])} SP. "
                       f"{force} must take the elimination result.")
            if result == "DA":
                summary += " All defending ground counters are destroyed and generate no combat replacements."
            draft = DecisiveCasualtyDialog(result, summary, options, self)
            if not draft.exec():
                return
            required = self.view.stage_decisive_eliminations(plan, draft.selections())
            reciprocal = {}
            if required:
                other = "defender" if loser == "attacker" else "attacker"
                options = [option for option in plan.forces[other] if option.full_loss]
                summary = f"The {other} takes {format_fraction(required)} SP based on actual contributing losses."
                draft = DecisiveCasualtyDialog(result, summary, options, self, required=required)
                if not draft.exec():
                    return
                reciprocal = draft.selections()
            retire = False
            if (result == "HX" and loser == "attacker"
                    and not any(uid in plan.units for uid in decision["attacker_ids"])):
                ruling, accepted = QInputDialog.getItem(
                    self, "HX Defender Election", "The attacker was eliminated. Choose the defender's action.",
                    ("Retain the hex", "Retreat"), editable=False,
                )
                if not accepted:
                    return
                retire = ruling == "Retreat"
            self.view.finish_decisive_plan(plan, required, reciprocal, defender_retires=retire)
            if plan.decisive["loss_side"] == "defender" and plan.pending and self.resolve_stavka_if_denied(
                attack["attack_id"], result, chart=chart, decisive=plan,
            ):
                return
            self.resolve_retreat_plan(plan, chart=chart)
        except (ValueError, ZeroDivisionError) as error:
            QMessageBox.warning(self, f"Cannot Apply {result}", str(error))

    def open_combat_preview(self, *_):
        targets = []
        attacks = pending_ground_attacks(self.view.turn_state)
        awaiting_recce = self.recce_targets()
        if attacks and len(attacks) == len(awaiting_recce):
            QMessageBox.information(self, "Ground Reconnaissance", "Resolve contested ground reconnaissance before previewing these attacks.")
            return
        awaiting_surprise = [attack for attack in self.surprise_targets() if airborne_surprise_options(self.view, attack)]
        if attacks and len(awaiting_surprise) == len(attacks):
            QMessageBox.information(self, "Airborne Tactical Surprise", "Use Attempt Tactical Surprise before previewing these attacks.")
            return
        if attacks and self.view.board_records and not self.view.history_blocked():
            for attack in attacks:
                if attack in awaiting_surprise or attack in awaiting_recce:
                    continue
                try:
                    require_attack_resolution(self.view, attack["attack_id"])
                except ValueError:
                    continue
                key = tuple(attack["target_hex"])
                label = f"{self.view.hex_reference(key)} ({key[0]})"
                try:
                    edges = self.view.ground_attacker_edges(attack)
                except ValueError:
                    edges = None
                units = [self.view.units.get(unit_id, {}) for unit_id in attack["attacker_ids"]]
                statuses = tuple(self.view.ground_supply_status(unit) for unit in units)
                factors = self.view.ground_combat_factors(attack, edges=edges)
                try:
                    previously_retreated = self.view.recorded_retreat_sp(key)
                except ValueError:
                    previously_retreated = None
                try:
                    defending_points = self.view.combat_defending_points(key)
                except ValueError:
                    defending_points = None
                sides = set(edges.values()) if edges is not None else None
                full_supply = self.view.ground_combat_factors(attack, edges=edges, assume_full_supply=True)
                works = FieldWorks(self.view)
                level = works.level(key)
                recompute = partial(self.view.ground_combat_factors, attack, edges=edges)
                combined = recompute if factors.fortification_ruling_required else None
                names = {nation: row["name"] for nation, row in self.view.campaign_identity().nations.items()}
                targets.append(DeclaredCombatTarget(label, sides, statuses, factors, previously_retreated,
                                                    defending_points, full_supply, attack["attack_id"],
                                                    partial(self.view.hq_retreat_warning, attack["attack_id"]),
                                                    level, combined, recompute, names))
        dialog = GroundCombatOddsDialog(self, declared_targets=targets)
        if not dialog.exec():
            return
        target = dialog.target_choice.currentData()
        attack = next((attack for attack in pending_ground_attacks(self.view.turn_state)
                       if target and attack["attack_id"] == target.attack_id), None)
        if attack is None or not dialog.apply_result.isEnabled():
            return
        code = dialog.calculated_result
        chart = dialog.chart_record()
        if code == "DR":
            self.apply_defender_retreat(attack=attack, chart=chart)
        elif code in DECISIVE_GROUND_RESULTS:
            self.resolve_decisive_result(code, attack=attack, chart=chart)
        elif code not in GROUND_COMBAT_LOSS_RESULTS:
            self.record_combat(attack=attack, chart=chart)
        else:
            self.apply_attacker_losses(code, attack=attack, hold=dialog.defender_holds.isChecked(),
                                       retreated_points=dialog.retreated_points.text().strip() or "0", chart=chart)

    def open_options(self, *_):
        if not self.view.board_records or self.view.history_blocked():
            return
        OptionalRulesDialog(self.view, self).exec()

    def can_intercept_air_qm(self, substep):
        from game.air_qm_fighters import AirQMFighters
        from rules.air_quartermaster import AIR_QM_ATTACK_WINDOW

        site = self.view.selected_hex_key
        return bool(substep == AIR_QM_ATTACK_WINDOW and site is not None and any(AirQMFighters(self.view, site).deliveries()))

    def open_air_qm_fighters(self):
        from game.air_qm_interdiction_dialog import AirQMFighterDialog

        if self.can_intercept_air_qm(self.view.movement_window()[2]):
            AirQMFighterDialog(self.view, self.view.selected_hex_key, self).exec()

    def open_supply_review(self, *_):
        if self.supply_review_button.isEnabled():
            SupplyReviewDialog(self.view, self).exec()
