"""Chronological campaign actions with a persistent detail view."""
from datetime import datetime, timezone

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QSplitter,
    QVBoxLayout, QWidget,
)

from game.action_history import field_fortifications, ownership_changes
from rules.field_fortifications import FIELD_EVENT
from rules.rail_capacity import CAPACITY_EVENT, network_label
from rules.water_transport import WATER_SERVICE, WATER_DAMAGE, WATER_MOVE, WATER_CARGO, WATER_KINDS
from rules.replacements import BRANCHES, combat_credit, donation_amounts, rebuild_cost
from rules.turn_sequence import current_substep, turn_label


ACTION_LABELS = {
    "place": "Placement", "flip": "Counter face", "move": "Movement", "ground_supply": "Ground supply",
    "supply_batch": "Supply review", "supply_logistics": "Supply spending", "supply_collapse": "Supply collapse",
    "combat_declaration": "Attack declaration", "combat_completion": "Combat outcome", "combat_losses": "Combat losses",
    "combat_retreat": "Combat retreat", "combat_advance": "Advance after combat", "attack_result": "Combat record",
    "hex_ownership": "Hex ownership", "dice_roll": "Dice roll", "weather_roll": "Weather", "turn_advance": "Turn sequence",
    "initiative_check": "Initiative", "opening_ur": "Opening fortified region",
    "reaction_overrun": "Cleared overrun",
    "combat_decisive": "Decisive combat result",
    "ground_overrun": "Ground overrun",
    "replacement_post": "Combat SRP review",
    "replacement_rebuild": "Ground rebuild",
    "replacement_donation": "Ground SRP donation",
    "rail_work": "Railway work",
    "rail_move": "Rail movement",
    FIELD_EVENT: "Field fortification",
    CAPACITY_EVENT: "Rail capacity ruling",
    WATER_SERVICE: "Ferry service ruling",
    WATER_DAMAGE: "Ferry damage or repair",
    WATER_MOVE: "Ferry movement",
    WATER_CARGO: "Ferry cargo",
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
            if target := spending.get("reaction_target"):
                start = self.view.mapped_hex_reference(tuple(spending["reaction_origin"]))
                ref = self.view.mapped_hex_reference(tuple(target))
                lines.append(f"Reaction toward {ref} from original start {start} · Player confirmed un-isolated")
            if route := entry.get("movement_route"):
                refs = [self.view.mapped_hex_reference(tuple(key)) for key in route["path"]]
                for start, end, step in zip(refs, refs[1:], route["steps"]):
                    detail = f"{start} → {end} · {step['spent']} MP"
                    if step["spent"] != step["terrain_cost"]:
                        detail += f" (full step cost {step['terrain_cost']} MP)"
                    if step["estimated"]:
                        detail += " · estimated"
                    lines.append(detail)
            else:
                lines.append("Step-by-step route unavailable for this move.")
        payload = entry.get("payload")
        if isinstance(payload, dict) and (chart := payload.get("chart")):
            ruling = " · player-selected column" if chart["manual_column"] else ""
            lines.append(f"CRT {chart['column']} · die face {chart['die_face']} · "
                         f"DRM {chart['modifier']:+d} · row {chart['row']} → {chart['result']}{ruling}")
            if fort := chart.get("field_fortification"):
                lines.append(f"Field works Level {fort['level']} · {fort['applied']} effective field levels + "
                             f"{fort['other_equivalent']} other levels · {fort['ruling']}")
        owners = ownership_changes(entry)
        works = field_fortifications(history["entries"][:row]).works if owners else {}
        for change in owners:
            ref = self.view.mapped_hex_reference(tuple(change["key"]))
            before = (change["before"] or "unassigned").title()
            after = (change["after"] or "unassigned").title()
            lines.append(f"{ref} ownership · {before} → {after}")
            work = works.get(tuple(change["key"]))
            if work and change["after"] in ("axis", "allied") and change["after"] != work["side"]:
                lines.append(f"Level {work['level']} field fortifications removed on enemy ownership.")
        if entry["kind"] == "turn_advance":
            for loss in payload.get("field_decay", ()):
                ref = self.view.mapped_hex_reference(tuple(loss["site"]))
                lines.append(f"{ref} · Level {loss['level']} field works lapsed. {loss['reason']}")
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
        if entry["kind"] == FIELD_EVENT:
            if payload["operation"] == "build":
                start = payload["from_level"]
                lines = [f"Field fortification Level {start} → {start + payload['levels']}"]
                lines.extend(f"{row['before']['name']} · {row['mp']} MP at {row['rate']} MP per level"
                             for row in payload["counter_changes"])
            else:
                lines = [f"Level {payload['level']} · {payload['operation']}"]
            return "\n".join([*lines, payload["ruling"], "R16a 4.A.1 and 14.B.3.b, printed pp19, 99 / PDF pp21, 101"])
        if entry["kind"] == "ground_overrun":
            lines = [entry["description"], "R16a 7.E, printed pp39–40 / PDF pp41–42 and C16 printed/PDF p11",
                     f"Adjusted strength: attack {payload['factors'][0]}, defence {payload['factors'][1]}.",
                     f"Required attacker loss: {payload['required_sp']} SP."]
            if roll := payload["roll"]:
                lines.append(f"{roll['roll_type']} dice {roll['faces']} → {roll['value']}")
            if crossing := payload["review"].get("river_check"):
                lines.append(f"Major River Success Table: {crossing['roll']['value']} {crossing['modifier']:+d} → S.")
            if payload["annihilate_attackers"] and payload["casualties"]:
                lines.append("Attacker casualties also count as DA.")
            lines.append("Defenders retreated before combat." if payload["retreat_first"]
                         else "Defenders annihilated. No standard combat replacement credit.")
            for change in payload["counter_changes"]:
                uid = change["unit_id"]
                if uid in payload["costs"] and change["after"] is not None:
                    cost = payload["costs"][uid]
                    if payload.get("attack_id"):
                        lines.append(f"{change['before']['name']}: half Pursuit allowance.")
                    else:
                        lines.append(f"{change['before']['name']}: {cost['entry']} MP entry + {cost['surcharge']} MP overrun.")
            return "\n".join(lines)
        if entry["kind"] == "combat_decisive":
            rule = {"AE": "10.D.1 (printed p73 / PDF p75)", "EX": "10.D.9 (printed p74 / PDF p76)",
                    "HX": "10.D.10 (printed p74 / PDF p76)", "DE": "10.D.13 (printed p74 / PDF p76)",
                    "DA": "10.D.14 (printed p74 / PDF p76)"}[payload["result"]]
            lines = [entry["description"], f"R16a {rule}"]
            for change in payload["counter_changes"]:
                lines.append(f"{change['before']['name']}: {', '.join(change['effects'])}")
            labels = {"annihilated": "no replacements (DA)",
                      "attacker_advanced": "standard defender credit excluded (attacker advanced)",
                      "review_required": "replacement eligibility to review"}
            for loss in payload["replacement_losses"]:
                lines.append(f"{loss['name']} · {loss['sp']} SP lost · {labels[loss['disposition']]}")
            if payload["advances"]:
                lines.append(f"{len(payload['advances'])} attacking counter(s) advanced.")
            return "\n".join(lines)
        if entry["kind"] == "reaction_overrun":
            return f"{entry['description']}\nR16a 7.C.2.h.ii, printed p38 / PDF p40"
        if entry["kind"] == "opening_ur":
            return (f"{entry['description']}\n"
                    "Soviet OB v1.7, printed p10 / PDF p11\n"
                    "Success Table, Charts v1.6, printed/PDF p11")
        if entry["kind"] == "supply_logistics":
            return f"{entry['description']}\n{payload.get('route', 'R16a 15.S–T, printed p127 / PDF p129')}"
        if entry["kind"] == "rail_move":
            route = " → ".join(self.view.mapped_hex_reference(tuple(key)) for key in payload["path"])
            if "capacity_networks" in payload:
                charges = [f"{network_label(network)} · {payload['capacity_sp']} SP booked"
                           for network in payload["capacity_charges"]]
                capacity = "\n".join(charges) or "No additional capacity booked."
            else:
                capacity = f"Train load {payload['capacity_sp']} SP · network bookings require review."
            return "\n".join((entry["description"], route,
                              f"{payload['gauge'].title()} gauge · {sum(payload['points'])} rail points · {payload['mp']} MP",
                              capacity, payload["ruling"],
                              "R16a 7.F.2, printed pp40–41 / PDF pp42–43 · C16 printed/PDF p9"))
        if entry["kind"] == CAPACITY_EVENT:
            lines = [entry["description"], f"Game Turn {payload['window'][0]} · {payload['gauge'].title()} gauge"]
            if payload.get("limit") is not None:
                lines.append(f"Reviewed capacity · {payload['limit']} SP")
            if payload.get("carry_in") is not None:
                lines.append(f"Prior spending · {payload['carry_in']} SP")
            if payload.get("access"):
                lines.append(f"Nation granted access · {payload['access']}")
            if payload["sites"]:
                lines.append("Assigned hexes · " + ", ".join(self.view.mapped_hex_reference(tuple(site))
                                                             for site in payload["sites"]))
            return "\n".join([*lines, payload["ruling"], "R16a 7.F.2.f, printed p41 / PDF p43 · C16 printed/PDF p9"])
        if entry["kind"] == "rail_work":
            detail = payload.get("bridge", payload.get("gauge", payload["operation"]))
            if payload["operation"] in ("regauge", "repair"):
                detail += " · Available at the start of the next owning Player Turn"
            return "\n".join((entry["description"], f"{detail} · {payload['mp']} MP", payload["ruling"],
                              "R16a 7.F.2.g, 7.F.5 and 14.B.6, printed pp41–43, 101 / PDF pp43–45, 103"))
        if entry["kind"] in (WATER_SERVICE, WATER_DAMAGE, WATER_MOVE, WATER_CARGO):
            details = [entry["description"]]
            if entry["kind"] == WATER_SERVICE:
                details.append(f"{WATER_KINDS[payload['kind']]} · {payload['theatre']} · {payload['group']}")
                if payload["kind"] == "river_general":
                    details.append(f"{len(payload['path'])} reviewed river hexsides")
            elif entry["kind"] == WATER_DAMAGE:
                if payload["action"] == "hit":
                    details.append(f"{payload['hits']} hits · Naval movement segment {payload['nms']}")
            else:
                details.append(f"{self.view.mapped_hex_reference(tuple(payload['origin']))} → "
                               f"{self.view.mapped_hex_reference(tuple(payload['destination']))} · {payload['ferry_sp']} SP")
                if entry["kind"] == WATER_MOVE:
                    details.append(f"{payload['mp']} MP")
                    details.extend(f"{network_label(network)} · {payload['capacity_sp']} rail SP booked"
                                   for network in payload.get("capacity_charges", ()))
                else:
                    details.append(f"{payload['lp_thirds']} LP thirds · {payload['gsp']} GSP")
            return "\n".join([*details, payload["ruling"], "R16a 7.F.6, printed pp43–44 / PDF pp45–46"])
        if entry["kind"] == "replacement_donation":
            values = donation_amounts(payload)
            return "\n".join((entry["description"], f"{payload['theatre']} · {payload['service']} → {payload['recipient_service']}",
                              f"Armour {values['armour']} · Artillery {values['artillery']}", payload["ruling"],
                              "R16a 16.A.2.e, printed p132 / PDF p134"))
        if entry["kind"] in ("replacement_post", "replacement_rebuild"):
            if entry["kind"] == "replacement_post":
                quantities = combat_credit(payload["basis"], payload["mode"], payload["divisor"],
                                           payload["share"], payload["disposition"])
                outcome = "Credit · " + payload["mode"].replace("_", " ")
                outcome += " · eligible to rebuild" if payload["replaceable"] else " · permanent loss"
            elif payload["step"] == "penal_return":
                quantities, outcome = dict.fromkeys(BRANCHES, 0), "Scheduled Penal return under 10.E.4"
            else:
                quantities = rebuild_cost(payload["basis"], payload["step"], payload["heavy"],
                                          payload["heavy_class"], payload["nation"])
                outcome = "Spent"
            amounts = " · ".join(f"{branch.replace('_', ' ').title()} {quantity}" for branch, quantity in quantities.items())
            return "\n".join((entry["description"], " · ".join(payload[field] for field in ("theatre", "nation", "service")),
                              f"{outcome} · {amounts}", payload["ruling"], f"Combat action {payload['source_id']}",
                              "R16a 16.A.2–3, printed pp131–132 / PDF pp133–134 · C16 printed/PDF p13"))
        if entry["kind"] == "supply_collapse":
            modifiers = payload["modifiers"]
            lines = [entry["description"], f"City {modifiers['city']:+d}, freezing {modifiers['freezing']:+d}, "
                     f"additional U3 rolls {modifiers['extended_u3']:+d}"]
            lines.extend(payload[field] for field in ("city_evidence", "weather_evidence") if field in payload)
            return "\n".join([*lines, "R16a 15.I.1.b–c, printed p119 / PDF p121"])
        if entry["kind"] == "supply_batch":
            findings = []
            for change in payload["counter_changes"]:
                unit = change["after"]
                trace = unit["ground_supply"].get("continental_trace")
                findings.append(f"{unit['name']}\n{trace}" if trace else unit["name"])
            return "\n\n".join([entry["description"], *findings])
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
            findings = [f"{item['location']}: {item['status'].replace('_', ' ')}. {item['detail']}"
                        for item in payload.get("evidence", ())]
            return "\n".join([entry["description"], *findings, f"R16a {check['rule']}, printed p8 / PDF p10"])
        if entry["kind"] == "hex_ownership":
            return "R16a 2.G.3 · printed p9 / PDF p11"
        if entry["kind"] == "dice_roll":
            return (f"Dice: {payload['faces']} | Result: {payload['value']}\n"
                    f"Controller: {payload['controller']} | {payload['method']}\n"
                    "v1.6a Rule 2.C.1, printed p8 / PDF p10")
        if entry["kind"] == "turn_advance":
            before = payload["before_turn"]
            after = payload["after_turn"]
            lines = [f"From: {turn_label(before)} — {current_substep(before)['title']}",
                     f"To: {turn_label(after)} — {current_substep(after)['title']}",
                     "v1.6a Rule 6, printed pp34-35 / PDF pp36-37"]
            for finding in payload.get("stacking_review", ()):
                lines.append(f"{finding['reference']} · Player confirmed stacking. {finding['explanation']}")
            return "\n".join(lines)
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
