"""Air supply flights and theatre Infantry SRP staging."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QSpinBox, QVBoxLayout,
)

from game.action_history import replacement_history
from game.air_supply import AirSupply
from game.air_defense import AirDefense
from game.air_transfer import AirMission
from rules.air_defense import day_interception_range
from rules.foundations import effective_option, format_fraction, to_fraction
from rules.turn_sequence import non_phasing_side, phasing_side


class AirSupplyDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.supply = AirSupply(view)
        self.setWindowTitle("Fly Air Supplies")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.operation = QComboBox()
        self.operation.addItem("Airlift to an airbase", "airlift")
        self.operation.addItem("Airdrop GSPs", "airdrop")
        self.aircraft = QListWidget()
        self.aircraft.setAccessibleName("Aircraft to fly the supplies")
        definitions = view.load_unit_definitions_lookup()
        for uid, unit in view.units.items():
            face = definitions.get(unit["type_id"], {}).get("aircraft", {}).get(view.effective_unit_face(unit), {})
            kind = (face.get("aircraft_type_code") or "").strip().upper()
            if unit["hex_key"] == view.selected_hex_key and kind in ("T", "B", "HB", "NB", "NHB"):
                item = QListWidgetItem(unit["name"])
                item.setData(Qt.ItemDataRole.UserRole, uid)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if self.aircraft.count() == 0 else Qt.CheckState.Unchecked)
                self.aircraft.addItem(item)
        self.cargo = QComboBox()
        self.stocks = self.supply.stock_choices(view.selected_hex_key)
        self.amount = QLineEdit()
        self.airbase = QComboBox()
        side = phasing_side(view.turn_state)
        for key, base in sorted(self.supply.airbases().items(), key=lambda item: item[1]["name"]):
            if key != view.selected_hex_key and self.supply.friendly_owned(key, side):
                self.airbase.addItem(f"{base['name']} · {view.mapped_hex_reference(key)}", key)
        self.drop_zone = QLineEdit()
        self.drop_zone.setPlaceholderText("Printed hex reference, including region")
        self.aqm = QCheckBox("Confirm Air QM assignment for starred supply capacity")
        self.defended = QCheckBox("Assign escort and resolve interception or AA before the drop")
        self.contact_route = QCheckBox("Plan outbound, target and return defense contacts")
        self.defended.toggled.connect(lambda checked: self.contact_route.setChecked(False) if checked else None)
        self.contact_route.toggled.connect(lambda checked: self.defended.setChecked(False) if checked else None)
        self.modifier = QSpinBox()
        self.modifier.setRange(-99, 99)
        self.ruling = QLineEdit()
        form.addRow("Mission", self.operation)
        form.addRow("Aircraft", self.aircraft)
        form.addRow("Departure stockpile", self.cargo)
        form.addRow("Amount", self.amount)
        form.addRow("Destination airbase", self.airbase)
        form.addRow("Drop-zone reference", self.drop_zone)
        form.addRow("Confirmed disruption DRM", self.modifier)
        form.addRow(self.aqm)
        form.addRow(self.defended)
        form.addRow(self.contact_route)
        form.addRow("Route, operating and disruption evidence", self.ruling)
        layout.addLayout(form)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.preview = buttons.addButton("Check Load", QDialogButtonBox.ButtonRole.ActionRole)
        self.commit = buttons.addButton("Fly Supplies", QDialogButtonBox.ButtonRole.ActionRole)
        self.preview.clicked.connect(self.check_load)
        self.commit.clicked.connect(self.fly)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.operation.currentIndexChanged.connect(self.show_operation)
        self.show_operation()

    def show_operation(self, *_):
        drop = self.operation.currentData() == "airdrop"
        self.defended.setVisible(drop)
        self.contact_route.setVisible(drop)
        form = self.layout().itemAt(0).layout()
        for widget, visible in ((self.airbase, not drop), (self.drop_zone, drop), (self.modifier, drop)):
            widget.setVisible(visible)
            form.labelForField(widget).setVisible(visible)
        self.cargo.clear()
        for resource, nation, service in self.stocks:
            if not drop or resource == "gsp":
                kind = {"gsp": "GSP", "lp": "LP thirds", "infantry": f"{service.title()} Infantry SRPs"}[resource]
                self.cargo.addItem(f"{nation.title()} · {kind}", (resource, nation, service))
        self.feedback.clear()

    def route(self):
        ids = [item.data(Qt.ItemDataRole.UserRole) for index in range(self.aircraft.count())
               if (item := self.aircraft.item(index)).checkState() == Qt.CheckState.Checked]
        operation, stock = self.operation.currentData(), self.cargo.currentData()
        if stock is None:
            raise ValueError("Choose a departure stockpile with supplies.")
        site = (self.supply.resolve_drop_reference(self.drop_zone.text()) if operation == "airdrop"
                else self.airbase.currentData())
        if site is None:
            raise ValueError("Choose a destination airbase.")
        return ids, operation, stock, self.amount.text(), site

    def check_load(self):
        try:
            _, row = self.supply.quote(*self.route(), aqm=self.aqm.isChecked())
            self.feedback.setText(f"{row['distance']} hexes · {row['amount']} loaded of {row['capacity']} capacity")
        except ValueError as error:
            self.feedback.setText(str(error))

    def fly(self):
        try:
            route = self.route()
            defense = None
            contacts = escort = None
            if route[1] == "airdrop" and (self.defended.isChecked() or self.contact_route.isChecked()):
                self.supply.quote(*route, aqm=self.aqm.isChecked())
                if len(route[0]) != 1:
                    raise ValueError("Live defense supports one GSP-drop aircraft and an optional fighter escort.")
                if self.contact_route.isChecked():
                    dialog = AirContactRouteDialog(self.supply, route[-1], route[0][0], self)
                    if not dialog.exec():
                        return
                    contacts, escort = dialog.contacts, dialog.escort.currentData()
                else:
                    dialog = SupplyDefenseDialog(self.supply.view, route[-1], route[0][0], self)
                    if not dialog.exec():
                        return
                    defense = dialog.settings()
            row = self.supply.fly(*route, ruling=self.ruling.text(), aqm=self.aqm.isChecked(),
                                  modifier=self.modifier.value() if route[1] == "airdrop" else 0, defense=defense,
                                  contacts=contacts, escort=escort)
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        planned = row.get("requested_amount", row["amount"])
        self.feedback.setText(f"Delivered {row['delivered']} of {planned}.")
        self.commit.setEnabled(False)
        self.preview.setEnabled(False)


def fill_escort_choices(combo, view, aircraft_id):
    combo.addItem("No escort assigned", None)
    mission = AirMission(view)
    for uid, unit in view.units.items():
        if uid == aircraft_id or unit["hex_key"] != view.units[aircraft_id]["hex_key"]:
            continue
        try:
            _, side, definition, face = mission.ready_aircraft(uid)
            if side == phasing_side(view.turn_state) and day_interception_range(definition, face) is not None:
                combo.addItem(unit["name"], uid)
        except ValueError:
            continue


class SupplyDefenseDialog(QDialog):
    def __init__(self, view, site, aircraft_id, parent=None, *, route_leg=None):
        super().__init__(parent)
        self.setWindowTitle("Assign Escort and Defenses")
        form = QFormLayout(self)
        self.supply = AirSupply(view)
        options = view.turn_state["rules_profile"]["options"]
        self.waypoint = QLineEdit()
        self.waypoint.setPlaceholderText("Blank uses the drop zone")
        self.waypoint.setEnabled(effective_option(options, "mid_course_interception") or effective_option(options, "mid_course_aa"))
        self.escort = QComboBox()
        if route_leg is None:
            fill_escort_choices(self.escort, view, aircraft_id)
        side = non_phasing_side(view.turn_state)
        self.fighter = QComboBox()
        self.intercept, self.intercept_drm, self.return_diff, self.return_drm, self.aa_drm = (QSpinBox() for _ in range(5))
        for field in (self.intercept, self.intercept_drm, self.return_diff, self.return_drm, self.aa_drm):
            field.setRange(-99, 99)
        self.return_fire = QCheckBox("The unescorted supply aircraft may return fire")
        self.aa = QSpinBox()
        self.aa.setRange(0, 999)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        form.addRow("Friendly fighter escort", self.escort)
        form.addRow("Mid-course hex reference", self.waypoint)
        if route_leg is not None:
            form.setRowVisible(self.escort, False)
            form.setRowVisible(self.waypoint, False)
        for label, field in (("Defending fighter", self.fighter), ("Interceptor differential", self.intercept),
                             ("Interceptor DRM", self.intercept_drm), ("Return fire differential", self.return_diff),
                             ("Return fire DRM", self.return_drm), ("Confirmed contact AA", self.aa),
                             ("AA DRM", self.aa_drm)):
            form.addRow(label, field)
        form.addRow(self.return_fire)
        form.addRow(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        def suggest_ratings(*_):
            fighter = self.fighter.currentData()
            escort = self.escort.currentData()
            self.return_fire.setEnabled(escort is None)
            if fighter is None:
                return
            definitions = view.load_unit_definitions_lookup()
            ratings = []
            for uid in (fighter, escort or aircraft_id):
                unit = view.units[uid]
                ratings.append(definitions[unit["type_id"]]["aircraft"][view.effective_unit_face(unit)])
            for field, attacker, defender in ((self.intercept, ratings[0], ratings[1]),
                                               (self.return_diff, ratings[1], ratings[0])):
                try:
                    difference = to_fraction(attacker.get("attack_factor")) - to_fraction(defender.get("air_defense"))
                except ValueError:
                    continue
                if difference.denominator == 1:
                    field.setValue(int(difference))

        def update_contact():
            try:
                contact = self.waypoint_key() or site
            except ValueError as error:
                self.feedback.setText(str(error))
                return
            self.feedback.clear()
            if contact == getattr(self, "contact", None):
                return
            self.contact = contact
            review = AirDefense(view, contact)
            self.fighter.clear()
            self.fighter.addItem("No fighter assigned", None)
            at_target = contact == site and route_leg in (None, "target")
            if at_target or effective_option(options, "mid_course_interception"):
                for uid, name, _, _, _ in review.interceptors(side, include_ids=True):
                    self.fighter.addItem(name, uid)
            self.aa.setEnabled(at_target or effective_option(options, "mid_course_aa"))
            self.aa.setValue(review.reviewed_light_aa(side) if self.aa.isEnabled() else 0)

        self.fighter.currentIndexChanged.connect(suggest_ratings)
        self.escort.currentIndexChanged.connect(suggest_ratings)
        self.waypoint.editingFinished.connect(update_contact)
        update_contact()

    def waypoint_key(self):
        reference = self.waypoint.text().strip()
        return self.supply.resolve_drop_reference(reference) if reference else None

    def settings(self):
        return {"fighter": self.fighter.currentData(), "escort": self.escort.currentData(),
                "waypoint": self.waypoint_key(), "intercept_differential": self.intercept.value(),
                "intercept_drm": self.intercept_drm.value(), "return_fire": self.return_fire.isChecked(),
                "return_differential": self.return_diff.value(), "return_drm": self.return_drm.value(),
                "aa": self.aa.value(), "aa_drm": self.aa_drm.value()}


class AirContactRouteDialog(QDialog):
    def __init__(self, supply, destination, aircraft, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Plan Air Defense Contacts")
        self.supply, self.destination, self.aircraft = supply, destination, aircraft
        self.contacts = []
        form = QFormLayout(self)
        self.escort, self.leg, self.reference, self.list = QComboBox(), QComboBox(), QLineEdit(), QListWidget()
        self.leg.addItem("Outbound", "outbound")
        self.leg.addItem("At the drop zone", "target")
        self.leg.addItem("Return to base", "return")
        fill_escort_choices(self.escort, supply.view, aircraft)
        self.reference.setPlaceholderText("Printed hex reference for an outbound or return contact")
        self.determined = QCheckBox("Determined transport at the drop zone")
        self.adjacent_aa = QSpinBox()
        self.adjacent_aa.setRange(0, 999)
        self.adjacent_aa.setEnabled(False)
        self.determined.toggled.connect(self.adjacent_aa.setEnabled)
        form.addRow("Fighter escort", self.escort)
        form.addRow("Contact leg", self.leg)
        form.addRow("Contact hex", self.reference)
        form.addRow(self.determined)
        form.addRow("Strongest adjacent AA hex", self.adjacent_aa)
        add = QPushButton("Add Defense Contact or Interceptor…")
        add.clicked.connect(self.add)
        form.addRow(add)
        form.addRow("Contact order", self.list)
        remove = QPushButton("Remove Selected Contact")
        remove.clicked.connect(self.remove)
        form.addRow(remove)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        form.addRow(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.finish)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def add(self):
        try:
            leg = self.leg.currentData()
            site = self.destination if leg == "target" else self.supply.resolve_drop_reference(self.reference.text())
            defense = SupplyDefenseDialog(self.supply.view, site, self.aircraft, self, route_leg=leg)
            if not defense.exec():
                return
            settings = defense.settings()
            uid = settings["fighter"]
            fighters = [{"id": uid, "drm": settings["intercept_drm"], "return_drm": settings["return_drm"],
                         "intercept_diff": settings["intercept_differential"], "return_diff": settings["return_differential"],
                         "return_fire": settings["return_fire"]}] if uid else []
            row = {"leg": leg, "site": site, "fighters": fighters, "aa": settings["aa"], "aa_drm": settings["aa_drm"]}
            if leg == "target" and self.determined.isChecked():
                row["dtm_adjacent_aa"] = self.adjacent_aa.value()
            self.supply.contact_settings([*self.contacts, row], self.destination)
            self.contacts.append(row)
            label = self.supply.view.mapped_hex_reference(site)
            fighter = self.supply.view.units[uid]["name"] if uid else "No interceptor"
            self.list.addItem(f"{leg.title()} · {label} · {fighter} · {settings['aa']} AA")
            self.feedback.clear()
        except ValueError as error:
            self.feedback.setText(str(error))

    def remove(self):
        row = self.list.currentRow()
        if row >= 0:
            self.list.takeItem(row)
            self.contacts.pop(row)

    def finish(self):
        if self.determined.isChecked() and not any(row["leg"] == "target" for row in self.contacts):
            self.feedback.setText("Add the drop-zone contact for a determined transport.")
            return
        if self.contacts:
            for row in self.contacts:
                row.pop("dtm_adjacent_aa", None)
                if row["leg"] == "target" and self.determined.isChecked():
                    row["dtm_adjacent_aa"] = self.adjacent_aa.value()
            try:
                self.supply.contact_settings(self.contacts, self.destination)
            except ValueError as error:
                self.feedback.setText(str(error))
                return
            self.accept()
        else:
            self.feedback.setText("Add at least one defense contact.")


class InfantryAirStockDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.supply, self.site = AirSupply(view), view.selected_hex_key
        self.setWindowTitle("Infantry SRPs at Airbase")
        form = QFormLayout(self)
        self.pool = QComboBox()
        pools = replacement_history(self.supply.entries())[0]
        for scope, stock in sorted(pools.items()):
            side, nation, service, theatre = scope
            if side == phasing_side(view.turn_state):
                self.pool.addItem(f"{nation.title()} · {service.title()} · {theatre} · {format_fraction(stock['infantry'])} Infantry SRPs", scope)
        self.operation = QComboBox()
        self.operation.addItem("Stage SRPs confirmed at this airbase at turn start", "stage")
        self.operation.addItem("Release staged SRPs to the theatre pool", "release")
        self.amount, self.ruling = QLineEdit(), QLineEdit()
        form.addRow("Theatre replacement pool", self.pool)
        form.addRow("Operation", self.operation)
        form.addRow("Infantry SRP amount", self.amount)
        form.addRow("Location and eligibility evidence", self.ruling)
        self.feedback = QLabel()
        form.addRow(self.feedback)
        commit = QPushButton("Record Infantry SRPs")
        commit.clicked.connect(self.record)
        form.addRow(commit)

    def record(self):
        try:
            scope = self.pool.currentData()
            if scope is None:
                raise ValueError("Select an existing theatre pool.")
            self.supply.infantry_stock(self.site, scope, self.amount.text(), self.operation.currentData(), self.ruling.text())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()
