"""Chronological campaign actions with a persistent detail view."""
from datetime import datetime, timezone

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QSplitter,
    QVBoxLayout, QWidget,
)

from game.action_history import ownership_changes
from rules.turn_sequence import current_substep, turn_label


ACTION_LABELS = {
    "place": "Placement", "flip": "Counter face", "move": "Movement", "ground_supply": "Ground supply",
    "supply_batch": "Supply review", "supply_logistics": "Supply spending", "supply_collapse": "Supply collapse",
    "combat_declaration": "Attack declaration", "combat_completion": "Combat outcome", "combat_losses": "Combat losses",
    "combat_retreat": "Combat retreat", "combat_advance": "Advance after combat", "attack_result": "Combat record",
    "hex_ownership": "Hex ownership", "dice_roll": "Dice roll", "weather_roll": "Weather", "turn_advance": "Turn sequence",
    "initiative_check": "Initiative",
}


class HistoryPanel(QWidget):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setObjectName("history-panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.last_applied_id = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(7)
        self.summary = QLabel()
        self.summary.setObjectName("history-metadata")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        buttons = QHBoxLayout()
        self.undo_button = QPushButton("Undo")
        self.redo_button = QPushButton("Redo")
        self.undo_button.setAccessibleName("Undo last applied action")
        self.redo_button.setAccessibleName("Redo next undone action")
        buttons.addWidget(self.undo_button)
        buttons.addWidget(self.redo_button)
        layout.addLayout(buttons)
        panes = QSplitter(Qt.Orientation.Vertical)
        panes.setChildrenCollapsible(False)
        layout.addWidget(panes, 1)
        self.results = QListWidget()
        self.results.setObjectName("history-list")
        self.results.setAccessibleName("Campaign actions, oldest first")
        self.results.setWordWrap(True)
        self.results.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.results.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results.setMinimumHeight(72)
        panes.addWidget(self.results)
        detail_panel = QWidget()
        detail_layout = QVBoxLayout(detail_panel)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        self.detail_title = QLabel("Action details")
        self.detail_title.setObjectName("history-detail-heading")
        self.detail_title.setWordWrap(True)
        detail_layout.addWidget(self.detail_title)
        self.details = QPlainTextEdit()
        self.details.setObjectName("history-details")
        self.details.setAccessibleName("Selected action details")
        self.details.setPlaceholderText("Select an action to see its details.")
        self.details.setReadOnly(True)
        self.details.setTabChangesFocus(True)
        self.details.setMinimumHeight(65)
        detail_layout.addWidget(self.details)
        panes.addWidget(detail_panel)
        panes.setStretchFactor(0, 3)
        panes.setStretchFactor(1, 2)
        self.setTabOrder(self.undo_button, self.redo_button)
        self.setTabOrder(self.redo_button, self.results)
        self.setTabOrder(self.results, self.details)
        self.undo_button.clicked.connect(view.undo_counter_action)
        self.redo_button.clicked.connect(view.redo_counter_action)
        self.results.currentItemChanged.connect(self.refresh_details)
        view.history_changed.connect(self.refresh)
        view.stack_changed.connect(self.refresh_controls)
        self.refresh()

    def refresh_controls(self):
        history = self.view.action_history
        cursor, entries = history["cursor"], history["entries"]
        self.undo_button.setEnabled(self.view.can_undo_counter_action())
        self.redo_button.setEnabled(self.view.can_redo_counter_action())
        self.undo_button.setToolTip(entries[cursor - 1]["description"] if cursor else "No applied actions to undo.")
        self.redo_button.setToolTip(entries[cursor]["description"] if cursor < len(entries) else "No undone actions to redo.")

    def refresh(self):
        history = self.view.action_history
        cursor, entries = history["cursor"], history["entries"]
        selected = self.results.currentItem()
        selected_id = selected.data(Qt.ItemDataRole.UserRole) if selected else None
        follow_latest = selected_id is None or selected_id == self.last_applied_id
        self.last_applied_id = entries[cursor - 1]["action_id"] if cursor else None
        keep_row = None
        self.results.blockSignals(True)
        self.results.clear()
        for index, entry in enumerate(entries):
            state = "Applied" if index < cursor else "Undone"
            kind = ACTION_LABELS.get(entry["kind"], entry["kind"].replace("_", " ").capitalize())
            item = QListWidgetItem(f"{kind} · {state}\n{entry['description']}")
            item.setData(Qt.ItemDataRole.UserRole, entry["action_id"])
            item.setData(Qt.ItemDataRole.UserRole + 1, kind)
            if index >= cursor:
                item.setForeground(QColor("#a6afb7"))
            if entry["action_id"] == selected_id:
                keep_row = index
            self.results.addItem(item)
        if entries:
            row = max(0, cursor - 1) if follow_latest or keep_row is None else keep_row
            self.results.setCurrentRow(row)
            self.results.scrollToItem(self.results.currentItem())
        self.results.blockSignals(False)
        self.summary.setText(f"{cursor} applied · {len(entries) - cursor} available to redo" if entries
                             else "No actions recorded yet.")
        self.refresh_details()
        self.refresh_controls()

    def refresh_details(self, *_):
        row = self.results.currentRow()
        history = self.view.action_history
        if not 0 <= row < len(history["entries"]):
            self.detail_title.setText("Action details")
            self.details.clear()
            return
        entry = history["entries"][row]
        kind = self.results.currentItem().data(Qt.ItemDataRole.UserRole + 1)
        state = "Applied" if row < history["cursor"] else "Undone"
        self.detail_title.setText(f"{kind} · {state}")
        lines = []
        if entry["kind"] == "move" and (spending := entry["after"].get("ground_movement")):
            lines.append(f"{spending['mode']} · {spending['spent']} MP spent in this movement window")
        for change in ownership_changes(entry):
            ref = self.view.mapped_hex_reference(tuple(change["key"]))
            before = (change["before"] or "unassigned").title()
            after = (change["after"] or "unassigned").title()
            lines.append(f"{ref} ownership · {before} → {after}")
        lines.append(f"Instance {entry['unit_id']}" if "unit_id" in entry else self.event_details(entry))
        timestamp = entry["timestamp"]
        try:
            recorded = datetime.fromisoformat(timestamp)
        except ValueError:
            pass
        else:
            if recorded.tzinfo is not None:
                timestamp = recorded.astimezone(timezone.utc).strftime("%b %d, %Y · %H:%M:%S UTC")
        lines.extend(("", timestamp, f"Action {entry['action_id']}"))
        self.details.setPlainText("\n".join(lines))

    @staticmethod
    def event_details(entry):
        payload = entry["payload"]
        if entry["kind"] == "supply_logistics":
            return f"{entry['description']}\n{payload.get('route', 'R16a 15.S–T, printed p127 / PDF p129')}"
        if entry["kind"] == "supply_collapse":
            modifiers = payload["modifiers"]
            return (f"{entry['description']}\n"
                    f"City {modifiers['city']:+d}, freezing {modifiers['freezing']:+d}, "
                    f"additional U3 rolls {modifiers['extended_u3']:+d}\n"
                    "R16a 15.I.1.b–c, printed p119 / PDF p121")
        if entry["kind"] == "supply_batch":
            names = ", ".join(change["after"]["name"] for change in payload["counter_changes"])
            return f"{entry['description']}\n{names}\nR16a 15.C.2.a, printed p115 / PDF p117"
        if entry["kind"] in ("combat_declaration", "combat_completion"):
            return f"{entry['description']}\nR16a 6.3.c, printed p35 / PDF p37"
        if entry["kind"] == "combat_losses":
            details = [
                entry["description"],
                f"Defending SP: {payload['defending_sp']} total, {payload['retreated_sp']} retreated in",
                f"Required attacker loss: {payload['required_sp']} SP",
            ]
            for change in payload["counter_changes"]:
                action = "Reduced" if change["after"] is not None else "Eliminated"
                details.append(f"{action} {change['before']['name']} ({change['sp']} SP)")
            details.append("R16a 10.D.2 / 10.E–F, printed pp73–74 / PDF pp75–76")
            return "\n".join(details)
        if entry["kind"] in ("combat_retreat", "combat_advance"):
            details = [entry["description"]]
            if "attacker_losses" in payload:
                losses = payload["attacker_losses"]
                details.append(f"Required attacker loss: {losses['required_sp']} SP")
                for change in losses["counter_changes"]:
                    action = "Reduced" if change["after"] is not None else "Eliminated"
                    details.append(f"{action} {change['before']['name']} ({change['sp']} SP)")
            for change in payload.get("counter_changes", []):
                name = change["before"]["name"]
                details.append(f"{name}: {', '.join(change['effects'])}")
            for change in payload.get("advances", []):
                details.append(f"{change['after']['name']}: advanced after combat")
            details.append("R16a 10.D.7 and 10.G.2, printed pp74–75 / PDF pp76–77")
            return "\n".join(details)
        if entry["kind"] == "initiative_check":
            check = payload["after_turn"]["initiative_check"]
            return f"{entry['description']}\nR16a {check['rule']}, printed p8 / PDF p10"
        if entry["kind"] == "hex_ownership":
            return "R16a 2.G.3 · printed p9 / PDF p11"
        if entry["kind"] == "dice_roll":
            return (f"Dice: {payload['faces']} | Result: {payload['value']}\n"
                    f"Controller: {payload['controller']} | {payload['method']}\n"
                    "v1.6a Rule 2.C.1, printed p8 / PDF p10")
        if entry["kind"] == "turn_advance":
            before = payload["before_turn"]
            after = payload["after_turn"]
            return (f"From: {turn_label(before)} — {current_substep(before)['title']}\n"
                    f"To: {turn_label(after)} — {current_substep(after)['title']}\n"
                    "v1.6a Rule 6, printed pp34-35 / PDF pp36-37")
        if entry["kind"] == "weather_roll":
            roll = payload["roll"]
            after = payload["after_turn"]
            cc = after["weather_state"]["zones"].get("CC", {})
            return (
                f"Turn: {turn_label(after)}\n"
                f"Dice [Temp, Weather]: {roll['faces']} ({roll['method']})\n"
                f"Continental Cold (CC): {cc.get('weather', '?')}/{cc.get('temperature', '?')}\n"
                "v1.6a Rule 3.A.4, printed p13 / PDF p15"
            )
        return (f"Attack: {payload['attack_id']}\nAttackers: {', '.join(payload['attacker_ids'])}\n"
                f"Defenders: {', '.join(payload['defender_ids'])}\n"
                f"Rolls: {', '.join(str(roll['value']) for roll in payload['rolls'])}\n"
                f"Notes: {payload['notes']}\nManually recorded; no combat effects applied.")
