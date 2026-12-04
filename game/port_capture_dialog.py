"""Review the operating condition of a captured port."""

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QSpinBox

from game.naval_routes import naval_route_state
from game.port_capture import captured_port_service_issue, port_entries, release_port_shipping, resolve_port_shipping, review_port_restoration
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
        for label, method in (("Supply unavailable", None), ("Connected by high-capacity rail", "high_capacity_rail"),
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
        self.anchor, self.prize = QComboBox(), QComboBox()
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
            _, _, prizes, results = shipping_outcomes(row)
            if prizes:
                count = sum(result.get("captured", 0) for result in results.values())
                origin = tuple(row["site"])
                original = port_capture(entries[:entries.index(entry)], origin)
                self.prize.addItem(f"{view.mapped_hex_reference(origin)} · {count} LC/NSP · Turn {original[2][0] + 6}",
                                   entry["action_id"])
        self.nearest = QCheckBox("Confirmed this is the nearest friendly owned port for these prizes")
        finding = captured_port_service_issue(view, site, phasing_side(view.turn_state)) if capture else "Select a port captured in play."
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
        form.addRow("Independent escape fuel (SMA)", self.escape_fuel)
        form.addRow("Captured transport", self.prize)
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
            self.layout().setRowVisible(widget, operation == "resolve")
        for widget in (self.prize, self.nearest):
            self.layout().setRowVisible(widget, operation == "release")
        for widget in (self.eligible, self.national, self.approach_eligible, self.approach):
            self.layout().setRowVisible(widget, operation == "demolition")

    def apply(self):
        try:
            operation = self.operation.currentData()
            if operation == "resolve":
                row = resolve_port_shipping(self.view, ruling=self.evidence.text(),
                                            anchor=self.anchor.currentData(), escape_fuel=self.escape_fuel.value())
                outcomes = [f"{ship['unit']['name']} · {row['results'][ship['unit']['unit_id']]['outcome']}"
                            for ship in row["fleet"]]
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
