"""Turn Sequence controls for Air Return and close-of-turn review."""
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFormLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QSpinBox,
)
from PySide6.QtCore import Qt

from game.air_quartermaster import AirQuartermasters, assignment_for
from game.air_supply import AirSupply
from game.supply_graph_dialog import reviewed_river_crossing
from game.turn_handoff import AirRecovery, accounting, handoff, review_end
from game.return_overflight import return_mission
from rules.foundations import effective_option
from rules.turn_sequence import phasing_side


class AirRecoveryDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.model = AirRecovery(view)
        self.setWindowTitle("Air Return")
        self.resize(630, 390)
        self.form = QFormLayout(self)
        self.aircraft, self.base, self.supply, self.loss = (QComboBox() for _ in range(4))
        self.ruling, self.center, self.supply_source, self.status = QLineEdit(), QLineEdit(), QLineEdit(), QLabel()
        self.status.setWordWrap(True)
        self.return_route = QLineEdit()
        self.return_route.setPlaceholderText("Comma-separated hex references between the target and airbase")
        self.supply_source.setPlaceholderText("Printed national source or supplied overseas terminal hex")
        self.center.setPlaceholderText("Optional printed sea-zone centre or reviewed return origin")
        self.home_distance = QSpinBox()
        self.home_distance.setRange(-1, 999)
        self.home_distance.setSpecialValueText("Use recorded distance")
        self.home_distance.setValue(-1)
        self.loss.addItem("No legal landing · loss over friendly territory", ("no_landing", "EFT"))
        options = self.view.turn_state["rules_profile"]["options"]
        self.damage = QComboBox()
        self.damage.addItem("None", None)
        for option, reason, label in (("mid_course_interception", "intercepted", "Interception"),
                                      ("mid_course_aa", "overflight_aa", "Overflight AA")):
            if effective_option(options, option):
                self.loss.addItem(f"{label} · loss over friendly territory", (reason, "EFT"))
                self.loss.addItem(f"{label} · loss over hostile territory", (reason, "EHT"))
                self.damage.addItem(f"{label} · verified one-step loss", reason)
        for label, widget in (
            ("Aircraft", self.aircraft), ("Return airbase", self.base), ("Landing qualification", self.supply),
            ("Reviewed return origin", self.center), ("Alternate supply source", self.supply_source), ("Home route distance", self.home_distance),
            ("If aircraft is lost", self.loss), ("Return-leg damage", self.damage),
            ("Calculate return-route AA", self.return_route),
            ("Route, supply and combat evidence", self.ruling),
        ):
            self.form.addRow(label, widget)
        self.form.setRowVisible(self.damage, self.damage.count() > 1)
        self.form.addRow(self.status)
        self.land = QPushButton("Record Landing")
        self.find_diversion = QPushButton("Find Verified Diversion…")
        self.carrier = QPushButton("Recover to Assigned Ship")
        self.eliminate = QPushButton("Record Aircraft Loss")
        self.quartermasters = QPushButton("Air Quartermaster Assignments…")
        self.land.clicked.connect(lambda: self.record("land"))
        self.find_diversion.clicked.connect(self.select_verified_diversion)
        self.carrier.clicked.connect(lambda: self.record("carrier"))
        self.eliminate.clicked.connect(lambda: self.record("lost"))
        self.quartermasters.clicked.connect(lambda: AirQuartermasterDialog(self.view, self).exec())
        for button in (self.find_diversion, self.land, self.carrier, self.eliminate, self.quartermasters):
            self.form.addRow(button)
        self.quartermasters.setVisible(any(AirQuartermasters(view).markers()))
        self.aircraft.currentIndexChanged.connect(self.refresh_airbases)
        self.base.currentIndexChanged.connect(self.refresh_supply)
        self.refresh()

    def refresh(self):
        self.aircraft.blockSignals(True)
        self.aircraft.clear()
        for uid, flight in sorted(self.model.pending().items(), key=lambda item: item[1]["side"] or ""):
            name = self.view.units.get(uid, {}).get("name", uid)
            side = (flight["side"] or "Review side").title()
            self.aircraft.addItem(f"{side} · {name}", uid)
        self.aircraft.blockSignals(False)
        self.refresh_airbases()

    def refresh_airbases(self, *_):
        uid = self.aircraft.currentData()
        flight = self.model.pending().get(uid)
        self.base.blockSignals(True)
        self.base.clear()
        if flight:
            legal = self.model.bases(uid)
            home = tuple(flight["base"] or ())
            side = self.model.flight_side(flight, self.view.units.get(uid))
            home_only = effective_option(self.view.turn_state["rules_profile"]["options"], "tactical_rebasing")
            for site, base in sorted(self.model.air.airbases().items(), key=lambda item: (item[0] != home, item[0])):
                if not side or home_only and site != home or site not in self.view.hexes or not self.model.air.can_land(site, side):
                    continue
                distance = legal.get(site, (None, None))[1]
                detail = f" · {distance} hexes" if distance is not None else " · route needs review"
                label = base["name"] + (" · home" if site == home else "") + detail
                self.base.addItem(label, site)
            position = self.view.mapped_hex_reference(tuple(flight["position"])) if flight["position"] else "Review return origin"
            distance = flight["range"] or "unknown"
            self.status.setText(f"{position} · return range {distance}")
        else:
            self.status.setText("Both sides' aircraft are accounted for. Close this dialog and advance.")
        self.base.blockSignals(False)
        self.refresh_supply()

    def refresh_supply(self, *_):
        flight = self.model.pending().get(self.aircraft.currentData())
        site = self.base.currentData()
        self.supply.clear()
        if site and flight:
            if tuple(flight["base"] or ()) == site:
                self.supply.addItem("Original airbase", "home")
            else:
                self.supply.addItem("Review the alternate supply qualification", None)
                self.supply.addItem("Continental rail LOC to the national supply source", "continental")
                self.supply.addItem("Overseas MSR to a supplied ST with the air LP paid", "overseas")
        self.land.setEnabled(bool(flight and site))
        self.find_diversion.setEnabled(bool(flight and any(
            self.base.itemData(i) != tuple(flight["base"] or ()) for i in range(self.base.count())
        )))
        side = self.model.flight_side(flight, self.view.units.get(self.aircraft.currentData())) if flight else None
        self.carrier.setEnabled(bool(side and self.model.carrier_site({**flight, "side": side}, uid=self.aircraft.currentData())))
        self.eliminate.setEnabled(bool(flight))
        self.form.setRowVisible(self.home_distance, bool(flight and not flight["position"] and flight["distance"] is None and site == tuple(flight["base"] or ())))
        self.form.setRowVisible(self.center, bool(flight and not flight["position"]))
        self.form.setRowVisible(self.supply_source, bool(flight and site and site != tuple(flight["base"] or ())))
        self.form.setRowVisible(self.return_route, bool(flight and site and return_mission(self.view, flight)))

    def select_verified_diversion(self):
        choices = {}
        for result in self.model.verified_diversions(self.aircraft.currentData()):
            base = self.view.mapped_hex_reference(result["site"])
            source = self.view.mapped_hex_reference(tuple(result["supply_source"]))
            label = f"{base} · {result['distance']} hexes · {result['supply'].title()} via {source}"
            choices[label] = result, source
        if not choices:
            self.status.setText("No verified diversion found. Review other routes or supply evidence before declaring a loss.")
            return
        label, accepted = QInputDialog.getItem(self, "Verified Diversion", "Choose supplied alternate airbase",
                                               list(choices), editable=False)
        if not accepted:
            return
        result, source = choices[label]
        index = next((i for i in range(self.base.count()) if self.base.itemData(i) == result["site"]), -1)
        if index < 0:
            self.refresh_airbases()
            self.status.setText("The airbase list changed. Check the diversion again.")
            return
        self.base.setCurrentIndex(index)
        self.supply.setCurrentIndex(self.supply.findData(result["supply"]))
        self.supply_source.setText(source)
        if not self.ruling.text().strip():
            self.ruling.setText("Verified alternate supplied under R16a 8.B.5.")
        self.status.setText(label)

    def record(self, mode):
        try:
            uid = self.aircraft.currentData()
            options = {"mode": mode, "ruling": self.ruling.text()}
            if mode in ("land", "carrier"):
                contact = self.damage.currentData()
                options.update(reduced=bool(contact), contact=contact)
            if mode == "land":
                origin = self.center.text().strip()
                source = self.supply_source.text().strip()
                lookup = AirSupply(self.view)
                options.update(site=self.base.currentData(), supply=self.supply.currentData(),
                               position=lookup.resolve_drop_reference(origin) if origin else None,
                               source_site=lookup.resolve_drop_reference(source) if source else None,
                               manual_distance=self.home_distance.value() if self.form.isRowVisible(self.home_distance)
                               and self.home_distance.value() >= 0 and not origin else None)
                if self.form.isRowVisible(self.return_route) and (route := self.return_route.text().strip()):
                    options["return_waypoints"] = [lookup.resolve_drop_reference(reference.strip()) for reference in route.split(",")]
            elif mode == "lost":
                options["loss_reason"], options["disposition"] = self.loss.currentData()
            self.model.record(uid, **options)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.ruling.clear()
        self.center.clear()
        self.supply_source.clear()
        self.home_distance.setValue(-1)
        self.return_route.clear()
        self.damage.setCurrentIndex(0)
        self.refresh()


class AirQuartermasterDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.model = AirQuartermasters(view)
        self.setWindowTitle("Air Quartermaster Assignments")
        self.marker, self.base = QComboBox(), QComboBox()
        self.water_qm, self.water_link = QComboBox(), QLineEdit()
        self.water_link.setPlaceholderText("Printed hexes, comma-separated")
        self.transports = QListWidget()
        self.transports.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.ruling, self.status = QLineEdit(), QLabel()
        self.status.setWordWrap(True)
        self.post = QPushButton()
        form = QFormLayout(self)
        for label, field in (("Air Quartermaster", self.marker), ("River QM for non-river stretch", self.water_qm),
                             ("Reviewed non-river stretch", self.water_link), ("Airbase", self.base),
                             ("Transports", self.transports), ("Reviewed assignment", self.ruling)):
            form.addRow(label, field)
        form.addRow(self.status)
        form.addRow(self.post)
        for uid in self.model.markers():
            self.marker.addItem(view.units[uid]["name"], uid)
        self.water_qm.addItem("None", None)
        for uid, unit in view.units.items():
            definition = self.model.definitions.get(unit["type_id"], {})
            if (definition.get("review_status") == "Verified" and definition.get("unit_type") == "River Quarter Master"
                    and unit["hex_key"] is not None and view.campaign_unit_side(definition, unit) == phasing_side(view.turn_state)):
                self.water_qm.addItem(unit["name"], uid)
        self.form = form
        self.marker.currentIndexChanged.connect(self.refresh_bases)
        self.water_qm.currentIndexChanged.connect(self.refresh_bases)
        self.water_link.editingFinished.connect(self.refresh_bases)
        self.ruling.editingFinished.connect(self.refresh_bases)
        self.base.currentIndexChanged.connect(self.refresh_transports)
        self.post.clicked.connect(self.record)
        self.refresh_bases()

    def refresh_bases(self):
        selected = self.base.currentData()
        marker = self.marker.currentData()
        assignment = assignment_for(self.view, marker)
        release = bool(assignment and assignment["operation"] == "form")
        for field in (self.water_qm, self.water_link):
            self.form.setRowVisible(field, not release and self.water_qm.count() > 1)
        self.base.blockSignals(True)
        self.base.clear()
        issue = None
        try:
            crossing = {} if release else reviewed_river_crossing(self.view, self.water_qm.currentData(), self.water_link.text())
        except ValueError as error:
            issue = str(error)
        else:
            bases = self.model.sites(marker, crossing=crossing, ruling=self.ruling.text()) if marker else {}
            for site, base in bases.items():
                self.base.addItem(base["name"], site)
                if site == selected:
                    self.base.setCurrentIndex(self.base.count() - 1)
        self.base.blockSignals(False)
        self.refresh_transports()
        if issue:
            self.status.setText(issue)

    def refresh_transports(self):
        selected = {item.data(Qt.ItemDataRole.UserRole) for item in self.transports.selectedItems()}
        self.transports.clear()
        marker, site = self.marker.currentData(), self.base.currentData()
        assignment = assignment_for(self.view, marker)
        self.release = bool(assignment and assignment["operation"] == "form")
        self.post.setText("Release Assigned Aircraft" if self.release else "Form Air Quartermaster")
        self.post.setEnabled(site is not None)
        self.transports.setEnabled(not self.release)
        if site is None:
            self.status.setText("No eligible friendly airbase.")
            return
        try:
            roster = assignment["lift"].items() if self.release else self.model.candidates(marker, site)
            for uid, capacity in roster:
                name = self.view.units.get(uid, {}).get("name", uid)
                item = QListWidgetItem(f"{name} · {capacity} SP", self.transports)
                item.setData(Qt.ItemDataRole.UserRole, uid)
                item.setSelected(uid in selected)
        except ValueError as error:
            self.status.setText(str(error))
            self.post.setEnabled(False)
            return
        self.status.setText("Release aircraft at this base before transferring them."
                            if self.release else "Select transports after landing them here. They supply from the next Game Turn.")
        if not self.release and not self.transports.count():
            self.post.setEnabled(False)

    def record(self):
        aircraft = [item.data(Qt.ItemDataRole.UserRole) for item in self.transports.selectedItems()]
        marker, site = self.marker.currentData(), self.base.currentData()
        try:
            crossing = {} if self.release else reviewed_river_crossing(self.view, self.water_qm.currentData(), self.water_link.text())
            if not self.release and aircraft and self.ruling.text().strip():
                residents, room = self.model.displacement(marker, site, aircraft)
                if sum(residents.values()) > room:
                    dialog = AirQuartermasterDisplacementDialog(self.model, marker, site, aircraft, self.ruling.text(),
                                                               residents, room, self, crossing=crossing)
                    if dialog.exec() == QDialog.DialogCode.Accepted:
                        self.accept()
                    return
            self.model.record(marker, site, aircraft=aircraft, release=self.release, ruling=self.ruling.text(), crossing=crossing)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()


class AirQuartermasterDisplacementDialog(QDialog):
    def __init__(self, model, marker, site, aircraft, ruling, residents, room, parent=None, *, crossing=None):
        super().__init__(parent)
        self.model, self.marker, self.site = model, marker, site
        self.aircraft, self.ruling = aircraft, ruling
        self.crossing = crossing
        self.setWindowTitle("Air Quartermaster Aircraft Displacement")
        form = QFormLayout(self)
        self.choices = {}
        self.status = QLabel(f"Choose which aircraft will leave. The runway has room for {room} remaining wings.")
        self.status.setWordWrap(True)
        form.addRow(self.status)
        side = phasing_side(model.view.turn_state)
        for uid, wings in residents.items():
            choice = self.choices[uid] = QComboBox()
            choice.addItem("Stay at this airbase", "stay")
            for destination, (base, distance, _) in model.transfer_options(uid, site, side, wings, {}).items():
                choice.addItem(f"Transfer to {base['name']} · {distance} hexes", destination)
            choice.addItem("EFT if no legal transfer · no combat credit", None)
            form.addRow(f"{model.view.units[uid]['name']} · {wings} wings", choice)
        self.post = QPushButton("Record Assignment and Displacement")
        self.post.clicked.connect(self.record)
        form.addRow(self.post)

    def record(self):
        destinations = {uid: choice.currentData() for uid, choice in self.choices.items() if choice.currentData() != "stay"}
        try:
            self.model.record(self.marker, self.site, aircraft=self.aircraft, destinations=destinations,
                              ruling=self.ruling, crossing=self.crossing)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()


class EndTurnDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("End Player Turn Review")
        self.resize(610, 380)
        form = QFormLayout(self)
        self.note = QLabel("Post combat SRPs in the owning side’s next Initial Administration. Both sides balance ARPs in the next Initial Phase.")
        self.note.setWordWrap(True)
        form.addRow(self.note)
        self.losses = QListWidget()
        self.ruling, self.status = QLineEdit(), QLabel()
        self.status.setWordWrap(True)
        self.receipt = QLabel()
        self.receipt.setWordWrap(True)
        self.confirm = QPushButton("Record Accounting Review")
        self.confirm.clicked.connect(self.record)
        form.addRow("Recorded casualties", self.losses)
        form.addRow(self.receipt)
        form.addRow("Reviewed accounting evidence", self.ruling)
        form.addRow(self.confirm)
        form.addRow(self.status)
        self.refresh()

    def refresh(self):
        self.losses.clear()
        casualties, expiring = accounting(self.view)
        for (kind, _, _), item in casualties.items():
            if kind == "ground":
                label = item["change"]["before"]["name"]
                points = item["actual"] if item["actual"] is not None else "Review"
                detail = f"{points} SP · {item['disposition'].replace('_', ' ')}"
            else:
                label = item["before"]["name"]
                steps = f"{item['steps']} step(s)" if item["steps"] is not None else "review strength"
                detail = f"{steps} · {item['disposition'] or 'review territory'}"
            self.losses.addItem(f"{item['side'].title()} · {label} · {detail}")
        prior = handoff(self.view)[1]
        if prior:
            self.ruling.setText(prior["payload"]["ruling"])
        self.receipt.setText(f"{len(expiring)} non-phasing naval intelligence search(es) expire on advance. "
                             f"{'Accounting review recorded.' if prior else ''}")

    def record(self):
        try:
            review_end(self.view, self.ruling.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
