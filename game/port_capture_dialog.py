"""Review the operating condition of a captured port."""

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QSpinBox

from game.defection_escape import pending_defection_escapes, record_defection_escape
from game.defection_prizes import pending_defection_prizes, record_defection_prize
from game.defection_transport import pending_defection_transports, release_defection_transport
from game.naval_routes import naval_route_state
from game.port_capture import (captured_port_service_issue, port_capture_commandos, port_entries, port_ship_candidates,
                               release_port_shipping, resolve_port_shipping, review_port_restoration)
from maps.mapping_fields import terrain_component_verified
from rules.port_capture import PORT_SHIPPING, port_capture, shipping_outcomes
from rules.turn_sequence import phasing_side


class PortCaptureDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Captured Port Restoration")
        form = QFormLayout(self)
        self.operation, self.method = QComboBox(), QComboBox()
        self.operation.addItem("Roll for naval repair recovery", "repair_roll")
        self.operation.addItem("Review refueling and munitioning supply", "supply")
        self.operation.addItem("Roll capture demolition", "demolition")
        self.operation.addItem("Allocate demolition hits", "allocate_demolition")
        self.operation.addItem("Resolve enemy shipping at selected port", "resolve")
        self.operation.addItem("Release captured transport at selected port", "release")
        self.operation.addItem("Recover a captured defection warship", "defection_prize")
        self.operation.addItem("Resolve defection port escape", "defection_escape")
        self.operation.addItem("Release a captured defection transport", "defection_transport")
        for label, method in (("Supply unavailable", None), ("High-capacity rail from the marked supply source", "high_capacity_rail"),
                              ("Delivered GSPs", "delivered_gsp"), ("Delivered Fuel Points", "delivered_fp")):
            self.method.addItem(label, method)
        self.evidence, self.feedback = QLineEdit(), QLabel()
        self.eligible = QCheckBox("Confirmed UK port or German-occupied continental port")
        self.approach_eligible = QCheckBox("Confirmed the optional approach or Special Forces modifier")
        self.national, self.approach = QComboBox(), QComboBox()
        for label, value in (("None", 0), ("Soviet recapture · +1", 1), ("Western Allied recapture after 1943 · +2", 2),
                              ("German capture in the UK · +4", 4)):
            self.national.addItem(label, value)
        for value in (0, -1, 1):
            self.approach.addItem(f"{value:+}", value)
        self.allocations = QLineEdit()
        self.allocations.setPlaceholderText("Port=3, Naval dockyard=2")
        self.feedback.setWordWrap(True)
        site = view.selected_hex_key
        entries = port_entries(view)
        capture = port_capture(entries, site)
        if capture and port_capture_commandos(view, capture, site, entries):
            self.approach_eligible.setText("Special Forces accompanied the recorded capture")
            self.approach_eligible.setChecked(True)
            self.approach_eligible.setEnabled(False)
        self.anchor, self.prize = QComboBox(), QComboBox()
        self.barge_sea = QComboBox()
        self.barge_sea.addItem("Use recorded sea conditions", None)
        for sea in ("Calm", "Rough", "Stormy"):
            self.barge_sea.addItem(sea, sea)
        self.has_barges = bool(capture and any(
            (definition.get("naval", {}).get(view.effective_unit_face(unit), {}).get("ship_type") or "").upper() == "LB"
            for _, unit, definition in port_ship_candidates(view, site, capture[1])))
        self.defection_prize = QComboBox()
        for uid, (_, ship) in pending_defection_prizes(entries).items():
            if ship["hex_key"] == site:
                self.defection_prize.addItem(ship["name"], uid)
        self.defection_escape = QComboBox()
        for uid in pending_defection_escapes(entries):
            ship = view.units.get(uid)
            if ship and ship["hex_key"] == site:
                self.defection_escape.addItem(ship["name"], uid)
        self.defection_transport = QComboBox()
        for uid, (_, available, prize) in pending_defection_transports(entries).items():
            self.defection_transport.addItem(f"{prize['name']} · Game Turn {available}", uid)
        self.cargo_nation = QComboBox()
        self.cargo_nation.addItem("Select the captor if more than one nation applies", None)
        self.cargo_needs_recipient = False
        if capture:
            from game.naval_cargo import NavalCargo
            from game.naval_task_groups import NavalTaskGroups

            for item in view.campaign_identity().nations_on(capture[1]):
                self.cargo_nation.addItem(item["name"], item["name"])
            groups = NavalTaskGroups(view)
            manifests = NavalCargo(view)
            self.cargo_needs_recipient = any(
                tuple(state["site"]) == site and state["port"] and groups.group_side(gid) != capture[1]
                and any(cargo["kind"] in ("stock", "fuel") for cargo in manifests.manifest(state).values())
                for gid, state in groups.states().items()
            )
        self.anchor.addItem("Select reviewed water in the port's sea zone", None)
        self.escape_fuel = QSpinBox()
        self.escape_fuel.setRange(0, 999)
        self.escape_fuel.setSpecialValueText("No fuel credited")
        anchors, _ = naval_route_state(view)
        for water, zone in sorted(anchors.items()):
            props = view.map_definitions.get(water, {})
            if zone == anchors.get(site) and props.get("surface") == "Water" and terrain_component_verified(props):
                self.anchor.addItem(f"{view.mapped_hex_reference(water)} · {zone}", water)
        released = {entry["payload"]["source_id"] for entry in entries
                    if entry["kind"] == PORT_SHIPPING and entry["payload"]["operation"] == "release"}
        for entry in entries:
            if entry["kind"] != PORT_SHIPPING or entry["payload"]["operation"] != "resolve" or entry["action_id"] in released:
                continue
            row = entry["payload"]
            if row["side"] != phasing_side(view.turn_state):
                continue
            _, _, prizes, results, _ = shipping_outcomes(row)
            if prizes:
                count = sum(result.get("captured", 0) for result in results.values())
                origin = tuple(row["site"])
                original = port_capture(entries[:entries.index(entry)], origin)
                self.prize.addItem(f"{view.mapped_hex_reference(origin)} · {count} LC/NSP · Turn {original[2][0] + 6}",
                                   entry["action_id"])
        self.nearest = QCheckBox("Confirmed this is the nearest friendly owned port for these prizes")
        finding = (captured_port_service_issue(view, site, phasing_side(view.turn_state)) if capture else
                   "Select a port captured in play or the original port of a defection prize.")
        status = QLabel(finding or "Naval service supply is recorded.")
        status.setWordWrap(True)
        form.addRow(status)
        form.addRow("Operation", self.operation)
        form.addRow("Supply evidence", self.method)
        form.addRow(self.eligible)
        form.addRow("National DRM", self.national)
        form.addRow(self.approach_eligible)
        form.addRow("Optional approach DRM", self.approach)
        form.addRow("Damage allocation", self.allocations)
        form.addRow("Escape anchor", self.anchor)
        form.addRow("Landing barge sea conditions", self.barge_sea)
        form.addRow("Independent escape fuel (SMA)", self.escape_fuel)
        form.addRow("Captured cargo recipient", self.cargo_nation)
        form.addRow("Captured transport", self.prize)
        form.addRow("Captured defection warship", self.defection_prize)
        form.addRow("Escaping defection ship or group member", self.defection_escape)
        form.addRow("Captured defection transport", self.defection_transport)
        form.addRow(self.nearest)
        form.addRow("Ruling and source", self.evidence)
        form.addRow(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.apply)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        operation = self.operation.currentData()
        self.layout().setRowVisible(self.method, operation == "supply")
        self.layout().setRowVisible(self.allocations, operation == "allocate_demolition")
        for widget in (self.anchor, self.escape_fuel):
            self.layout().setRowVisible(widget, operation in ("resolve", "defection_escape"))
        self.layout().setRowVisible(self.cargo_nation, operation == "resolve" and self.cargo_needs_recipient)
        self.layout().setRowVisible(self.barge_sea, operation == "resolve" and self.has_barges)
        self.layout().setRowVisible(self.prize, operation == "release")
        self.layout().setRowVisible(self.nearest, operation in ("release", "defection_transport"))
        self.layout().setRowVisible(self.defection_prize, operation == "defection_prize")
        self.layout().setRowVisible(self.defection_escape, operation == "defection_escape")
        self.layout().setRowVisible(self.defection_transport, operation == "defection_transport")
        for widget in (self.eligible, self.national, self.approach_eligible, self.approach):
            self.layout().setRowVisible(widget, operation == "demolition")

    def apply(self):
        try:
            operation = self.operation.currentData()
            if operation == "defection_transport":
                release_defection_transport(self.view, self.defection_transport.currentData(), nearest=self.nearest.isChecked(),
                                            ruling=self.evidence.text())
                self.accept()
                return
            if operation == "defection_escape":
                row = record_defection_escape(self.view, self.defection_escape.currentData(), self.anchor.currentData(),
                                              escape_fuel=self.escape_fuel.value(), ruling=self.evidence.text())
                for uid in row["after_group"]["members"]:
                    index = self.defection_escape.findData(uid)
                    if index >= 0:
                        self.defection_escape.removeItem(index)
                self.feedback.setText("The ships escaped to their reviewed sea zone.")
                return
            if operation == "defection_prize":
                row = record_defection_prize(self.view, self.defection_prize.currentData(), ruling=self.evidence.text())
                self.defection_prize.removeItem(self.defection_prize.currentIndex())
                self.feedback.setText("The damaged prize entered Axis service." if row["counter_changes"]
                                      else "Capture damage exceeded remaining hull capacity. The ship sank.")
                return
            if operation == "resolve":
                row = resolve_port_shipping(self.view, ruling=self.evidence.text(),
                                            anchor=self.anchor.currentData(), escape_fuel=self.escape_fuel.value(),
                                            cargo_nation=self.cargo_nation.currentData(),
                                            barge_sea=self.barge_sea.currentData())
                outcomes = []
                for ship in row["fleet"]:
                    unit = ship["unit"]
                    outcome = row["results"][unit["unit_id"]]["outcome"]
                    outcomes.append(f"{unit['name']} · {'lost in storm' if outcome == 'storm_lost' else outcome}")
                if interrupted := row.get("interrupted_refueling"):
                    outcomes.extend(f"{row['before_groups'][gid]['name']} · unfinished refueling interrupted"
                                    for gid in interrupted)
                if recovery := row.get("cargo_recovery"):
                    outcomes.append(f"Recovered at the next owning Initial Phase · {recovery['lp_thirds']}/3 LP, "
                                    f"{recovery['gsp']} GSP, {recovery['fuel_points']} FP.")
                self.feedback.setText("\n".join(outcomes))
                return
            if operation == "release":
                if not self.nearest.isChecked():
                    raise ValueError("Confirm the selected prize destination is the nearest friendly owned port.")
                release_port_shipping(self.view, self.prize.currentData(), ruling=self.evidence.text())
                self.accept()
                return
            method = self.method.currentData()
            if operation == "allocate_demolition":
                method = {}
                for field in self.allocations.text().split(","):
                    key, separator, value = field.partition("=")
                    if not separator or not value.strip().isdigit() or key.strip() in method:
                        raise ValueError("Enter each target once in the form Port=3, Naval dockyard=2.")
                    method[key.strip()] = int(value)
            row = review_port_restoration(self.view, operation=operation, ruling=self.evidence.text(), method=method,
                                          national_drm=self.national.currentData(), approach_drm=self.approach.currentData(),
                                          demolition_eligible=self.eligible.isChecked(), approach_eligible=self.approach_eligible.isChecked())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        if row["operation"] == "demolition":
            finding = (f"Allocate {row['hits']} hits" if row["outcome"] == "hits" else row["outcome"].title())
            if row["outcome"] == "destroyed":
                finding += f" · {row['hits']} port repair hits (20 + D10)"
            self.feedback.setText(f"Demolition result · {finding}.")
        elif roll := row.get("roll"):
            self.feedback.setText(f"D10 {roll['value']} · repair capacity recovers over {roll['value']} Game Turns after the delay.")
        else:
            self.accept()
