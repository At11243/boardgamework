"""Guided Turn Sequence dock widget, Weather Roll UI, and Optional Rules dialog."""
from copy import deepcopy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from rules.foundations import OPTIONAL_RULES_REGISTRY, validate_rules_profile
from rules.turn_sequence import (
    current_substep,
    non_phasing_side,
    phasing_side,
    turn_label,
)
from rules.weather import TEMPERATURE_LABELS, WEATHER_LABELS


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


class TurnPanel(QWidget):
    """Dock widget displaying calendar turn, weather, phasing side, substep, and reminders."""

    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view

        layout = QVBoxLayout(self)

        self.calendar_label = QLabel()
        self.calendar_label.setWordWrap(True)
        layout.addWidget(self.calendar_label)

        self.sides_label = QLabel()
        self.sides_label.setWordWrap(True)
        layout.addWidget(self.sides_label)

        self.weather_box = QGroupBox("Game Turn Weather (R16a 3.A)")
        weather_layout = QVBoxLayout(self.weather_box)
        self.weather_summary = QLabel()
        self.weather_summary.setWordWrap(True)
        self.weather_summary.setTextFormat(Qt.TextFormat.PlainText)
        weather_layout.addWidget(self.weather_summary)
        self.hex_weather_label = QLabel()
        self.hex_weather_label.setWordWrap(True)
        self.hex_weather_label.setTextFormat(Qt.TextFormat.PlainText)
        weather_layout.addWidget(self.hex_weather_label)
        weather_btns = QHBoxLayout()
        self.roll_weather_button = QPushButton("Roll Turn Weather (2D10)")
        self.manual_weather_button = QPushButton("Enter Weather Dice...")
        weather_btns.addWidget(self.roll_weather_button)
        weather_btns.addWidget(self.manual_weather_button)
        weather_layout.addLayout(weather_btns)
        layout.addWidget(self.weather_box)

        self.phase_box = QGroupBox("Current Phase & Substep")
        phase_layout = QVBoxLayout(self.phase_box)
        self.phase_title = QLabel()
        self.phase_title.setWordWrap(True)
        self.substep_title = QLabel()
        self.substep_title.setWordWrap(True)
        self.citation_label = QLabel()
        self.citation_label.setWordWrap(True)
        phase_layout.addWidget(self.phase_title)
        phase_layout.addWidget(self.substep_title)
        phase_layout.addWidget(self.citation_label)
        layout.addWidget(self.phase_box)

        layout.addWidget(QLabel("Substep Checklist (Manual Reminders):"))
        self.reminders_list = QListWidget()
        layout.addWidget(self.reminders_list)

        btn_row = QHBoxLayout()
        self.advance_button = QPushButton("Advance Substep (F9)")
        self.options_button = QPushButton("Optional Rules...")
        btn_row.addWidget(self.advance_button)
        btn_row.addWidget(self.options_button)
        layout.addLayout(btn_row)

        self.stacking_audit_label = QLabel()
        self.stacking_audit_label.setWordWrap(True)
        layout.addWidget(self.stacking_audit_label)

        self.roll_weather_button.clicked.connect(self.roll_weather_auto)
        self.manual_weather_button.clicked.connect(self.roll_weather_manual)
        self.advance_button.clicked.connect(self.advance_clicked)
        self.options_button.clicked.connect(self.open_options)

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
        self.advance_button.setEnabled(ready)
        self.options_button.setEnabled(ready)

    def refresh(self, *_):
        state = self.view.turn_state
        sub = current_substep(state)
        phasing = phasing_side(state).title()
        non_phasing = non_phasing_side(state).title()

        self.calendar_label.setText(f"Calendar: {turn_label(state)}")
        if state.get("at_game_turn_start"):
            self.sides_label.setText(
                f"Turn Order: 1st {phasing} | 2nd {non_phasing} (Game Turn Boundary)"
            )
        else:
            player_num = state["player_turn_index"] + 1
            self.sides_label.setText(
                f"Player Turn {player_num} of 2 | Phasing: {phasing} | Non-Phasing: {non_phasing}"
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

        acting_map = {
            "phasing": f"{phasing} (Phasing)",
            "non_phasing": f"{non_phasing} (Non-Phasing)",
            "both": "Both Players",
        }
        self.phase_title.setText(
            f"Phase: {sub['phase']} — Acting: {acting_map.get(sub['acting'], sub['acting'])}"
        )
        self.substep_title.setText(sub["title"])
        self.citation_label.setText(
            f"Source: R16a Rule {sub['rule']} (printed p{sub['printed_page']} / PDF p{sub['pdf_page']})"
        )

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

    def roll_weather_auto(self, *_):
        try:
            self.view.roll_turn_weather()
        except ValueError as error:
            QMessageBox.warning(self, "Cannot Roll Weather", str(error))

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

    def open_options(self, *_):
        if not self.view.board_records or self.view.history_blocked():
            return
        OptionalRulesDialog(self.view, self).exec()