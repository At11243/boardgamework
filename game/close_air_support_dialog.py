"""Allocate reviewed bombing factors to declared ground battles."""
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox,
                               QTableWidget, QTableWidgetItem)
from PySide6.QtCore import Qt

from game.close_air_support import CloseAirSupport
from game.airbase_strike import AirbaseStrike
from game.air_defense import AirDefense
from game.air_weather import ground_bombing_weather
from game.air_engagement_dialog import AirEngagementDialog
from game.target_aa import land_fire
from game.infrastructure_strike import InfrastructureStrike
from game.movement_sequence import orders, stage_defense, stage_raid
from game.strategic_strike import recorded_flying_weather
from rules.air_engagement import NIGHT_RANGES
from rules.interdiction import BAI_KINDS
from rules.infrastructure_strike import RIVER_BOMBING_WATERS
from rules.strategic_strike import WEATHER_FACTOR
from rules.turn_sequence import pending_ground_attacks, phasing_side

INFRASTRUCTURE_LABELS = {"port": "Port", "rail": "Rail line", "yard": "Rail marshalling yard", "bridge": "Bridge bombing",
                         "river_craft": "River craft bombing",
                         "coastal_battery": "Coastal battery bombing",
                         "naval_facility": "Naval facility bombing",
                         "bai": "Battlefield air interdiction", "sea_bai": "Sea-zone battlefield air interdiction"}


class CloseAirSupportDialog(QDialog):
    def __init__(self, view, parent=None, *, bombing=False, infrastructure=False, defend_order=None, combat_declaration=None, carpet=False):
        super().__init__(parent)
        self.setWindowTitle("Operational Bombing" if infrastructure else "Airbase Attack" if bombing else "Close Air Support")
        self.combat_declaration = combat_declaration
        self.carpet = carpet
        self.bombing = bombing or infrastructure or carpet
        self.infrastructure = infrastructure
        self.defend_order = defend_order
        self.declare_raid = bombing and orders(view) is not None and not defend_order
        self.night_supported = not carpet
        self.model = AirbaseStrike(view) if bombing else CloseAirSupport(view)
        if carpet:
            from game.carpet_bombing import CarpetBombing

            self.setWindowTitle("Declare Carpet Bombing")
            self.model = CarpetBombing(view)
        self.target, self.side = QComboBox(), QComboBox()
        self.terrain, self.ruling, self.status = QLineEdit(), QLineEdit(), QLabel()
        self.status.setWordWrap(True)
        self.terrain.setPlaceholderText("Enter the reviewed multiplier, such as 1")
        if infrastructure:
            targets = ({"target_hex": view.selected_hex_key, "kind": kind} for kind in INFRASTRUCTURE_LABELS
                       if view.selected_hex_key is not None and InfrastructureStrike(view, kind).available())
        else:
            targets = ({"target_hex": key} for key in ([tuple(defend_order["target"])] if defend_order else self.model.target_bases())) if bombing else pending_ground_attacks(view.turn_state)
        for row in targets:
            if combat_declaration and combat_declaration[0] != row["attack_id"]:
                continue
            name = view.mapped_hex_reference(tuple(row["target_hex"]))
            if infrastructure:
                name += " · " + INFRASTRUCTURE_LABELS[row["kind"]]
            self.target.addItem(name, row)
        active = phasing_side(view.turn_state)
        sides = (defend_order["side"],) if defend_order else (active, "allied" if active == "axis" else "axis")
        if combat_declaration:
            sides = (combat_declaration[1],)
        for side in sides:
            self.side.addItem(side.title(), side)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(("Aircraft", "Maximum factors", "Factors", "Enemy interceptor", "Ground attack (T)"))
        self.table.setColumnHidden(4, True)
        self.auto = QCheckBox("Resolve target interception and AA")
        self.auto.setChecked(bool(combat_declaration) or self.bombing and not self.declare_raid)
        self.auto.setVisible(not self.bombing)
        self.formation = QCheckBox("Resolve air-to-air formations")
        self.formation.setEnabled(not self.declare_raid)
        self.night_region = QComboBox()
        self.night_region.addItem("Daylight", None)
        for region in NIGHT_RANGES:
            self.night_region.addItem(f"Night • {region}", region)
        if defend_order:
            self.night_region.setCurrentIndex(self.night_region.findData(defend_order.get("night_region")))
            self.night_region.setEnabled(False)
            if defend_order.get("night_region"):
                self.formation.setChecked(True)
                self.formation.setEnabled(False)
        self.fire_back = QCheckBox("Attacking aircraft may return fire" if self.bombing else "CAS aircraft may return fire")
        self.calculate_aa = QCheckBox("Calculate target AA from reviewed sources")
        self.aa_preview = QLabel()
        self.aa_preview.setWordWrap(True)
        self.weather_preview = QLabel()
        self.weather_preview.setWordWrap(True)
        self.determined = QCheckBox("Determined bombing attack (DBA)")
        self.determined.setEnabled(False)
        self.calculate_aa.toggled.connect(self.determined.setEnabled)
        self.calculate_aa.toggled.connect(lambda enabled: self.aa.setEnabled(not enabled))
        self.aa, self.aa_drm, self.intercept, self.reply = (QSpinBox() for _ in range(4))
        self.bai_hex_count = QSpinBox()
        self.bai_hex_count.setRange(0, 9999)
        self.bai_hex_count.setSpecialValueText("Unreviewed")
        self.bai_hex_count.setToolTip("Include water hexes in the count. Confirm all land batteries in the zone are entered.")
        self.functioning_yard = QCheckBox("Confirmed enemy rail supply line to this yard")
        self.bridge_end = QComboBox()
        self.unit_target, self.river_water = QComboBox(), QComboBox()
        self.facility_clear = QCheckBox("Confirm all shipping under construction or repair is recorded")
        self.river_water.addItems(("", *RIVER_BOMBING_WATERS))
        self.aa.setRange(0, 99)
        for box in (self.aa_drm, self.intercept, self.reply):
            box.setRange(-30, 30)
        form = QFormLayout(self)
        form.addRow("Target" if self.bombing else "Declared attack", self.target)
        form.addRow("Attacking side" if self.bombing else "Side flying CAS", self.side)
        form.addRow(self.auto)
        form.addRow(self.formation)
        form.addRow(self.table)
        form.addRow("Reviewed target AA", self.aa)
        form.addRow(self.calculate_aa)
        form.addRow("Total printed sea-zone hexes", self.bai_hex_count)
        form.addRow(self.aa_preview)
        form.addRow(self.determined)
        form.addRow("AA DRM", self.aa_drm)
        form.addRow("Interception DRM", self.intercept)
        form.addRow(self.fire_back)
        form.addRow("Return fire DRM", self.reply)
        if not self.bombing:
            form.addRow("Attacker CAS terrain multiplier", self.terrain)
        if self.night_supported:
            form.addRow("Flight conditions", self.night_region)
        form.addRow(self.functioning_yard)
        form.addRow("Other bridge bank", self.bridge_end)
        form.addRow("Target counter", self.unit_target)
        form.addRow("Reviewed water", self.river_water)
        form.addRow(self.facility_clear)
        form.addRow(self.weather_preview)
        form.addRow("Operating conditions and resolved defenses", self.ruling)
        form.addRow(self.status)
        self.resolve_button = QPushButton("Resolve Bombing" if self.bombing else "Record CAS")
        if combat_declaration:
            self.resolve_button.setText("Declare Carpet Bombing" if carpet else "Declare CAS")
        if self.declare_raid or self.defend_order:
            self.resolve_button.setText("Set Raid Defenses" if self.defend_order else "Declare Raid")
        self.resolve_button.clicked.connect(self.record)
        form.addRow(self.resolve_button)
        self.target.currentIndexChanged.connect(self.refresh)
        self.side.currentIndexChanged.connect(self.refresh)
        self.auto.toggled.connect(self.update_defense)
        self.formation.toggled.connect(self.update_defense)
        self.night_region.currentIndexChanged.connect(self.select_flight_conditions)
        self.calculate_aa.toggled.connect(self.update_defense)
        self.bai_hex_count.valueChanged.connect(self.update_aa_preview)
        self.bridge_end.currentIndexChanged.connect(self.update_aa_preview)
        self.refresh()
        self.update_defense()

    def update_defense(self):
        enabled = self.auto.isChecked()
        self.table.setColumnHidden(3, not enabled or self.formation.isChecked())
        self.table.horizontalHeaderItem(2).setText("Factors committed" if enabled else "Reviewed delivered factors")
        form = self.layout()
        for field in (self.aa, self.aa_drm, self.intercept, self.reply, self.fire_back, self.formation, self.calculate_aa, self.determined):
            form.setRowVisible(field, enabled)
        kind = (self.target.currentData() or {}).get("kind")
        if self.defend_order or kind in BAI_KINDS:
            form.setRowVisible(self.determined, False)
        form.setRowVisible(self.bai_hex_count, enabled and kind == "sea_bai" and self.calculate_aa.isChecked())
        form.setRowVisible(self.aa_preview, enabled and self.calculate_aa.isChecked())
        self.update_aa_preview()
        if self.night_supported:
            form.setRowVisible(self.night_region, self.declare_raid or enabled)

    def select_flight_conditions(self):
        if not self.declare_raid and not self.defend_order:
            night = self.night_region.currentData() is not None
            if night:
                self.formation.setChecked(True)
            self.formation.setEnabled(not night)

    def refresh(self, *_):
        attack = self.target.currentData()
        kind = attack.get("kind") if attack else None
        bai = kind in BAI_KINDS
        self.layout().setRowVisible(self.bai_hex_count, self.auto.isChecked() and kind == "sea_bai"
                                    and self.calculate_aa.isChecked())
        self.weather_preview.clear()
        if bai and getattr(self, "previous_kind", None) != kind:
            self.determined.setChecked(False)
            self.calculate_aa.setChecked(True)
        self.previous_kind = kind
        self.layout().setRowVisible(self.determined, self.auto.isChecked() and not self.defend_order and not bai)
        self.layout().setRowVisible(self.weather_preview, bool(attack))
        if attack and self.carpet:
            weather = recorded_flying_weather(self.model.view, tuple(attack["target_hex"]))
            self.weather_preview.setText(f"Target weather {weather} · delivered factors ×{WEATHER_FACTOR[weather]}"
                                         if weather else "Determine target weather before resolving carpet bombing.")
        elif attack and kind != "sea_bai":
            weather = ground_bombing_weather(self.model.view, tuple(attack["target_hex"]), self.side.currentData())
            if weather:
                label = {"G": "Good", "P": "Poor", "S": "Severe"}[weather["weather"]]
                self.weather_preview.setText(f"Target weather {label} · delivered factors ×{weather['scale']}")
            else:
                self.weather_preview.setText("Target weather unrecorded. Include it in the mission review.")
        self.functioning_yard.setChecked(False)
        self.layout().setRowVisible(self.functioning_yard, bool(attack and attack.get("kind") == "yard"))
        self.layout().setRowVisible(self.bridge_end, kind == "bridge")
        self.bridge_end.clear()
        self.layout().setRowVisible(self.unit_target, kind in ("river_craft", "coastal_battery", "naval_facility"))
        self.layout().setRowVisible(self.river_water, kind == "river_craft")
        self.unit_target.clear()
        self.river_water.setCurrentIndex(0)
        self.layout().setRowVisible(self.facility_clear, kind == "naval_facility")
        self.facility_clear.setChecked(False)
        self.terrain.setEnabled(self.side.currentData() == phasing_side(self.model.view.turn_state))
        self.ids = []
        self.table.setRowCount(0)
        self.table.setColumnHidden(4, True)
        self.resolve_button.setEnabled(False)
        if not attack:
            if self.infrastructure:
                self.status.setText("Select a target hex on the map before opening Operational Bombing.")
            return
        if self.infrastructure:
            self.model = InfrastructureStrike(self.model.view, attack["kind"])
            try:
                site, side = tuple(attack["target_hex"]), self.side.currentData()
                target_type = self.model.target_type(site, side)
                if kind == "bridge":
                    for end in sorted(target_type):
                        self.bridge_end.addItem(self.model.view.mapped_hex_reference(end), end)
                if kind == "river_craft":
                    for uid, (unit, *_) in target_type.items():
                        self.unit_target.addItem(unit["name"], uid)
                    mapped_water = self.model.river_water(site)
                    self.river_water.setEnabled(mapped_water is None)
                    if mapped_water:
                        self.river_water.setCurrentText(mapped_water)
                if kind == "coastal_battery":
                    for uid, unit in target_type.items():
                        self.unit_target.addItem(unit["name"], uid)
                if kind == "naval_facility":
                    for facility in sorted(target_type):
                        self.unit_target.addItem(facility, facility)
                if kind == "sea_bai":
                    zone, area, _ = target_type
                    weather = self.model.mission_weather(site, side, zone=zone)
                    conditions = (f"{weather['sea']} · delivered factors ×{weather['scale']}" if weather
                                  else "Sea condition unrecorded. Include it in the mission review.")
                    self.weather_preview.setText(f"{zone} · {len(area)} mapped hexes · {conditions}")
            except ValueError as error:
                self.status.setText(str(error))
                return
        self.status.clear()
        enemy = "allied" if self.side.currentData() == "axis" else "axis"
        defense = AirDefense(self.model.view, tuple(attack["target_hex"]))
        candidates = defense.interceptors(enemy, include_ids=True, require_target_control=False,
                                          airbase_attack=self.bombing and not self.infrastructure)
        self.aa.setValue(0 if bai else defense.reviewed_light_aa(enemy))
        for uid in self.model.view.units:
            if self.defend_order and uid not in self.defend_order["loads"]:
                continue
            try:
                unit, side, rating = self.model.rating(uid, tuple(attack["target_hex"]))
            except ValueError:
                continue
            if side != self.side.currentData():
                continue
            index = len(self.ids)
            self.ids.append(uid)
            self.table.insertRow(index)
            loaded = self.defend_order["loads"][uid] if self.defend_order else ""
            for col, value in enumerate((unit["name"], rating["ceiling"], loaded)):
                item = QTableWidgetItem(value)
                if col < 2 or self.defend_order:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(index, col, item)
            fighter = QComboBox()
            fighter.addItem("None", None)
            for interceptor, name, *_ in candidates:
                fighter.addItem(name, interceptor)
            self.table.setCellWidget(index, 3, fighter)
            if "bai_ground_configuration" in rating:
                config = QCheckBox()
                config.setAccessibleName(f"{unit['name']} ground attack configuration")
                config.toggled.connect(lambda selected, counter=uid, row=index:
                                       self.configure_ground_attack(counter, row, selected))
                self.table.setCellWidget(index, 4, config)
                self.table.setColumnHidden(4, False)
        self.resolve_button.setEnabled(bool(self.ids))
        self.update_defense()
        if self.infrastructure and not self.ids:
            self.status.setText("No ready aircraft can strike this target in the current substep.")

    def configure_ground_attack(self, uid, row, selected):
        configured = self.model.ground_attack_configured
        if selected:
            configured.add(uid)
        else:
            configured.discard(uid)
        target = tuple(self.target.currentData()["target_hex"])
        try:
            _, _, rating = self.model.rating(uid, target)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.table.item(row, 1).setText(rating["ceiling"])
        self.status.clear()

    def update_aa_preview(self):
        attack = self.target.currentData()
        side = self.side.currentData()
        if not self.calculate_aa.isChecked() or not attack or not side:
            return
        label = ("Carpet bombing" if self.carpet else "BAI" if attack.get("kind") == "bai" else "Port bombing"
                 if attack.get("kind") in ("port", "naval_facility")
                 else "Operational bombing" if self.bombing else "CAS")
        try:
            site = tuple(attack["target_hex"])
            if attack.get("kind") == "sea_bai":
                _, area, _ = self.model.target_type(site, side)
                fire = self.model.sea_aa(site, side, area, self.bai_hex_count.value())
            elif attack.get("kind") == "bridge":
                end = self.bridge_end.currentData()
                if end is None:
                    self.aa_preview.clear()
                    return
                fire = self.model.bridge_aa(site, end, side)
            else:
                fire = land_fire(self.model.view, site, side, label, attack=None if self.bombing else attack)
        except ValueError as error:
            self.aa_preview.setText(str(error))
            return
        summary = f"{len(fire['sources'])} reviewed AA sources. Aircraft type and mission determine the applicable strength."
        if fire["unconfirmed_organic"]:
            summary += " Unconfirmed organic AA: " + ", ".join(fire["unconfirmed_organic"]) + "."
        self.aa_preview.setText(summary)

    def record(self):
        attack = self.target.currentData()
        if attack is None:
            return
        delivered = {uid: value for index, uid in enumerate(self.ids) if (value := self.table.item(index, 2).text().strip())}
        defenses = None
        if self.auto.isChecked():
            pairs = {uid: interceptor for index, uid in enumerate(self.ids)
                     if (interceptor := self.table.cellWidget(index, 3).currentData()) is not None}
            defenses = {"interceptions": pairs, "aa": self.aa.value(), "aa_drm": self.aa_drm.value(),
                        "intercept_drm": self.intercept.value(), "return_drm": self.reply.value(),
                        "return_fire": self.fire_back.isChecked()}
            if self.calculate_aa.isChecked():
                defenses.update(calculate_aa=True, determined=self.determined.isChecked()
                                and not self.defend_order and attack.get("kind") not in BAI_KINDS)
                if attack.get("kind") == "sea_bai":
                    defenses["bai_hex_count"] = self.bai_hex_count.value()
        try:
            if defenses is not None and self.formation.isChecked() and delivered:
                dialog = AirEngagementDialog(self.model, tuple(attack["target_hex"]), self.side.currentData(), delivered, self,
                                             airbase_attack=self.bombing and not self.infrastructure and not self.carpet,
                                             raid_defense=bool(self.defend_order), night_region=self.night_region.currentData())
                if not dialog.exec():
                    return
                defenses.update(interceptions={}, formation=dialog.result_plan)
            if self.infrastructure:
                self.model.record(tuple(attack["target_hex"]), self.side.currentData(), delivered, ruling=self.ruling.text(),
                                  defense=defenses, functioning_yard=self.functioning_yard.isChecked(),
                                  bridge_end=self.bridge_end.currentData(), unit_target=self.unit_target.currentData(),
                                  river_water=self.river_water.currentText(), facility_clear=self.facility_clear.isChecked())
            elif self.defend_order:
                stage_defense(self.model, self.defend_order, defenses, self.ruling.text())
            elif self.declare_raid:
                stage_raid(self.model, tuple(attack["target_hex"]), self.side.currentData(), delivered, self.ruling.text(),
                           night_region=self.night_region.currentData())
            elif self.combat_declaration:
                from game.combat_sequence import stage_air_mission

                stage_air_mission(self.model, attack["attack_id"], self.side.currentData(), delivered,
                                  kind="carpet" if self.carpet else "cas",
                                  terrain_multiplier=self.terrain.text(), ruling=self.ruling.text(), defense=defenses)
            elif self.bombing:
                self.model.record(tuple(attack["target_hex"]), self.side.currentData(), delivered,
                                  ruling=self.ruling.text(), defense=defenses)
            else:
                self.model.record(attack["attack_id"], self.side.currentData(), delivered,
                                  terrain_multiplier=self.terrain.text(), ruling=self.ruling.text(), defense=defenses)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
