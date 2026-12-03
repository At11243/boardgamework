"""Co-located ship selection and reviewed printed sea-zone voyages."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from game.air_supply import AirSupply
from game.coastal_defence import CoastalDefence
from game.convoy_scatter import ConvoyScatter
from game.naval_cargo_dialog import NavalCargoDialog
from game.naval_gunfire import NavalGunfire
from game.naval_intelligence import NavalIntelligence
from game.naval_group_operations_dialog import NavalCapitalRasDialog, NavalRasDialog, NavalReorganizeDialog
from game.naval_replenishment import NavalReplenishment
from game.naval_task_groups import NavalTaskGroups
from game.naval_routes import NavalRoutes
from game.naval_spotting import NavalSpotting
from game.naval_transit import NavalTransit
from game.soviet_recovery import soviet_food_effects
from rules.coastal_defence import COASTAL_TORPEDO_ATTEMPTS, COASTAL_WATERS, coastal_strength
from rules.naval_combat import (
    GUNNERY_CAPITALS, GUNNERY_CHART_YEARS, GUNNERY_NAVY_DRMS, RANGE_BANDS, maneuver_efficiencies, transit_weather_effects,
)
from rules.naval_night import NIGHT_CAPABILITIES, polar_night_check
from rules.naval_intelligence import NIM_AGENCIES
from rules.naval_service import MAGAZINE_CHARGES, SERVICE_FACILITIES, emergency_return_due, refuel_duration
from rules.naval_task_groups import cruising_allowance, naval_segment


class NavalTaskGroupDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Naval Task Groups")
        self.model = NavalTaskGroups(view)
        self.reference_lookup = AirSupply(view)
        self.view = view
        form = QFormLayout(self)
        self.group = QComboBox()
        self.group.addItem("Form a new task group", None)
        spotting = NavalSpotting(view)
        spotted_by = {key: side.title() for side in ("axis", "allied") for key in spotting.spotted_groups(side)}
        for group, state in self.model.states().items():
            if state["members"] and tuple(state["site"]) == view.selected_hex_key:
                label = f"{state['name']} · {state['kind']} · {state['fuel']} SMA left"
                if state.get("extended_supply"):
                    label += f" · Extended Supply ({cruising_allowance(state)} SMP)"
                if group in spotted_by:
                    label += f" · spotted by {spotted_by[group]}"
                self.group.addItem(label, group)
        self.ships = QListWidget()
        for uid, unit, _ in self.model.candidates(view.selected_hex_key):
            item = QListWidgetItem(unit["name"])
            item.setData(Qt.ItemDataRole.UserRole, uid)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.ships.addItem(item)
        self.name, self.destination, self.zones, self.ruling = (QLineEdit() for _ in range(4))
        self.destination.setPlaceholderText("Printed hex reference, including region")
        self.zones.setPlaceholderText("Printed sea-zone IDs separated by commas")
        self.fuel = QSpinBox()
        self.fuel.setRange(1, 999)
        self.arrive = QCheckBox("Arrive in a friendly port")
        self.search = QCheckBox("Use destroyer Search Mode on this leg")
        self.full_supply = QCheckBox("Confirm Full Supply on departure")
        self.extend_supply = QCheckBox("Begin Extended Supply on this leg")
        self.extend_supply.setToolTip("Adds 50% of departure SMA and lowers cruising speed one class.")
        self.recovery = QLabel()
        self.emergency_return = QCheckBox("Confirm this is the nearest suitable port for emergency work")
        self.dkm_orders = QLineEdit()
        self.dkm_orders.setPlaceholderText("Optional. Cite the OB order covering each affected German ship.")
        form.addRow("Task group", self.group)
        form.addRow("Ships at this port", self.ships)
        form.addRow("Task-group name", self.name)
        form.addRow("Limiting remaining SMA points", self.fuel)
        form.addRow("Destination hex", self.destination)
        form.addRow("Sea-zone route", self.zones)
        form.addRow(self.arrive)
        form.addRow(self.full_supply)
        form.addRow(self.extend_supply)
        form.addRow(self.recovery)
        form.addRow(self.search)
        form.addRow(self.emergency_return)
        form.addRow("German departure orders", self.dkm_orders)
        self.dkm_orders_label = form.labelForField(self.dkm_orders)
        form.addRow("Ship, route or port evidence", self.ruling)
        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)
        self.commit = QPushButton()
        self.commit.clicked.connect(self.apply)
        form.addRow(self.commit)
        self.hold_button = QPushButton("Hold Station for This Segment")
        self.hold_button.clicked.connect(self.hold)
        form.addRow(self.hold_button)
        self.spot_button = QPushButton("Attempt Naval Spotting…")
        self.spot_button.clicked.connect(lambda: NavalSpottingDialog(view, self.group.currentData(), self).exec())
        form.addRow(self.spot_button)
        self.watcher_button = QPushButton("Resolve Coastal Watchers…")
        self.watcher_button.clicked.connect(self.coastal_watchers)
        form.addRow(self.watcher_button)
        self.intelligence_button = QPushButton("Assign Intelligence Port Watch…")
        self.intelligence_button.clicked.connect(self.claim_intelligence)
        form.addRow(self.intelligence_button)
        self.transit_button = QPushButton("Resolve Transit Combat…")
        self.transit_button.clicked.connect(self.transit)
        form.addRow(self.transit_button)
        self.scatter_button = QPushButton("Resolve Convoy Scattering…")
        self.scatter_button.clicked.connect(self.scatter)
        form.addRow(self.scatter_button)
        self.gunfire_button = QPushButton("Prepare Combat Gunnery Support…")
        self.gunfire_button.clicked.connect(self.gunfire)
        form.addRow(self.gunfire_button)
        self.coastal_button = QPushButton("Resolve Coastal Defence Fire…")
        self.coastal_button.clicked.connect(self.coastal_fire)
        form.addRow(self.coastal_button)
        self.refuel_button = QPushButton("Port Refueling…")
        self.refuel_button.clicked.connect(self.refuel)
        form.addRow(self.refuel_button)
        self.reorganize_button = QPushButton("Split or Recombine…")
        self.reorganize_button.clicked.connect(self.reorganize)
        form.addRow(self.reorganize_button)
        self.ras_button = QPushButton("Supply Ship Operations…")
        self.ras_button.clicked.connect(self.ras)
        form.addRow(self.ras_button)
        self.capital_ras_button = QPushButton("Refuel Escort from Capital Ship…")
        self.capital_ras_button.clicked.connect(self.capital_ras)
        form.addRow(self.capital_ras_button)
        self.cargo_button = QPushButton("Convoy Cargo…")
        self.cargo_button.clicked.connect(self.cargo)
        form.addRow(self.cargo_button)
        self.group.currentIndexChanged.connect(self.show_operation)
        self.full_supply.toggled.connect(self.update_extended_supply)
        self.show_operation()

    def show_operation(self, *_):
        sailing = self.group.currentData() is not None
        form = self.layout()
        for widget in (self.ships, self.name, self.fuel, self.destination, self.zones, self.arrive):
            form.setRowVisible(widget, sailing == (widget in (self.destination, self.zones, self.arrive)))
        self.commit.setText("Sail Task Group" if sailing else "Form Task Group")
        state = self.model.states().get(self.group.currentData(), {})
        capable = sailing and state.get("allowance") in (14, 21) and "Convoy" not in state["kind"]
        self.full_supply.setVisible(capable and state.get("port", False))
        if self.full_supply.isHidden():
            self.full_supply.setChecked(False)
        self.update_extended_supply()
        remaining = state.get("recovery_until", 0) - naval_segment(self.view.movement_window()) if sailing else 0
        self.recovery.setVisible(remaining > 0)
        self.recovery.setText(f"Extended patrol recovery · {remaining} segment(s) until departure" if remaining > 0 else "")
        ships = [self.view.units.get(uid) for uid in state.get("members", ())]
        self.dkm_orders.setVisible(bool(sailing and state.get("port") and all(ships) and self.model.dkm_ships(ships)))
        self.dkm_orders_label.setVisible(not self.dkm_orders.isHidden())
        if self.dkm_orders.isHidden():
            self.dkm_orders.clear()
        returning = sailing and any(emergency_return_due(ship or {}, self.view.movement_window()[0]) for ship in ships)
        depleted = sailing and not state.get("port") and state.get("fuel") == 0
        fuel_damage = sailing and state.get("port") and any(ship and ship.get("naval_fuel_repair_turns") for ship in ships)
        prompt = "Confirm this is the nearest suitable port for emergency work"
        if depleted:
            prompt = "Confirm a direct return to a port that can refuel this ship"
        elif fuel_damage:
            prompt = "Confirm a direct transfer to a friendly dockyard or shipyard"
        if returning:
            prompt = "Confirm a direct return to a Naval Dockyard for full repairs"
        self.emergency_return.setText(prompt)
        self.emergency_return.setVisible(bool(returning or fuel_damage or depleted or sailing and not state.get("port")
                                              and self.model.needs_emergency(ships)))
        if self.emergency_return.isHidden():
            self.emergency_return.setChecked(False)
        self.hold_button.setVisible(sailing and not state.get("port"))
        self.spot_button.setVisible(sailing)
        self.watcher_button.setVisible(sailing and NavalSpotting(self.view).watcher_leg(self.group.currentData()) is not None)
        self.intelligence_button.setVisible(sailing and bool(NavalIntelligence(self.view).port_watches(self.group.currentData())))
        self.transit_button.setVisible(sailing and not state.get("port"))
        self.scatter_button.setVisible(sailing and not state.get("port") and "Task Force" in state.get("kind", ""))
        self.scatter_button.setEnabled(bool(ConvoyScatter(self.view).targets(self.group.currentData())))
        self.gunfire_button.setVisible(sailing and not state.get("port") and self.view.movement_window()[2] == "movement_naval_segments"
                                       and any(kind in state.get("kind", "") for kind in ("Task Force", "Battle Group")))
        coastal = CoastalDefence(self.view)
        group_id = self.group.currentData()
        self.coastal_button.setVisible(bool(sailing and (
            (not state.get("port") and coastal.mission(group_id)) or coastal.transit(group_id)
        )))
        self.search.setVisible(sailing and any(label in state.get("kind", "") for label in ("Task Force", "Battle Group")))
        if self.search.isHidden():
            self.search.setChecked(False)
        self.refuel_button.setVisible(sailing and state.get("port", False))
        self.reorganize_button.setVisible(sailing)
        self.ras_button.setVisible(sailing)
        self.capital_ras_button.setVisible(sailing and NavalReplenishment(self.view).capital_oiler_candidate(state))
        self.cargo_button.setVisible(sailing and state.get("port", False) and "Convoy" in state.get("kind", ""))

    def update_extended_supply(self, *_):
        state = self.model.states().get(self.group.currentData(), {})
        available = ((self.full_supply.isChecked() or state.get("departure_fuel")) and not state.get("extended_supply"))
        self.extend_supply.setVisible(bool(available))
        if not available:
            self.extend_supply.setChecked(False)

    def cargo(self):
        if NavalCargoDialog(self.view, self.group.currentData(), self).exec():
            self.accept()

    def coastal_watchers(self):
        if CoastalWatcherDialog(self.view, self.group.currentData(), self).exec():
            self.accept()

    def claim_intelligence(self):
        model, group = NavalIntelligence(self.view), self.group.currentData()
        ledger = model.ledger()
        watches = {NIM_AGENCIES[ledger.searches[watch["search_id"]]["agency"]][0]: uid
                   for uid, watch in model.port_watches(group).items()}
        if not watches:
            return
        label, accepted = QInputDialog.getItem(self, "Intelligence Port Watch", "Assign this watch to the departing group?",
                                               list(watches), editable=False)
        if accepted:
            try:
                model.claim(group, watches[label])
            except ValueError as error:
                self.status.setText(str(error))
                return
            self.accept()

    def reorganize(self):
        if NavalReorganizeDialog(self.model, self.group.currentData(), self).exec():
            self.accept()

    def ras(self):
        if NavalRasDialog(self.view, self.group.currentData(), self).exec():
            self.accept()

    def capital_ras(self):
        if NavalCapitalRasDialog(self.view, self.group.currentData(), self).exec():
            self.accept()

    def refuel(self):
        if NavalRefuelDialog(self.view, self.model, self.group.currentData(), self).exec():
            self.accept()

    def transit(self):
        if NavalTransitDialog(self.view, self.group.currentData(), self).exec():
            self.accept()

    def scatter(self):
        if ConvoyScatterDialog(self.view, self.group.currentData(), self).exec():
            self.accept()

    def gunfire(self):
        if NavalGunfireDialog(self.view, self.group.currentData(), self).exec():
            self.accept()

    def coastal_fire(self):
        if CoastalFireDialog(self.view, self.group.currentData(), self).exec():
            self.accept()

    def hold(self):
        try:
            self.model.hold(self.group.currentData(), self.ruling.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()

    def apply(self):
        group = self.group.currentData()
        try:
            if group:
                site = self.reference_lookup.resolve_drop_reference(self.destination.text())
                zones = [zone.strip() for zone in self.zones.text().split(",")]
                self.model.sail(group, site, zones, arrive=self.arrive.isChecked(), ruling=self.ruling.text(),
                                emergency_port_confirmed=self.emergency_return.isChecked(), search=self.search.isChecked(),
                                full_supply=self.full_supply.isChecked(), extend_supply=self.extend_supply.isChecked(),
                                dkm_orders=self.dkm_orders.text())
            else:
                ids = [item.data(Qt.ItemDataRole.UserRole) for index in range(self.ships.count())
                       if (item := self.ships.item(index)).checkState() == Qt.CheckState.Checked]
                self.model.form(ids, self.name.text(), self.fuel.value(), self.ruling.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()


class CoastalWatcherDialog(QDialog):
    def __init__(self, view, group, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Coastal Watchers")
        self.model, self.group, self.references = NavalSpotting(view), group, AirSupply(view)
        leg = self.model.watcher_leg(group)
        zone = leg["payload"]["zones"][-1] if leg else "No current sailing leg"
        self.site, self.ruling, self.status = QLineEdit(), QLineEdit(), QLabel()
        self.site.setPlaceholderText("Printed coast or island hex reference")
        self.ruling.setPlaceholderText("Confirm this shore is inside the entered sea zone")
        self.sea, self.modifier = QComboBox(), QSpinBox()
        self.sea.addItem("Choose sea conditions", None)
        for sea in ("Calm", "Rough", "Stormy"):
            self.sea.addItem(sea, sea)
        if leg and (sea := self.model.recorded_sea(leg["payload"]["after_group"])):
            self.sea.setCurrentIndex(self.sea.findData(sea))
            self.sea.setEnabled(False)
        self.modifier.setRange(-20, 20)
        self.german = QCheckBox("German observers")
        self.status.setWordWrap(True)
        form = QFormLayout(self)
        form.addRow("Entered sea zone", QLabel(zone))
        form.addRow("Watching coast or island", self.site)
        form.addRow("Sea conditions", self.sea)
        form.addRow(self.german)
        form.addRow("Other reviewed DRM", self.modifier)
        form.addRow("Coast and zone evidence", self.ruling)
        form.addRow(self.status)
        roll = QPushButton("Roll for Spotting")
        roll.setEnabled(leg is not None)
        roll.clicked.connect(self.apply)
        form.addRow(roll)

    def apply(self):
        try:
            site = self.references.resolve_drop_reference(self.site.text())
            result = self.model.record_watchers(self.group, site, ruling=self.ruling.text(), sea=self.sea.currentData(),
                                                german=self.german.isChecked(), modifier=self.modifier.value())
        except ValueError as error:
            self.status.setText(str(error))
            return
        contact = "Task group spotted" if result["spotted"] else "Task group unspotted by watchers"
        self.model.view.window().statusBar().showMessage(f"Coastal Watchers {result['result']} · {contact}")
        self.accept()


class NavalRefuelDialog(QDialog):
    def __init__(self, view, model, group, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Port Refueling")
        self.model, self.group = model, group
        state = model.states()[group]
        self.work = state.get("refueling")
        form = QFormLayout(self)
        self.facility, self.full_fuel, self.points, self.ruling = QComboBox(), QSpinBox(), QLineEdit(), QLineEdit()
        self.facility.addItems(SERVICE_FACILITIES)
        port = view.map_definitions.get(view.selected_hex_key, {}).get("port") or {}
        self.facility.setEnabled(not self.work and port.get("facilities") == "Present")
        self.full_fuel.setRange(1, 9999)
        self.full_fuel.setValue(state["fuel"])
        self.points.setPlaceholderText("Fuel Points required to fill the group")
        self.supplied = QCheckBox("Confirm the port is supplied")
        form.addRow("Current fuel", QLabel(f"{state['fuel']} SMA"))
        if state.get("depleted_refuel_segments"):
            form.addRow("Fuel-depleted replenishment", QLabel(f"{refuel_duration(state)} full naval segments in port"))
        form.addRow("Reviewed facility", self.facility)
        if self.work:
            self.facility.setCurrentText(self.work["facility"])
            form.addRow("Reserved transfer", QLabel(f"{self.work['points']} FP · {self.work['full_fuel']} SMA when complete"))
        else:
            form.addRow("Limiting full-tank SMA", self.full_fuel)
            form.addRow("Reviewed Fuel Points", self.points)
        form.addRow(self.supplied)
        form.addRow("Fuel chart and supply evidence", self.ruling)
        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)
        button = QPushButton("Complete Refueling" if self.work else "Book Refueling")
        button.clicked.connect(self.apply)
        form.addRow(button)

    def apply(self):
        try:
            self.model.refuel(self.group, facility=self.facility.currentText(), supplied=self.supplied.isChecked(),
                              ruling=self.ruling.text(), full_fuel=self.full_fuel.value(), fuel_points=self.points.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()


class NavalRouteDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Review Sea-Zone Route")
        self.model = NavalRoutes(view)
        form = QFormLayout(self)
        self.operation = QComboBox()
        self.operation.addItems(("Identify the selected hex's zone", "Record adjacent sea zones", "Close a sea-zone connection"))
        self.zone, self.adjacent, self.ruling = (QLineEdit() for _ in range(3))
        form.addRow("Operation", self.operation)
        form.addRow("Printed sea zone", self.zone)
        form.addRow("Adjacent printed zone", self.adjacent)
        form.addRow("Map evidence", self.ruling)
        self.feedback = QLabel()
        form.addRow(self.feedback)
        commit = QPushButton("Record Sea Zone")
        commit.clicked.connect(self.record)
        form.addRow(commit)

    def record(self):
        operation = self.operation.currentIndex()
        try:
            self.model.record(self.zone.text(), adjacent=self.adjacent.text() if operation else None,
                              allowed=operation != 2, ruling=self.ruling.text())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()


class NavalSpottingDialog(QDialog):
    def __init__(self, view, spotter, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Naval Spotting")
        self.model, self.spotter = NavalSpotting(view), spotter
        form = QFormLayout(self)
        self.target, self.sea = QComboBox(), QComboBox()
        self.candidates = self.model.candidates(spotter)
        for key, state in self.candidates.items():
            search = self.model.groups.search_modifier(spotter, view.movement_window(), state["zone"])
            label = f"{state['name']} · {state['zone']}"
            if search:
                label += f" · Search Mode +{search}"
            self.target.addItem(label, key)
        self.sea.addItem("Unrecorded", None)
        for sea in ("Calm", "Rough", "Stormy"):
            self.sea.addItem(sea, sea)
        self.drm, self.counter_drm = QSpinBox(), QSpinBox()
        for field in (self.drm, self.counter_drm):
            field.setRange(-99, 99)
        self.counter = QCheckBox("Resolve reciprocal spotting")
        self.radar = QCheckBox("Confirm spotting group has radar equipment")
        self.counter_radar = QCheckBox("Confirm reciprocal group has radar equipment")
        self.counter_radar.setEnabled(False)
        self.counter_drm.setEnabled(False)
        self.counter.toggled.connect(self.counter_radar.setEnabled)
        self.counter.toggled.connect(self.counter_drm.setEnabled)
        self.ruling, self.status = QLineEdit(), QLabel()
        self.status.setWordWrap(True)
        if not self.target.count():
            self.status.setText("This group has no eligible untried contact in an occupied or visited sea zone.")
        form.addRow("Opposing group in a visited sea zone", self.target)
        form.addRow("Sea conditions", self.sea)
        form.addRow("Other spotting DRM (e.g. naval efficiency)", self.drm)
        form.addRow(self.radar)
        form.addRow(self.counter)
        form.addRow("Other reciprocal DRM", self.counter_drm)
        form.addRow(self.counter_radar)
        form.addRow("Spotting evidence", self.ruling)
        form.addRow(self.status)
        self.roll = QPushButton("Roll Spotting")
        self.roll.clicked.connect(self.record)
        self.roll.setEnabled(bool(self.target.count()))
        form.addRow(self.roll)
        self.target.currentIndexChanged.connect(self.update_sea)
        self.update_sea()

    def update_sea(self, *_):
        target = self.candidates.get(self.target.currentData())
        recorded = self.model.recorded_sea(target) if target else None
        self.sea.setCurrentIndex(self.sea.findData(recorded))
        self.sea.setEnabled(bool(target) and recorded is None)
        self.counter_radar.setChecked(False)

    def record(self):
        try:
            result, reciprocal = self.model.record(self.spotter, self.target.currentData(), self.drm.value(),
                                                   reciprocal_modifier=self.counter_drm.value() if self.counter.isChecked() else None,
                                                   ruling=self.ruling.text(), sea=self.sea.currentData(),
                                                   radar=self.radar.isChecked(), reciprocal_radar=self.counter_radar.isChecked())
        except ValueError as error:
            self.status.setText(str(error))
            return
        summary = f"{result['adjusted']} · {'Spotted' if result['spotted'] else 'Failed to spot'}"
        if reciprocal:
            summary += f" · Reciprocal {reciprocal['adjusted']} · {'Spotted' if reciprocal['spotted'] else 'Failed to spot'}"
        self.status.setText(summary)
        self.roll.setEnabled(False)


class CoastalFireDialog(QDialog):
    def __init__(self, view, group_id, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Resolve Coastal Defence Fire")
        self.model, self.group_id = CoastalDefence(view), group_id
        self.battery, self.weather, self.target = QComboBox(), QComboBox(), QComboBox()
        if self.model.mission(group_id):
            self.target.addItem("Naval gunfire support", False)
        if self.model.transit(group_id):
            self.target.addItem("Spotted restricted-water transit", True)
        for label, code in (("Good", "G"), ("Poor", "P"), ("Severe", "S")):
            self.weather.addItem(label, code)
        self.sea, self.waters = QComboBox(), QComboBox()
        self.sea.addItem("Unrecorded", None)
        for sea in ("Calm", "Rough", "Stormy"):
            self.sea.addItem(sea, sea)
        self.waters.addItems(COASTAL_WATERS)
        self.waters.setToolTip("Select River or Fjord when it describes the group's position during this fire.")
        conditions = self.model.conditions(group_id)
        for combo, field in ((self.weather, "weather"), (self.sea, "sea_condition")):
            if value := conditions.get(field):
                combo.setCurrentIndex(combo.findData(value))
                combo.setEnabled(False)
        self.drm, self.critical = QSpinBox(), QSpinBox()
        for box in (self.drm, self.critical):
            box.setRange(-20, 20)
        self.ruling = QLineEdit()
        self.ruling.setPlaceholderText("Name the waters and explain battery adjacency for transit fire")
        self.status = QLabel()
        self.status.setWordWrap(True)
        form = QFormLayout(self)
        form.addRow("Target operation", self.target)
        form.addRow("Opposing battery", self.battery)
        self.isolation = QComboBox()
        self.isolation.addItem("Review isolation", None)
        self.isolation.addItem("Battery has a supply line", False)
        self.isolation.addItem("Battery is isolated", True)
        form.addRow("Battery isolation", self.isolation)
        form.addRow("Weather at the target", self.weather)
        form.addRow("Sea conditions", self.sea)
        form.addRow("Reviewed waters", self.waters)
        form.addRow("Other gunnery DRM", self.drm)
        form.addRow("Reviewed critical hit DRM", self.critical)
        self.torpedo_drm, self.torpedo_critical = QSpinBox(), QSpinBox()
        self.torpedo_attempts = {}
        torpedo_panel = QWidget()
        torpedo_form = QFormLayout(torpedo_panel)
        for field in (self.torpedo_drm, self.torpedo_critical):
            field.setRange(-20, 20)
        torpedo_form.addRow("Reviewed torpedo strike DRM", self.torpedo_drm)
        torpedo_form.addRow("Reviewed torpedo critical DRM", self.torpedo_critical)
        self.torpedo_limit = QLabel()
        torpedo_form.addRow(self.torpedo_limit)
        state = self.model.groups.states().get(group_id, {})
        for uid in state.get("members", ()):
            attempts = QSpinBox()
            attempts.setRange(0, COASTAL_TORPEDO_ATTEMPTS)
            self.torpedo_attempts[uid] = attempts
            torpedo_form.addRow(view.units[uid]["name"], attempts)
        self.torpedo_panel = QScrollArea()
        self.torpedo_panel.setWidget(torpedo_panel)
        self.torpedo_panel.setWidgetResizable(True)
        self.torpedo_panel.setMaximumHeight(176)
        form.addRow("Short-range torpedoes", self.torpedo_panel)
        form.addRow("Range, isolation and targeting evidence", self.ruling)
        form.addRow(self.status)
        self.fire = QPushButton("Resolve Fire Against Task Group")
        self.fire.clicked.connect(self.commit)
        form.addRow(self.fire)
        self.target.currentIndexChanged.connect(self.refresh_batteries)
        self.battery.currentIndexChanged.connect(self.update_torpedoes)
        self.refresh_batteries()

    def refresh_batteries(self):
        mission = (self.model.transit if self.target.currentData() else self.model.mission)(self.group_id)
        self.batteries = self.model.batteries(mission)
        ledger = self.model.supply.ledger()
        self.battery.clear()
        for uid, (unit, _) in self.batteries.items():
            status, _ = ledger.state(uid)
            label = f"{unit['name']} · {self.model.view.mapped_hex_reference(unit['hex_key'])} · {status} ammunition"
            self.battery.addItem(label, uid)
        self.fire.setEnabled(self.battery.count() > 0)
        self.update_torpedoes()

    def update_torpedoes(self, *_):
        _, profile = self.batteries.get(self.battery.currentData(), (None, {}))
        equipped = profile.get("torpedoes") == "Present"
        self.layout().setRowVisible(self.torpedo_panel, equipped)
        status, _ = self.model.supply.ledger().state(self.battery.currentData())
        maximum = coastal_strength(COASTAL_TORPEDO_ATTEMPTS, status) if equipped else 0
        self.torpedo_limit.setText(f"Allocate up to {maximum} attempts across the targets.")
        for attempts in self.torpedo_attempts.values():
            attempts.setMaximum(maximum)

    def commit(self):
        torpedo_orders = [{"target": uid, "attacks": attempts.value(), "modifier": self.torpedo_drm.value(),
                           "critical_drm": self.torpedo_critical.value()}
                          for uid, attempts in self.torpedo_attempts.items() if attempts.value()]
        try:
            self.model.record(self.group_id, self.battery.currentData(), weather=self.weather.currentData(),
                              drm=self.drm.value(), critical_drm=self.critical.value(), ruling=self.ruling.text(),
                              transit=bool(self.target.currentData()), sea=self.sea.currentData(),
                              waters=self.waters.currentText(), torpedo_orders=torpedo_orders,
                              isolated=self.isolation.currentData())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()


class NavalGunfireDialog(QDialog):
    def __init__(self, view, group_id, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Prepare Combat Gunnery Support")
        self.model, self.group_id = NavalGunfire(view), group_id
        self.ships = QListWidget()
        for uid in self.model.groups.states()[group_id]["members"]:
            unit = view.units[uid]
            if unit.get("naval_ammo_spent") or unit.get("naval_port_work"):
                continue
            item = QListWidgetItem(unit["name"], self.ships)
            item.setData(Qt.ItemDataRole.UserRole, uid)
            item.setCheckState(Qt.CheckState.Checked)
        self.target, self.gunnery, self.spotted, self.ruling = (QLineEdit() for _ in range(4))
        self.target.setPlaceholderText("Printed hex reference including region")
        self.spotted.setText("0")
        self.status = QLabel()
        self.status.setWordWrap(True)
        form = QFormLayout(self)
        form.addRow("Fully munitioned ships", self.ships)
        form.addRow("Battle hex", self.target)
        form.addRow("Reviewed in-range gunnery", self.gunnery)
        form.addRow("Floatplane-spotted portion", self.spotted)
        form.addRow("Adjacent sea zone and defense evidence", self.ruling)
        form.addRow(self.status)
        button = QPushButton("Record Gunnery Support")
        button.setEnabled(self.ships.count() > 0)
        button.clicked.connect(self.commit)
        form.addRow(button)

    def commit(self):
        try:
            target = AirSupply(self.model.view).resolve_drop_reference(self.target.text())
            ships = [self.ships.item(index).data(Qt.ItemDataRole.UserRole) for index in range(self.ships.count())
                     if self.ships.item(index).checkState() == Qt.CheckState.Checked]
            self.model.record(self.group_id, target, ships, gunnery=self.gunnery.text(),
                              spotted_gunnery=self.spotted.text(), ruling=self.ruling.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()


class ConvoyScatterDialog(QDialog):
    def __init__(self, view, attacker, parent=None):
        super().__init__(parent)
        self.model, self.attacker = ConvoyScatter(view), attacker
        self.setWindowTitle("Resolve Convoy Scattering")
        form = QFormLayout(self)
        self.target, self.gunnery, self.ruling = QComboBox(), QLineEdit(), QLineEdit()
        self.calculated_gunnery = QCheckBox("Calculate the attacking group's gunnery")
        self.calculated_gunnery.setChecked(True)
        self.gunnery.setEnabled(False)
        self.calculated_gunnery.toggled.connect(lambda checked: self.gunnery.setEnabled(not checked))
        for uid, state in self.model.targets(attacker).items():
            self.target.addItem(state["name"], uid)
        self.rounds = QSpinBox()
        self.rounds.setRange(0, 4)
        self.evaded = QCheckBox("Escort successfully evaded")
        self.roll_evasion = QCheckBox("Roll escort evasion, then scatter if it fails")
        self.evasion_drm = QSpinBox()
        self.evasion_drm.setRange(-99, 99)
        self.evasion_drm.setToolTip("Include reviewed naval efficiency and other adjustments. Sea state and ship speeds are automatic.")
        self.evasion_drm.setEnabled(False)
        self.roll_evasion.toggled.connect(self.update_evasion)
        self.light = QComboBox()
        for label, value in (("Day unless Arctic night check is required", ("default", False)),
                             ("Attempt night combat", ("attempt", False)),
                             ("Record reviewed day combat", ("reviewed", False)),
                             ("Record reviewed night combat", ("reviewed", True))):
            self.light.addItem(label, value)
        self.polar_drm = QSpinBox()
        self.polar_drm.setRange(-99, 99)
        self.radar = QCheckBox("Confirm attacking force has radar")
        self.nnct = QCheckBox("Confirm attacking force is trained for night combat (NNCT)")
        source = self.model.groups.states().get(attacker, {})
        self.nnct.setChecked(self.model.night_capability(source) == "NNCT")
        self.polar = bool(source) and polar_night_check(view.turn_state["month"], self.model.weather_zone(tuple(source["site"])))
        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow("Spotted convoy", self.target)
        form.addRow(self.calculated_gunnery)
        form.addRow("Reviewed attacking gunnery", self.gunnery)
        form.addRow("Screening rounds resolved", self.rounds)
        form.addRow(self.roll_evasion)
        form.addRow("Reviewed escort evasion DRM", self.evasion_drm)
        form.addRow("Day or night", self.light)
        if self.polar:
            form.addRow("Reviewed signed Arctic efficiency DRM", self.polar_drm)
        for checkbox in (self.evaded, self.radar, self.nnct):
            form.addRow(checkbox)
        form.addRow("Gunnery and escort evidence", self.ruling)
        form.addRow(self.status)
        resolve = QPushButton("Scatter and Record Losses")
        resolve.clicked.connect(self.resolve)
        resolve.setEnabled(self.target.count() > 0)
        form.addRow(resolve)
        self.light.currentIndexChanged.connect(self.update_lighting)
        self.update_lighting()

    def update_lighting(self, *_):
        mode, _ = self.light.currentData()
        self.polar_drm.setEnabled(self.polar and mode != "reviewed")

    def update_evasion(self, checked):
        if checked:
            self.rounds.setValue(0)
            self.evaded.setChecked(False)
        self.rounds.setEnabled(not checked)
        self.evaded.setEnabled(not checked)
        self.evasion_drm.setEnabled(checked)

    def resolve(self):
        mode, night = self.light.currentData()
        try:
            self.model.resolve(
                self.attacker, self.target.currentData(),
                gunnery=None if self.calculated_gunnery.isChecked() else self.gunnery.text(), rounds=self.rounds.value(),
                evaded=self.evaded.isChecked(), night=night, radar=self.radar.isChecked(),
                ruling=self.ruling.text(),
                escort_evasion_modifier=self.evasion_drm.value() if self.roll_evasion.isChecked() else None,
                lighting_order={"mode": mode, "night": night, "radar": self.radar.isChecked(),
                                "nnct": self.nnct.isChecked(), "polar_modifier": self.polar_drm.value()},
            )
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()


class NavalTransitDialog(QDialog):
    def __init__(self, view, attacker, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Naval Transit Combat")
        self.model, self.attacker = NavalTransit(view), attacker
        self.groups = self.model.groups.states()
        outer = QVBoxLayout(self)
        panel, scroll = QWidget(), QScrollArea()
        scroll.setWidget(panel)
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        self.resize(660, 720)
        self.form = form = QFormLayout(panel)
        self.enemy, self.combat_range = QComboBox(), QComboBox()
        for key, state in self.model.targets(attacker).items():
            self.enemy.addItem(f"{state['name']} · {state['zone']}", key)
        self.combat_range.addItems(("Long", "Short"))
        prior = self.model.groups.engagements().get(attacker)
        self.continuing = prior is not None
        self.group_gunnery = not prior or "group_fire" in prior
        conditions = self.model.recorded_conditions(attacker)
        self.weather, self.sea = QComboBox(), QComboBox()
        for box, key, choices in (
            (self.weather, "weather", (("Good", "G"), ("Poor", "P"), ("Severe", "S"))),
            (self.sea, "sea", (("Calm", "Calm"), ("Rough", "Rough"), ("Stormy", "Stormy"))),
        ):
            box.addItem("Unrecorded", None)
            for label, value in choices:
                box.addItem(label, value)
            box.setCurrentIndex(box.findData(conditions.get(key)))
            box.setEnabled(not self.continuing and not conditions.get(key))
        self.sea.setToolTip("Evasion and disengagement receive +1 in Rough seas or +2 in Stormy seas.")
        self.prior_bands = prior.get("next_bands", [prior["range"]] * 2) if prior else None
        self.armed = prior.get("armed") if prior else None
        self.polar = not self.continuing and bool(attacker in self.groups) and polar_night_check(
            view.turn_state["month"], self.model.weather_zone(tuple(self.groups[attacker]["site"])))
        self.night_request = QCheckBox("Attempt night combat")
        self.night_request.setEnabled(not self.polar)
        self.night_capabilities = [QComboBox(), QComboBox()]
        for combo in self.night_capabilities:
            combo.addItems(NIGHT_CAPABILITIES)
        self.night_range = QComboBox()
        self.night_range.addItems(RANGE_BANDS)
        self.polar_sign, self.polar_review = QComboBox(), QSpinBox()
        self.polar_sign.addItem("Add the efficiency magnitude", 1)
        self.polar_sign.addItem("Subtract the efficiency magnitude", -1)
        self.polar_review.setRange(-99, 99)
        self.calculated = QCheckBox("Calculate gunnery from printed ship ratings")
        self.calculated.setToolTip("Select a ship and target for a full salvo, or add allocations to pool or split fire. "
                                   "DD and DE fire at short range only. Review other DRMs separately.")
        self.prior_gunnery_rules = prior.get("gunnery_rules") if prior else None
        self.full_secondary = QCheckBox("Full secondary-battery strength against escorts (optional)")
        if prior:
            if prior["range"] == "Torpedo":
                self.combat_range.addItem("Torpedo")
            self.combat_range.setCurrentText(prior["range"])
            self.combat_range.setEnabled(False)
            self.calculated.setChecked("calculated_fire" in prior or "group_fire" in prior)
            self.calculated.setEnabled(False)
            self.full_secondary.setChecked(bool(self.prior_gunnery_rules and self.prior_gunnery_rules["full_secondary"]))
            self.full_secondary.setEnabled(False)
        form.addRow("Round", QLabel(str(prior["round"] + 1 if prior else 1)))
        form.addRow("Spotted group", self.enemy)
        form.addRow("Engagement weather", self.weather)
        form.addRow("Sea conditions", self.sea)
        form.addRow("Reviewed opening range", self.combat_range)
        if self.continuing:
            active = (prior.get("night_combat") or {}).get("active")
            form.addRow("Time of combat", QLabel("Night" if active else "Day"))
        else:
            form.addRow(QLabel("Arctic winter night check required") if self.polar else self.night_request)
            form.addRow("Initiator night capability", self.night_capabilities[0])
            form.addRow("Opponent night capability", self.night_capabilities[1])
            form.addRow("Preferred range if night training gives a choice", self.night_range)
            if self.polar:
                form.addRow("Arctic night efficiency sign", self.polar_sign)
                form.addRow("Reviewed Arctic DRM if using a manual navy row", self.polar_review)
        form.addRow(self.calculated)
        form.addRow(self.full_secondary)
        self.withdraw, self.target, self.net, self.drm, self.critical, self.critical_drm, self.armament = [], [], [], [], [], [], []
        self.sources = []
        self.allocations, self.allocation_controls = [], []
        self.gunnery_navies, self.gunnery_radars = [], []
        self.range_orders, self.torpedoes = [], []
        for index, name in enumerate(("Initiator", "Opponent")):
            withdraw_drm, net, drm, critical_drm = (QSpinBox() for _ in range(4))
            for field in (withdraw_drm, net, drm, critical_drm):
                field.setRange(-99, 999)
            retreat = QCheckBox(f"{name} attempts {'disengagement' if prior else 'evasion'}")
            critical = QCheckBox(f"{name} confirms a critical hit is applicable")
            target, source = QComboBox(), QComboBox()
            self.withdraw.append((retreat, withdraw_drm))
            self.target.append(target)
            self.sources.append(source)
            self.net.append(net)
            self.drm.append(drm)
            self.critical.append(critical)
            self.critical_drm.append(critical_drm)
            armed = QLabel()
            armed.setWordWrap(True)
            self.armament.append(armed)
            form.addRow(retreat)
            form.addRow(f"{name} other withdrawal DRM", withdraw_drm)
            form.addRow(f"{name} ships with ammunition", armed)
            form.addRow(f"{name} firing ship", source)
            form.addRow(f"{name} gunnery target", target)
            form.addRow(f"{name} net gunnery after protection", net)
            drm.setToolTip("The app adds recorded sea conditions and any selected navy and radar modifiers.")
            form.addRow(f"{name} other gunnery DRM", drm)
            navy, radar = QComboBox(), QCheckBox("Confirm radar applies to this fire")
            navy.addItem("Review efficiency and radar manually", None)
            if view.turn_state["year"] in GUNNERY_CHART_YEARS:
                for nation in GUNNERY_NAVY_DRMS:
                    navy.addItem(nation, nation)
            navy.setEnabled(navy.count() > 1)
            radar.setEnabled(False)
            navy.currentIndexChanged.connect(lambda _=0, side=index: self.update_gunnery_radar(side))
            self.gunnery_navies.append(navy)
            self.gunnery_radars.append(radar)
            if prior and prior.get("maneuver_navies"):
                navy.setCurrentIndex(max(0, navy.findData(prior["maneuver_navies"][index])))
            navy.setToolTip("Applies to maneuvers and default gunnery. Select both navies for automatic efficiency comparisons.")
            form.addRow(f"{name} navy for maneuvers and gunnery", navy)
            form.addRow(radar)
            form.addRow(critical)
            form.addRow(f"{name} critical DRM", critical_drm)
            allocation_list = QListWidget()
            allocation_list.setMaximumHeight(82)
            allocation_list.setToolTip("An empty list uses the selected ship and target at full strength.")
            share = QSpinBox()
            share.setRange(1, 100)
            share.setValue(100)
            share.setSuffix("%")
            add, remove = QPushButton("Add allocation"), QPushButton("Remove selected")
            allocation_controls = QHBoxLayout()
            allocation_controls.addWidget(share)
            allocation_controls.addWidget(add)
            allocation_controls.addWidget(remove)
            self.allocations.append(allocation_list)
            self.allocation_controls.append(allocation_controls)
            form.addRow(f"{name} gunnery share", allocation_controls)
            form.addRow(f"{name} allocations", allocation_list)
            add.clicked.connect(lambda _=False, side=index, field=share: self.add_allocation(side, field.value()))
            remove.clicked.connect(lambda _=False, box=allocation_list: box.takeItem(box.currentRow()))
            direction, nem, band = QComboBox(), QSpinBox(), QLabel()
            direction.setToolTip("On opening, this order applies if the resulting band allows it.")
            nem.setRange(-99, 99)
            nem.setToolTip("Other adjustments to a contested range change. Selected navy rows supply the efficiency difference.")
            range_controls = QHBoxLayout()
            range_controls.addWidget(band)
            range_controls.addWidget(direction)
            range_controls.addWidget(nem)
            form.addRow(f"{name} range order and other DRM", range_controls)
            self.range_orders.append((band, direction, nem))
            torpedo_ship, torpedo_target = QComboBox(), QComboBox()
            attack_count, strike_drm, hit_drm = QSpinBox(), QSpinBox(), QSpinBox()
            attack_count.setRange(0, 99)
            attack_count.setSpecialValueText("All available")
            for field in (strike_drm, hit_drm):
                field.setRange(-99, 99)
            torpedo_widgets = (torpedo_ship, torpedo_target, attack_count, strike_drm, hit_drm)
            self.torpedoes.append(torpedo_widgets)
            for label, widget in zip(("torpedo ship", "torpedo target", "torpedo attempts", "torpedo strike DRM",
                                      "torpedo critical DRM"), torpedo_widgets):
                form.addRow(f"{name} {label}", widget)
        self.ruling, self.status = QLineEdit(), QLabel()
        self.status.setWordWrap(True)
        form.addRow("Range, modifiers and allocations reviewed", self.ruling)
        form.addRow(self.status)
        apply = QPushButton("Resolve Round")
        apply.setEnabled(bool(self.enemy.count()))
        if not self.enemy.count():
            self.status.setText("Select the initiating task group with an eligible spotted opponent in its sea zone.")
        apply.clicked.connect(self.resolve)
        form.addRow(apply)
        self.enemy.currentIndexChanged.connect(self.update_targets)
        self.enemy.currentIndexChanged.connect(self.review_night_capabilities)
        self.night_request.toggled.connect(self.update_night_controls)
        self.night_range.currentIndexChanged.connect(self.update_night_controls)
        for combo in self.night_capabilities:
            combo.currentIndexChanged.connect(self.update_night_controls)
        self.enemy.currentIndexChanged.connect(self.clear_allocations)
        self.combat_range.currentIndexChanged.connect(self.update_targets)
        self.weather.currentIndexChanged.connect(self.update_opening_range)
        self.update_opening_range()
        self.calculated.toggled.connect(self.update_gunnery_fields)
        self.update_targets()
        self.update_gunnery_fields()
        self.review_night_capabilities()
        self.update_night_controls()

    def review_night_capabilities(self, *_):
        if self.continuing:
            return
        for index, uid in enumerate((self.attacker, self.enemy.currentData())):
            self.night_capabilities[index].setCurrentText(self.model.night_capability(self.groups.get(uid, {})))

    def update_night_controls(self, *_):
        if self.continuing:
            return
        enabled = self.polar or self.night_request.isChecked()
        for combo in self.night_capabilities:
            combo.setEnabled(enabled)
        choices = [box.currentText() for box in self.night_capabilities]
        self.night_range.setEnabled(enabled and choices == ["NNCT", "Untrained"])
        torpedoes = self.night_range.isEnabled() and self.night_range.currentText() == "Torpedo"
        opening = self.combat_range.currentText()
        for _, direction, _ in self.range_orders:
            for label, value, available in (("Close one band", "Close", enabled or opening != "Torpedo"),
                                            ("Open one band", "Open", enabled or opening != "Long")):
                item = direction.findData(value)
                if available and item < 0:
                    direction.addItem(label, value)
                elif not available and item >= 0:
                    direction.removeItem(item)
        for index, widgets in enumerate(self.torpedoes):
            for widget in widgets:
                self.form.setRowVisible(widget, torpedoes)
            if not torpedoes:
                self.torpedoes[index][0].setCurrentIndex(0)

    def update_opening_range(self, *_):
        if self.continuing:
            return
        opening, _ = transit_weather_effects(self.weather.currentData(), self.sea.currentData())
        if opening:
            self.combat_range.setCurrentText(opening)
        self.combat_range.setEnabled(opening is None)

    def update_gunnery_fields(self, *_):
        calculated = self.calculated.isChecked()
        automatic_critical = calculated and (not self.continuing or self.prior_gunnery_rules is not None)
        self.form.setRowVisible(self.full_secondary, automatic_critical)
        for source, net, critical in zip(self.sources, self.net, self.critical):
            self.form.setRowVisible(source, calculated)
            self.form.setRowVisible(net, not calculated)
            self.form.setRowVisible(critical, not automatic_critical)
        for box, controls in zip(self.allocations, self.allocation_controls):
            visible = calculated and self.group_gunnery
            self.form.setRowVisible(box, visible)
            self.form.setRowVisible(controls, visible)

    def add_allocation(self, side, share):
        source, target = self.sources[side], self.target[side]
        if not source.currentData() or not target.currentData():
            self.status.setText("Choose a firing ship and an opposing target before adding an allocation.")
            return
        modifier, critical_drm = self.drm[side].value(), self.critical_drm[side].value()
        row = QListWidgetItem(f"{source.currentText()} → {target.currentText()} · {share}%")
        profile = self.gunnery_profile(side)
        navy = profile["navy"] or "Manual NEM and radar"
        radar = " · Radar confirmed" if profile["radar"] else ""
        row.setToolTip(f"{navy}{radar} · Other DRM {modifier:+d} · Critical DRM {critical_drm:+d}")
        row.setData(Qt.ItemDataRole.UserRole, {
            "source": source.currentData(), "target": target.currentData(), "share": f"{share}/100",
            "modifier": modifier, "critical_drm": critical_drm, "environment": profile,
        })
        self.allocations[side].addItem(row)

    def clear_allocations(self, *_):
        for box in self.allocations:
            box.clear()

    def gunnery_profile(self, side):
        navy = self.gunnery_navies[side].currentData()
        return {"navy": navy, "radar": navy is not None and self.gunnery_radars[side].isChecked()}

    def update_gunnery_radar(self, side):
        radar = self.gunnery_radars[side]
        radar.setChecked(False)
        radar.setEnabled(self.gunnery_navies[side].currentData() is not None)

    def gunnery_allocations(self):
        plan = []
        for index, box in enumerate(self.allocations):
            if box.count():
                plan.append([box.item(row).data(Qt.ItemDataRole.UserRole) for row in range(box.count())])
            elif uid := self.sources[index].currentData():
                plan.append([{"source": uid, "target": self.target[index].currentData(), "share": "1",
                              "modifier": self.drm[index].value(), "critical_drm": self.critical_drm[index].value()}])
            else:
                plan.append([])
        return plan

    def update_targets(self, *_):
        bands = self.prior_bands or [self.combat_range.currentText()] * 2
        definitions = self.model.view.load_unit_definitions_lookup()
        for index, group in enumerate((self.enemy.currentData(), self.attacker)):
            for combo in (self.target[index], self.torpedoes[index][1]):
                combo.clear()
                for uid in self.groups.get(group, {}).get("members", ()):
                    combo.addItem(self.model.view.units[uid]["name"], uid)
        for index, group in enumerate((self.attacker, self.enemy.currentData())):
            band, direction, _ = self.range_orders[index]
            band.setText(bands[index])
            self.withdraw[index][0].setEnabled(not self.continuing or bands[index] != "Torpedo")
            direction.clear()
            direction.addItem("Hold", None)
            if bands[index] != RANGE_BANDS[-1]:
                direction.addItem("Close one band", "Close")
            if bands[index] != RANGE_BANDS[0]:
                direction.addItem("Open one band", "Open")
            torpedo_ship = self.torpedoes[index][0]
            torpedo_ship.clear()
            torpedo_ship.addItem("Hold torpedoes", None)
            for widget in self.torpedoes[index]:
                self.form.setRowVisible(widget, bands[index] == "Torpedo")
            members = self.groups.get(group, {}).get("members", ())
            armed = []
            choices = self.sources[index]
            choices.clear()
            for uid in members:
                unit = self.model.view.units[uid]
                face = definitions.get(unit["type_id"], {}).get("naval", {}).get(self.model.view.effective_unit_face(unit), {})
                rating = face.get("torpedo")
                if (rating is not None and str(rating).isdigit() and int(rating) > 0
                        and face.get("ship_type") not in GUNNERY_CAPITALS):
                    torpedo_ship.addItem(unit["name"], uid)
                if self.armed is not None and uid not in self.armed[index]:
                    continue
                if self.armed is None and unit.get("naval_ammo_spent", 0) >= MAGAZINE_CHARGES:
                    continue
                warning = " (20% gunnery after NGS)" if unit.get("naval_ngs_spent") else ""
                armed.append(unit["name"] + warning)
                choices.addItem(armed[-1], uid)
            choices.addItem("Hold fire", None)
            self.armament[index].setText(", ".join(armed) or "None")
        self.update_night_controls()

    def resolve(self):
        withdrawals = {index: drm.value() for index, (flag, drm) in enumerate(self.withdraw) if flag.isChecked()}
        volleys = {index: (self.target[index].currentData(), self.net[index].value(), self.drm[index].value(),
                           self.critical[index].isChecked(), self.critical_drm[index].value()) for index in (0, 1)}
        orders = [{"direction": direction.currentData(), "nem": nem.value()} if direction.currentData() else None
                  for _, direction, nem in self.range_orders]
        torpedoes = [{"source": source.currentData(), "target": target.currentData(), "attacks": attacks.value(),
                      "modifier": drm.value(), "critical_drm": critical.value()} if source.currentData() else None
                     for source, target, attacks, drm, critical in self.torpedoes]
        gunnery_rules = self.prior_gunnery_rules
        if not self.continuing and self.calculated.isChecked():
            gunnery_rules = {"full_secondary": self.full_secondary.isChecked()}
        calculated = self.calculated.isChecked()
        group_fire = calculated and self.group_gunnery
        navies = [box.currentData() for box in self.gunnery_navies]
        night_order = None
        if not self.continuing:
            view = self.model.view
            efficiency = maneuver_efficiencies(view.turn_state["year"], navies, soviet_famine=soviet_food_effects(view).famine)[0]
            polar_drm = self.polar_review.value() if efficiency is None else abs(efficiency) * self.polar_sign.currentData()
            night_order = {"requested": self.night_request.isChecked(), "polar_modifier": polar_drm,
                           "capabilities": [box.currentText() for box in self.night_capabilities],
                           "choice": self.night_range.currentText()}
        try:
            row = self.model.resolve(self.attacker, self.enemy.currentData(), withdrawals=withdrawals, volleys=volleys,
                                     combat_range=self.combat_range.currentText(), ruling=self.ruling.text(),
                                     fire_sources={index: box.currentData() for index, box in enumerate(self.sources)}
                                     if calculated and not group_fire else None, range_orders=orders, torpedo_orders=torpedoes,
                                     weather=self.weather.currentData(), sea=self.sea.currentData(), gunnery_rules=gunnery_rules,
                                     gunnery_orders=self.gunnery_allocations() if group_fire else None,
                                     gunnery_environment=[self.gunnery_profile(side) for side in (0, 1)],
                                     maneuver_navies=navies, night_order=night_order)
        except ValueError as error:
            self.status.setText(str(error))
            return
        light = "night" if (row.get("night_combat") or {}).get("active") else "day"
        self.model.view.window().statusBar().showMessage(f"Transit combat round {row['round']} · {light} · {row['status']}")
        self.accept()

