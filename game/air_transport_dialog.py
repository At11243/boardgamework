"""Review a ground unit, Type T transport, and destination before flying."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout,
)

from game.air_engagement_dialog import AirEngagementDialog
from game.air_transport import AirTransport
from game.airlift_interception import eligible_interceptors
from rules.air_defense import day_interception_range
from rules.foundations import effective_option
from rules.turn_sequence import phasing_side


class AirTransportDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.transport = AirTransport(view)
        self.setWindowTitle("Airlift Ground Unit")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.aircraft = QListWidget()
        self.aircraft.setAccessibleName("Select the transports for this airlift")
        self.escorts = QListWidget()
        self.escorts.setAccessibleName("Select the departure-base escorts for this airlift")
        self.escorts.setMaximumHeight(90)
        self.fighter_contacts = QCheckBox("Assign outbound fighter contacts")
        options = view.turn_state["rules_profile"]["options"]
        interception = effective_option(options, "mid_course_interception")
        self.cargo, self.destination = QComboBox(), QComboBox()
        definitions = view.load_unit_definitions_lookup()
        for uid, unit in view.units.items():
            if unit["hex_key"] != view.selected_hex_key:
                continue
            if (unit.get("air_base") or {}).get("kind") == "airbase":
                definition = definitions.get(unit["type_id"], {})
                face = definition.get("aircraft", {}).get(view.effective_unit_face(unit), {})
                if (face.get("aircraft_type_code") or "").strip().upper() == "T":
                    item = QListWidgetItem(unit["name"])
                    item.setData(Qt.ItemDataRole.UserRole, uid)
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(Qt.CheckState.Checked if self.aircraft.count() == 0 else Qt.CheckState.Unchecked)
                    self.aircraft.addItem(item)
                elif interception and day_interception_range(definition, view.effective_unit_face(unit)) is not None:
                    try:
                        _, allegiance, _, _ = self.transport.ready_aircraft(uid, mission_role="escort")
                    except ValueError:
                        continue
                    if allegiance == phasing_side(view.turn_state):
                        item = QListWidgetItem(unit["name"])
                        item.setData(Qt.ItemDataRole.UserRole, uid)
                        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                        item.setCheckState(Qt.CheckState.Unchecked)
                        self.escorts.addItem(item)
            elif definitions.get(unit["type_id"], {}).get("counter_category") == "Ground unit":
                self.cargo.addItem(unit["name"], uid)
        if self.cargo.findData(view.selected_unit_id) >= 0:
            self.cargo.setCurrentIndex(self.cargo.findData(view.selected_unit_id))
        form.addRow("Transport aircraft", self.aircraft)
        form.addRow("Ground counter", self.cargo)
        form.addRow("Airlift destination", self.destination)
        self.ruling = QLineEdit()
        form.addRow("Reviewed operating and route conditions", self.ruling)
        self.waypoints = QLineEdit()
        self.waypoints.setPlaceholderText("Every intermediate printed hex, comma separated")
        form.addRow("Outbound route", self.waypoints)
        form.addRow("Day fighter escorts", self.escorts)
        form.addRow(self.fighter_contacts)
        form.setRowVisible(self.waypoints, interception or effective_option(options, "mid_course_aa"))
        form.setRowVisible(self.escorts, interception and self.escorts.count() > 0)
        form.setRowVisible(self.fighter_contacts, interception)
        layout.addLayout(form)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        self.fly_button = buttons.button(QDialogButtonBox.StandardButton.Apply)
        self.fly_button.setText("Fly Airlift")
        self.fly_button.clicked.connect(self.fly)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.quotes = {}
        self.aircraft.itemChanged.connect(self.load_destinations)
        self.cargo.currentIndexChanged.connect(self.load_destinations)
        self.destination.currentIndexChanged.connect(self.show_quote)
        self.load_destinations()

    def aircraft_ids(self):
        return [item.data(Qt.ItemDataRole.UserRole) for index in range(self.aircraft.count())
                if (item := self.aircraft.item(index)).checkState() == Qt.CheckState.Checked]

    def load_destinations(self, *_):
        self.quotes = {}
        self.destination.clear()
        self.fly_button.setEnabled(False)
        try:
            self.quotes = self.transport.destinations(self.aircraft_ids(), self.cargo.currentData())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        for key, (base, distance, _) in sorted(self.quotes.items(), key=lambda item: (item[1][1], item[1][0]["name"])):
            reference = self.transport.view.mapped_hex_reference(key)
            self.destination.addItem(f"{base['name']} · {reference} · {distance} hexes", key)
        self.show_quote()

    def show_quote(self, *_):
        choice = self.quotes.get(self.destination.currentData())
        if not choice:
            self.feedback.setText("No eligible destination within range for this cargo and transport group.")
            self.fly_button.setEnabled(False)
            return
        _, _, quote = choice
        if isinstance(quote, str):
            self.feedback.setText(quote)
            self.fly_button.setEnabled(False)
            return
        cold = " · Freezing at destination" if quote["freezing"] else ""
        self.feedback.setText(f"{quote['band']} Range · {quote['capacity']} SP capacity · {quote['mode_mp']} {quote['mode']} MP{cold}")
        self.fly_button.setEnabled(True)

    def fly(self):
        view = self.transport.view
        try:
            waypoints = None
            if route := self.waypoints.text().strip():
                from game.air_supply import AirSupply

                lookup = AirSupply(view)
                waypoints = [lookup.resolve_drop_reference(reference.strip()) for reference in route.split(",")]
            aircraft = self.aircraft_ids()
            escorts = [item.data(Qt.ItemDataRole.UserRole) for index in range(self.escorts.count())
                       if (item := self.escorts.item(index)).checkState() == Qt.CheckState.Checked]
            plans = {}
            if self.fighter_contacts.isChecked():
                if not waypoints:
                    raise ValueError("Enter the intermediate route hexes before assigning fighter contacts.")
                used = set()
                side = phasing_side(view.turn_state)
                for index, site in enumerate(waypoints, start=1):
                    fighters = [row[0] for row in eligible_interceptors(view, site, side) if row[0] not in used]
                    if not fighters:
                        continue
                    dialog = AirEngagementDialog(self.transport, site, side, aircraft, self,
                                                 outbound={"interceptors": fighters, "escorts": escorts})
                    if not dialog.exec():
                        return
                    plan = dialog.result_plan
                    if engaged := plan["superiority"] + plan["destroyers"]:
                        used.update(engaged)
                        plans[index] = plan
            result = self.transport.fly(aircraft, self.cargo.currentData(), self.destination.currentData(),
                                        ruling=self.ruling.text(), outbound_waypoints=waypoints,
                                        escorts=escorts, interceptions=plans)
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        intercepted = (result.get("outbound_atac") or {}).get("stopped") is not None
        if intercepted or (result.get("outbound_aa") or {}).get("arrived") is False:
            reason = "interception" if intercepted else "AA"
            self.feedback.setText(f"Outbound {reason} stopped the airlift. The aircraft results are recorded. "
                                  "The cargo stays at departure pending any separate casualty review.")
            for widget in (self.fly_button, self.aircraft, self.cargo, self.destination, self.waypoints, self.ruling,
                           self.escorts, self.fighter_contacts):
                widget.setEnabled(False)
            return
        self.accept()
