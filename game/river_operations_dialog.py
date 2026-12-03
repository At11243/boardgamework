"""Review a river retreat, shipping loss or naval contact from the Game menu."""

from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox

from game.river_operations import RiverOperations
from rules.river_battle import RIVER_GROUND_HITS
from rules.river_operations import RSP_POOL


class RiverOperationsDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("River Combat and Shipping")
        self.view = view
        self.path = []
        form = QFormLayout(self)
        self.ops = RiverOperations(view)
        self.operation, self.craft, self.target, self.result = (QComboBox() for _ in range(4))
        self.points = QSpinBox()
        self.points.setRange(1, 5)
        self.authority, self.ruling = QLineEdit(), QLineEdit()
        self.modifiers = [QSpinBox() for _ in range(2)]
        self.criticals = [QSpinBox() for _ in range(2)]
        for spin in (*self.modifiers, *self.criticals):
            spin.setRange(-20, 20)
        for operation, label in (("retreat", "Retreat along the river"), ("forced_entry", "Record forced entry loss"),
                                 ("rsp_damage", "Record ground combat damage to an RSP"), ("rebuild", "Deploy authorized RSP replacements"),
                                 ("engage", "Fight a short-range river engagement"), ("coastal", "Resolve coastal interception")):
            self.operation.addItem(label, operation)
        for result in RIVER_GROUND_HITS:
            self.result.addItem(result, result)
        self.route_note = QLabel()
        self.route_note.setWordWrap(True)
        self.add_bank = QPushButton("Add Retreat Bank")
        self.add_bank.clicked.connect(self.add_retreat_bank)
        self.status = QLabel()
        self.status.setWordWrap(True)
        for label, field in (("Operation", self.operation), ("River counter", self.craft), ("Bank or opposing ship", self.target),
                             ("Ground result", self.result), ("Replacement SP", self.points), ("OB or arrival authority", self.authority),
                             ("River craft gunnery DRM", self.modifiers[0]), ("Opposing ship gunnery DRM", self.modifiers[1]),
                             ("River craft critical DRM", self.criticals[0]), ("Opposing ship critical DRM", self.criticals[1]),
                             ("Reviewed evidence", self.ruling)):
            form.addRow(label, field)
        form.addRow(self.add_bank)
        form.addRow(self.route_note)
        form.addRow(self.status)
        submit = QPushButton("Record River Operation")
        submit.clicked.connect(self.record)
        form.addRow(submit)
        self.operation.currentIndexChanged.connect(self.refresh_craft)
        self.craft.currentIndexChanged.connect(self.refresh_target)
        self.refresh_craft()

    def refresh_craft(self):
        self.craft.blockSignals(True)
        self.craft.clear()
        rebuild = self.operation.currentData() == "rebuild"
        for uid, unit in self.view.units.items():
            if unit.get("hex_key") is None and (not rebuild or unit.get("off_map_location", {}).get("id") != RSP_POOL):
                continue
            try:
                _, _, _, code, _ = self.ops.unit_info(uid, pooled=rebuild)
            except ValueError:
                continue
            if not rebuild or code == "RSP" and unit.get("nsp_losses"):
                self.craft.addItem(unit["name"], uid)
        self.craft.setCurrentIndex(max(0, self.craft.findData(self.view.selected_unit_id)))
        self.craft.blockSignals(False)
        self.refresh_target()

    def refresh_target(self):
        self.path.clear()
        self.update_targets()

    def update_targets(self):
        operation = self.operation.currentData()
        uid = self.craft.currentData()
        self.target.clear()
        self.route_note.setText(" → ".join(self.view.mapped_hex_reference(site) for site in self.path))
        self.target.setEnabled(operation != "rsp_damage")
        self.result.setEnabled(operation == "rsp_damage")
        self.add_bank.setEnabled(operation == "retreat")
        self.authority.setEnabled(operation == "rebuild")
        self.points.setEnabled(operation == "rebuild")
        for spin in (*self.modifiers, *self.criticals):
            spin.setEnabled(operation in ("engage", "coastal"))
        if uid is None:
            return
        site = self.view.units[uid]["hex_key"]
        if operation in ("retreat", "forced_entry"):
            bank = self.path[-1] if self.path else site
            for target, _ in self.view.movement_neighbors(bank, {}):
                if target not in self.path and target != site:
                    self.target.addItem(self.view.mapped_hex_reference(target), target)
        elif operation == "rebuild":
            sites = (site,) if site is not None else sorted(self.view.hexes)
            for key in sites:
                if self.view.hexes[key].get("owner_side") == self.ops.phasing and self.ops.routes.port(key):
                    self.target.addItem(self.view.mapped_hex_reference(key), key)
        elif operation in ("engage", "coastal"):
            for other, counter in self.view.units.items():
                if other == uid or counter["hex_key"] is None:
                    continue
                if operation == "coastal":
                    if not counter.get("naval_task_group"):
                        continue
                    allegiance = self.view.campaign_unit_side(self.ops.definitions.get(counter["type_id"], {}))
                else:
                    try:
                        _, target, allegiance, _, _ = self.ops.unit_info(other)
                    except ValueError:
                        continue
                    if target != site and target not in self.ops.routes.rail.neighbors(site):
                        continue
                if allegiance and allegiance != self.ops.phasing:
                    self.target.addItem(counter["name"], other)

    def add_retreat_bank(self):
        if (site := self.target.currentData()) is not None:
            self.path.append(tuple(site))
            self.update_targets()

    def record(self):
        try:
            ops = RiverOperations(self.view)
            if ops.window != self.ops.window:
                raise ValueError("The phase changed. Reopen the river review.")
            uid, operation = self.craft.currentData(), self.operation.currentData()
            target, ruling = self.target.currentData(), self.ruling.text()
            if uid is None or target is None and operation != "rsp_damage" and not (operation == "retreat" and self.path):
                raise ValueError("Choose the river craft and any required destination or opponent.")
            if operation == "retreat":
                ops.retreat(uid, self.path or [tuple(target)], ruling=ruling)
            elif operation == "forced_entry":
                ops.force_entry(uid, tuple(target), ruling=ruling)
            elif operation == "rsp_damage":
                ops.rsp_damage(uid, self.result.currentData(), ruling=ruling)
            elif operation == "rebuild":
                ops.rebuild(uid, tuple(target), self.points.value(), self.authority.text(), ruling=ruling)
            else:
                row = ops.engage(uid, target, coastal=operation == "coastal", ruling=ruling,
                                 modifiers=tuple(spin.value() for spin in self.modifiers),
                                 critical_drms=tuple(spin.value() for spin in self.criticals))
                self.view.window().statusBar().showMessage(
                    "River gunnery hits: " + " / ".join(str(volley["hits"]) for volley in row["volleys"]), 10000)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
