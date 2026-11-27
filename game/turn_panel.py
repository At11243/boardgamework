"""Guided Turn Sequence dock widget, Weather Roll UI, and Optional Rules dialog."""
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from fractions import Fraction
from functools import partial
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

from rules.foundations import OPTIONAL_RULES_REGISTRY, format_fraction, to_fraction, validate_rules_profile
from rules.combat_modifiers import GroundCombatFactors
from game.dice_dialog import show_dice_reveal
from rules.dice import roll_dice
from rules.combat_odds import (
    GROUND_COMBAT_LOSS_RESULTS,
    concentric_attack_modifier,
    ground_combat_losses,
    ground_combat_odds,
    ground_combat_row,
    ground_combat_result,
    validate_combat_loss_selection,
)
from rules.turn_sequence import (
    GROUND_SUPPLY_STATES,
    PLAYER_TURN_SUBSTEPS,
    current_substep,
    initiative_rule,
    non_phasing_side,
    phasing_side,
    pending_ground_attacks,
    turn_label,
)
from rules.weather import TEMPERATURE_LABELS, WEATHER_LABELS
from game.supply_review import SupplyReviewDialog
from game.logistics_dialog import LogisticsDialog
from game.window_style import rule_dialog_layout


class OptionalRulesDialog(QDialog):
    """Configure campaign rules profile and optional rules (F01, F06)."""

    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.profile = deepcopy(view.turn_state["rules_profile"])
        self.setWindowTitle("Campaign Rules Profile & Optional Rules")
        self.resize(560, 480)

        layout = QVBoxLayout(self)
        header = QLabel(
            f"Governing Rulebook: TSWW v{self.profile['governing_edition']} | "
            f"Charts: v{self.profile['charts_edition']}\n"
            "Combat Declaration Policy: Declare all attacks before resolving any (SRC-02).\n"
            "Fraction Policy: Retain exact fractions unless a mechanic specifies otherwise (Rule 2.A)."
        )
        header.setWordWrap(True)
        layout.addWidget(header)

        form = QFormLayout()
        layout.addLayout(form)
        self.controls = {}

        for key, spec in OPTIONAL_RULES_REGISTRY.items():
            src = spec["source"]
            citation = f"{src['document']} {src['rule']} (p{src['printed_page']} / PDF p{src['pdf_page']})"
            current_val = self.profile["options"].get(key, spec["default"])

            if "modes" in spec:
                combo = QComboBox()
                for mode in spec["modes"]:
                    combo.addItem(mode.replace("_", " ").title(), mode)
                combo.setCurrentIndex(spec["modes"].index(current_val))
                combo.setToolTip(citation)
                form.addRow(f"{spec['name']} ({src['rule']})", combo)
                self.controls[key] = ("modes", combo)
            else:
                checkbox = QCheckBox(citation)
                checkbox.setChecked(bool(current_val))
                form.addRow(spec["name"], checkbox)
                self.controls[key] = ("bool", checkbox)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.save_profile)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def save_profile(self):
        updated = deepcopy(self.profile)
        for key, (kind, widget) in self.controls.items():
            if kind == "modes":
                updated["options"][key] = widget.currentData()
            else:
                updated["options"][key] = widget.isChecked()
        try:
            validated = validate_rules_profile(updated)
        except ValueError as error:
            QMessageBox.warning(self, "Invalid Rules Profile", str(error))
            return
        self.view.turn_state["rules_profile"] = validated
        self.view.turn_changed.emit()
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
        self.calculated_result = None
        self.retreat_warnings = {}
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
            chart_layout.addLayout(factor_buttons)
        else:
            for button in (self.factor_details, self.load_factors):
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
        round_down = self.round_down.isChecked()
        self.percentile.setEnabled(not round_down)
        self.percentile_roll.setEnabled(not round_down)
        if not self.attack.text().strip() or not self.defence.text().strip():
            self.result.setText("Enter both adjusted strengths.")
            self.refresh_crt_result()
            return
        try:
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
            else:
                messages.append(f"A percentile roll of {odds.threshold} or less uses {upper}. Higher rolls use {lower}.")
        if odds.column is not None:
            messages.insert(0, f"Use CRT column {self.column_label(odds.column)}.")
        self.result.setText(" ".join(messages))
        self.crt_column = odds.column
        self.refresh_crt_result()

    @staticmethod
    def column_label(odds):
        return f"{odds.numerator}:{odds.denominator}"

    def current_factors(self, target):
        if target is None:
            return None
        if self.assume_supply.isChecked() and target.full_supply_factors is not None:
            return target.full_supply_factors
        return target.factors

    def refresh_target(self):
        target = self.target_choice.currentData()
        self.assume_supply.setEnabled(target is not None and target.full_supply_factors is not None)
        factors = self.current_factors(target)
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
        supply_statuses = set(target.supply_statuses) if target is not None else set()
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
            if self.assume_supply.isEnabled() and self.assume_supply.isChecked():
                notes.append("Full supply assumed for units with no recorded status.")
            if factors is not None:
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
        self.round_down.setChecked(bool(supply_statuses) and supply_statuses <= round_down_statuses)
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
        if not face:
            self.row_result.setText("Enter the combat die face to find the CRT row.")
            self.refresh_crt_result()
            return
        try:
            modifier = int(self.modifier.text().strip() or "0") + concentric + sum(value for _, value in calculated)
            adjusted, row = ground_combat_row(int(face), modifier)
        except ValueError:
            self.row_result.setText("Enter a die face from 0 to 9 and an integer modifier.")
            self.refresh_crt_result()
            return
        message = f"Use CRT row {row}."
        if adjusted != row:
            message += f" Adjusted die roll {adjusted} is outside the table."
        self.crt_row = row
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
        is_hq = result is not None and result[0] == "HQ"
        self.defender_holds.setVisible(is_hq)
        if not is_hq and self.defender_holds.isChecked():
            self.defender_holds.setChecked(False)
        points = self.defending_points.text().strip()
        retreated = self.retreated_points.text().strip()
        target = self.target_choice.currentData()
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
            )
        except (ValueError, ZeroDivisionError) as error:
            self.loss_result.setText(str(error))
            return
        self.apply_result.setEnabled(bool(target and target.attack_id and code == self.calculated_result))
        instruction = "Defender must retreat." if retreat else "Defender holds the hex."
        message = f"Minimum losses: attacker {attacker} SP, defender {defender} SP. {instruction}"
        if is_hq and retreat and target and target.retreat_warning is not None:
            basis = to_fraction(retreated or "0")
            key = (target.attack_id, basis)
            if key not in self.retreat_warnings:
                self.retreat_warnings[key] = target.retreat_warning(basis)
            if warning := self.retreat_warnings[key]:
                message += f" {warning}"
        self.loss_result.setText(message)


class GroundCombatLossDialog(QDialog):
    def __init__(self, reference, defending_points, options, parent=None, *, result="AH", previously_retreated=0, defender_options=(), hold=False):
        super().__init__(parent)
        self.result_code = result
        self.hold = hold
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
                label = QLabel(option.name)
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
            option.reduction_loss if selected[option.unit_id] == "reduce" else option.full_loss
            for option in self.options if option.unit_id in selected
        )
        self.apply_button.setEnabled(False)
        try:
            retreated = to_fraction(self.retreated.text())
            if retreated < self.previously_retreated:
                raise ValueError("Previously retreated SP cannot be below the recorded total.")
            required, defender_required, _ = ground_combat_losses(self.result_code, self.defending_points, retreated, hold=self.hold)
        except (ValueError, ZeroDivisionError) as error:
            self.summary.setText(str(error))
            return
        message = f"Required {format_fraction(required)} SP. Selected {format_fraction(actual)} SP."
        try:
            validate_combat_loss_selection(required, actual, (option.possible_losses for option in self.options))
            if self.result_code in ("QH", "HQ", "DQ", "DH"):
                choices = self.defender_selections()
                defender_loss = sum(
                    option.reduction_loss if choices[option.unit_id] == "reduce" else option.full_loss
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
    def __init__(self, view, attack_id, *, units=None, parent=None):
        super().__init__("Advance After Combat (Optional)", parent)
        self.view, self.attack_id, self.units = view, attack_id, units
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
            _, options, issue = self.view.combat_advance_options(self.attack_id, units=self.units)
        except ValueError as error:
            options, issue = {}, str(error)
        units = self.view.units if self.units is None else self.units
        for uid, reason in options.items():
            unit = units[uid]
            text = f"{unit['name']} ({self.view.mapped_hex_reference(unit['hex_key'])})"
            item = QListWidgetItem(f"{text} · {reason}" if reason else text)
            item.setData(Qt.ItemDataRole.UserRole, uid)
            if reason:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            else:
                item.setCheckState(Qt.CheckState.Unchecked)
            self.choices.addItem(item)
        self.choices.setVisible(bool(options))
        self.note.setText(issue or "Select participating counters to enter the attacked hex. Leave all unchecked to decline.")

    def selected_ids(self):
        return [self.choices.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.choices.count())
                if self.choices.item(i).checkState() == Qt.CheckState.Checked]

    def validate_selection(self):
        try:
            changes, ownership = self.view.prepare_combat_advance(self.attack_id, self.selected_ids(), units=self.units)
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
        self.setWindowTitle(f"{plan.result} Defender Retreat")
        self.resize(550, 420)
        layout = rule_dialog_layout(self, f"{plan.result} · Defender retreat")
        info = QLabel("Choose the order in which defending counters retreat. Each choice follows the retreat priorities in Rule 10.G.2.")
        info.setWordWrap(True)
        layout.addWidget(info)
        self.confirmed = QCheckBox("I checked the applicable national retreat restrictions.")
        self.confirmed.setToolTip("Resolve any required national die roll or exception before using the general retreat rules.")
        layout.addWidget(self.confirmed)
        self.allow_ezoi = QCheckBox("This counter’s national rules allow retreat into enemy ZOI.")
        layout.addWidget(self.allow_ezoi)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.defender = QComboBox()
        self.destination = QComboBox()
        form.addRow("Defending counter", self.defender)
        form.addRow("Retreat choice", self.destination)
        layout.addLayout(form)
        self.stage = QPushButton("Stage Retreat Step")
        layout.addWidget(self.stage)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setProperty("ruleResult", True)
        layout.addWidget(self.summary)
        self.advance = CombatAdvanceChoices(plan.view, plan.attack_id, units=plan.units, parent=self)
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
        self.advance.choices.itemChanged.connect(self.refresh_apply)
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
        self.refresh_apply()
        if not remaining:
            self.summary.setText(f"All defenders accounted for. Apply {self.plan.result} to commit the result.")
            self.advance.setVisible(True)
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
            label = ("Eliminate (no legal retreat)" if choice.destination is None
                     else f"{self.plan.view.mapped_hex_reference(choice.destination)} ({effect})")
            self.destination.addItem(label, choice)
        self.stage.setEnabled(bool(choices))
        self.summary.setText(f"{remaining} defender(s) still to resolve.")

    def refresh_apply(self):
        self.apply_button.setEnabled(not self.plan.pending and self.confirmed.isChecked()
                                     and self.advance.validate_selection())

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
        self.initiative_roll_button = QPushButton("Roll Initiative")
        self.initiative_skip_button = QPushButton("No Roll Applies")
        self.initiative_label = QLabel()
        self.initiative_label.setWordWrap(True)
        self.supply_review_button = QPushButton("Review Supply for Both Sides")
        self.logistics_button = QPushButton("Continental Supply and Spending")
        self.declare_button = QPushButton("Declare Attack")
        self.combat_odds_button = QPushButton("Preview Combat Chart")
        self.advance_button = QPushButton("Advance Substep (F9)")
        self.active_primary = None
        for widget in (
            self.roll_weather_button, self.manual_weather_button, self.initiative_label,
            self.initiative_roll_button, self.initiative_skip_button, self.supply_review_button,
            self.logistics_button, self.declare_button, self.combat_odds_button, self.advance_button,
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
        self.combat_result_buttons = (
            self.apply_ah_button, self.apply_aq_button, self.apply_dr_button, self.apply_qr_button,
            self.apply_hr_button, self.apply_qh_button, self.complete_combat_button,
        )
        results = QGridLayout()
        results.setContentsMargins(0, 0, 0, 0)
        for index, button in enumerate(self.combat_result_buttons[:-1]):
            results.addWidget(button, index // 2, index % 2)
        results.addWidget(self.complete_combat_button, 3, 0, 1, 2)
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
        self.reminder_step = None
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
        layout.addStretch()

        self.roll_weather_button.clicked.connect(self.roll_weather_auto)
        self.manual_weather_button.clicked.connect(self.roll_weather_manual)
        self.initiative_roll_button.clicked.connect(lambda: self.record_initiative(True))
        self.initiative_skip_button.clicked.connect(lambda: self.record_initiative(False))
        self.advance_button.clicked.connect(self.advance_clicked)
        self.options_button.clicked.connect(self.open_options)
        self.declare_button.clicked.connect(self.declare_attack)
        self.complete_combat_button.clicked.connect(self.record_combat)
        self.apply_ah_button.clicked.connect(lambda: self.apply_attacker_losses("AH"))
        self.apply_aq_button.clicked.connect(lambda: self.apply_attacker_losses("AQ"))
        self.apply_dr_button.clicked.connect(self.apply_defender_retreat)
        self.apply_qr_button.clicked.connect(lambda: self.apply_attacker_losses("QR"))
        self.apply_qh_button.clicked.connect(lambda: self.apply_attacker_losses("QH"))
        self.apply_hr_button.clicked.connect(lambda: self.apply_attacker_losses("HR"))
        self.combat_odds_button.clicked.connect(self.open_combat_preview)
        self.supply_review_button.clicked.connect(self.open_supply_review)
        self.logistics_button.clicked.connect(lambda: LogisticsDialog(self.view, self).exec())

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
        self.initiative_roll_button.setEnabled(can_check)
        self.initiative_skip_button.setEnabled(can_check)
        self.advance_button.setEnabled(ready)
        self.options_button.setEnabled(ready)
        substep = current_substep(state)["substep_id"]
        initial_supply = substep == "initial_supply_and_events"
        self.supply_review_button.setVisible(initial_supply)
        self.supply_review_button.setEnabled(ready and initial_supply)
        logistics_phase = initial_supply or substep in ("initial_administration", "combat_declare_all_attacks")
        self.logistics_button.setVisible(logistics_phase)
        self.logistics_button.setEnabled(ready and logistics_phase)
        declaring = substep == "combat_declare_all_attacks"
        self.declare_button.setText("Cancel Target Selection" if self.view.attack_target_items else "Declare Attack")
        self.declare_button.setEnabled(ready and declaring and bool(self.view.ground_attack_targets()))
        can_resolve = ready and substep == "combat_resolution" and bool(pending_ground_attacks(state))
        self.combat_odds_button.setEnabled(can_resolve)
        for button in self.combat_result_buttons:
            button.setEnabled(can_resolve)
        if can_roll_weather:
            primary = self.roll_weather_button
        elif can_check:
            primary = self.initiative_roll_button
        elif initial_supply and ready:
            primary = self.supply_review_button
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
        self.initiative_roll_button.setVisible(bool(initiative_pending))
        self.initiative_skip_button.setVisible(bool(initiative_pending))
        self.initiative_label.setVisible(state["at_game_turn_start"] and bool(check or initiative_pending))
        if check:
            result = check["percentile"]
            self.initiative_label.setText(
                f"{check['rule']}: {result if result is not None else 'no roll required'}. {phasing} moves first."
            )
        elif initiative:
            self.initiative_label.setText(
                f"After weather, confirm whether Rule {initiative} calls for a roll based on the applicable locations and their ownership."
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

        acting_map = {
            "phasing": f"{phasing} (Phasing)",
            "non_phasing": f"{non_phasing} (Non-Phasing)",
            "both": "Both Players",
        }
        self.phase_title.setText(sub["phase"])
        self.substep_title.setText(self.step_title(sub))
        self.acting_label.setText(f"Acting · {acting_map[sub['acting']]}")
        self.citation_label.setText(
            f"R16a {sub['rule']} · printed p{sub['printed_page']} / PDF p{sub['pdf_page']}"
        )
        if sub["substep_id"] == "reaction_movement":
            self.citation_label.setText(
                self.citation_label.text() + "\nMove toward the nearest qualifying cleared combat hex. Confirm isolation and check manually resolved overruns separately."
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

        step = (state["game_turn"], state["player_turn_index"], substep)
        if self.reminder_step != step:
            self.reminder_step = step
            self.reminders_list.clear()
            for reminder in sub.get("manual_reminders", ()):
                item = QListWidgetItem(reminder)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Unchecked)
                self.reminders_list.addItem(item)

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

    @staticmethod
    def step_title(substep):
        title = re.sub(r"^\d[\da-z.-]*(?: & [\da-z.-]+)?\s+", "", substep["title"])
        return title.removesuffix(" (Both Sides)")

    def roll_weather_auto(self, *_):
        try:
            self.view.roll_turn_weather()
        except ValueError as error:
            QMessageBox.warning(self, "Cannot Roll Weather", str(error))

    def record_initiative(self, required):
        rule = initiative_rule(self.view.turn_state)
        if rule is None:
            return
        prompt = (f"Confirm that the applicable locations and ownership under {rule} require this roll."
                  if required else f"Confirm that no initiative roll applies under {rule} this Game Turn.")
        if QMessageBox.question(self, "Confirm Initiative Check", prompt) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.view.record_turn_initiative(required=required)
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

    def advance_clicked(self, *_):
        if not self.view.board_records:
            if self.view.window() and self.view.window().statusBar():
                self.view.window().statusBar().showMessage("Load the campaign before advancing the phase.")
            return
        if self.view.history_blocked():
            if self.view.window() and self.view.window().statusBar():
                self.view.window().statusBar().showMessage("Finish counter movement or turn off mapping tools before advancing the phase.")
            return
        try:
            self.view.advance_turn_phase()
        except ValueError as error:
            QMessageBox.warning(self, "Cannot Advance Phase", str(error))

    def declare_attack(self, *_):
        if self.view.attack_target_items:
            self.view.cancel_ground_attack_selection()
            self.view.window().statusBar().showMessage("Attack selection cancelled.")
        else:
            self.view.begin_ground_attack_selection()

    def choose_ground_attack(self):
        attacks = pending_ground_attacks(self.view.turn_state)
        if not attacks:
            return None
        if len(attacks) == 1:
            return attacks[0]
        choices = [f"{i}. {self.view.hex_reference(tuple(a['target_hex']))} ({a['target_hex'][0]})"
                   for i, a in enumerate(attacks, 1)]
        choice, accepted = QInputDialog.getItem(self, "Resolve Declared Target", "Target hex", choices, editable=False)
        return attacks[choices.index(choice)] if accepted else None

    def record_combat(self, *_):
        attack = self.choose_ground_attack()
        if attack is None:
            return
        outcome, accepted = QInputDialog.getText(
            self, "Record Manual Outcome", "Enter the result after applying losses and retreats."
        )
        if accepted:
            try:
                attack_id = attack["attack_id"]
                advance_ids = []
                _, options, issue = self.view.combat_advance_options(attack_id)
                if not issue and any(not reason for reason in options.values()):
                    dialog = QDialog(self)
                    dialog.setWindowTitle("Finish Combat Result")
                    layout = QVBoxLayout(dialog)
                    advance = CombatAdvanceChoices(self.view, attack_id, parent=dialog)
                    advance.populate()
                    layout.addWidget(advance)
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
                self.view.complete_manual_ground_combat(attack_id, outcome, advance_ids=advance_ids)
            except ValueError as error:
                QMessageBox.warning(self, "Cannot Record Combat", str(error))

    def apply_attacker_losses(self, result, *, attack=None, hold=False, retreated_points=None):
        attack = attack or self.choose_ground_attack()
        if attack is None:
            return
        attack_id = attack["attack_id"]
        try:
            target, _, defending_points, options = self.view.combat_attacker_loss_context(attack_id)
            defenders = []
            if result in ("QH", "HQ", "DQ", "DH"):
                _, _, definitions, defending_ids = self.view.combat_retreat_context(attack_id)
                defenders = self.view.combat_casualty_options(defending_ids, definitions)
            dialog = GroundCombatLossDialog(self.view.hex_reference(target), defending_points, options, self,
                                            result=result, previously_retreated=self.view.recorded_retreat_sp(target),
                                            defender_options=defenders, hold=hold)
            if retreated_points is not None:
                dialog.retreated.setText(retreated_points)
            if not dialog.exec():
                return
            if result in ("QR", "HR", "QH", "HQ", "DQ", "DH"):
                plan = self.view.plan_combat_retreat(attack_id, result=result,
                                                    retreated_points=dialog.retreated.text(), selections=dialog.selections(),
                                                    defender_selections=dialog.defender_selections(), hold=hold)
                if hold:
                    self.view.apply_combat_retreat(plan)
                else:
                    self.resolve_retreat_plan(plan)
            else:
                self.view.apply_combat_attacker_losses(attack_id, result, dialog.retreated.text(), dialog.selections())
        except (ValueError, ZeroDivisionError) as error:
            QMessageBox.warning(self, f"Cannot Apply {result} Losses", str(error))

    def apply_defender_retreat(self, *_, attack=None):
        attack = attack or self.choose_ground_attack()
        if attack is None:
            return
        try:
            plan = self.view.plan_combat_retreat(attack["attack_id"])
            self.resolve_retreat_plan(plan)
        except ValueError as error:
            QMessageBox.warning(self, "Cannot Apply Defender Retreat", str(error))

    def resolve_retreat_plan(self, plan):
        dialog = GroundCombatRetreatDialog(plan, self)
        if dialog.exec():
            self.view.apply_combat_retreat(plan, advance_ids=dialog.advance.selected_ids())

    def open_combat_preview(self, *_):
        targets = []
        attacks = pending_ground_attacks(self.view.turn_state)
        if attacks and self.view.board_records and not self.view.history_blocked():
            for attack in attacks:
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
                targets.append(DeclaredCombatTarget(label, sides, statuses, factors, previously_retreated,
                                                    defending_points, full_supply, attack["attack_id"],
                                                    partial(self.view.hq_retreat_warning, attack["attack_id"])))
        dialog = GroundCombatOddsDialog(self, declared_targets=targets)
        if not dialog.exec():
            return
        target = dialog.target_choice.currentData()
        attack = next((attack for attack in pending_ground_attacks(self.view.turn_state)
                       if target and attack["attack_id"] == target.attack_id), None)
        if attack is None or not dialog.apply_result.isEnabled():
            return
        code = dialog.calculated_result
        if code == "DR":
            self.apply_defender_retreat(attack=attack)
        else:
            self.apply_attacker_losses(code, attack=attack, hold=dialog.defender_holds.isChecked(),
                                       retreated_points=dialog.retreated_points.text().strip() or "0")

    def open_options(self, *_):
        if not self.view.board_records or self.view.history_blocked():
            return
        OptionalRulesDialog(self.view, self).exec()

    def open_supply_review(self, *_):
        if self.supply_review_button.isEnabled():
            SupplyReviewDialog(self.view, self).exec()
