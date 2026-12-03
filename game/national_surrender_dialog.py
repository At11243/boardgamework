"""Campaign controls for government seats and R16a 19.B decisions."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPushButton, QTextEdit)

from game.air_supply import AirSupply
from game.national_surrender import entries, record_national_decision, seat_status
from rules.national_surrender import COUNTRY_TERMS, NATIONAL_SURRENDER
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
        self.sites.setPlaceholderText("Comma-separated printed hex references when required")
        self.complete = QCheckBox("Confirm the complete printed city/region roster and territorial evidence")
        self.both = QCheckBox("Both German and Soviet players accept the Finnish armistice")
        for nation in view.player_setup["nations"]:
            if nation.get("kind", "nation") == "nation" and nation["allegiance"] in ("axis", "allied"):
                self.nation.addItem(nation["name"], nation["nation_id"])
        for text, name in (("Register original seat", "seat"), ("Evade or move the seat", "evade"),
                           ("Go into exile", "exile"), ("Surrender unconditionally", "unconditional"),
                           ("Record agreed armistice", "armistice"), ("Transfer eligible homeland hexes", "transfer"),
                           ("Resolve surrendered ship at its destination port", "fleet_arrival"),
                           ("Apply a printed national surrender provision", "national_terms")):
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
        form.addRow("Finnish SP in replacements", self.points)
        form.addRow("Loyal exile contingents", self.loyal)
        form.addRow("Raising and equipping nation", self.sponsor)
        for check in (self.supply, self.no_evasion, self.no_exile, self.neutral, self.remove_exiles, self.complete, self.both):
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
        self.refresh()

    def refresh_fields(self, *_):
        operation = self.operation.currentData()
        policy = self.policy.currentData() if operation == "national_terms" else None
        for widget, visible in ((self.destination, operation in ("seat", "evade", "exile", "fleet_arrival")),
                                (self.ship, operation == "fleet_arrival"),
                                (self.policy, operation == "national_terms"),
                                (self.sites, operation == "national_terms" and policy != "finnish_surrender"),
                                (self.points, policy == "finnish_surrender"),
                                (self.complete, policy in ("romania_cities", "romania_western", "hungary_soviet", "hungary_western", "finnish_armistice")),
                                (self.both, policy == "finnish_armistice"),
                                (self.loyal, operation == "exile"), (self.sponsor, operation == "exile"),
                                (self.supply, operation == "evade" or policy in ("finnish_surrender", "finnish_armistice", "romania_western")),
                                (self.basis, operation == "exile"),
                                (self.no_evasion, operation in ("exile", "unconditional")),
                                (self.no_exile, operation == "unconditional"),
                                (self.neutral, operation == "unconditional"),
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
                for ally in roster:
                    if ally["nation_id"] != nation and ally["allegiance"] == row["allegiance"] and ally.get("kind", "nation") == "nation":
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
        lines = []
        if nation in seats:
            lines.append("Seat · " + self.view.mapped_hex_reference(tuple(seats[nation])))
        if nation in outcomes:
            row = outcomes[nation]["payload"]
            outcome = TERM_LABELS.get(row.get("terms", {}).get("policy"), row["operation"].replace("_", " ").title())
            lines.append(f"Outcome · {outcome} · Game Turn {row['window'][0]}")
            if sponsor := row.get("sponsor"):
                lines.append(f"Exile sponsor · {sponsor['name']} · {len(sponsor['units'])} loyal counters")
            if row["destination"]:
                lines.append("Exile destination · " + self.view.mapped_hex_reference(tuple(row["destination"])))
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
            destination = None
            if operation in ("seat", "evade", "exile", "fleet_arrival"):
                reference = self.destination.text().strip()
                destination = AirSupply(self.view).resolve_drop_reference(reference) if reference else self.view.selected_hex_key
            sites = ()
            if operation == "national_terms" and self.policy.currentData() != "finnish_surrender":
                sites = [AirSupply(self.view).resolve_drop_reference(item.strip()) for item in self.sites.text().split(",") if item.strip()]
            row = record_national_decision(self.view, self.nation.currentData(), operation, destination=destination,
                                           supplied=self.supply.isChecked(), no_evasion=self.no_evasion.isChecked(),
                                           no_exile=self.no_exile.isChecked(), exile_basis=self.basis.currentData(),
                                           friendly_neutral=self.neutral.isChecked(), remove_exiles=self.remove_exiles.isChecked(),
                                           confirmed=self.confirm.isChecked(), ruling=self.ruling.text(),
                                           fleet_unit=self.ship.currentData(), policy=self.policy.currentData(), sites=sites,
                                           complete=self.complete.isChecked(), replacement_sp=self.points.text(),
                                           both_accept=self.both.isChecked(), sponsor_id=self.sponsor.currentData(),
                                           loyal_ids=[item.data(Qt.ItemDataRole.UserRole) for item in self.loyal.selectedItems()])
        except ValueError as error:
            self.result.setText(str(error))
            return
        self.refresh()
        if operation == "transfer":
            self.result.setText(f"Transferred {len(row['ownership_changes'])} eligible homeland hexes.")
        elif operation == "unconditional":
            self.result.setText(f"Removed {len(row['counter_changes'])} ground/air counters and issued {len(row['naval_orders'])} naval orders.")
        elif operation == "national_terms":
            self.result.setText(f"Removed {len(row['counter_changes'])} counters under the printed national provision.")
        else:
            self.result.setText("Recorded the national decision.")
