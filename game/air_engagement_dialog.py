"""Choose fighter groups and preferences for a target interception."""
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHeaderView, QSpinBox,
                               QTableWidget, QTableWidgetItem)
from PySide6.QtCore import Qt

from game.air_defense import AirDefense
from game.cas_defense import ready_escort
from rules.air_defense import FIGHTER_CODES
from rules.air_engagement import CHOICES, ROLES, validate_formation


class AirEngagementDialog(QDialog):
    def __init__(self, mission, target, side, committed, parent=None, *, airbase_attack=False, raid_defense=False,
                 night_region=None, naval=None, outbound=None):
        super().__init__(parent)
        self.setWindowTitle("Air-to-air formation")
        self.resize(980, 460)
        view = mission.view
        self.committed = list(committed)
        self.night_region = night_region
        self.outbound = outbound
        self.result_plan = None
        enemy = "allied" if side == "axis" else "axis"
        self.rows = []
        if outbound is not None:
            self.setWindowTitle(f"Outbound interception · {view.mapped_hex_reference(target)}")
            self.rows.extend((uid, view.units[uid]["name"], "enemy") for uid in outbound["interceptors"])
            self.rows.extend((uid, view.units[uid]["name"], "committed escort") for uid in outbound["escorts"])
        elif naval is None:
            fighters = AirDefense(view, target).interceptors(enemy, include_ids=True,
                                                             require_target_control=getattr(mission, "kind", None) != "sea_bai",
                                                             airbase_attack=airbase_attack, night=bool(night_region))
            self.rows.extend((uid, f"{name} • {distance}/{limit} hexes", "enemy")
                             for uid, name, _, distance, limit in fighters)
        else:
            self.rows.extend((uid, view.units[uid]["name"], "patrol") for uid in naval["patrols"])
            self.rows.extend((uid, view.units[uid]["name"], "committed escort") for uid in naval["escorts"])
        if outbound is None and naval is None and not raid_defense and not night_region:
            for uid in view.units.keys() - set(committed):
                try:
                    unit, distance = ready_escort(mission, target, side, uid)
                except ValueError:
                    continue
                self.rows.append((uid, f"{unit['name']} • {distance} hexes", "friendly"))
        definitions = view.load_unit_definitions_lookup()
        for uid in committed:
            unit = view.units[uid]
            face = view.effective_unit_face(unit)
            kind = definitions[unit["type_id"]]["aircraft"][face].get("aircraft_type_code") or ""
            fighter_bomber = naval is None and not raid_defense and not night_region and kind.strip().upper() in FIGHTER_CODES
            self.rows.append((uid, unit["name"], "fighter-bomber" if fighter_bomber else "mission"))
        self.table = QTableWidget(len(self.rows), 8)
        self.table.setHorizontalHeaderLabels(("Aircraft", "Role", "Bypass", "GCI", "Pair order", "Extra DRM", "Preferred reply", "Drop tanks"))
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for index, (uid, name, side_role) in enumerate(self.rows):
            item = QTableWidgetItem(name)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(index, 0, item)
            role = QComboBox()
            choices = {"enemy": (("Hold", ""), ("Air superiority", "superiority"), ("Bomber destroyer", "destroyers")),
                       "patrol": (("Bomber destroyer", "destroyers"), ("Air superiority", "superiority")),
                       "committed escort": (("Escort", "escorts"),),
                       "friendly": (("Hold", ""), ("Escort", "escorts")),
                       "fighter-bomber": (("Retain bombs", ""), ("Jettison and escort", "jettison")),
                       "mission": (("Mission aircraft", ""),)}
            for label, key in choices[side_role]:
                role.addItem(label, key)
            if side_role == "patrol" and uid in naval["superiority"]:
                role.setCurrentIndex(role.findData("superiority"))
            bypass, gci = QCheckBox(), QCheckBox()
            if side_role == "enemy":
                gci.setToolTip("Select only if the aircraft and theatre qualify under C16 p. 26.")
            priority, drm = QSpinBox(), QSpinBox()
            priority.setRange(0, len(self.rows))
            priority.setValue(index)
            drm.setRange(-30, 30)
            reply = QComboBox()
            reply.addItem("First paired opponent", None)
            for other, label, other_role in self.rows:
                if (side_role in ("enemy", "patrol")) != (other_role in ("enemy", "patrol")):
                    reply.addItem(label, other)
            tanks = QCheckBox()
            tanks.setEnabled(outbound is None)
            for column, widget in enumerate((role, bypass, gci, priority, drm, reply, tanks), start=1):
                self.table.setCellWidget(index, column, widget)

            def reflect(*_, role=role, bypass=bypass, gci=gci, patrol=side_role == "patrol"):
                bypass.setEnabled(outbound is None and role.currentData() in ("destroyers", "escorts", "jettison"))
                gci.setEnabled(outbound is None and not patrol and role.currentData() in ("destroyers", "superiority"))

            role.currentIndexChanged.connect(reflect)
            reflect()
        self.ordered = QCheckBox("Use player pairing order (lowest first)")
        self.single_pairs = QCheckBox("Leave surplus fighters unpaired in the first two engagements")
        self.include_hf = QCheckBox("Count HF in the fighter ratio if the mission force has no Type F")
        self.cancelled = QCheckBox("Cancel delivery after launch (interception still applies)")
        self.cancelled.setHidden(raid_defense or outbound is not None)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.record)
        buttons.rejected.connect(self.reject)
        form = QFormLayout(self)
        for widget in (self.table, self.ordered, self.single_pairs, self.include_hf, self.cancelled, buttons):
            form.addRow(widget)

    def record(self):
        plan = {role: [] for role in (*ROLES, *CHOICES)}
        plan.update(ordered=self.ordered.isChecked(), include_hf=self.include_hf.isChecked(),
                    cancelled=self.cancelled.isChecked(), single_pairs=self.single_pairs.isChecked(), drms={}, replies={})
        if self.night_region:
            plan.update(night=True, night_region=self.night_region)
        for index in sorted(range(len(self.rows)), key=lambda i: self.table.cellWidget(i, 4).value()):
            uid, _, side_role = self.rows[index]
            role, bypass, gci, _, drm, reply, tanks = (self.table.cellWidget(index, col) for col in range(1, 8))
            key = role.currentData()
            if not key and side_role in ("enemy", "friendly"):
                continue
            if key:
                plan[key].append(uid)
            if bypass.isEnabled() and bypass.isChecked():
                plan["destroyer_bypass" if key == "destroyers" else "escort_bypass"].append(uid)
            if gci.isEnabled() and gci.isChecked():
                plan["gci"].append(uid)
            if tanks.isChecked():
                plan["drop_tanks"].append(uid)
            if drm.value():
                plan["drms"][uid] = drm.value()
            if reply.currentData():
                plan["replies"][uid] = reply.currentData()
        participants = set(self.committed).union(*(plan[role] for role in ROLES))
        if self.outbound is not None:
            plan["escorts"] = list(self.outbound["escorts"])
        plan["replies"] = {source: target for source, target in plan["replies"].items() if target in participants}
        if plan["ordered"]:
            plan["mission_order"] = [self.rows[index][0] for index in sorted(
                range(len(self.rows)), key=lambda i: self.table.cellWidget(i, 4).value()) if self.rows[index][0] in self.committed]
        validate_formation(plan, self.committed)
        self.result_plan = plan
        self.accept()
