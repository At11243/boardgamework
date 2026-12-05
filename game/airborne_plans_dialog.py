"""Review airborne alternatives and coordinate the flights of one division."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from game.air_supply import AirSupply
from game.airborne import Airborne, reviewed_airborne_face
from game.formation_changes import FormationChanges
from rules.airborne import AIRBORNE_PLANNING, AIRBORNE_WINDOW
from rules.airborne_plans import active_plans, assigned_drop_sites, formation_identity
from rules.engineering import FORMATION_EVENT
from rules.turn_sequence import phasing_side


class AirbornePlansDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Divisional and Reinforcement Airborne Plans")
        self.resize(720, 540)
        self.view, self.model = view, Airborne(view)
        self.entries = self.model.entries()
        self.window, self.side = view.movement_window(), phasing_side(view.turn_state)
        self.definitions = view.load_unit_definitions_lookup()
        self.eligible = {}
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.mode = QComboBox()
        self.mode.addItem("Review or cancel a recorded plan", "cancel")
        if self.window[2] in AIRBORNE_PLANNING:
            self.mode.addItem("Plan an airborne division", "formation")
            self.mode.addItem("Plan a scheduled reinforcement", "arrival")
            for key, definition in self.definitions.items():
                if definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit":
                    continue
                if view.campaign_unit_side(definition) != self.side:
                    continue
                for face in ("front", "back"):
                    if not definition.get(f"{face}_image"):
                        continue
                    try:
                        size = reviewed_airborne_face(definition, face, glider=True, type_id=key)
                    except ValueError:
                        continue
                    self.eligible[key, face] = size
        elif self.window[2] == AIRBORNE_WINDOW:
            self.mode.addItem("Fly a coordinated division", "fly")
        self.selection = QComboBox()
        self.reference, self.ruling = QLineEdit(), QLineEdit()
        self.reference.setPlaceholderText("Unique OB or Order of Appearance entry due next Game Turn")
        form.addRow("Action", self.mode)
        form.addRow("Plan, division or counter face", self.selection)
        form.addRow("Scheduled reinforcement entry", self.reference)
        form.addRow("Planning or execution evidence", self.ruling)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        self.details = QFormLayout(container)
        scroll.setWidget(container)
        layout.addWidget(scroll)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.submit = QPushButton()
        close = QPushButton("Close")
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.submit)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.form = form
        self.mode.currentIndexChanged.connect(self.refresh)
        self.selection.currentIndexChanged.connect(self.refresh_details)
        self.submit.clicked.connect(self.apply)
        close.clicked.connect(self.reject)
        self.refresh()

    def label(self, key):
        return self.definitions.get(key, {}).get("designation") or key

    def refresh(self):
        mode = self.mode.currentData()
        self.form.setRowVisible(self.reference, mode == "arrival")
        self.selection.blockSignals(True)
        self.selection.clear()
        self.plans = active_plans(self.entries, self.side, self.window[0])
        if mode == "cancel":
            self.plans |= active_plans(self.entries, self.side, self.window[0] + 1)
        self.boxes = {}
        if mode == "formation":
            formations = FormationChanges(self.view)
            for uid in dict.fromkeys(entry["payload"]["formation"] for entry in self.entries if entry["kind"] == FORMATION_EVENT):
                box = formations.box(uid, "split")
                if box:
                    parent = box["counter_changes"][0]["before"]
                    if (parent["type_id"], self.view.effective_unit_face(parent)) in self.eligible:
                        self.boxes[uid] = box
                        self.selection.addItem(parent["name"], uid)
            for uid, unit in self.view.units.items():
                if (unit["hex_key"] is not None and self.eligible.get(
                        (unit["type_id"], self.view.effective_unit_face(unit))) == "XX"):
                    self.selection.addItem(f"{unit['name']} · assembled", uid)
        elif mode == "arrival":
            for (key, face), size in sorted(self.eligible.items(), key=lambda item: self.label(item[0][0]).casefold()):
                self.selection.addItem(f"{self.label(key)} · {size} · {face} · {key}", (key, face))
        else:
            for key, (_, plan) in self.plans.items():
                if mode == "fly" and not formation_identity(plan):
                    continue
                label = (plan.get("arrival") or {}).get("reference") or plan.get("formation") or plan.get("unit_id")
                if label in self.view.units:
                    label = self.view.units[label]["name"]
                elif plan.get("formation"):
                    box = FormationChanges(self.view).box(plan["formation"], "split")
                    if box:
                        label = box["counter_changes"][0]["before"]["name"]
                targets = plan.get("components") or [plan]
                zones = ", ".join(self.view.mapped_hex_reference(tuple(item["site"])) for item in targets)
                self.selection.addItem(f"Turn {plan['window'][0] + 1} · {label} · {zones}", key)
        self.selection.blockSignals(False)
        self.submit.setText({"cancel": "Cancel Selected Plan", "formation": "Record Division Alternative",
                             "arrival": "Record Scheduled Plan", "fly": "Fly the Chosen Division"}[mode])
        self.refresh_details()

    def refresh_details(self):
        while self.details.rowCount():
            self.details.removeRow(0)
        self.status.clear()
        self.targets, self.flights, self.arrival_rows = {}, {}, []
        mode, choice = self.mode.currentData(), self.selection.currentData()
        self.submit.setEnabled(choice is not None)
        if choice is None:
            self.status.setText("No eligible plan or counter is available for this action.")
        elif mode == "formation" and choice in self.boxes:
            for item in self.boxes[choice]["counter_changes"][1:]:
                part = item["after"]
                field = self.targets[part["type_id"]] = QLineEdit()
                field.setPlaceholderText("Printed drop-zone reference with region")
                self.details.addRow(part["name"], field)
        elif mode in ("formation", "arrival"):
            if mode == "formation" or self.eligible[choice] == "XX":
                self.add_arrival_component()
                self.add_arrival_component()
                button = QPushButton("Add a Breakdown Component")
                button.clicked.connect(self.add_arrival_component)
                self.details.addRow(button)
            else:
                field = self.targets[choice[0]] = QLineEdit()
                self.details.addRow("Hostile drop zone", field)
        elif mode == "fly":
            targets = assigned_drop_sites(self.entries, self.plans[choice][1], self.window[:2])
            self.submit.setEnabled(bool(targets))
            if not targets:
                self.status.setText("The scheduled division must arrive and split into its reviewed breakdown components first.")
            for uid, target in targets.items():
                self.add_flight(uid, target)

    def add_arrival_component(self):
        field, target = QComboBox(), QLineEdit()
        field.addItem("Choose reviewed breakdown component", None)
        choice = self.selection.currentData()
        parent = self.view.units[choice]["type_id"] if self.mode.currentData() == "formation" else choice[0]
        nationality = self.definitions[parent].get("nationality")
        for (key, face), size in sorted(self.eligible.items(), key=lambda item: self.label(item[0][0]).casefold()):
            if face == "front" and size in ("III", "X") and self.definitions[key].get("nationality") == nationality:
                field.addItem(f"{self.label(key)} · {key}", key)
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(field, 2)
        target.setPlaceholderText("Printed drop-zone reference")
        layout.addWidget(target, 1)
        drop = QPushButton("Remove")
        drop.clicked.connect(lambda: self.remove_arrival_component(row, field, target))
        layout.addWidget(drop)
        self.arrival_rows.append((field, target))
        self.details.insertRow(len(self.arrival_rows) - 1, row)

    def remove_arrival_component(self, row, field, target):
        self.arrival_rows.remove((field, target))
        self.details.removeRow(row)

    def add_flight(self, uid, target):
        unit = self.view.units.get(uid)
        if unit is None or unit["hex_key"] is None:
            self.submit.setEnabled(False)
            self.details.addRow(QLabel(f"{uid} is unavailable to fly."))
            return
        origin = unit["hex_key"]
        self.details.addRow(QLabel(f"{unit['name']} · {self.view.mapped_hex_reference(origin)} → "
                                   f"{self.view.mapped_hex_reference(target)}"))
        planes = QListWidget()
        planes.setMaximumHeight(106)
        planes.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        glider = QComboBox()
        glider.addItem("Parachute landing", None)
        for aircraft_id, aircraft in self.view.units.items():
            if aircraft["hex_key"] != origin:
                continue
            face = self.view.effective_unit_face(aircraft)
            code = (self.definitions.get(aircraft["type_id"], {}).get("aircraft", {}).get(face, {}).get("aircraft_type_code") or "").strip().upper()
            if code not in ("T", "HB", "G"):
                continue
            try:
                self.model.ready_aircraft(aircraft_id, towed=code == "G")
            except ValueError:
                continue
            if code == "G":
                glider.addItem(aircraft["name"], aircraft_id)
            else:
                item = QListWidgetItem(f"{aircraft['name']} · {code}", planes)
                item.setData(Qt.ItemDataRole.UserRole, aircraft_id)
        modifier = QSpinBox()
        modifier.setRange(-40, 40)
        lost = QCheckBox("The tug was eliminated in reviewed air combat")
        lost.setEnabled(False)
        glider.currentIndexChanged.connect(lambda _: lost.setEnabled(glider.currentData() is not None))
        self.details.addRow("Transports or one tug", planes)
        self.details.addRow("Glider", glider)
        self.details.addRow("Reviewed disruption DRM", modifier)
        self.details.addRow(lost)
        self.flights[uid] = planes, glider, modifier, lost

    def apply(self):
        choice, mode, ruling = self.selection.currentData(), self.mode.currentData(), self.ruling.text()
        resolve = AirSupply(self.view).resolve_drop_reference
        try:
            if choice is None:
                raise ValueError("Choose an available plan or counter.")
            if mode == "cancel":
                self.model.cancel_plan(choice, ruling=ruling)
            elif mode == "formation":
                self.model.plan_division(choice, self.reviewed_targets(resolve), ruling=ruling)
            elif mode == "arrival":
                key, face = choice
                if self.eligible[choice] == "XX":
                    self.model.plan_reinforcement(key, face, self.reference.text(),
                                                  targets=self.reviewed_targets(resolve), ruling=ruling)
                else:
                    self.model.plan_reinforcement(key, face, self.reference.text(), resolve(self.targets[key].text()), ruling=ruling)
            else:
                flights = {uid: {"aircraft_ids": [item.data(Qt.ItemDataRole.UserRole) for item in planes.selectedItems()],
                                 "glider_id": glider.currentData(), "modifier": modifier.value(),
                                 "tug_lost": lost.isEnabled() and lost.isChecked()}
                           for uid, (planes, glider, modifier, lost) in self.flights.items()}
                self.model.fly_division(choice, flights, ruling=ruling)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()

    def reviewed_targets(self, resolve):
        if not self.arrival_rows:
            return {key: resolve(field.text()) for key, field in self.targets.items()}
        ids = [field.currentData() for field, _ in self.arrival_rows]
        if len(ids) < 2 or None in ids or len(ids) != len(set(ids)):
            raise ValueError("Select at least two distinct reviewed components.")
        return {key: resolve(target.text()) for key, (_, target) in zip(ids, self.arrival_rows)}
