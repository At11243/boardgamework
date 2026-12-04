"""Orders for a multi-division surface engagement."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QScrollArea, QSpinBox,
    QVBoxLayout, QWidget,
)

from game.naval_divisions import NavalDivisions
from rules.naval_combat import GUNNERY_CHART_YEARS, GUNNERY_NAVY_DRMS
from rules.naval_divisions import damaged_split_ships


class NavalDivisionsDialog(QDialog):
    def __init__(self, view, group, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Divisional Transit Combat")
        self.model, self.view = NavalDivisions(view), view
        self.group, self.prior = group, self.model.current(group)
        self.target, self.weather, self.sea = QComboBox(), QComboBox(), QComboBox()
        self.night = QCheckBox("Attempt night combat")
        self.convoy = QComboBox()
        self.radar = QCheckBox("Confirm attacking force has radar for scattering")
        self.secondary = QCheckBox("Use the optional full secondary battery rule")
        self.augmented = QCheckBox("Use +2 when a new division joins an established torpedo screen")
        self.weather.addItems(("Good", "Poor", "Severe"))
        self.sea.addItems(("Calm", "Rough", "Stormy"))
        self.ruling, self.feedback = QLineEdit(), QLabel()
        self.feedback.setWordWrap(True)
        self.prepare = QPushButton("Review divisions")
        self.resolve_button = QPushButton("Resolve round")
        self.resolve_button.setEnabled(False)
        self.prepare.clicked.connect(self.show_orders)
        self.split_button = QPushButton("Split Off Damaged Ships...")
        self.split_button.clicked.connect(self.open_split)
        self.split_button.setVisible(bool(self.prior))
        self.resolve_button.clicked.connect(self.apply)
        layout = QVBoxLayout(self)
        header = QFormLayout()
        layout.addLayout(header)
        if not self.prior:
            self.target.addItem("Choose spotted opposing group", None)
            for uid, state in self.model.targets(group).items():
                self.target.addItem(state["name"], uid)
            header.addRow("Opposing task group", self.target)
            header.addRow("Convoy protected by the opposing screen", self.convoy)
            header.addRow(self.radar)
            header.addRow("Weather if unrecorded", self.weather)
            header.addRow("Sea state if unrecorded", self.sea)
            header.addRow(self.night)
            header.addRow(self.secondary)
        else:
            header.addRow(QLabel(f"Round {self.prior['round'] + 1}"))
            header.addRow(self.augmented)
        self.navies = [QComboBox(), QComboBox()]
        for index, (label, box) in enumerate(zip(("Attacker's naval efficiency", "Defender's naval efficiency"), self.navies)):
            box.addItem("Review DRMs manually", None)
            if view.turn_state["year"] in GUNNERY_CHART_YEARS:
                for navy in GUNNERY_NAVY_DRMS:
                    box.addItem(navy, navy)
            if self.prior and self.prior.get("maneuver_navies"):
                box.setCurrentIndex(max(0, box.findData(self.prior["maneuver_navies"][index])))
            header.addRow(label, box)
        header.addRow(self.prepare)
        header.addRow(self.split_button)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        layout.addWidget(self.scroll)
        header = QFormLayout()
        header.addRow("Order and modifier evidence", self.ruling)
        layout.addLayout(header)
        layout.addWidget(self.feedback)
        layout.addWidget(self.resolve_button)
        self.resize(720, 630)
        if self.prior:
            self.show_orders()
        self.target.currentIndexChanged.connect(self.choose_target)
        self.choose_target()
        if self.prior:
            self.resolve_button.setEnabled(True)

    def open_split(self):
        if DamagedDivisionDialog(self.model, self.prior, self).exec():
            self.prior = self.model.current(self.group)
            self.show_orders()

    def choose_target(self):
        self.convoy.clear()
        self.convoy.addItem("Ordinary transit", None)
        if target := self.target.currentData():
            for gid, state in self.model.protected_convoys(self.group, target).items():
                self.convoy.addItem(state["name"], gid)
        self.resolve_button.setEnabled(False)

    def spin(self):
        field = QSpinBox()
        field.setRange(-20, 20)
        return field

    def show_orders(self):
        self.anchors = self.prior["anchors"] if self.prior else [self.group, self.target.currentData()]
        if not self.anchors[1]:
            self.feedback.setText("Choose a spotted opponent.")
            return
        self.feedback.clear()
        states = self.model.groups.states()
        candidates = self.model.candidates(self.anchors, self.prior)
        self.lineup = ([[uid for uid in side if uid in self.prior["active"]] for side in self.prior["lineup"]]
                       if self.prior else [[self.anchors[0]], [self.anchors[1]]])
        possible = [side + list(available) for side, available in zip(self.lineup, candidates)]
        widget = QWidget()
        form = QFormLayout(widget)
        self.scroll.setWidget(widget)
        self.rows = []
        self.floatplanes, self.fire_ships = {}, {}
        paid = set((self.prior or {}).get("floatplane_paid", ()))
        night = ((self.prior or {}).get("night") or {}).get("active")
        for side, divisions in enumerate(possible):
            for gid in divisions:
                state = states[gid]
                band = self.prior["next_bands"].get(gid, "Long") if self.prior else "Opening range"
                join = QCheckBox("Join this round")
                if gid in self.lineup[side]:
                    join.setChecked(True)
                    join.setEnabled(False)
                title = QLabel(f"{self.model.groups.group_side(gid).title()} · {state['name']} · {band}")
                form.addRow(title, join)
                retreat = QCheckBox("Attempt disengagement" if self.prior else "Attempt opening evasion")
                retreat_drm, gun_drm, range_drm, critical_drm = (self.spin() for _ in range(4))
                maneuver, cover, target = QComboBox(), QComboBox(), QComboBox()
                maneuver.addItems(("Hold", "Close", "Open"))
                cover.addItem("No screen", None)
                if self.prior:
                    for friend in divisions:
                        if friend != gid:
                            cover.addItem(f"Cover {states[friend]['name']}", friend)
                    cover.addItem("Torpedo screen", "torpedo_screen")
                target.addItem("Hold gunnery", None)
                for peer in possible[1 - side]:
                    for uid in states[peer]["members"]:
                        target.addItem(f"{states[peer]['name']} · {self.view.units[uid]['name']}", uid)
                form.addRow(retreat, retreat_drm)
                form.addRow("End-of-round range", maneuver)
                form.addRow("Other range-change DRM", range_drm)
                if self.prior:
                    form.addRow("Screen", cover)
                form.addRow("Gunnery target", target)
                form.addRow("Other gunnery DRM", gun_drm)
                form.addRow("Gunnery critical DRM", critical_drm)
                ships = [self.view.units[uid] for uid in state["members"]]
                eligible = self.model.groups.floatplane_ships(ships)
                if eligible and not night:
                    if len(ships) > 1:
                        for unit in ships:
                            fire = QCheckBox(f"Fire {unit['name']} at the selected target")
                            fire.setChecked(True)
                            self.fire_ships[unit["unit_id"]] = fire
                            form.addRow(fire)
                    for uid in eligible:
                        check = QCheckBox(f"{self.view.units[uid]['name']} | Code F fall-of-shot spotting")
                        check.setToolTip("Day gunnery only. Spend one extra SMA once per engagement for +1.")
                        check.setChecked(uid in paid)
                        check.setEnabled(uid not in paid)
                        self.floatplanes[uid] = check
                        form.addRow(check)
                torpedo = QComboBox()
                torpedo.addItem("Hold torpedoes", None)
                for index in range(1, target.count()):
                    torpedo.addItem(target.itemText(index), target.itemData(index))
                if self.prior:
                    form.addRow("Torpedo target", torpedo)
                self.rows.append((side, gid, state["members"], join, retreat, retreat_drm, maneuver, cover, target,
                                  gun_drm, torpedo, range_drm, critical_drm))
        self.resolve_button.setEnabled(True)
        self.split_button.setEnabled(bool(self.prior and any(damaged_split_ships(self.prior, uid)
                                                             for uid in self.prior["active"])))

    def apply(self):
        joins, orders, guns, torpedoes = [[], []], {}, [], []
        for side, gid, members, join, retreat, retreat_drm, maneuver, cover, target, modifier, torpedo, range_drm, critical in self.rows:
            if not join.isChecked():
                continue
            if gid not in self.lineup[side]:
                joins[side].append(gid)
            settings = {"range": maneuver.currentText(), "range_drm": range_drm.value()}
            if retreat.isChecked():
                settings["retreat"] = retreat_drm.value()
            if cover.currentData() == "torpedo_screen":
                settings["torpedo_screen"] = True
            elif cover.currentData():
                settings["cover"] = [cover.currentData()]
            orders[gid] = settings
            if target.currentData():
                guns.extend({"source": uid, "target": target.currentData(), "share": "1",
                             "modifier": modifier.value(), "critical_drm": critical.value()} for uid in members
                            if uid not in self.fire_ships or self.fire_ships[uid].isChecked())
            if torpedo.currentData():
                manifest = self.model.transit.ship_ratings(self.model.groups.states()[gid])
                torpedoes.extend({"source": uid, "target": torpedo.currentData(), "attacks": 0,
                                  "modifier": 0, "critical_drm": 0} for uid in members
                                 if (manifest[uid]["torpedo"] or 0) > 0 and manifest[uid]["code"] not in ("BB", "BBV", "BC"))
        floatplanes = [order["source"] for order in guns
                       if (check := self.floatplanes.get(order["source"])) and check.isEnabled() and check.isChecked()]
        night_order = None
        if not self.prior and self.night.isChecked():
            states = self.model.groups.states()
            night_order = {"requested": True, "capabilities": [self.model.transit.night_capability(states[gid])
                                                               for gid in self.anchors],
                           "polar_modifier": 0, "choice": "Long"}
        try:
            self.model.resolve(*self.anchors, joins=joins, orders=orders, gunnery=guns, torpedo_orders=torpedoes,
                               ruling=self.ruling.text(), sea=self.sea.currentText(),
                               weather=self.weather.currentText()[0], night_order=night_order,
                               protected_convoy=self.convoy.currentData(), convoy_radar=self.radar.isChecked(),
                               full_secondary=self.secondary.isChecked(), augmented_screen=self.augmented.isChecked(),
                               floatplane_ships=floatplanes,
                               maneuver_navies=[box.currentData() for box in self.navies])
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()

class DamagedDivisionDialog(QDialog):
    def __init__(self, model, prior, parent=None):
        super().__init__(parent)
        self.model, self.prior = model, prior
        self.setWindowTitle("Split Off Damaged Ships")
        self.division, self.ships = QComboBox(), QListWidget()
        self.name, self.ruling, self.status = QLineEdit(), QLineEdit(), QLabel()
        self.status.setWordWrap(True)
        states = model.groups.states()
        for uid in prior["active"]:
            if damaged_split_ships(prior, uid):
                self.division.addItem(states[uid]["name"], uid)
        form = QFormLayout(self)
        form.addRow("Source division", self.division)
        form.addRow("Ships damaged this round", self.ships)
        form.addRow("New division name", self.name)
        form.addRow("Reviewed split order", self.ruling)
        form.addRow(self.status)
        confirm = QPushButton("Split Off Selected Ships")
        confirm.clicked.connect(self.apply)
        form.addRow(confirm)
        self.division.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self, *_):
        self.ships.clear()
        for uid in damaged_split_ships(self.prior, self.division.currentData()):
            unit = self.model.view.units[uid]
            item = QListWidgetItem(f"{unit['name']} | {unit['naval_hits']} hull hits")
            item.setData(Qt.ItemDataRole.UserRole, uid)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.ships.addItem(item)

    def apply(self):
        ships = [item.data(Qt.ItemDataRole.UserRole) for index in range(self.ships.count())
                 if (item := self.ships.item(index)).checkState() == Qt.CheckState.Checked]
        try:
            self.model.split(self.division.currentData(), ships, name=self.name.text(), ruling=self.ruling.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
