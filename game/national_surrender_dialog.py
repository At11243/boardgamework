"""Campaign controls for government seats and R16a 19.B decisions."""

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPushButton, QTextEdit)

from game.air_supply import AirSupply
from game.defection_escape import pending_defection_escapes
from game.national_surrender import entries, interned_naval_replacements, record_national_decision, seat_status
from game.romanian_defection import record_finnish_rejection, record_finnish_retreat
from rules.national_defection import FINNISH_RETREAT, validate_finnish_decision_history
from rules.national_surrender import COUNTRY_TERMS, FINNISH_TERRITORIAL_DECISIONS, NATIONAL_SURRENDER
from rules.sides import nationality_key


TERM_LABELS = {
    "finnish_surrender": "Finland · three supplied cities and Finnish losses",
    "finnish_armistice": "Finland · mutual armistice",
    "hungary_soviet": "Hungary · all cities Soviet-held",
    "hungary_western": "Hungary · Western Allied SP threshold",
    "romania_cities": "Romania · early surrender, Soviet-held cities",
    "romania_western": "Romania · early surrender, Western Allied strength",
    "slovakia_entry": "Slovakia · Allied entry combat factors",
}


class NationalSurrenderDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Government and National Surrender")
        self.view = view
        self.resize(600, 470)
        form = QFormLayout(self)
        self.nation, self.operation, self.basis = QComboBox(), QComboBox(), QComboBox()
        self.ship = QComboBox()
        self.policy, self.sponsor = QComboBox(), QComboBox()
        self.loyal = QListWidget()
        self.loyal.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.loyal.setMaximumHeight(120)
        self.sites, self.points = QLineEdit(), QLineEdit("0")
        self.withdrawal = QTextEdit()
        self.withdrawal.setMaximumHeight(90)
        self.withdrawal.setPlaceholderText("Printed hex references in the reviewed Finnish and Baltic withdrawal area")
        self.retreat_unit, self.retreat_path = QComboBox(), QLineEdit()
        self.retreat_path.setPlaceholderText("Successive printed hex references, or blank if no legal route")
        self.retreat_reduce = QCheckBox("Choose an available reduction to fit stacking")
        self.sites.setPlaceholderText("Comma-separated printed hex references when required")
        self.complete = QCheckBox("Confirm the complete printed city/region roster and territorial evidence")
        self.both = QCheckBox("Both German and Soviet players accept the Finnish armistice")
        self.finnish_decision = QComboBox()
        self.finnish_decision.addItem("Both players accept", "mutual")
        self.finnish_decision.addItem("Soviet player rejects", "soviet_reject")
        self.finnish_decision.addItem("Soviet player accepts and German player rejects", "german_reject")
        identity = view.campaign_identity()
        seats, outcomes = seat_status(view)
        for nation in identity.nations.values():
            key = nation["nation_id"]
            if nation.get("kind", "nation") == "nation" and (
                    identity.side(key) in ("axis", "allied") or key in seats or key in outcomes):
                self.nation.addItem(nation["name"], nation["nation_id"])
        for text, name in (("Register original seat", "seat"), ("Evade or move the seat", "evade"),
                           ("Go into exile", "exile"), ("Surrender unconditionally", "unconditional"),
                           ("Record agreed armistice", "armistice"), ("Transfer eligible homeland hexes", "transfer"),
                           ("Resolve surrendered ship at its destination port", "fleet_arrival"),
                           ("Apply a printed national surrender provision", "national_terms"),
                           ("Resolve a Finnish defection ground retreat", "finnish_retreat"),
                           ("Intern German forces remaining in the Finnish armistice area", "finnish_internment"),
                           ("Cede reviewed Petsamo territory", "petsamo"),
                           ("Settle Finnish neutrality after withdrawal", "finnish_neutrality")):
            self.operation.addItem(text, name)
        self.basis.addItem("Own overseas possession", "overseas")
        self.basis.addItem("Allied capital at least 15 hexes from the enemy", "allied_distance")
        self.basis.addItem("Allied capital separated by water", "allied_water")
        self.destination, self.ruling = QLineEdit(), QLineEdit()
        self.destination.setPlaceholderText("Printed hex reference, or use the selected hex")
        self.supply = QCheckBox("Confirm destination in General Supply")
        self.no_evasion = QCheckBox("No home destination qualifies for evasion")
        self.no_exile = QCheckBox("No overseas or allied exile destination qualifies")
        self.neutral = QCheckBox("A neutral nation remains friendly for naval escape")
        self.nearest_port = QCheckBox("Confirm the closest eligible port, including off-map alternatives")
        self.remove_exiles = QCheckBox("Apply reviewed force removal and retain the selected loyal contingents")
        self.confirm = QCheckBox("Confirm the reviewed conditions and applicable P&E outcome")
        self.status, self.result = QTextEdit(), QLabel()
        self.status.setReadOnly(True)
        self.result.setWordWrap(True)
        form.addRow("Nation", self.nation)
        form.addRow(self.status)
        form.addRow("Decision", self.operation)
        form.addRow("Destination", self.destination)
        form.addRow("Exile basis", self.basis)
        form.addRow("Pending naval order", self.ship)
        form.addRow("National provision", self.policy)
        form.addRow("Reviewed hexes", self.sites)
        form.addRow("Withdrawal area", self.withdrawal)
        form.addRow("Finnish SP in replacements", self.points)
        form.addRow("Finnish armistice decision", self.finnish_decision)
        form.addRow("Ground counter ordered to retreat", self.retreat_unit)
        form.addRow("Retreat route", self.retreat_path)
        form.addRow(self.retreat_reduce)
        form.addRow("Loyal exile contingents", self.loyal)
        form.addRow("Raising and equipping nation", self.sponsor)
        for check in (self.supply, self.no_evasion, self.no_exile, self.neutral, self.nearest_port,
                      self.remove_exiles, self.complete, self.both):
            form.addRow(check)
        form.addRow("Evidence", self.ruling)
        form.addRow(self.confirm)
        self.record_button = QPushButton("Record National Decision")
        form.addRow(self.record_button)
        form.addRow(self.result)
        self.record_button.clicked.connect(self.record)
        self.nation.currentIndexChanged.connect(self.refresh)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.policy.currentIndexChanged.connect(self.refresh_fields)
        self.finnish_decision.currentIndexChanged.connect(self.refresh_fields)
        self.refresh()

    def refresh_fields(self, *_):
        operation = self.operation.currentData()
        policy = self.policy.currentData() if operation == "national_terms" else None
        evidence = "Confirm the complete printed city/region roster and territorial evidence"
        if policy == "finnish_armistice":
            evidence = "Confirm Soviet control of all Leningrad Military District cities and the listed objectives' printed eligibility"
        elif operation == "petsamo":
            evidence = "Confirm the list covers the printed Petsamo boundary east of Siskeli"
        elif operation == "finnish_neutrality":
            evidence = "Confirm the withdrawal and territorial review, including the off-map area"
        self.complete.setText(evidence)
        for widget, visible in ((self.destination, operation in ("seat", "evade", "exile", "fleet_arrival")),
                                (self.ship, operation == "fleet_arrival"),
                                (self.policy, operation == "national_terms"),
                                (self.sites, operation == "petsamo" or operation == "national_terms" and policy != "finnish_surrender"),
                                (self.points, policy == "finnish_surrender"),
                                (self.complete, operation in FINNISH_TERRITORIAL_DECISIONS or policy in
                                 ("romania_cities", "romania_western", "hungary_soviet", "hungary_western", "finnish_armistice")),
                                (self.finnish_decision, policy == "finnish_armistice"),
                                (self.withdrawal, policy == "finnish_armistice" and self.finnish_decision.currentData() == "mutual"),
                                (self.retreat_unit, operation == "finnish_retreat"),
                                (self.retreat_path, operation == "finnish_retreat"),
                                (self.retreat_reduce, operation == "finnish_retreat"),
                                (self.both, policy == "finnish_armistice" and self.finnish_decision.currentData() == "mutual"),
                                (self.loyal, operation == "exile"), (self.sponsor, operation == "exile"),
                                (self.supply, operation == "evade" or policy in ("finnish_surrender", "finnish_armistice", "romania_western")),
                                (self.basis, operation == "exile"),
                                (self.no_evasion, operation in ("exile", "unconditional")),
                                (self.no_exile, operation == "unconditional"),
                                (self.neutral, operation == "unconditional"),
                                (self.nearest_port, operation == "fleet_arrival"),
                                (self.remove_exiles, operation == "exile")):
            self.layout().setRowVisible(widget, visible)

    def refresh(self, *_):
        self.confirm.setChecked(False)
        nation = self.nation.currentData()
        current = self.policy.currentData()
        self.policy.clear()
        self.sponsor.clear()
        self.loyal.clear()
        self.sponsor.addItem("Choose an allied sponsor", None)
        roster = self.view.player_setup["nations"]
        row = next((item for item in roster if item["nation_id"] == nation), None)
        if row:
            labels = {nationality_key(name) for name in (row["name"], *row.get("aliases", ()))}
            for policy in sorted(COUNTRY_TERMS.get(nationality_key(row["name"]), ())):
                self.policy.addItem(TERM_LABELS[policy], policy)
            index = self.policy.findData(current)
            if index >= 0:
                self.policy.setCurrentIndex(index)
            if self.operation.currentData() == "exile":
                identity = self.view.campaign_identity()
                for ally in identity.nations_on(identity.side(nation)):
                    if ally["nation_id"] != nation and ally.get("kind", "nation") == "nation":
                        self.sponsor.addItem(ally["name"], ally["nation_id"])
                definitions = self.view.load_unit_definitions_lookup()
                for uid, unit in self.view.units.items():
                    definition = definitions.get(unit["type_id"], {})
                    if (unit["hex_key"] is not None and nationality_key(definition.get("nationality") or "") in labels
                            and definition.get("counter_category") in ("Ground unit", "Air unit")):
                        item = QListWidgetItem(unit["name"])
                        item.setData(Qt.ItemDataRole.UserRole, uid)
                        self.loyal.addItem(item)
        self.refresh_fields()
        seats, outcomes = seat_status(self.view)
        self.ship.clear()
        self.retreat_unit.clear()
        lines = []
        if nation in seats:
            lines.append("Seat · " + self.view.mapped_hex_reference(tuple(seats[nation])))
        if nation == "finland" and (decision := validate_finnish_decision_history(entries(self.view))):
            if decision["result"] == "defected":
                lines.append(f"Finland defects · Game Turn {decision['window'][0]} · replacements resume on {decision['window'][0] + 7}")
                if decision["pending_sites"]:
                    lines.append(f"{len(decision['pending_sites'])} homeland hexes require ownership review.")
                closed = {entry["payload"]["counter_changes"][0]["unit_id"] for entry in entries(self.view)
                          if entry["kind"] == FINNISH_RETREAT}
                naval_escapes = pending_defection_escapes(entries(self.view))
                for uid, order in decision["pending_separation"].items():
                    if unit := self.view.units.get(uid):
                        status = "resolved" if uid in closed or order == "naval_escape" and uid not in naval_escapes else "pending"
                        lines.append(f"{unit['name']} · {order.replace('_', ' ')} · {status}")
                        if order == "retreat" and uid not in closed:
                            self.retreat_unit.addItem(unit["name"], uid)
                for uid, order in decision["dispositions"].items():
                    if order["result"] == "captured":
                        lines.append(f"Captured counter {uid} · review reuse and placement under Rule 4.C.7")
            else:
                lines.append("Soviet player rejected the armistice. Finland remains Axis until surrender.")
        if nation in outcomes:
            row = outcomes[nation]["payload"]
            outcome = TERM_LABELS.get(row.get("terms", {}).get("policy"), row["operation"].replace("_", " ").title())
            lines.append(f"Outcome · {outcome} · Game Turn {row['window'][0]}")
            if sponsor := row.get("sponsor"):
                lines.append(f"Exile sponsor · {sponsor['name']} · {len(sponsor['units'])} loyal counters")
            if row["destination"]:
                lines.append("Exile destination · " + self.view.mapped_hex_reference(tuple(row["destination"])))
            if row.get("terms", {}).get("policy") == "finnish_armistice":
                for unit in interned_naval_replacements(self.view).values():
                    lines.append(f"{unit['name']} · interned in naval replacement pool · rebuild terms pending review")
            for entry in entries(self.view):
                if entry["kind"] != NATIONAL_SURRENDER:
                    continue
                result = entry["payload"]
                if result["nation"] == nation and result["operation"] in FINNISH_TERRITORIAL_DECISIONS:
                    lines.append(f"{result['operation'].replace('_', ' ').title()} · {len(result['territory'])} reviewed hexes")
            resolved = {event["payload"]["fleet_unit"] for event in entries(self.view) if event["kind"] == NATIONAL_SURRENDER
                        and event["payload"]["operation"] == "fleet_arrival" and event["payload"]["nation"] == nation}
            for uid, order in row["naval_orders"].items():
                text = f"{order['name']} · {order['roll']['value']} · {order['result'].replace('_', ' ')}"
                lines.append(text + (" · resolved" if uid in resolved else " · pending arrival"))
                if uid not in resolved:
                    self.ship.addItem(text, uid)
        self.status.setPlainText("\n".join(lines) or "No seat registered.")

    def record(self):
        operation = self.operation.currentData()
        try:
            if operation == "finnish_retreat":
                if not self.confirm.isChecked():
                    raise ValueError("Confirm the reviewed separation order.")
                path = [AirSupply(self.view).resolve_drop_reference(item.strip())
                        for item in self.retreat_path.text().split(",") if item.strip()]
                record_finnish_retreat(self.view, self.retreat_unit.currentData(), path, ruling=self.ruling.text(),
                                       stacking_reduction=self.retreat_reduce.isChecked())
                self.refresh()
                self.result.setText("Recorded the Finnish defection retreat.")
                return
            destination = None
            if operation in ("seat", "evade", "exile", "fleet_arrival"):
                reference = self.destination.text().strip()
                destination = AirSupply(self.view).resolve_drop_reference(reference) if reference else self.view.selected_hex_key
            sites = ()
            if operation == "petsamo" or operation == "national_terms" and self.policy.currentData() != "finnish_surrender":
                sites = [AirSupply(self.view).resolve_drop_reference(item.strip()) for item in self.sites.text().split(",") if item.strip()]
            if (operation == "national_terms" and self.policy.currentData() == "finnish_armistice"
                    and self.finnish_decision.currentData() != "mutual"):
                record_finnish_rejection(self.view, decision=self.finnish_decision.currentData(), sites=sites,
                                         supplied=self.supply.isChecked(), complete=self.complete.isChecked(),
                                         confirmed=self.confirm.isChecked(), ruling=self.ruling.text())
                self.refresh()
                self.result.setText("Recorded the Finnish armistice rejection.")
                return
            row = record_national_decision(self.view, self.nation.currentData(), operation, destination=destination,
                                           supplied=self.supply.isChecked(), no_evasion=self.no_evasion.isChecked(),
                                           no_exile=self.no_exile.isChecked(), exile_basis=self.basis.currentData(),
                                           friendly_neutral=self.neutral.isChecked(), remove_exiles=self.remove_exiles.isChecked(),
                                           confirmed=self.confirm.isChecked(), ruling=self.ruling.text(),
                                           fleet_unit=self.ship.currentData(), policy=self.policy.currentData(), sites=sites,
                                           complete=self.complete.isChecked(), replacement_sp=self.points.text(),
                                           both_accept=self.both.isChecked(), sponsor_id=self.sponsor.currentData(),
                                           nearest_port=self.nearest_port.isChecked(),
                                           withdrawal_sites=([AirSupply(self.view).resolve_drop_reference(ref.strip())
                                                              for ref in re.split(r"[,\n]", self.withdrawal.toPlainText()) if ref.strip()]
                                                             if operation == "national_terms" and
                                                             self.policy.currentData() == "finnish_armistice" else ()),
                                           loyal_ids=[item.data(Qt.ItemDataRole.UserRole) for item in self.loyal.selectedItems()])
        except ValueError as error:
            self.result.setText(str(error))
            return
        self.refresh()
        if operation == "transfer" or operation in FINNISH_TERRITORIAL_DECISIONS:
            self.result.setText(f"Transferred {len(row['ownership_changes'])} eligible homeland hexes.")
        elif operation == "unconditional":
            self.result.setText(f"Removed {len(row['counter_changes'])} ground/air counters and issued {len(row['naval_orders'])} naval orders.")
        elif operation == "national_terms":
            self.result.setText(f"Removed {len(row['counter_changes'])} counters under the printed national provision.")
        else:
            self.result.setText("Recorded the national decision.")
