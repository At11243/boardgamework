"""Player-facing Movement orders, handoffs, sorties and spotting."""
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QAbstractItemView, QSpinBox, QTableWidget, QTableWidgetItem,
)
from PySide6.QtCore import Qt

from game.air_transfer import AirMission, AirTransfer
from game.air_supply import AirSupply
from game.air_defense import AirDefense
from game.airbase_strike import AirbaseStrike
from game.carrier_air import CarrierAir
from game.close_air_support_dialog import CloseAirSupportDialog
from game.initial_phase import naval_air_assignments
from game.movement_sequence import orders, record_order, towed_glider
from game.naval_air_spotting import establish_patrol, record_spotting
from game.naval_air_strike import NavalAirStrike
from game.naval_task_groups import NavalTaskGroups
from rules.air_engagement import NIGHT_RANGES
from rules.foundations import format_fraction
from rules.movement_sequence import AIR, NAVAL, NAVAL_ORDER_WINDOWS, PURSUIT, RAIDS, SPOTTING, ground_bombing_order
from rules.naval_air_strike import naval_attack_factors


KINDS = {
    "air_transfer": "Transfer",
    "air_transport": "Ground-unit airlift",
    "air_supply:airlift": "Supply airlift",
    "air_supply:airdrop": "Supply drop",
    "airborne_drop": "Airborne landing",
    "infrastructure_strike:port": "Port bombing",
    "infrastructure_strike:rail": "Rail bombing",
    "infrastructure_strike:yard": "Rail yard bombing",
    "infrastructure_strike:bridge": "Bridge bombing",
    "infrastructure_strike:river_craft": "River craft bombing",
    "infrastructure_strike:coastal_battery": "Coastal battery bombing",
    "infrastructure_strike:naval_facility": "Naval facility bombing",
    "infrastructure_strike:bai": "Battlefield air interdiction",
    "strategic_strike": "Daylight oil bombing",
    "reviewed_air_mission": "Other non-CAS air mission (table ruling)",
}


class MovementOrdersDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.form = QFormLayout(self)
        self.setWindowTitle("Pursuit Orders" if view.movement_window()[2] == PURSUIT else "Movement Orders")
        self.resize(670, 510)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.side, self.mission, self.kind = QComboBox(), QComboBox(), QComboBox()
        self.night_region = QComboBox()
        self.night_region.addItem("Daylight", None)
        for region in NIGHT_RANGES:
            self.night_region.addItem(f"Night • {region}", region)
        self.aircraft = QListWidget()
        self.aircraft.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.ruling = QLineEdit()
        self.ruling.setPlaceholderText("Record orders, operating conditions or the table ruling.")
        self.form.addRow(self.status)
        self.form.addRow("Side", self.side)
        self.form.addRow("Declared sortie", self.mission)
        self.form.addRow("Mission", self.kind)
        self.form.addRow("Flight conditions", self.night_region)
        self.form.addRow("Aircraft", self.aircraft)
        self.form.addRow("Evidence", self.ruling)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        self.form.addRow(self.feedback)
        self.buttons = {}
        for key, title, handler in (
            ("raid", "Declare an Airbase Attack…", self.declare_raid),
            ("declare", "Declare Sortie to Selected Map Hex", self.declare),
            ("seal", "Complete This Side's Declarations", lambda: self.order("seal")),
            ("defend", "Assign Interceptors and AA…", self.defend),
            ("ready", "Complete This Side's Defense Assignments", lambda: self.order("ready")),
            ("heads", "Call Heads and Toss", lambda: self.order("coin", call="heads")),
            ("tails", "Call Tails and Toss", lambda: self.order("coin", call="tails")),
            ("resolve", "Resolve Selected Airbase Attack", self.resolve),
            ("review", "Record Table Resolution", lambda: self.review(flew=True)),
            ("stand", "Record Grounded Sortie", lambda: self.review(flew=False)),
            ("spot", "Naval Spotting Attempt…", self.spot),
            ("naval_raid", "Declare Naval Attack…", self.declare_naval_raid),
            ("resolve_naval_raid", "Resolve Declared Naval Attack…", self.resolve_naval_raid),
            ("bomb", "Record Naval Unit Bombing…", self.bomb),
            ("finish", "Finish This Side / Hand Over", lambda: self.order("finish")),
        ):
            button = QPushButton(title)
            button.clicked.connect(lambda checked=False, run=handler: self.run(run))
            self.buttons[key] = button
            self.form.addRow(button)
        self.side.currentIndexChanged.connect(self.refresh_aircraft)
        self.kind.currentIndexChanged.connect(self.refresh_aircraft)
        self.mission.currentIndexChanged.connect(self.refresh_buttons)
        for key, label in KINDS.items():
            self.kind.addItem(label, key)
        self.refresh()

    def run(self, fn):
        try:
            fn()
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.feedback.clear()
        self.refresh()

    def refresh(self):
        state = self.state = orders(self.view)
        if state is None:
            self.reject()
            return
        side = self.side.currentData()
        self.side.blockSignals(True)
        self.side.clear()
        for item in state.sides:
            self.side.addItem(item.title(), item)
        default = state.next_sortie if state.air and (state.random or state.sealed) else state.current
        if side is None or side in state.finished:
            side = default or state.phasing
        self.side.setCurrentIndex(self.side.findData(side))
        self.side.blockSignals(False)
        pick = self.mission.currentData()
        self.mission.blockSignals(True)
        self.mission.clear()
        for row in state.pending():
            title = KINDS.get(row["kind"], "Airbase attack")
            target = self.view.mapped_hex_reference(tuple(row["target"]))
            defended = " · defense recorded" if row["mission"] in state.defenses else ""
            night = f" · Night • {region}" if (region := row.get("night_region")) else ""
            self.mission.addItem(f"{row['side'].title()} · {title} · {target}{night}{defended}", row["mission"])
        if pick:
            index = self.mission.findData(pick)
            if index >= 0:
                self.mission.setCurrentIndex(index)
        self.mission.blockSignals(False)
        labels = {RAIDS: "Airbase attacks", SPOTTING: "Pre-movement Naval Spotting",
                  NAVAL: "Naval segments", AIR: "Ground movement and non-CAS air missions", PURSUIT: "Pursuit naval segments"}
        lead = state.next_sortie if state.air else state.current
        phase_text = labels[state.phase]
        if state.current is None:
            phase_text += (" · both sides finished. Ground Pursuit is open." if state.phase == PURSUIT
                           else " · both sides finished. Close this dialog and advance.")
        elif lead:
            if state.phase == RAIDS and lead in state.sealed and all(other not in state.ready for other in state.sides if other != lead):
                defender = next(side for side in state.sides if side != lead)
                phase_text += f" · {defender.title()} assigns defenses to {lead.title()} raids."
            else:
                phase_text += f" · {lead.title()}{' moves ships' if state.naval else ' is active'}"
        else:
            phase_text += " · finalize both sides' orders and toss for air order."
        if state.naval and lead:
            phase_text += ". Pause sailing in any intermediate zone where the other side will act."
        if raid := state.pending_naval_raid():
            remaining = len(raid["forces"]) - len(state.naval_resolved)
            phase_text += f" · {remaining} unresolved attacking forces in {raid['zone']}."
        if state.coin:
            phase_text += f" · {state.coin['face'].title()}, {state.coin['winner'].title()} flew first."
        self.status.setText(phase_text)
        self.form.setRowVisible(self.mission, state.air)
        self.form.setRowVisible(self.kind, state.phase == AIR)
        self.form.setRowVisible(self.aircraft, state.phase in (AIR, *NAVAL_ORDER_WINDOWS))
        self.refresh_aircraft()

    def refresh_aircraft(self, *_):
        if not getattr(self, "state", None):
            return
        side, phase = self.side.currentData(), self.state.phase
        self.aircraft.clear()
        if phase in (AIR, *NAVAL_ORDER_WINDOWS):
            transfer = phase == AIR and self.kind.currentData() == "air_transfer"
            model = AirTransfer(self.view) if transfer else AirMission(self.view)
            if phase in NAVAL_ORDER_WINDOWS:
                from game.infrastructure_strike import InfrastructureStrike
                model = InfrastructureStrike(self.view, "port")
            for uid in self.view.units:
                if phase == AIR and side in self.state.sealed and uid not in self.state.additional_aircraft(side):
                    continue
                try:
                    unit, allegiance, _, _ = model.ready_aircraft(
                        uid, naval=phase in NAVAL_ORDER_WINDOWS, towed=transfer and towed_glider(self.view, uid, "air_transfer"))
                except ValueError:
                    continue
                if side == allegiance:
                    item = QListWidgetItem(unit["name"])
                    item.setData(Qt.ItemDataRole.UserRole, uid)
                    self.aircraft.addItem(item)
        self.refresh_buttons()

    def refresh_buttons(self, *_):
        state = self.state
        side = self.side.currentData()
        mid = self.mission.currentData()
        row = state.missions.get(mid, {})
        pending = state.current is not None
        air, raid = state.air, state.phase == RAIDS
        declaring = air and side not in state.sealed and (state.random or side == state.current)
        additional = (state.phase == AIR and side not in state.finished and bool(state.additional_aircraft(side))
                      and (state.random or side == state.current))
        self.form.setRowVisible(self.night_region, state.phase == AIR and (declaring or additional)
                                and ground_bombing_order(self.kind.currentData() or ""))
        defense = raid and side not in state.ready and any(other != side and other in state.sealed
                  and (state.random or state.current == other) for other in state.sides)
        due = air and row.get("side") == side == state.next_sortie and side in state.sealed
        due = due and (not raid or any(other in state.ready for other in state.sides if other != side))
        carrier_strike = False
        if state.naval and pending:
            model = NavalAirStrike(self.view)
            for uid, unit in self.view.units.items():
                if not unit.get("naval_air_home") or unit.get("air_base"):
                    continue
                try:
                    carrier_strike = model.aircraft(uid)[1] == side
                except ValueError:
                    continue
                if carrier_strike:
                    break
        visible = {"raid": raid and declaring, "declare": state.phase == AIR and (declaring or additional), "seal": declaring,
                   "defend": defense and row.get("side") not in (None, side), "ready": defense,
                   "heads": air and state.random and not state.coin and side == state.phasing,
                   "tails": air and state.random and not state.coin and side == state.phasing,
                   "resolve": raid and due, "stand": due,
                   "review": due or state.can_cooperate(side),
                   "spot": state.phase in (SPOTTING, *NAVAL_ORDER_WINDOWS) and pending,
                   "bomb": state.can_cooperate(side) or carrier_strike,
                   "naval_raid": state.can_cooperate(side) or carrier_strike,
                   "resolve_naval_raid": False,
                   "finish": pending and side not in state.finished and (state.random or side == state.current)}
        if state.pending_naval_raid():
            visible = dict.fromkeys(visible, False)
            visible["resolve_naval_raid"] = True
        for key, show in visible.items():
            self.form.setRowVisible(self.buttons[key], show)

    def order(self, op, **fields):
        return record_order(self.view, op, self.side.currentData(), **fields)

    def declare_raid(self):
        dialog = CloseAirSupportDialog(self.view, self, bombing=True)
        dialog.side.setCurrentIndex(dialog.side.findData(self.side.currentData()))
        dialog.side.setEnabled(False)
        dialog.exec()

    def selected_aircraft(self):
        return [item.data(Qt.ItemDataRole.UserRole) for item in self.aircraft.selectedItems()]

    def declare(self):
        target = self.view.selected_hex_key
        if target is None:
            raise ValueError("Select the destination or target on the map before opening Movement Orders.")
        kind = self.kind.currentData()
        region = self.night_region.currentData() if ground_bombing_order(kind or "") else None
        self.order("declare", kind=kind, aircraft=self.selected_aircraft(), target=list(target),
                   ruling=self.ruling.text(), **({"night_region": region} if region is not None else {}))

    def defend(self):
        row = self.state.missions[self.mission.currentData()]
        CloseAirSupportDialog(self.view, self, bombing=True, defend_order=row).exec()

    def resolve(self):
        row = self.state.missions[self.mission.currentData()]
        AirbaseStrike(self.view).record(tuple(row["target"]), row["side"], row["loads"],
                                       ruling=self.ruling.text() or row["ruling"])

    def review(self, *, flew):
        fields = {"ruling": self.ruling.text(), "flew": flew}
        if self.state.air:
            fields["mission"] = self.mission.currentData()
        else:
            fields["aircraft"] = self.selected_aircraft()
            if self.view.selected_hex_key is None:
                raise ValueError("Select the Naval Cooperation target on the map.")
            fields["target"] = list(self.view.selected_hex_key)
        self.order("review", **fields)

    def spot(self):
        NavalSpottingDialog(self.view, self, side=self.side.currentData()).exec()

    def bomb(self):
        NavalAirStrikeDialog(self.view, self.side.currentData(), self).exec()

    def declare_naval_raid(self):
        NavalRaidDialog(self.view, self.side.currentData(), self).exec()

    def resolve_naval_raid(self):
        raid = self.state.pending_naval_raid()
        if raid:
            NavalAirStrikeDialog(self.view, raid["side"], self, raid=raid).exec()


class NavalRaidDialog(QDialog):
    def __init__(self, view, side, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Declare Naval Attack")
        self.model, self.side = NavalAirStrike(view), side
        self.target, self.centre, self.ruling, self.status = QComboBox(), QLineEdit(), QLineEdit(), QLabel()
        self.status.setWordWrap(True)
        for gid, group in self.model.targets(side).items():
            if not group["port"]:
                self.target.addItem(f"{group['name']} · {group['zone']}", gid)
        roster = []
        for uid, unit in view.units.items():
            try:
                if self.model.aircraft(uid)[1] == side:
                    roster.append((uid, unit["name"]))
            except ValueError:
                continue
        self.forces = QTableWidget(len(roster), 5)
        self.forces.setHorizontalHeaderLabels(("Attack with", "Range band", "Attack method", "Join force led by", "Role"))
        self.roster = []
        self.formation_roles = {}
        for index, (uid, name) in enumerate(roster):
            select = QTableWidgetItem(name)
            select.setFlags((select.flags() | Qt.ItemFlag.ItemIsUserCheckable) & ~Qt.ItemFlag.ItemIsEditable)
            select.setCheckState(Qt.CheckState.Unchecked)
            band, method = QComboBox(), QComboBox()
            for value in ("normal", "extended", "long"):
                band.addItem(value.title(), value)
            for value in ("Bombing", "Torpedo bombing"):
                method.addItem(value, value)
            self.forces.setItem(index, 0, select)
            self.forces.setCellWidget(index, 1, band)
            self.forces.setCellWidget(index, 2, method)
            leader, role = QComboBox(), QComboBox()
            leader.addItem("Lead own force", None)
            for other, title in roster:
                if other != uid:
                    leader.addItem(title, other)
            role.addItem("Bomber", "bomber")
            role.addItem("Escort", "escort")
            self.forces.setCellWidget(index, 3, leader)
            self.forces.setCellWidget(index, 4, role)
            self.formation_roles[uid] = (leader, role)
            self.roster.append((uid, select, band, method))
        self.forces.resizeColumnsToContents()
        self.centre.setPlaceholderText("Printed reference, including map region")
        form = QFormLayout(self)
        form.addRow("Spotted task group", self.target)
        form.addRow("Printed sea-zone centre", self.centre)
        form.addRow(self.forces)
        form.addRow("Operating conditions", self.ruling)
        form.addRow(self.status)
        declare = QPushButton("Commit Forces and Roll for Location")
        declare.setEnabled(bool(roster and self.target.count()))
        declare.clicked.connect(self.record)
        form.addRow(declare)

    def record(self):
        try:
            centre = AirSupply(self.model.view).resolve_drop_reference(self.centre.text())
            forces = {}
            for uid, select, band, method in self.roster:
                if select.checkState() != Qt.CheckState.Checked:
                    continue
                leader, role = self.formation_roles[uid]
                forces[uid] = {"band": band.currentData(), "method": method.currentData(),
                               "leader": leader.currentData(), "role": role.currentData()}
            self.model.declare(self.side, self.target.currentData(), forces, centre=centre, ruling=self.ruling.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()


class NavalSpottingDialog(QDialog):
    def __init__(self, view, parent=None, *, side=None):
        super().__init__(parent)
        self.view = view
        self.setWindowTitle("Land-Based Naval Spotting")
        self.aircraft, self.group, self.defense = QComboBox(), QComboBox(), QComboBox()
        self.distances, self.center, self.ruling = QLineEdit(), QLineEdit(), QLineEdit()
        self.distances.setPlaceholderText("Enter reviewed centers as ZONE=distance, ZONE=distance")
        self.center.setPlaceholderText("Leave blank for Naval Area Spotting")
        self.cleared = QCheckBox("Reviewed Air Cover / CAP allows this patrol to spot")
        self.cleared.setChecked(True)
        self.status = QLabel()
        self.status.setWordWrap(True)
        state = orders(view)
        if state.phase != PURSUIT:
            side = state.current if state.phase == SPOTTING else next(item for item in state.sides if item != state.current)
        for uid, row in naval_air_assignments(view).items():
            if uid in view.units and row["side"] == side and row["role"] == "area_spotting":
                self.aircraft.addItem(f"{view.units[uid]['name']} · {row['range_band']}", uid)
        groups = NavalTaskGroups(view)
        for uid, row in groups.states().items():
            if row["members"] and groups.group_side(uid) not in (None, side):
                self.group.addItem(f"{row['name']} · {row['zone'] or view.mapped_hex_reference(tuple(row['site']))}", uid)
        for label, value in (("No qualifying enemy air cover", 0), ("Qualifying enemy air cover", -1),
                             ("Qualifying enemy air cover with radar", -2)):
            self.defense.addItem(label, value)
        form = QFormLayout(self)
        form.addRow("Committed aircraft", self.aircraft)
        form.addRow("Enemy task group or port", self.group)
        form.addRow("Distance from base to printed centers", self.distances)
        form.addRow("Optional patrol center", self.center)
        form.addRow(self.cleared)
        form.addRow("Naval Area Spotting defense", self.defense)
        form.addRow("Range, zone and defense evidence", self.ruling)
        patrol = QPushButton("Establish Patrol")
        patrol.setVisible(state.phase == SPOTTING)
        patrol.clicked.connect(lambda: self.record(establish=True))
        form.addRow(patrol)
        button = QPushButton("Record Spotting Attempt")
        button.clicked.connect(lambda: self.record())
        form.addRow(button)
        form.addRow(self.status)

    def record(self, *, establish=False):
        try:
            distances = {}
            for pair in filter(None, self.distances.text().split(",")):
                zone, value = pair.split("=")
                distances[zone.strip().upper()] = int(value)
            if establish:
                establish_patrol(self.view, self.aircraft.currentData(), self.center.text().strip().upper(),
                                 distances, ruling=self.ruling.text())
                self.status.setText("Patrol established for this Player Turn.")
                return
            row = record_spotting(self.view, self.aircraft.currentData(), self.group.currentData(), distances,
                                  ruling=self.ruling.text(), defense=self.defense.currentData(),
                                  patrol_center=self.center.text().strip().upper() or None,
                                  cleared=self.cleared.isChecked())
        except ValueError as error:
            self.status.setText(str(error))
            return
        result = row["result"] or "stopped by Air Cover"
        self.status.setText(f"{result} · {'Spotted' if row['spotted'] else 'No contact'}")


class NavalAirStrikeDialog(QDialog):
    def __init__(self, view, side, parent=None, *, raid=None):
        super().__init__(parent)
        self.setWindowTitle("Record Naval Unit Bombing")
        self.view, self.side = view, side
        self.model = NavalAirStrike(view)
        self.raid = raid
        self.tactics = None
        phase = orders(view)
        self.used_cap = phase.naval_cap_used if raid else set()
        self.plane, self.target, self.band, self.method, self.disposition = (QComboBox() for _ in range(5))
        self.distance, self.locate, self.friendly = QSpinBox(), QSpinBox(), QComboBox()
        self.centre = QLineEdit()
        self.centre.setPlaceholderText("Printed reference, including map region")
        self.calculated = QCheckBox("Calculate attack and resolve selected defenses")
        self.bomb_target, self.intercept, self.sea = QComboBox(), QComboBox(), QComboBox()
        self.cap = QListWidget()
        self.cap.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.cap.setMaximumHeight(100)
        self.cap.setToolTip("Select aircraft to intercept. Check a selected fighter's box to assign it to Air Superiority.")
        self.return_fire = QCheckBox("Mission aircraft may return fire")
        self.review_tactics = QPushButton("Review Formation Tactics…")
        self.review_tactics.clicked.connect(self.configure_tactics)
        for condition in ("Calm", "Rough", "Stormy"):
            self.sea.addItem(condition, condition)
        self.aa, self.aa_drm, self.fighter_drm, self.attack_drm, self.critical_drm = (QSpinBox() for _ in range(5))
        self.aa.setRange(0, 99)
        self.calculate_aa = QCheckBox("Calculate ship AA and record ammunition")
        self.ice_supply = QComboBox()
        self.ice_supply.addItem("Review replenishment if an icebreaker is ready", None)
        self.ice_supply.addItem("All target ships fully replenished", True)
        self.ice_supply.addItem("Target ships are not fully replenished", False)
        self.ice_supply.setEnabled(False)
        self.determined = QCheckBox("Determined naval bombing attack")
        self.determined.setEnabled(False)
        self.calculate_aa.toggled.connect(self.determined.setEnabled)
        self.calculate_aa.toggled.connect(self.ice_supply.setEnabled)
        self.calculate_aa.toggled.connect(lambda enabled: self.aa.setEnabled(not enabled))
        for control in (self.aa_drm, self.fighter_drm, self.attack_drm, self.critical_drm):
            control.setRange(-20, 20)
        self.fraction = QCheckBox("Review any fractional factors as one additional attempt")
        self.distance.setRange(0, 999)
        self.locate.setRange(0, 10)
        self.locate.setSpecialValueText("Roll for calculated strike")
        self.ruling, self.status = QLineEdit(), QLabel()
        self.status.setWordWrap(True)
        self.ice_drms = QLabel()
        self.night_review = QLabel("Polar-night attack. Use night-capable aircraft and enter the reviewed chart result.")
        self.night_review.setWordWrap(True)
        self.attack_factors, self.attempts, self.successes, self.supply_total = QLineEdit(), QSpinBox(), QSpinBox(), QLabel()
        self.attempts.setRange(0, 999)
        self.successes.setRange(0, 999)
        self.ready_groups = ({raid["target"]: NavalTaskGroups(view).states()[raid["target"]]} if raid
                             else self.model.targets(side))
        for key, row in self.ready_groups.items():
            label = view.mapped_hex_reference(tuple(row["site"])) if row["port"] else row["zone"]
            self.target.addItem(f"{row['name']} · {label}", key)
        for uid, unit in view.units.items():
            if raid:
                if uid in raid["forces"] and uid not in phase.naval_resolved:
                    force = raid["forces"][uid]
                    label = f"{unit['name']} · Location {force['locate']['value']}"
                    if wingmen := force.get("wingmen"):
                        label += f" · {len(wingmen) + 1} aircraft"
                    self.plane.addItem(label, uid)
                continue
            try:
                if self.model.aircraft(uid)[1] == side:
                    self.plane.addItem(unit["name"], uid)
            except ValueError:
                continue
        for item in ("normal", "extended", "long"):
            self.band.addItem(item.title(), item)
        for item in ("Bombing", "Torpedo bombing"):
            self.method.addItem(item, item)
        for label, value in (("Survived", "ready"), ("Reduced by one squadron", "reduce"), ("Eliminated", "eliminate")):
            self.disposition.addItem(label, value)
        form = QFormLayout(self)
        for label, widget in (("Aircraft", self.plane), ("Spotted task group", self.target), ("Range band", self.band),
                              ("Reviewed distance to port or sea-zone center", self.distance),
                              ("Printed sea-zone centre", self.centre), ("Target location D10", self.locate),
                              ("Friendly contact on a 1", self.friendly), ("Attack method", self.method), ("Aircraft after defenses", self.disposition)):
            form.addRow(label, widget)
        for label, widget in (("Reviewed factors before supply and friendly contact", self.attack_factors),
                              ("Effective attack factors", self.supply_total), ("Chart attempts", self.attempts),
                              ("Successful strikes before critical damage", self.successes)):
            form.addRow(label, widget)
        self.damage = QListWidget()
        self.damage.setMaximumHeight(135)
        form.addRow("Adjudicated hits", self.damage)
        form.addRow(self.calculated)
        form.addRow(self.night_review)
        for label, control in (("Ship receiving the bombing", self.bomb_target), ("Eligible defending fighter", self.intercept),
                               ("Carrier patrols in the target sea zone", self.cap),
                               ("Reviewed naval AA", self.aa), ("AA DRM", self.aa_drm),
                               ("Interception DRM", self.fighter_drm), ("Sea state if unrecorded", self.sea),
                               ("Other bombing DRM", self.attack_drm), ("Critical hit DRM", self.critical_drm)):
            form.addRow(label, control)
        form.addRow(self.fraction)
        form.addRow(self.return_fire)
        form.addRow(self.review_tactics)
        form.addRow(self.calculate_aa)
        form.addRow(self.determined)
        form.addRow("Sea ice modifiers", self.ice_drms)
        form.addRow("Iced port replenishment", self.ice_supply)
        form.addRow("Air defense, hit and critical result evidence", self.ruling)
        form.addRow(self.status)
        save = QPushButton("Apply Reviewed Strike")
        save.clicked.connect(self.record)
        form.addRow(save)
        self.target.currentIndexChanged.connect(self.refresh_damage)
        self.target.currentIndexChanged.connect(lambda _: self.ice_supply.setCurrentIndex(0))
        self.locate.valueChanged.connect(self.refresh_damage)
        self.friendly.currentIndexChanged.connect(self.refresh_damage)
        self.plane.currentIndexChanged.connect(self.refresh_supply)
        self.plane.currentIndexChanged.connect(self.refresh_damage)
        self.method.currentIndexChanged.connect(self.refresh_damage)
        self.calculated.toggled.connect(self.refresh_damage)
        self.cap.itemSelectionChanged.connect(self.refresh_cap_selection)
        self.centre.editingFinished.connect(self.refresh_damage)
        self.target.currentIndexChanged.connect(self.refresh_supply)
        self.locate.valueChanged.connect(self.refresh_supply)
        self.attack_factors.textChanged.connect(self.refresh_supply)
        if raid:
            self.centre.setText(view.mapped_hex_reference(tuple(raid["station"])))
            self.ruling.setText(raid["ruling"])
            self.calculated.setChecked(True)
            for control in (self.target, self.centre, self.locate, self.calculated, self.band, self.method):
                control.setEnabled(False)
            self.plane.currentIndexChanged.connect(self.apply_declared_force)
            self.apply_declared_force()
        self.refresh_supply()
        self.refresh_damage()

    def apply_declared_force(self):
        self.tactics = None
        if force := self.raid["forces"].get(self.plane.currentData()):
            self.band.setCurrentIndex(self.band.findData(force["band"]))
            self.method.setCurrentIndex(self.method.findData(force["method"]))
            self.locate.setValue(force["locate"]["value"])
            self.refresh_damage()

    def refresh_supply(self, *_):
        unit = self.view.units.get(self.plane.currentData(), {})
        grade = self.view.ground_supply_status(unit) if unit else None
        limited = grade in ("E1", "U1") and not self.uses_calculation()
        for widget in (self.attack_factors, self.attempts, self.successes, self.supply_total):
            self.layout().setRowVisible(widget, limited)
        if not limited:
            return
        target = self.ready_groups.get(self.target.currentData(), {})
        try:
            value = naval_attack_factors(self.attack_factors.text(), grade,
                                         friendly_contact=not target.get("port") and self.locate.value() == 1)
            self.supply_total.setText(f"{format_fraction(value)} · {grade}")
        except ValueError:
            self.supply_total.setText(f"{grade} halves the reviewed factors")

    def uses_calculation(self):
        unit = self.view.units.get(self.plane.currentData(), {})
        target = self.ready_groups.get(self.target.currentData(), {})
        return bool(unit and target) and not self.model.polar_port(target) and self.calculated.isChecked()

    def refresh_damage(self, *_):
        self.damage.clear()
        self.hit_fields = {}
        self.layout().setRowVisible(self.ice_drms, False)
        self.layout().setRowVisible(self.ice_supply, False)
        target = self.ready_groups.get(self.target.currentData())
        die = self.locate.value()
        selected = self.friendly.currentData()
        self.friendly.blockSignals(True)
        self.friendly.clear()
        self.friendly.addItem("Adjudicate if multiple friendly groups are present", None)
        self.friendly.blockSignals(False)
        at_sea = bool(target and not target["port"])
        deck = bool(self.view.units.get(self.plane.currentData(), {}).get("naval_air_home")
                    and not self.view.units.get(self.plane.currentData(), {}).get("air_base"))
        calculated = self.uses_calculation()
        polar_port = self.model.polar_port(target)
        self.layout().setRowVisible(self.distance, not (deck or calculated or polar_port))
        self.layout().setRowVisible(self.centre, (deck or calculated) and at_sea)
        self.layout().setRowVisible(self.calculated, bool(target) and not polar_port)
        self.layout().setRowVisible(self.night_review, polar_port)
        prior_cap = {item.data(Qt.ItemDataRole.UserRole): item.checkState() for item in self.cap.selectedItems()}
        self.cap.blockSignals(True)
        self.cap.clear()
        if calculated and at_sea and (die == 0 or die >= 6):
            enemy = "allied" if self.side == "axis" else "axis"
            for uid, patrol in CarrierAir(self.view).patrols(enemy, target["zone"]).items():
                if uid in self.used_cap:
                    continue
                item = QListWidgetItem(f"{self.view.units[uid]['name']} · {self.view.units[patrol['ship']]['name']}")
                item.setData(Qt.ItemDataRole.UserRole, uid)
                item.setCheckState(prior_cap.get(uid, Qt.CheckState.Unchecked))
                self.cap.addItem(item)
                item.setSelected(uid in prior_cap)
        self.cap.blockSignals(False)
        self.layout().setRowVisible(self.cap, bool(self.cap.count()))
        self.layout().setRowVisible(self.return_fire, bool(self.cap.count()))
        force = self.raid["forces"].get(self.plane.currentData(), {}) if self.raid else {}
        self.layout().setRowVisible(self.review_tactics, calculated and bool(force.get("wingmen") or self.cap.count()))
        self.refresh_cap_selection()
        for control in (self.bomb_target, self.intercept, self.aa, self.aa_drm, self.fighter_drm, self.sea,
                        self.attack_drm, self.critical_drm, self.fraction, self.calculate_aa, self.determined):
            self.layout().setRowVisible(control, calculated)
        self.layout().setRowVisible(self.damage, not calculated)
        self.layout().setRowVisible(self.disposition, not calculated)
        self.refresh_supply()
        prior_ship, prior_fighter = self.bomb_target.currentData(), self.intercept.currentData()
        self.bomb_target.clear()
        self.intercept.clear()
        self.intercept.addItem("No fighter committed", None)
        original = target
        self.layout().setRowVisible(self.friendly, at_sea and die == 1)
        self.layout().setRowVisible(self.locate, at_sea)
        if not target:
            self.status.setText("No eligible spotted enemy group.")
            return
        if at_sea and die < 6 and not (calculated and die == 0):
            task_groups = NavalTaskGroups(self.view)
            friendly = {gid: row for gid, row in task_groups.states().items() if row["members"] and not row["port"]
                        and row["zone"] == target["zone"] and task_groups.group_side(gid) == self.side}
            if die == 1:
                self.friendly.blockSignals(True)
                for gid, row in friendly.items():
                    self.friendly.addItem(row["name"], gid)
                if len(friendly) == 1:
                    selected = next(iter(friendly))
                self.friendly.setCurrentIndex(max(0, self.friendly.findData(selected)))
                self.friendly.blockSignals(False)
            target = friendly.get(selected) if die == 1 else None
            self.status.setText("Friendly contact. Apply the reviewed half-strength result." if target else
                                "No contact, or multiple friendly groups require adjudication.")
        else:
            self.status.setText("Enter the confirmed hit totals after defenses and critical results.")
        if calculated and target:
            self.status.setText("The selected interception, AA, bombing and critical rolls are recorded with the sortie.")
            for uid in target["members"]:
                self.bomb_target.addItem(self.view.units[uid]["name"], uid)
            self.bomb_target.setCurrentIndex(max(0, self.bomb_target.findData(prior_ship)))
            station = None
            if not at_sea:
                station = tuple(original["site"])
            elif self.centre.text().strip():
                try:
                    station = AirSupply(self.view).resolve_drop_reference(self.centre.text())
                except ValueError:
                    pass
            if station and die != 1 and not force.get("wingmen"):
                enemy = "allied" if self.side == "axis" else "axis"
                for uid, name, _, _, _ in AirDefense(self.view, station).interceptors(
                        enemy, include_ids=True, require_target_control=False):
                    self.intercept.addItem(name, uid)
                self.intercept.setCurrentIndex(max(0, self.intercept.findData(prior_fighter)))
        if target and (ice := self.model.ice_modifiers(target)):
            self.ice_drms.setText(f"Air attack {ice['attack']:+d} where applicable · Naval AA {ice['naval_aa']:+d}")
            self.layout().setRowVisible(self.ice_drms, True)
            self.layout().setRowVisible(self.ice_supply, calculated and target["port"])
        for uid in (target or {}).get("members", []):
            item = QListWidgetItem()
            box = QSpinBox()
            box.setRange(0, 99)
            box.setPrefix(f"{self.view.units[uid]['name']} · ")
            item.setSizeHint(box.sizeHint())
            self.damage.addItem(item)
            self.damage.setItemWidget(item, box)
            self.hit_fields[uid] = box

    def refresh_cap_selection(self):
        self.intercept.setEnabled(not self.cap.selectedItems())

    def patrol_selection(self):
        return {item.data(Qt.ItemDataRole.UserRole): item.checkState() for item in self.cap.selectedItems()}

    def configure_tactics(self):
        from game.air_engagement_dialog import AirEngagementDialog

        uid = self.plane.currentData()
        if not uid:
            return
        force = self.raid["forces"][uid] if self.raid else {}
        wingmen = force.get("wingmen", {})
        patrols = self.patrol_selection()
        try:
            station = (tuple(self.raid["station"]) if self.raid
                       else AirSupply(self.view).resolve_drop_reference(self.centre.text()))
        except ValueError as error:
            self.status.setText(str(error))
            return
        fighters = {"patrols": patrols, "escorts": [aid for aid, order in wingmen.items() if order.get("role") == "escort"],
                    "superiority": [aid for aid, flag in patrols.items() if flag == Qt.CheckState.Checked]}
        bombers = [uid, *(aid for aid in wingmen if aid not in fighters["escorts"])]
        dialog = AirEngagementDialog(self.model, station, self.side, bombers, self, naval=fighters)
        if dialog.exec():
            self.tactics = (patrols, dialog.result_plan)
            self.status.setText("Formation tactics recorded for this force.")

    def record(self):
        try:
            target = self.ready_groups.get(self.target.currentData())
            if target and not target["port"] and not self.locate.value() and not self.uses_calculation():
                raise ValueError("Enter the target location die from the reviewed strike.")
            centre = (AirSupply(self.view).resolve_drop_reference(self.centre.text())
                      if self.layout().isRowVisible(self.centre) else None)
            uid = self.plane.currentData()
            calculation = None
            if self.uses_calculation():
                patrols = [item.data(Qt.ItemDataRole.UserRole) for item in self.cap.selectedItems()]
                fighter = self.intercept.currentData() if not patrols else None
                calculation = {"target_ship": self.bomb_target.currentData(), "sea": self.sea.currentData(),
                               "attack_drm": self.attack_drm.value(), "critical_drm": self.critical_drm.value(),
                               "fraction_attempt": self.fraction.isChecked(),
                               "defense": {"aa": self.aa.value(), "aa_drm": self.aa_drm.value(),
                                           "intercept_drm": self.fighter_drm.value(),
                                           "interceptions": {uid: fighter} if fighter else {}}}
                if patrols:
                    superiority = [item.data(Qt.ItemDataRole.UserRole) for item in self.cap.selectedItems()
                                   if item.checkState() == Qt.CheckState.Checked]
                    calculation["defense"].update(cap=patrols, cap_superiority=superiority, return_fire=self.return_fire.isChecked())
                if self.tactics:
                    selected, plan = self.tactics
                    if selected != self.patrol_selection():
                        raise ValueError("Review formation tactics again after changing the selected patrols.")
                    calculation["tactics"] = plan
                if self.calculate_aa.isChecked():
                    calculation["defense"].update(calculate_aa=True, determined=self.determined.isChecked(),
                                                  ice_full_supply=self.ice_supply.currentData())
            self.model.record(self.plane.currentData(), self.target.currentData(), distance=self.distance.value(),
                              band=self.band.currentData(), method=self.method.currentData(),
                              locate_face=self.locate.value() % 10 if self.locate.value() else None,
                              hits={} if calculation else {ship: box.value() for ship, box in self.hit_fields.items() if box.value()},
                              disposition="ready" if calculation else self.disposition.currentData(), ruling=self.ruling.text(),
                              friendly_group=self.friendly.currentData(),
                              attack_factors=self.attack_factors.text() or None if self.layout().isRowVisible(self.attack_factors) else None,
                              attempts=self.attempts.value(), successes=self.successes.value(), centre=centre, bombing=calculation,
                              naval_raid=self.raid["mission"] if self.raid else None)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()
