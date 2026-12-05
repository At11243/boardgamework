"""Railway Operations, opened from the normal Hex Stack dock."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                              QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QSpinBox, QTabWidget,
                              QVBoxLayout, QWidget)

from game.rail_work import RailNetwork, RailWork
from rules.movement import MOVEMENT_MODE_MULTIPLIERS
from rules.rail import BRIDGE_RULINGS, GAUGES, NATIONAL_GAUGES, rail_segment, rail_trip_cost
from rules.rail_capacity import CAPTURED_SOVIET_RAIL, CHART_NETWORKS, CapacityLedger, network_label
from rules.sides import nationality_key
from rules.terminal_supply import terminal_faces
from rules.turn_sequence import phasing_side


class RailOperationsDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Railway & Port Operations")
        self.resize(700, 495)
        self.view, self.rail = view, RailWork(view)
        layout = QVBoxLayout(self)
        selected = self.rail.selected()
        name = selected["name"] if selected else "No counter selected"
        layout.addWidget(QLabel(f"{view.mapped_hex_reference(view.selected_hex_key)} · {name}"))
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        travel, work, networks = QWidget(), QWidget(), QWidget()
        self.tabs.addTab(travel, "Rail Movement")
        self.tabs.addTab(work, "Rail & Port Work")
        self.tabs.addTab(networks, "Network Review")
        if selected is None:
            self.tabs.setCurrentWidget(work)
        travel_form, work_form = QFormLayout(travel), QFormLayout(work)
        national = NATIONAL_GAUGES.get(self.rail.selected_nation())
        self.gauge = self.gauge_choice(national)
        self.confirm_start = QCheckBox("Use my turn-start ownership ruling where the campaign has no start record")
        self.terminal_move = QCheckBox("Use two-Game-Turn Supply Terminal relocation (15.K.1.a)")
        transit = (selected or {}).get("terminal_transit")
        if selected:
            definition = view.load_unit_definitions_lookup().get(selected["type_id"], {})
            transport_face = terminal_faces(definition).get("ST")
            packed = transport_face is not None and transport_face == view.effective_unit_face(selected)
        else:
            packed = False
        self.terminal_move.setVisible(packed or bool(transit))
        self.terminal_move.setChecked(bool(transit))
        self.terminal_move.setEnabled(not transit)
        if transit:
            self.gauge.setCurrentIndex(self.gauge.findData(transit["gauge"]))
        self.preview_button = QPushButton("Preview Rail Routes")
        self.destination = QComboBox()
        self.route_review = QPlainTextEdit()
        self.route_review.setReadOnly(True)
        self.move_note = QLineEdit()
        self.move_note.setPlaceholderText("Record the route evidence and any turn-start ownership or gauge ruling")
        self.move_button = QPushButton("Commit Rail Move")
        self.move_button.setEnabled(False)
        self.review_networks = QPushButton("Review Route Networks")
        self.review_networks.clicked.connect(lambda: self.tabs.setCurrentWidget(networks))
        self.routes, self.findings = {}, []
        self.travel_inputs = None
        travel_form.addRow("Network gauge", self.gauge)
        travel_form.addRow(self.confirm_start)
        travel_form.addRow(self.terminal_move)
        travel_form.addRow(self.preview_button)
        travel_form.addRow("Destination", self.destination)
        travel_form.addRow(self.route_review)
        travel_form.addRow(self.review_networks)
        travel_form.addRow("Player ruling / evidence", self.move_note)
        travel_form.addRow(self.move_button)
        self.preview_button.clicked.connect(self.preview)
        self.gauge.currentIndexChanged.connect(self.invalidate)
        self.confirm_start.toggled.connect(self.invalidate)
        self.terminal_move.toggled.connect(self.invalidate)
        self.destination.currentIndexChanged.connect(self.show_route)
        self.move_button.clicked.connect(self.move)

        self.operation = QComboBox()
        for label, operation in (
            ("Break rail through this hex (1 MP)", "break"),
            ("Record a resolved break from air, naval fire or partisan action", "record_break"),
            ("Railway Engineer repairs break (½ MP)", "repair"),
            ("Engineer repairs a marshalling-yard hit", "yard_repair"),
            ("Engineer repairs a port hit", "port_repair"),
            ("Railway Engineer regauges one line", "regauge"),
            ("Record a rail bridge ruling", "bridge"),
        ):
            self.operation.addItem(label, operation)
        self.segment = QComboBox()
        self.work_gauge = self.gauge_choice(national)
        self.bridge = QComboBox()
        for condition, description in BRIDGE_RULINGS.items():
            self.bridge.addItem(description, condition)
        self.cost = QLineEdit()
        self.port_weather = QComboBox()
        self.bai = QSpinBox()
        self.bai.setRange(0, 4)
        for label, code in (("Use recorded weather", None), ("Good", "G"), ("Poor", "P"), ("Severe", "S")):
            self.port_weather.addItem(label, code)
        self.work_note = QLineEdit()
        self.work_note.setPlaceholderText("Record eligibility, national limits, completed work or the resolved bridge result")
        self.work_status = QLabel()
        self.work_status.setWordWrap(True)
        self.work_button = QPushButton("Record Work")
        work_form.addRow("Action", self.operation)
        work_form.addRow("Adjoining line", self.segment)
        work_form.addRow("New gauge", self.work_gauge)
        work_form.addRow("Bridge status", self.bridge)
        work_form.addRow("MP contribution or reviewed cost", self.cost)
        work_form.addRow("Repair weather if unresolved", self.port_weather)
        work_form.addRow("Reviewed BAI level", self.bai)
        work_form.addRow("Player ruling / evidence", self.work_note)
        work_form.addRow(self.work_status)
        work_form.addRow(self.work_button)
        self.operation.currentIndexChanged.connect(self.work_controls)
        self.segment.currentIndexChanged.connect(self.work_controls)
        self.work_button.clicked.connect(self.work)
        self.refresh_lines()

        network_form = QFormLayout(networks)
        self.network_gauge = self.gauge_choice(national)
        self.network_selection = QComboBox()
        self.network_name = QLineEdit()
        self.network_name.setPlaceholderText("Distinct name if recording a captured or other reviewed network")
        self.network_sites = QListWidget()
        self.network_sites.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.network_sites.setMinimumHeight(100)
        self.network_limit = QLineEdit()
        self.network_limit.setPlaceholderText("Leave blank to keep the current or chart total")
        self.network_carry = QLineEdit()
        self.network_carry.setPlaceholderText("Recorded elsewhere this Game Turn, including older saves when needed")
        self.network_access = QCheckBox("Confirm the selected counter's nation may use this network this Game Turn")
        self.network_note = QLineEdit()
        self.network_note.setPlaceholderText("Record home territory, capture, authority, or national exception")
        self.network_status = QLabel()
        self.network_status.setWordWrap(True)
        self.network_button = QPushButton("Record Network Ruling")
        self.invading_nation = QComboBox()
        self.invading_nation.addItem("Choose the invading nation", None)
        for nation in self.view.campaign_identity().nations_on(phasing_side(self.view.turn_state)):
            self.invading_nation.addItem(nation["name"], nation["nation_id"])
        self.invading_nation.setCurrentIndex(max(0, self.invading_nation.findData(self.rail.roster_id(self.rail.selected_nation()))))
        self.yard_button = QPushButton("Record Invaded Rail Yard")
        self.yard_roster = QCheckBox("Confirmed the full railway city roster from the scenario")
        self.yard_network_button = QPushButton("Transfer Entire Invaded Network")
        network_form.addRow("Gauge", self.network_gauge)
        network_form.addRow("Rail network", self.network_selection)
        network_form.addRow("Reviewed network name", self.network_name)
        network_form.addRow("Route hexes to assign", self.network_sites)
        network_form.addRow("Total military capacity (SP)", self.network_limit)
        network_form.addRow("Prior spending (SP)", self.network_carry)
        network_form.addRow(self.network_access)
        network_form.addRow("Player ruling / evidence", self.network_note)
        network_form.addRow(self.network_status)
        network_form.addRow(self.network_button)
        network_form.addRow("Invading nation for this yard", self.invading_nation)
        network_form.addRow(self.yard_button)
        network_form.addRow(self.yard_roster)
        network_form.addRow(self.yard_network_button)
        self.yard_button.clicked.connect(self.record_invaded_yard)
        self.yard_network_button.clicked.connect(self.record_invaded_network)
        self.network_gauge.currentIndexChanged.connect(self.refresh_networks)
        self.network_selection.currentIndexChanged.connect(self.show_network_balance)
        self.network_button.clicked.connect(self.record_network)
        self.refresh_networks()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @staticmethod
    def gauge_choice(national):
        combo = QComboBox()
        combo.addItem("Choose the applicable gauge", None)
        for gauge in GAUGES:
            combo.addItem(gauge.title(), gauge)
        combo.setCurrentIndex(combo.findData(national))
        return combo

    def invalidate(self, *_):
        self.routes = {}
        self.travel_inputs = None
        self.destination.clear()
        self.move_button.setEnabled(False)
        self.route_review.setPlainText("Preview assessed routes before committing movement.")

    def preview(self):
        self.invalidate()
        try:
            result = self.rail.preview(self.gauge.currentData(), confirm_start=self.confirm_start.isChecked())
        except ValueError as error:
            self.route_review.setPlainText(str(error))
            return
        self.routes, self.findings, *self.travel_inputs = result
        unit = self.rail.selected()
        transit = unit.get("terminal_transit")
        if transit:
            destination = tuple(transit["destination"])
            self.routes = {destination: self.routes[destination]} if destination in self.routes else {}
            self.routes[unit["hex_key"]] = ((unit["hex_key"],), (), ())
        self.destination.addItem("Choose a reachable destination", None)
        for key, (_, _, points) in sorted(self.routes.items(), key=lambda item: (sum(item[1][2]), item[0])):
            detail = "return to origin" if key == unit["hex_key"] else f"{sum(points)} rail points"
            self.destination.addItem(f"{self.view.mapped_hex_reference(key)} · {detail}", key)
        self.show_route()

    def show_route(self, *_):
        if self.travel_inputs is None:
            return
        destination = self.destination.currentData()
        self.move_button.setEnabled(False)
        if destination and self.terminal_move.isChecked():
            try:
                path, _, operation = self.rail.terminal_quote(tuple(destination), self.gauge.currentData(),
                                                              confirm_start=self.confirm_start.isChecked())
            except ValueError as error:
                self.route_review.setPlainText(str(error))
                return
            description = {"start": "Begin relocation. The terminal will be unavailable until next Game Turn.",
                           "arrive": "Complete the relocation at the destination.",
                           "return": "End the relocation at the starting hex."}[operation]
            route = " → ".join(self.view.mapped_hex_reference(key) for key in path)
            self.route_review.setPlainText(f"{route}\n{description}\n5 SP this Game Turn")
            self.move_button.setEnabled(True)
            return
        lines = []
        if destination:
            path, _, points = self.routes[tuple(destination)]
            rate, bank, rail_only, mode, capacity = self.travel_inputs
            spent, remaining = rail_trip_cost(sum(points), rate, bank, rail_only)
            mode_spent = spent * MOVEMENT_MODE_MULTIPLIERS[mode]
            charge = f"{spent} MP" if mode_spent == spent else f"{spent} tactical MP ({mode_spent} {mode} MP)"
            lines = [" → ".join(self.view.mapped_hex_reference(key) for key in path),
                     f"{mode} · {charge} · {remaining} rail points left on this train",
                     f"Train load · {capacity if capacity is not None else 'SP review needed'} SP"]
            quote = self.rail.assess_capacity(path, self.gauge.currentData(), capacity)
            if quote["rows"]:
                lines.append("Networks · " + " → ".join(map(network_label, quote["journey"])))
                for network, limit, used, debit in quote["rows"]:
                    balance = "capacity pending" if limit is None else f"{limit - used} of {limit} SP left"
                    lines.append(f"{network_label(network)} · {balance} · {debit} SP for this move")
            lines.extend(quote["problems"])
            self.move_button.setEnabled(not quote["problems"])
            self.network_gauge.setCurrentIndex(self.network_gauge.findData(self.gauge.currentData()))
            self.refresh_networks(quote=quote)
        elif not self.routes:
            lines.append("No reachable destination on this gauge within the available rail allowance.")
        lines.extend(f"{self.view.mapped_hex_reference(key)} · {reason}" for key, reason in self.findings[:20])
        if len(self.findings) > 20:
            lines.append(f"{len(self.findings) - 20} additional rail checks.")
        self.route_review.setPlainText("\n".join(lines))

    def refresh_networks(self, *_args, quote=None):
        gauge = self.network_gauge.currentData()
        previous = self.network_selection.currentData()
        view = self.view
        ledger = CapacityLedger(RailNetwork(view).entries)
        side = phasing_side(view.turn_state)
        friendly = {row["nation_id"] for row in view.campaign_identity().nations_on(side)}
        self.network_selection.blockSignals(True)
        self.network_selection.clear()
        self.network_selection.addItem("Choose a network", None)
        for network, (label, nation, size, limit) in CHART_NETWORKS.items():
            if nation in friendly and size == gauge:
                summary = (f"{ledger.limit(view.turn_state['game_turn'], network)} SP"
                           if network == CAPTURED_SOVIET_RAIL else f"chart {limit} SP")
                self.network_selection.addItem(f"{label} · {summary}", network)
        for network, identity in sorted(ledger.identity.items()):
            if identity == (gauge, side):
                self.network_selection.addItem(network_label(network), network)
        self.network_selection.addItem("New reviewed network", "new")
        self.network_selection.setCurrentIndex(max(0, self.network_selection.findData(previous)))
        self.network_selection.blockSignals(False)
        selected = {tuple(item.data(Qt.ItemDataRole.UserRole)) for item in self.network_sites.selectedItems()}
        self.network_sites.clear()
        destination = self.destination.currentData()
        if quote is None and destination and self.travel_inputs:
            path = self.routes[tuple(destination)][0]
            quote = self.rail.assess_capacity(path, gauge, self.travel_inputs[-1])
        sites = list(quote["sites"]) if quote else [view.selected_hex_key]
        for key in sites:
            if key not in view.hexes:
                continue
            network = self.rail.network_at(ledger, key, gauge, side)
            reference = view.mapped_hex_reference(key)
            item = QListWidgetItem(f"{reference} · {network_label(network) if network else 'Network pending'}")
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.network_sites.addItem(item)
            item.setSelected(key in selected)
        self.show_network_balance()

    def show_network_balance(self, *_):
        network = self.network_selection.currentData()
        self.network_name.setEnabled(network == "new")
        self.network_carry.setEnabled(network is not None)
        self.network_button.setEnabled(network is not None and self.network_gauge.currentData() is not None)
        if network in (None, "new"):
            self.network_status.setText("Assign reviewed hexes or enter a Game Turn capacity ruling.")
            return
        ledger = CapacityLedger(RailNetwork(self.view).entries)
        turn = self.view.turn_state["game_turn"]
        limit = ledger.limit(turn, network, window=self.view.movement_window())
        used = ledger.spent(turn, network)
        self.network_status.setText(f"Game Turn {turn} · {used} SP spent · "
                                    + (f"{limit - used} SP left" if limit is not None else "capacity needs review"))

    def record_network(self):
        network = self.network_selection.currentData()
        if network == "new":
            network = "reviewed:" + nationality_key(self.network_name.text())
        try:
            self.rail.rule_network(
                network, self.network_gauge.currentData(),
                [tuple(item.data(Qt.ItemDataRole.UserRole)) for item in self.network_sites.selectedItems()],
                limit=self.network_limit.text().strip() or None, carry_in=self.network_carry.text().strip() or None,
                grant_access=self.network_access.isChecked(), ruling=self.network_note.text(),
            )
        except ValueError as error:
            self.network_status.setText(str(error))
            return
        self.network_limit.clear()
        self.network_carry.clear()
        self.network_note.clear()
        self.network_access.setChecked(False)
        self.network_sites.clearSelection()
        self.refresh_networks()
        self.network_selection.setCurrentIndex(self.network_selection.findData(network))
        if self.destination.currentData():
            self.show_route()

    def record_invaded_yard(self):
        try:
            row = self.rail.record_invaded_yard(
                self.invading_nation.currentData(), self.network_gauge.currentData(), self.view.msr_origin,
                section=self.network_name.text(), ruling=self.network_note.text())
        except ValueError as error:
            self.network_status.setText(str(error))
            return
        self.refresh_networks()
        self.network_selection.setCurrentIndex(self.network_selection.findData(row["network"]))
        self.network_note.clear()

    def record_invaded_network(self):
        network = self.network_selection.currentData()
        try:
            self.rail.record_invaded_network(network, roster_confirmed=self.yard_roster.isChecked(),
                                            ruling=self.network_note.text())
        except ValueError as error:
            self.network_status.setText(str(error))
            return
        self.refresh_networks()
        self.network_selection.setCurrentIndex(self.network_selection.findData(network))
        self.network_note.clear()
        self.yard_roster.setChecked(False)

    def move(self):
        destination = self.destination.currentData()
        if destination is None:
            return
        try:
            operation = self.rail.relocate_terminal if self.terminal_move.isChecked() else self.rail.move
            operation(tuple(destination), self.gauge.currentData(), self.move_note.text(),
                      confirm_start=self.confirm_start.isChecked())
        except ValueError as error:
            self.route_review.appendPlainText(str(error))
            return
        self.accept()

    def refresh_lines(self):
        network = RailNetwork(self.view)
        key = self.view.selected_hex_key
        self.segment.clear()
        self.segment.addItem("Choose a reviewed rail line", None)
        for end, kind in sorted(network.links.get(key, ())):
            if network.reviewed(key, end):
                use = network.use(key, end, kind)
                description = f"{self.view.mapped_hex_reference(end)} · {use.gauge.title()} · {'Low' if use.stage else 'High'} capacity"
                self.segment.addItem(description, rail_segment(key, end, kind))
        self.work_controls()

    def work_controls(self, *_):
        operation = self.operation.currentData()
        self.segment.setEnabled(operation in ("regauge", "bridge"))
        self.work_gauge.setEnabled(operation == "regauge")
        self.bridge.setEnabled(operation == "bridge")
        self.cost.setEnabled(operation == "port_repair" or
                             operation == "regauge" and self.rail.selected_nation() not in ("germany", "german", "italy", "italian"))
        self.port_weather.setEnabled(operation in ("port_repair", "yard_repair", "repair"))
        self.bai.setEnabled(operation in ("port_repair", "yard_repair", "repair", "regauge"))
        network = RailNetwork(self.view)
        notes = [network.state.hex_break(self.view.selected_hex_key)]
        if operation in ("regauge", "repair"):
            notes.append("Completed work becomes available at the start of the next owning Player Turn.")
        if operation == "port_repair":
            notes = ["Completed port repairs restore capacity next Game Turn. Leave MP blank to use the available "
                     "whole MPs needed for the hit, or enter a contribution to combine with another engineer this phase."]
        if operation == "regauge":
            notes.append("Review P&E authority, route and annual limits, and any RMY or Rail HQ conditions before recording.")
        if self.segment.isEnabled() and (segment := self.segment.currentData()):
            use = network.use(tuple(segment[0]), tuple(segment[1]), segment[2])
            notes.append(use.movement)
        self.work_status.setText("\n".join(dict.fromkeys(note for note in notes if note)))

    def work(self):
        segment = self.segment.currentData()
        try:
            self.rail.work(self.operation.currentData(), self.work_note.text(),
                           segment=(tuple(segment[0]), tuple(segment[1]), segment[2]) if segment else None,
                           gauge=self.work_gauge.currentData(), bridge=self.bridge.currentData(), cost=self.cost.text(),
                           reviewed_weather=self.port_weather.currentData(), bai_level=self.bai.value() if self.bai.isEnabled() else 0)
        except ValueError as error:
            self.work_status.setText(str(error))
            return
        self.accept()
