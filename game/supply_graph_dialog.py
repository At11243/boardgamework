"""National-source evidence and extended route previews for Supply Review."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QSpinBox)

from game.national_supply import national_supply_gauge, national_supply_status, record_source_roster, source_nation, source_rosters
from game.supply_graph import SupplyGraph
from game.supply_profiles import INITIAL, apply_trace, exception_issue, fund, no_qm_enabled, profile_at, record_profile, reserve_rail
from rules.rail import GAUGES
from rules.sides import nationality_key
from rules.supply_profiles import EXCEPTIONS, SYSTEMS, SupplyProfileLedger, route_allowed


def supply_hex(view, reference):
    ref = reference.strip().casefold()
    region = ref.rsplit(":", 1)[0]
    keys = [key for key in view.map_definitions if key[1].casefold() == region
            and view.mapped_hex_reference(key).casefold() == ref]
    if len(keys) != 1:
        raise ValueError(f"Use one mapped printed hex reference, including its region ({reference}).")
    return keys[0]


def reviewed_river_crossing(view, feeder, reference):
    if not reference.strip():
        return {}
    if not feeder:
        raise ValueError("Choose the River Quartermaster operating the non-river stretch.")
    return {feeder: tuple(supply_hex(view, ref) for ref in reference.split(","))}


class SupplyRosterDialog(QDialog):
    def __init__(self, view, nation, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("National Supply Sources")
        self.resize(670, 480)
        form = QFormLayout(self)
        self.nation, self.gauge = QComboBox(), QComboBox()
        for item in view.player_setup["nations"]:
            if item.get("kind") != "control_group":
                self.nation.addItem(item["name"], source_nation(item["name"]))
        for gauge in GAUGES:
            self.gauge.addItem(gauge.title(), gauge)
        self.cities = QPlainTextEdit()
        self.cities.setPlaceholderText("Printed hex | city name | printed class | capital, designated (if applicable)\n"
                                       "For an off-map city use its mapped entry hex and add | owned: scenario entry reference")
        self.complete = QCheckBox("Complete under the governing scenario or P&E source")
        self.peers = QSpinBox()
        self.peers.setRange(-1, 99)
        self.peers.setSpecialValueText("Rule 15.Q.1 defaults")
        self.citation = QLineEdit()
        self.message = QLabel()
        self.message.setWordWrap(True)
        for label, widget in (("Nation", self.nation), ("Rail gauge", self.gauge), ("Home cities, one hex per line", self.cities),
                              ("Designated cities that must also connect", self.peers), ("Rule / OB / scenario evidence", self.citation)):
            form.addRow(label, widget)
        form.addRow(self.complete)
        apply = QPushButton("Record Source Roster")
        check = QPushButton("Check Saved Source Eligibility")
        form.addRow(apply)
        form.addRow(check)
        form.addRow(self.message)
        apply.clicked.connect(self.record)
        check.clicked.connect(self.check_sources)
        self.nation.currentIndexChanged.connect(self.refresh)
        self.nation.setCurrentIndex(max(0, self.nation.findData(source_nation(nation))))
        self.refresh()

    def refresh(self, *_):
        nation = self.nation.currentData()
        row = source_rosters(self.view).get(nation, {})
        self.message.clear()
        self.gauge.setCurrentIndex(self.gauge.findData(row.get("gauge") or national_supply_gauge(self.view, nation)))
        self.citation.setText(row.get("citation", ""))
        self.complete.setChecked(row.get("complete", False))
        self.peers.setValue(-1 if row.get("required_peers") is None else row["required_peers"])
        lines = []
        for city in row.get("cities", ()):
            flags = ", ".join(flag for flag in ("capital", "designated") if city[flag])
            line = f"{self.view.mapped_hex_reference(tuple(city['site']))} | {city['name']} | {city['size']} | {flags}"
            if city.get("external"):
                line += f" | {'owned' if city['external_owned'] else 'lost'}: {city['external']}"
            lines.append(line)
        self.cities.setPlainText("\n".join(lines))

    def check_sources(self):
        nation = self.nation.currentData()
        side = self.view.campaign_unit_side({"nationality": self.nation.currentText()})
        row = source_rosters(self.view).get(nation, {})
        lines = []
        for city in row.get("cities", ()):
            status, detail = national_supply_status(self.view, nation, tuple(city["site"]), side)
            lines.append(f"{city['name']} · {status} · {detail}")
        self.message.setText("\n".join(lines) if lines else "No campaign roster saved for this nation.")

    def record(self):
        try:
            rows = []
            for line in self.cities.toPlainText().splitlines():
                if not line.strip():
                    continue
                fields = [field.strip() for field in line.split("|")]
                if len(fields) not in (3, 4, 5):
                    raise ValueError("Separate the printed hex, name, class, optional flags and any off-map finding with |.")
                ref, name, size = fields[:3]
                flags = {item.strip().casefold() for item in fields[3].split(",") if item.strip()} if len(fields) >= 4 else set()
                if flags - {"capital", "designated"}:
                    raise ValueError("Use capital and designated as the optional flags.")
                city = {"site": list(supply_hex(self.view, ref)), "name": name, "size": size,
                        "capital": "capital" in flags, "designated": "designated" in flags}
                if len(fields) == 5:
                    owner, _, citation = fields[4].partition(":")
                    if owner.casefold() not in ("owned", "lost") or not citation.strip():
                        raise ValueError("For an off-map location, record owned: or lost: followed by the scenario entry reference.")
                    city.update(external=citation.strip(), external_owned=owner.casefold() == "owned")
                rows.append(city)
            record_source_roster(self.view, self.nation.currentData(), rows, gauge=self.gauge.currentData(),
                                 complete=self.complete.isChecked(), citation=self.citation.text(),
                                 required_peers=None if self.peers.value() < 0 else self.peers.value())
        except ValueError as error:
            self.message.setText(str(error))
            return
        self.accept()


class SupplyProfileDialog(QDialog):
    def __init__(self, view, parent=None, *, source=None, nation=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Supply System Profiles")
        self.resize(660, 470)
        form = self.form = QFormLayout(self)
        self.nation, self.system, self.exception, self.purpose, self.gauge = (QComboBox() for _ in range(5))
        self.site, self.objectives, self.ruling, self.network_site = (QLineEdit() for _ in range(4))
        self.mainland_rail_hex = QLineEdit()
        self.mainland_rail_hex.setPlaceholderText("Reviewed German rail hex outside East Prussia")
        self.east_connected = QCheckBox("High-capacity rail now connects East Prussia to Germany")
        self.java_transfer = QCheckBox("Reviewed three rail capacity points transferred from Java")
        self.general_rqm = QCheckBox("Allow a River QM of at most 10 SP at a General Port")
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.site.setText(view.mapped_hex_reference(source) if source else "")
        self.objectives.setPlaceholderText("Printed objective references separated by commas")
        for item in view.player_setup["nations"]:
            if item.get("kind") != "control_group" and view.campaign_unit_side({"nationality": item["name"]}) in ("axis", "allied"):
                self.nation.addItem(item["name"], nationality_key(item["name"]))
        for key, name in SYSTEMS.items():
            self.system.addItem(name, key)
        for key, (name, rule, _, _) in EXCEPTIONS.items():
            self.exception.addItem(f"{name} · {rule}", key)
        for purpose in ("general", "offensive", "air", "naval"):
            self.purpose.addItem(purpose.title(), purpose)
        self.gauge.addItem("National gauge", None)
        for gauge in GAUGES:
            self.gauge.addItem(gauge.title(), gauge)
        for label, widget in (("Nation", self.nation), ("Source hex", self.site), ("System", self.system),
                              ("Regional provision", self.exception), ("Reviewed objectives", self.objectives),
                              ("Rule and operating evidence", self.ruling), ("Funding purpose", self.purpose),
                              ("Commitment gauge", self.gauge), ("Rail network hex", self.network_site)):
            form.addRow(label, widget)
        for item in (self.general_rqm, self.east_connected, self.java_transfer):
            form.addRow(item)
        form.addRow("Mainland rail connection", self.mainland_rail_hex)
        for name, action in (("Record Profile", self.save_profile), ("Spend ⅓ LP", self.fund_source), ("Commit Local Rail to Supply", self.commit_rail)):
            button = QPushButton(name)
            form.addRow(button)
            button.clicked.connect(action)
        self.air_qm_supply = QPushButton("Reserve Air Quartermaster Lift…")
        self.air_qm_supply.clicked.connect(self.open_air_qm_supply)
        form.addRow(self.air_qm_supply)
        form.addRow(self.status)
        self.nation.setCurrentIndex(max(0, self.nation.findData(nationality_key(nation or ""))))
        self.nation.currentIndexChanged.connect(self.read_profile)
        self.site.editingFinished.connect(self.read_profile)
        self.system.currentIndexChanged.connect(self.show_options)
        self.exception.currentIndexChanged.connect(self.show_options)
        self.read_profile()

    def show_options(self, *_):
        system = self.system.currentData()
        exception = self.exception.currentData() if system == "exception" else None
        for widget in (self.exception, self.objectives):
            self.form.setRowVisible(widget, bool(exception))
        self.form.setRowVisible(self.east_connected, exception == "east_prussia")
        self.form.setRowVisible(self.mainland_rail_hex, exception == "east_prussia")
        self.form.setRowVisible(self.java_transfer, exception == "burma")
        self.form.setRowVisible(self.network_site, bool(exception))
        self.form.setRowVisible(self.general_rqm, system in ("qm", "exception"))

    def read_profile(self, *_):
        try:
            site = supply_hex(self.view, self.site.text())
            row = (profile_at(self.view, self.nation.currentData(), site) or {}).get("payload", {})
        except ValueError:
            row = {}
        self.system.setCurrentIndex(max(0, self.system.findData(row.get("system"))))
        self.exception.setCurrentIndex(max(0, self.exception.findData(row.get("exception"))))
        self.objectives.setText(", ".join(self.view.mapped_hex_reference(tuple(site)) for site in row.get("objectives", ())))
        self.ruling.setText(row.get("ruling", ""))
        self.east_connected.setChecked(row.get("high_rail_connected", False))
        mainland = row.get("mainland_rail_hex")
        self.mainland_rail_hex.setText(self.view.mapped_hex_reference(tuple(mainland)) if mainland else "")
        self.java_transfer.setChecked(row.get("java_transfer") == 3)
        self.general_rqm.setChecked(row.get("general_rqm", False))
        text = f"Saved profile · {SYSTEMS[row['system']]}" if row else "Choose a source and record its scenario system."
        if row:
            history = self.view.action_history
            ledger = SupplyProfileLedger(history["entries"][:history["cursor"]])
            key = row["nation"], tuple(row["site"]), *self.view.movement_window()[:2]
            paid = [purpose for purpose in ("general", "offensive", "air", "naval") if (*key, purpose) in ledger.funding]
            lp, gsp = self.view.supply_stock(row["nation"], tuple(row["site"]), side=row["side"])
            text += f"\n{lp} LP thirds and {gsp} GSP available. Funded this Player Turn · {', '.join(paid) or 'none'}."
            if mainland and (issue := exception_issue(self.view, row)):
                text += f"\n{issue}"
        self.status.setText(text)
        self.air_qm_supply.setVisible(row.get("system") in ("qm", "exception")
                                      and self.view.movement_window()[2] in INITIAL)
        self.show_options()

    def save_profile(self):
        def save(nation, site, ruling):
            system = self.system.currentData()
            exception = self.exception.currentData() if system == "exception" else None
            mainland = self.mainland_rail_hex.text().strip() if exception == "east_prussia" else ""
            return record_profile(
                self.view, nation, self.view.campaign_unit_side({"nationality": nation}), site, system, ruling=ruling,
                exception=exception, objectives=[supply_hex(self.view, part) for part in self.objectives.text().split(",") if part.strip()],
                java_transfer=3 if self.java_transfer.isChecked() else None,
                high_rail_connected=self.east_connected.isChecked(), general_rqm=self.general_rqm.isChecked(),
                mainland_rail_hex=supply_hex(self.view, mainland) if mainland else None)

        self.run(save)

    def fund_source(self):
        self.run(lambda nation, site, ruling: fund(self.view, nation, site, self.purpose.currentData(), ruling))

    def commit_rail(self):
        self.run(lambda nation, site, ruling: reserve_rail(
            self.view, nation, site, ruling, gauge=self.gauge.currentData(),
            network_site=supply_hex(self.view, self.network_site.text())
            if self.system.currentData() == "exception"
            and self.network_site.text().strip() else None))

    def open_air_qm_supply(self):
        def open_reservations(nation, site, ruling):
            AirQMPriorityDialog(self.view, nation, site, self, ruling=ruling).exec()

        self.run(open_reservations)

    def run(self, action):
        try:
            action(self.nation.currentData(), supply_hex(self.view, self.site.text()), self.ruling.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.read_profile()


class AirQMPriorityDialog(QDialog):
    def __init__(self, view, nation, source, parent=None, *, ruling=""):
        from game.air_qm_supply import AirQuartermasterSupply

        super().__init__(parent)
        self.setWindowTitle("Reserve Air Quartermaster Lift")
        self.view, self.source = view, source
        self.graph = SupplyGraph(view, None, site_nation=nation)
        self.supply = AirQuartermasterSupply(self.graph)
        self.marker, self.feeder = QComboBox(), QComboBox()
        self.water_qm, self.water_link = QComboBox(), QLineEdit()
        self.rail_gauge = QComboBox()
        self.rail_receivers = QListWidget()
        self.rail_receivers.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.rail_receivers.setMaximumHeight(100)
        self.rail_gauge.addItem("No regional railway", None)
        if rail := self.supply.regional_rail(profile_at(view, nation, source)):
            for gauge in rail.gauges:
                self.rail_gauge.addItem(gauge.title(), gauge)
        self.water_link.setPlaceholderText("Printed hexes, comma-separated")
        self.ruling, self.feedback = QLineEdit(ruling), QLabel()
        self.feedback.setWordWrap(True)
        self.post = QPushButton("Reserve Priority Lift")
        form = QFormLayout(self)
        form.addRow("Funded source", QLabel(view.mapped_hex_reference(source)))
        form.addRow("Air Quartermaster", self.marker)
        form.addRow("Regional railway gauge", self.rail_gauge)
        form.addRow("Rail receivers (blank uses first QM)", self.rail_receivers)
        self.form = form
        form.setRowVisible(self.rail_gauge, self.rail_gauge.count() > 1)
        form.addRow("River QM for non-river stretch", self.water_qm)
        form.addRow("Reviewed non-river stretch", self.water_link)
        form.addRow("Upstream Quartermaster chain", self.feeder)
        form.addRow("Reviewed connection", self.ruling)
        form.addRow(self.feedback)
        form.addRow(self.post)
        for uid, unit in view.units.items():
            if (element := self.graph.element(uid)) and element[0] == "aqm" and "assigned_lift" in element[2] and self.graph.operational(element):
                self.marker.addItem(unit["name"], uid)
        self.water_qm.addItem("None", None)
        for uid, role in self.graph.relays().items():
            if role == "rqm" and self.graph.operational(self.graph.element(uid)):
                self.water_qm.addItem(self.view.units[uid]["name"], uid)
            if role in ("qm", "rqm", "aqm") and self.graph.operational(self.graph.element(uid)):
                item = QListWidgetItem(self.view.units[uid]["name"], self.rail_receivers)
                item.setData(Qt.ItemDataRole.UserRole, uid)
        form.setRowVisible(self.water_qm, self.water_qm.count() > 1)
        form.setRowVisible(self.water_link, self.water_qm.count() > 1)
        self.marker.currentIndexChanged.connect(self.refresh_feeders)
        self.rail_gauge.currentIndexChanged.connect(self.refresh_feeders)
        self.rail_receivers.itemSelectionChanged.connect(self.refresh_feeders)
        self.water_qm.currentIndexChanged.connect(self.refresh_feeders)
        self.water_link.editingFinished.connect(self.refresh_feeders)
        self.ruling.editingFinished.connect(self.refresh_feeders)
        self.post.clicked.connect(self.record)
        self.refresh_feeders()

    def refresh_feeders(self):
        selected = self.feeder.currentData()
        self.feeder.clear()
        gauge = self.rail_gauge.currentData()
        self.form.setRowVisible(self.rail_receivers, gauge is not None)
        try:
            crossing = self.reviewed_crossing()
        except ValueError as error:
            self.post.setEnabled(False)
            self.feedback.setText(str(error))
            return
        if marker := self.marker.currentData():
            site = self.view.units[marker]["hex_key"]
            for chain in self.supply.potential_chains(site, self.source, crossing=crossing, ruling=self.ruling.text(),
                                                      rail_gauge=gauge, rail_to=self.selected_rail_receivers(), marker=marker):
                groups = self.supply.feeder_groups(chain)
                names = [" + ".join(self.view.units[uid]["name"] for uid in group) for group in groups]
                self.feeder.addItem(" → ".join(names), chain)
                if chain == selected:
                    self.feeder.setCurrentIndex(self.feeder.count() - 1)
        self.post.setEnabled(bool(self.feeder.count()))
        self.feedback.setText("The reservation covers the operating Air Quartermaster within the chain's weakest link."
                              if self.feeder.count() else "No reviewed feeder chain connects this terminal and airbase.")

    def reviewed_crossing(self):
        return reviewed_river_crossing(self.view, self.water_qm.currentData(), self.water_link.text())

    def selected_rail_receivers(self):
        if self.rail_gauge.currentData() is None:
            return None
        return {item.data(Qt.ItemDataRole.UserRole) for item in self.rail_receivers.selectedItems()} or None

    def record(self):
        try:
            chain = self.feeder.currentData()
            if not chain:
                raise ValueError("Choose a reviewed feeder chain.")
            self.supply.record(self.marker.currentData(), self.source, chain[-1], self.ruling.text(), upstream=chain[:-1],
                               crossing=self.reviewed_crossing(), rail_gauge=self.rail_gauge.currentData(),
                               rail_to=self.selected_rail_receivers())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()


class SupplyRouteDialog(QDialog):
    def __init__(self, view, uid, source, gauge, parent=None, *, status="General", record=True):
        super().__init__(parent)
        self.view, self.model, self.gauge = view, SupplyGraph(view, uid), gauge
        self.status, self.recording = status, record
        self.setWindowTitle("Extended Supply Route")
        self.resize(740, 640)
        self.finding = None
        self.route = []
        self.rail_to = set()
        self.last_inputs = None
        form = self.form = QFormLayout(self)
        self.mode, self.element, self.special_qm = QComboBox(), QComboBox(), QComboBox()
        self.air_qm_range = QComboBox()
        for band in ("Normal", "Extended", "Long"):
            self.air_qm_range.addItem(band, band)
        self.air_qm_range.setToolTip("Review the assigned transports before choosing a range beyond the printed radius.")
        self.origin, self.national, self.endpoint, self.evidence = (QLineEdit() for _ in range(4))
        self.water_link = QLineEdit()
        self.water_link.setPlaceholderText("Printed hexes in travel order, separated by commas")
        self.origin.setText(view.mapped_hex_reference(source) if source else "")
        self.elements, self.report = QListWidget(), QPlainTextEdit()
        self.army_as_corps = QCheckBox("Final Army HQ serves as a Corps HQ (15.D.1.a)")
        self.add_via_rail = QCheckBox("Reach this element by a regional RSR (15.M.1.b)")
        self.continue_air_qm = QCheckBox("Confirm continuing Air Quartermaster support at E2")
        self.elements.setMaximumHeight(96)
        self.report.setReadOnly(True)
        for label, mode in (("Continental MSR chain", "msr"), ("Motorised QM chain", "qmsr"),
                            ("Overseas RSR from an emplaced ST", "rsr_st"), ("Overseas RSR from port or airbase GSPs", "rsr_gsp"),
                            ("Line of Supply for isolation", "los"), ("No-QM port or airbase MSR", "port_msr"),
                            ("Exceptional local rail net", "rsr_local"),
                            ("No-QM overseas ferry", "overseas_ferry"), ("River QM supply", "rvsr"), ("Air QM supply", "asr"),
                            ("Mixed Overseas chain", "mixed")):
            self.mode.addItem(label, mode)
        for label, widget in (("Route", self.mode), ("Origin hex", self.origin), ("National source for ST, or LOS origin", self.national),
                              ("Rail head, serviced port, or airbase", self.endpoint), ("River or Air QM", self.special_qm),
                              ("Maximum Air QM range", self.air_qm_range),
                              ("Logistics counter", self.element),
                              ("Route elements in order", self.elements), ("Rule, authority and operating evidence", self.evidence)):
            form.addRow(label, widget)
        self.add = QPushButton("Add Selected Element")
        remove = QPushButton("Remove Last Element")
        trace = QPushButton("Trace Route")
        self.use = QPushButton("Use Finding in Supply Review")
        self.post = QPushButton("Record Profiled Supply")
        self.use.setEnabled(False)
        self.post.setEnabled(False)
        for widget in (self.add, remove, trace, self.report, self.use, self.post):
            form.addRow(widget)
        form.insertRow(form.indexOf(self.add), self.army_as_corps)
        form.insertRow(form.indexOf(self.add), self.add_via_rail)
        form.insertRow(form.indexOf(self.add), self.continue_air_qm)
        form.insertRow(form.indexOf(self.add), "Optional reviewed sea or lake stretch (15.L.3)", self.water_link)
        self.add.clicked.connect(self.add_element)
        remove.clicked.connect(self.remove_element)
        trace.clicked.connect(self.trace)
        self.use.clicked.connect(self.accept)
        self.post.clicked.connect(self.post_trace)
        self.special_qm.currentIndexChanged.connect(self.invalidate)
        self.air_qm_range.currentIndexChanged.connect(self.invalidate)
        self.army_as_corps.toggled.connect(self.invalidate)
        self.continue_air_qm.toggled.connect(self.invalidate)
        self.mode.currentIndexChanged.connect(self.refresh_mode)
        for field in (self.origin, self.national, self.endpoint, self.evidence, self.water_link):
            field.textChanged.connect(self.invalidate)
        self.refresh_mode()

    def invalidate(self, *_):
        self.finding = None
        self.use.setEnabled(False)
        self.post.setEnabled(False)

    def refresh_mode(self, *_):
        self.mode_id = self.mode.currentData()
        self.continue_air_qm.setChecked(False)
        self.form.setRowVisible(self.continue_air_qm,
                                self.mode_id == "asr" and self.status == "General" and self.recording
                                and self.view.ground_supply_status(self.view.units[self.model.uid]) == "E2")
        self.form.setRowVisible(self.water_link, self.mode_id in ("rvsr", "mixed"))
        self.route.clear()
        self.rail_to.clear()
        self.elements.clear()
        self.element.clear()
        self.special_qm.clear()
        for uid, role in self.model.relays().items():
            eligible = role == "rqm" if self.mode_id == "los" else role in ("qm", "army_group", "army", "corps")
            if self.mode_id == "mixed":
                eligible = eligible or role in ("aqm", "rqm")
            if eligible and self.mode_id != "asr":
                self.element.addItem(self.view.units[uid]["name"], uid)
            if role == {"rvsr": "rqm", "asr": "aqm", "mixed": "rqm"}.get(self.mode_id):
                self.special_qm.addItem(self.view.units[uid]["name"], uid)
        self.add.setEnabled(bool(self.element.count()))
        self.form.setRowVisible(self.endpoint, self.mode_id.startswith("rsr") or self.mode_id in ("los", "asr", "rvsr", "overseas_ferry"))
        self.form.setRowVisible(self.special_qm, self.mode_id in ("asr", "rvsr", "mixed"))
        self.form.setRowVisible(self.air_qm_range, self.mode_id in ("asr", "mixed"))
        self.army_as_corps.setChecked(False)
        self.form.setRowVisible(self.army_as_corps, self.mode_id in ("qmsr", "rvsr", "mixed"))
        self.add_via_rail.setChecked(False)
        self.form.setRowVisible(self.add_via_rail, self.mode_id == "mixed")
        self.form.setRowVisible(self.national, self.mode_id in ("msr", "qmsr", "los"))
        self.invalidate()

    def add_element(self):
        uid = self.element.currentData()
        name = self.element.currentText()
        try:
            if self.mode_id == "los":
                site = supply_hex(self.view, self.endpoint.text())
                self.route.append((uid, site))
                name += f" → {self.view.mapped_hex_reference(site)}"
            else:
                self.route.append(uid)
                if self.mode_id == "mixed" and self.add_via_rail.isChecked():
                    self.rail_to.add(uid)
                    name += " · via rail"
        except ValueError as error:
            self.report.setPlainText(str(error))
            return
        self.elements.addItem(name)
        self.invalidate()

    def remove_element(self):
        if self.route:
            removed = self.route.pop()
            if self.mode_id == "mixed":
                self.rail_to.discard(removed)
            self.elements.takeItem(self.elements.count() - 1)
            self.invalidate()

    def trace(self):
        self.invalidate()
        try:
            origin = supply_hex(self.view, self.origin.text())
            national = supply_hex(self.view, self.national.text()) if self.form.isRowVisible(self.national) and self.national.text().strip() else None
            endpoint = supply_hex(self.view, self.endpoint.text()) if self.mode_id.startswith("rsr") and self.endpoint.text().strip() else None
            destination = supply_hex(self.view, self.endpoint.text()) if self.mode_id in ("asr", "rvsr", "overseas_ferry") and self.endpoint.text().strip() else None
            relays = tuple(self.route) if self.mode_id != "los" else ()
            options = dict(national_source=national, rail_end=endpoint, rail_gauge=self.gauge,
                           destination=destination,
                           qm_id=self.special_qm.currentData() if self.mode_id != "mixed" or self.water_link.text().strip() else None,
                           special=self.route if self.mode_id == "los" else (),
                           army_as_corps=relays[-1] if relays and self.army_as_corps.isChecked() else None,
                           rail_to=tuple(self.rail_to))
            if self.mode_id in ("asr", "mixed"):
                options["air_qm_range"] = self.air_qm_range.currentData()
            if self.continue_air_qm.isChecked():
                options["continue_air_qm"] = True
            if self.mode_id in ("rvsr", "mixed") and self.water_link.text().strip():
                options["water_link"] = tuple(supply_hex(self.view, ref) for ref in self.water_link.text().split(","))
            self.last_inputs = ((origin, self.mode_id, relays), options)
            self.finding = self.model.trace(*self.last_inputs[0], **options, status=self.status, evidence=self.evidence.text())
        except ValueError as error:
            self.report.setPlainText(str(error))
            return
        self.report.setPlainText(self.finding.report)
        self.use.setEnabled(True)
        self.post.setEnabled(self.recording and bool(self.finding.profile_use or self.finding.distribution))

    def post_trace(self):
        try:
            args, options = self.last_inputs
            if self.finding.distribution:
                from game.supply_distribution import record_general_distribution

                origin, _, relays = args
                self.finding = record_general_distribution(self.model, origin, relays, **options, ruling=self.evidence.text())
            else:
                self.finding = apply_trace(self.model, *args, **options, status=self.status, ruling=self.evidence.text())
        except ValueError as error:
            self.report.setPlainText(str(error))
            return
        self.post.setEnabled(False)
        self.accept()
