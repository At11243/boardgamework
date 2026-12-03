"""Chronological campaign actions with a persistent detail view."""
from datetime import datetime, timezone

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QSplitter,
    QVBoxLayout, QWidget,
)

from game.action_history import field_fortifications, ownership_changes
from rules.field_fortifications import FIELD_EVENT
from rules.air_replacements import SOVIET_AIR_PRODUCTION
from rules.rail_capacity import CAPACITY_EVENT, SOVIET_FACTORY_CAPTURE, network_label
from rules.national_politics import SWEDISH_RAIL_CONCESSION
from rules.soviet_campaign import SOVIET_CAMPAIGN_REVIEW
from rules.ground_reconnaissance import GROUND_RECCE
from rules.soviet_guards import GUARDS_CONVERSION, GUARDS_FORMATION, GUARDS_FORMATIONS, GUARDS_JANUARY
from rules.partisans import PARTISAN_ACTION, PARTISAN_ALLOCATION
from rules.national_surrender import NATIONAL_SURRENDER
from rules.strategic_strike import STRATEGIC_STRIKE
from rules.romanian_defection import ROMANIAN_DEFECTION
from rules.ground_intelligence import GROUND_NIM, GROUND_NIM_CONTACT
from rules.barbarossa_victory import VICTORY_EVENT
from rules.stack_reveals import STACK_REVEAL
from rules.soviet_special_units import SOVIET_SKI_CONVERSION, SOVIET_SPECIAL_ACTION
from rules.soviet_recovery import SOVIET_MANPOWER, SOVIET_RECOVERY, WEATHER_STAGES
from rules.soviet_fuel import BAKU_AIR_REVIEW, BAKU_LOSS
from rules.soviet_politics import OPENING_AIR_REVIEW, SOVIET_POCKET_SURRENDER
from rules.soviet_factory_reconstruction import FACTORY_RECONSTRUCTION
from rules.soviet_naval_maintenance import SOVIET_NAVAL_MAINTENANCE
from rules.water_transport import WATER_SERVICE, WATER_DAMAGE, WATER_MOVE, WATER_CARGO, WATER_KINDS
from rules.replacements import BRANCHES, CARRIED_REDUCED, FACTORY_SRP_PRODUCTION, combat_credit, donation_amounts, rebuild_cost
from rules.foundations import to_fraction
from rules.turn_sequence import current_substep, turn_label


ACTION_LABELS = {
    "place": "Placement", "flip": "Counter face", "move": "Movement", "ground_supply": "Ground supply",
    "supply_batch": "Supply review", "supply_logistics": "Supply spending", "supply_collapse": "Supply collapse",
    "soviet_attack_on_finland": "National ruling",
    "swedish_transit": "Swedish transit", "swedish_dominance": "Swedish dominance",
    "national_operation": "National operations review",
    "soviet_rail_capture": "Captured Soviet rail capacity", "norway_ssf_loss": "Norway SSF loss",
    "oranienbaum_supply": "Oranienbaum barge supply", "road_of_life_review": "Road of Life",
    "soviet_rail_transfer": "Soviet strategic rail", "soviet_factory_evacuation": "Soviet factory evacuation",
    "soviet_factory_commission": "Soviet factory commissioning",
    FACTORY_SRP_PRODUCTION: "Soviet factory production",
    SOVIET_FACTORY_CAPTURE: "Soviet factory capture",
    "order_227": "Soviet Order No. 227", "stavka_withdrawal": "STAVKA withdrawal",
    "order_270": "Soviet Order No. 270",
    OPENING_AIR_REVIEW: "Soviet opening air review",
    FACTORY_RECONSTRUCTION: "Soviet factory reconstruction",
    "combat_stavka": "Order No. 270 combat losses",
    SOVIET_NAVAL_MAINTENANCE: "Soviet naval maintenance",
    SOVIET_POCKET_SURRENDER: "Soviet pocket surrender",
    SOVIET_CAMPAIGN_REVIEW: "Soviet campaign review",
    GUARDS_CONVERSION: "Soviet Guards conversion",
    GUARDS_FORMATION: "Soviet Guards formation",
    PARTISAN_ACTION: "Soviet partisan operation",
    PARTISAN_ALLOCATION: "Partisan raid loss allocation",
    NATIONAL_SURRENDER: "Government and national surrender",
    STRATEGIC_STRIKE: "Strategic bombing and oil repairs",
    ROMANIAN_DEFECTION: "Romanian instability and defection",
    GROUND_NIM: "Ground NIM search",
    GROUND_NIM_CONTACT: "Ground NIM contact",
    VICTORY_EVENT: "Barbarossa victory review",
    STACK_REVEAL: "Ground stacking marker",
    SOVIET_SPECIAL_ACTION: "Soviet special action",
    SOVIET_SKI_CONVERSION: "Soviet ski and light infantry conversion",
    GROUND_RECCE: "Ground reconnaissance combat",
    SOVIET_RECOVERY: "Soviet recovery review",
    SOVIET_MANPOWER: "Soviet Infantry SRP credit",
    BAKU_LOSS: "Baku fuel restriction", BAKU_AIR_REVIEW: "Soviet aircraft fuel review",
    SWEDISH_RAIL_CONCESSION: "Swedish one-turn rail",
    "axis_rail_boundary": "Inter-Polish boundary",
    "combat_declaration": "Attack declaration", "combat_completion": "Combat outcome", "combat_losses": "Combat losses",
    "combat_retreat": "Combat retreat", "combat_advance": "Advance after combat", "attack_result": "Combat record",
    "hex_ownership": "Hex ownership", "dice_roll": "Dice roll", "weather_roll": "Weather", "turn_advance": "Turn sequence",
    "ownership_ruling": "Ownership review",
    "sea_ice_review": "Sea Ice review",
    "air_readiness": "Air readiness",
    "air_transfer": "Air transfer",
    "air_transport": "Airlift",
    "air_supply": "Air supplies",
    "airbase_operation": "Airbase operation",
    "naval_task_group": "Naval task group",
    "sea_route_review": "Sea-zone route",
    "naval_spotting": "Naval spotting",
    "naval_transit": "Naval transit combat",
    "naval_port_service": "Naval port work",
    "naval_refuel": "Port refueling",
    "naval_reorganize": "Naval task-group reorganization",
    "naval_ras": "Oiler operations",
    "close_air_support": "Close air support",
    "airbase_strike": "Airbase attack",
    "naval_cargo": "Convoy cargo",
    "amphibious_evacuation": "Amphibious evacuation",
    "convoy_engagement": "Convoy scattering",
    "airborne_plan": "Airborne plan",
    "airborne_drop": "Airborne landing",
    "airborne_assault_result": "Occupied-hex airborne assault",
    "airborne_surprise": "Airborne tactical surprise",
    "ground_surprise": "Ground tactical surprise",
    "sea_ice_survival": "Sea-ice survival",
    "sea_ice_thaw": "Sea-ice thaw losses",
    "naval_gunfire": "Combat gunnery support",
    "coastal_fire": "Coastal defence fire",
    "infrastructure_strike": "Operational bombing",
    "yard_repair": "Rail marshalling-yard repair",
    "port_repair": "Port repair",
    "air_arp_post": "Aircraft loss credit",
    "air_arp_receipt": "Air replacement receipt",
    SOVIET_AIR_PRODUCTION: "Soviet aircraft production",
    "air_arp_schedule": "Scheduled air replacement receipt",
    "air_wing_allowance": "Air Wing Allowance",
    "air_rebuild": "Aircraft rebuild",
    "infantry_air_stock": "Infantry SRP airbase stock",
    "air_aa_review": "Air defense AA",
    "air_atac_review": "Air-to-air combat",
    "initiative_check": "Initiative", "opening_ur": "Opening fortified region",
    "reaction_overrun": "Cleared overrun",
    "combat_decisive": "Decisive combat result",
    "ground_overrun": "Ground overrun",
    "replacement_post": "Combat SRP review",
    "replacement_rebuild": "Ground rebuild",
    "replacement_donation": "Ground SRP donation",
    "stack_move": "Stack movement",
    "motor_breakdown": "Motor breakdown",
    "motor_restore": "Restored motorisation",
    "rail_work": "Railway work",
    "rail_move": "Rail movement",
    FIELD_EVENT: "Field fortification",
    CAPACITY_EVENT: "Rail capacity ruling",
    WATER_SERVICE: "Ferry service ruling",
    WATER_DAMAGE: "Ferry damage or repair",
    WATER_MOVE: "Ferry movement",
    WATER_CARGO: "Ferry cargo",
}


class HistoryPanel(QWidget):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.setObjectName("history-panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.last_applied_id = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(7)
        self.summary = QLabel()
        self.summary.setObjectName("history-metadata")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        buttons = QHBoxLayout()
        self.undo_button = QPushButton("Undo")
        self.redo_button = QPushButton("Redo")
        self.undo_button.setAccessibleName("Undo last applied action")
        self.redo_button.setAccessibleName("Redo next undone action")
        buttons.addWidget(self.undo_button)
        buttons.addWidget(self.redo_button)
        layout.addLayout(buttons)
        panes = QSplitter(Qt.Orientation.Vertical)
        panes.setChildrenCollapsible(False)
        layout.addWidget(panes, 1)
        self.results = QListWidget()
        self.results.setObjectName("history-list")
        self.results.setAccessibleName("Campaign actions, oldest first")
        self.results.setWordWrap(True)
        self.results.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.results.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results.setMinimumHeight(72)
        panes.addWidget(self.results)
        detail_panel = QWidget()
        detail_layout = QVBoxLayout(detail_panel)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        self.detail_title = QLabel("Action details")
        self.detail_title.setObjectName("history-detail-heading")
        self.detail_title.setWordWrap(True)
        detail_layout.addWidget(self.detail_title)
        self.details = QPlainTextEdit()
        self.details.setObjectName("history-details")
        self.details.setAccessibleName("Selected action details")
        self.details.setPlaceholderText("Select an action to see its details.")
        self.details.setReadOnly(True)
        self.details.setTabChangesFocus(True)
        self.details.setMinimumHeight(65)
        detail_layout.addWidget(self.details)
        panes.addWidget(detail_panel)
        panes.setStretchFactor(0, 3)
        panes.setStretchFactor(1, 2)
        self.setTabOrder(self.undo_button, self.redo_button)
        self.setTabOrder(self.redo_button, self.results)
        self.setTabOrder(self.results, self.details)
        self.undo_button.clicked.connect(view.undo_counter_action)
        self.redo_button.clicked.connect(view.redo_counter_action)
        self.results.currentItemChanged.connect(self.refresh_details)
        view.history_changed.connect(self.refresh)
        view.stack_changed.connect(self.refresh_controls)
        self.refresh()

    def refresh_controls(self):
        history = self.view.action_history
        cursor, entries = history["cursor"], history["entries"]
        self.undo_button.setEnabled(self.view.can_undo_counter_action())
        self.redo_button.setEnabled(self.view.can_redo_counter_action())
        self.undo_button.setToolTip(entries[cursor - 1]["description"] if cursor else "No applied actions to undo.")
        self.redo_button.setToolTip(entries[cursor]["description"] if cursor < len(entries) else "No undone actions to redo.")

    def refresh(self):
        history = self.view.action_history
        cursor, entries = history["cursor"], history["entries"]
        selected = self.results.currentItem()
        selected_id = selected.data(Qt.ItemDataRole.UserRole) if selected else None
        follow_latest = selected_id is None or selected_id == self.last_applied_id
        self.last_applied_id = entries[cursor - 1]["action_id"] if cursor else None
        keep_row = None
        self.results.blockSignals(True)
        self.results.clear()
        for index, entry in enumerate(entries):
            state = "Applied" if index < cursor else "Undone"
            kind = ACTION_LABELS.get(entry["kind"], entry["kind"].replace("_", " ").capitalize())
            item = QListWidgetItem(f"{kind} · {state}\n{entry['description']}")
            item.setData(Qt.ItemDataRole.UserRole, entry["action_id"])
            item.setData(Qt.ItemDataRole.UserRole + 1, kind)
            if index >= cursor:
                item.setForeground(QColor("#a6afb7"))
            if entry["action_id"] == selected_id:
                keep_row = index
            self.results.addItem(item)
        if entries:
            row = max(0, cursor - 1) if follow_latest or keep_row is None else keep_row
            self.results.setCurrentRow(row)
            self.results.scrollToItem(self.results.currentItem())
        self.results.blockSignals(False)
        self.summary.setText(f"{cursor} applied · {len(entries) - cursor} available to redo" if entries
                             else "No actions recorded yet.")
        self.refresh_details()
        self.refresh_controls()

    def refresh_details(self, *_):
        row = self.results.currentRow()
        history = self.view.action_history
        if not 0 <= row < len(history["entries"]):
            self.detail_title.setText("Action details")
            self.details.clear()
            return
        entry = history["entries"][row]
        kind = self.results.currentItem().data(Qt.ItemDataRole.UserRole + 1)
        state = "Applied" if row < history["cursor"] else "Undone"
        self.detail_title.setText(f"{kind} · {state}")
        lines = []
        if entry["kind"] == "move" and (spending := entry["after"].get("ground_movement")):
            lines.append(f"{spending['mode']} · {spending['spent']} MP spent in this movement window")
            if target := spending.get("reaction_target"):
                start = self.view.mapped_hex_reference(tuple(spending["reaction_origin"]))
                ref = self.view.mapped_hex_reference(tuple(target))
                lines.append(f"Reaction toward {ref} from original start {start} · Player confirmed un-isolated")
            if route := entry.get("movement_route"):
                refs = [self.view.mapped_hex_reference(tuple(key)) for key in route["path"]]
                for start, end, step in zip(refs, refs[1:], route["steps"]):
                    detail = f"{start} → {end} · {step['spent']} MP"
                    if step["spent"] != step["terrain_cost"]:
                        detail += f" (full step cost {step['terrain_cost']} MP)"
                    if step["estimated"]:
                        detail += " · estimated"
                    lines.append(detail)
            else:
                lines.append("Step-by-step route unavailable for this move.")
        payload = entry.get("payload")
        if isinstance(payload, dict) and (chart := payload.get("chart")):
            ruling = " · player-selected column" if chart["manual_column"] else ""
            lines.append(f"CRT {chart['column']} · die face {chart['die_face']} · "
                         f"DRM {chart['modifier']:+d} · row {chart['row']} → {chart['result']}{ruling}")
            if fort := chart.get("field_fortification"):
                lines.append(f"Field works Level {fort['level']} · {fort['applied']} effective field levels + "
                             f"{fort['other_equivalent']} other levels · {fort['ruling']}")
        owners = ownership_changes(entry)
        works = field_fortifications(history["entries"][:row]).works if owners else {}
        shown_owners = owners[:30] if entry["kind"] == "ownership_ruling" else owners
        for change in shown_owners:
            ref = self.view.mapped_hex_reference(tuple(change["key"]))
            before = (change["before"] or "unassigned").title()
            after = (change["after"] or "unassigned").title()
            lines.append(f"{ref} ownership · {before} → {after}")
            work = works.get(tuple(change["key"]))
            if work and change["after"] in ("axis", "allied") and change["after"] != work["side"]:
                lines.append(f"Level {work['level']} field fortifications removed on enemy ownership.")
        if len(owners) > len(shown_owners):
            lines.append(f"{len(owners) - len(shown_owners)} additional hexes transferred.")
        if entry["kind"] == "turn_advance":
            for loss in payload.get("field_decay", ()):
                ref = self.view.mapped_hex_reference(tuple(loss["site"]))
                lines.append(f"{ref} · Level {loss['level']} field works lapsed. {loss['reason']}")
        lines.append(f"Instance {entry['unit_id']}" if "unit_id" in entry else self.event_details(entry))
        timestamp = entry["timestamp"]
        try:
            recorded = datetime.fromisoformat(timestamp)
        except ValueError:
            pass
        else:
            if recorded.tzinfo is not None:
                timestamp = recorded.astimezone(timezone.utc).strftime("%b %d, %Y · %H:%M:%S UTC")
        lines.extend(("", timestamp, f"Action {entry['action_id']}"))
        self.details.setPlainText("\n".join(lines))

    @staticmethod
    def event_details(entry):
        payload = entry["payload"]
        if entry["kind"] in ("order_227", "order_270", "stavka_withdrawal"):
            commissar = entry["kind"] == "order_270" or payload.get("order") == "order_270"
            if entry["kind"] == "order_227":
                detail = f"Axis forces within {payload['distance']} hexes of Stalingrad"
            elif entry["kind"] == "order_270":
                detail = "Six Game Turns · +0.1 CEV for the first four"
            else:
                detail = f"D10 {payload['roll']['value']} · {payload['outcome']}"
                if payload.get("attack_id") and payload["roll"]["value"] >= 4:
                    detail += " · Resolve 4 additional Soviet SP and 1 eligible Axis SP of losses."
            return "\n".join((entry["description"], detail, payload["ruling"],
                              f"R16a 17.C.10.j.{'i' if commissar else 'ii'} · printed pp160–161 / PDF pp162–163"))
        if entry["kind"] == "soviet_rail_transfer":
            charges = ", ".join(network_label(network) for network in payload["capacity_charges"])
            return "\n".join((entry["description"], f"{payload['points']} rail points · {charges or 'continuing train, already booked'}",
                              payload["ruling"], "R16a 17.C.10.l.i.1.b · printed p161 / PDF p163"))
        if entry["kind"] in (BAKU_LOSS, BAKU_AIR_REVIEW):
            return "\n".join((entry["description"], payload["ruling"], "R16a 17.C.10.k.ii.1 · printed p161 / PDF p163"))
        if entry["kind"] == SOVIET_CAMPAIGN_REVIEW:
            operation = payload["operation"]
            lines = [entry["description"]]
            if operation in ("capture", "relocate"):
                source = "R16a 17.C.10.i.ii · printed p160 / PDF p162"
                lines.append("−0.2 CEV within five hexes of the former capital")
            elif operation == "losses":
                source = "R16a 17.C.10.l.v · printed p162 / PDF p164"
                if to_fraction(payload["srp"]) >= 300:
                    start = payload["loss_turn"] + 1
                    lines.append(f"−0.25 CEV in Game Turns {start}–{start + 4}, then two recovery turns")
            else:
                source = "R16a 17.C.10.k.i · printed p161 / PDF p163"
                if operation == "delivery":
                    year, month, _ = payload["date"]
                    lines.append(f"{year}-{month:02d} · {payload['external_sp']} SP external · "
                                 f"{payload['lend_lease_nsp']} NSP Lend-Lease GCP capacity")
            return "\n".join((*lines, payload["ruling"], source))
        if entry["kind"] == SOVIET_RECOVERY:
            weather = payload["operation"] in WEATHER_STAGES
            detail = f"Game Turn {payload['window'][0]}"
            if weather:
                detail += f" · {payload['distance']} hexes from city"
            source = ("R16a 17.C.10.h.ii · printed p160 / PDF p162" if weather else
                      "R16a 17.C.10.k.iii · printed p161 / PDF p163")
            return "\n".join((entry["description"], detail, payload["ruling"], source))
        if entry["kind"] == SOVIET_MANPOWER:
            roll = f" · D10 {payload['roll']['value']}" if "roll" in payload else ""
            return "\n".join((entry["description"], f"{payload['kind']}{roll} · {payload['service']} · {payload['theatre']}",
                              payload["ruling"], "R16a 17.C.10.l.vi.10 · printed p163 / PDF p165"))
        if entry["kind"] == GUARDS_CONVERSION:
            source = ("Soviet OB v1.7 · printed p34 / PDF p35" if payload["kind"] == "ground" else
                      "Soviet OB v1.7 · printed pp5, 41 / PDF pp6, 42")
            if payload["target"] in GUARDS_JANUARY:
                source = "Soviet OB v1.7 · printed p44 / PDF p45"
            elif payload["target"] in ("LaGG-3/4", "IL-2"):
                source = "Soviet OB v1.7 · printed pp5, 42 / PDF pp6, 43"
            return "\n".join((entry["description"], payload["ruling"], source))
        if entry["kind"] == GUARDS_FORMATION:
            page = GUARDS_FORMATIONS[payload["recipe"]]["page"]
            return "\n".join((entry["description"], payload["ruling"], f"Soviet OB v1.7 · printed p{page} / PDF p{page + 1}"))
        if entry["kind"] == PARTISAN_ACTION:
            lines = [entry["description"], payload["ruling"]]
            if payload["operation"] == "raid":
                lines.append("D10 " + ", ".join(str(roll["value"]) for roll in payload["rolls"]))
                if payload["quantity"] is not None:
                    lines.append(f"Recorded allocation · {payload['quantity']}")
            else:
                lines.append(f"Recruitment allowance · {payload['reference']}")
            return "\n".join((*lines, "R16a 14.G.2, 12.c · printed pp103–105 / PDF pp105–107"))
        if entry["kind"] == PARTISAN_ALLOCATION:
            losses = sum(len(convoy["ground"]) for convoy in payload.get("cargo_results", {}).values())
            return "\n".join((entry["description"], f"Recorded amount {payload['quantity']} · unassigned {payload['remaining']}",
                              f"{losses} embarked counter loss allocations", payload["ruling"],
                              "R16a 14.G.12.c.5–6 and 13.M.5 · printed pp91, 105 / PDF pp93, 107"))
        if entry["kind"] == NATIONAL_SURRENDER:
            return "\n".join((entry["description"], payload["ruling"], "R16a 19.B · printed p173 / PDF p175"))
        if entry["kind"] == STRATEGIC_STRIKE:
            result = (f"{payload['hits']} hits" if "hits" in payload else "One Game Turn of repair completed")
            return "\n".join((entry["description"], result, payload["ruling"], "R16a 8.H and 14.B.3.h · C16 pp34–35"))
        if entry["kind"] == ROMANIAN_DEFECTION:
            lines = [entry["description"], payload["ruling"]]
            if payload.get("roll"):
                lines.append(f"Peace D10 · {payload['roll']['value']}")
            if payload["operation"] == "peace":
                lines.append(f"{len(payload['dispositions'])} unit dispositions · {len(payload['pending_separation'])} separation orders")
            return "\n".join((*lines, "R16a 17.C.7.d.v–vi · printed p153 / PDF p155"))
        if entry["kind"] in (GROUND_NIM, GROUND_NIM_CONTACT):
            return "\n".join((entry["description"], payload["ruling"], "R16a 2.K.6 · printed p11 / PDF p13 · C16 p15"))
        if entry["kind"] == VICTORY_EVENT:
            return "\n".join((entry["description"], payload["ruling"], "R16a 19.A · printed p173 / PDF p175 · C16 pp34–35"))
        if entry["kind"] == STACK_REVEAL:
            return "\n".join((entry["description"], payload["ruling"], "R16a 2.K.2–4 · printed pp10–11 / PDF pp12–13"))
        if entry["kind"] == SOVIET_SKI_CONVERSION:
            return "\n".join((entry["description"], f"{payload['city']} · Calendar year {payload['year']}", payload["ruling"]))
        if entry["kind"] == GROUND_RECCE:
            a, d = payload["counts"]
            lost = len(payload["counter_changes"])
            return "\n".join((entry["description"], f"{a} attacking / {d} defending recce equivalents",
                              f"{lost} standalone counters eliminated" if payload["outcome"] == "losses" else "Contested check resolved",
                              payload["ruling"]))
        if entry["kind"] == SOVIET_SPECIAL_ACTION:
            lines = [entry["description"], payload["ruling"], "R16a 17.C.10.l.vi.1, 3 · printed p162 / PDF p164"]
            if "modifier" in payload:
                lines.insert(1, f"D10 {payload['roll']['value']} · DRM {payload['modifier']:+d}")
            return "\n".join(lines)
        if entry["kind"] == SOVIET_NAVAL_MAINTENANCE:
            return "\n".join((entry["description"], payload["ruling"], "R16a 17.C.10.l.iii · printed p162 / PDF p164"))
        if entry["kind"] == "combat_stavka":
            lines = [entry["description"]]
            for stage in payload["stages"]:
                label = stage["stage"].replace("_", " ").capitalize()
                lost = sum(to_fraction(change["sp"]) for change in stage["counter_changes"])
                lines.append(f"{label} · {lost} SP lost")
            lines.append("R16a 17.C.10.j.i.4.b · printed p160 / PDF p162")
            return "\n".join(lines)
        if entry["kind"] == SOVIET_POCKET_SURRENDER:
            rule = "i.ii.3" if payload.get("trigger") == "governmental_chaos" else "i.i.2"
            return "\n".join((entry["description"], f"{len(payload['group'])} pocket hexes · {len(payload['boundary'])} perimeter hexes",
                              payload["ruling"], f"R16a 17.C.10.{rule} · printed p160 / PDF p162"))
        if entry["kind"] == OPENING_AIR_REVIEW:
            return "\n".join((entry["description"], payload["ruling"], "R16a 17.C.10.h.i.2 · printed p159 / PDF p161"))
        if entry["kind"] == FACTORY_RECONSTRUCTION:
            return "\n".join((entry["description"], payload["ruling"], "R16a 17.C.10.g.vii · printed p159 / PDF p161"))
        if entry["kind"] == FACTORY_SRP_PRODUCTION:
            return "\n".join((entry["description"], f"Reviewed capacity {payload['basis']} SRP · posted {payload['credit']} SRP",
                              payload["ruling"], "R16a 17.C.10.g.i–iii, i.i.1 and k.ii.1.c · printed pp158, 160–161"))
        if entry["kind"] == SOVIET_FACTORY_CAPTURE:
            return "\n".join((entry["description"], payload["ruling"], "R16a 17.C.10.g.vi · printed p159 / PDF p161"))
        if entry["kind"] == "soviet_factory_evacuation":
            lines = [entry["description"], f"{payload['rail_cost']} rail movement points"]
            if interior := payload.get("interior"):
                lines.append(f"{interior['location']['name']} · {interior['remaining']} rail movement points beyond the map")
            if interior_cost := payload.get("interior_cost"):
                lines.append(f"Off-map portion · {interior_cost} rail movement points")
            return "\n".join((*lines, payload["ruling"], "R16a 17.C.10.g.iv · printed pp158–159 / PDF pp160–161"))
        if entry["kind"] == "soviet_factory_commission":
            state = payload["counter_changes"][0]["after"]["soviet_factory_evacuation"]
            detail = (f"Ready Game Turn {state['ready']} · {payload['lp_thirds'] // 3} LP spent"
                      if payload["operation"] == "start" else state["stage"].replace("_", " ").capitalize())
            return "\n".join((entry["description"], detail, payload["ruling"],
                              "R16a 17.C.10.g.iv.3–4 and v · printed pp158–159 / PDF pp160–161"))
        if entry["kind"] in ("oranienbaum_supply", "road_of_life_review"):
            rule = "vi" if entry["kind"] == "oranienbaum_supply" else "v"
            return "\n".join((entry["description"], payload["ruling"],
                              f"R16a 17.C.10.d.{rule} · printed p157 / PDF p159"))
        if entry["kind"] == "soviet_rail_capture":
            return "\n".join((entry["description"],
                              f"Isolated through Game Turn {payload['isolated_turn']} · captured Game Turn {payload['capture_turn']}",
                              payload["ruling"], "R16a 17.C.4.e.xvi and 17.C.10.d.viii · printed pp146, 157–158"))
        if entry["kind"] == "norway_ssf_loss":
            return "\n".join((entry["description"], payload["ruling"],
                              "R16a 17.C.4.e.xiv · printed p146 / PDF p148 · Axis OB §11"))
        if entry["kind"] == "national_operation":
            roll = payload.get("roll")
            source = {
                "withdrawal": "R16a 17.C.4.e.xi · printed p146 / PDF p148",
                "army_fuel": "R16a 17.C.4.e.xii · printed p146 / PDF p148",
                "leningrad": "R16a 17.C.3.e.ii.3 · printed p142 / PDF p144",
            }[payload["rule"]]
            lines = [entry["description"], payload["evidence"]]
            if roll:
                lines.append(f"D10 result {roll['value']}")
            return "\n".join((*lines, source))
        if entry["kind"] == "sea_route_review":
            return "\n".join((payload["zone"] if payload["operation"] == "anchor" else " ↔ ".join(payload["zones"]),
                              payload["ruling"]))
        if entry["kind"] == "naval_spotting":
            lines = [entry["description"], f"{payload['zone']} · {payload['adjusted']} · {payload['result']}", payload["ruling"]]
            if search := payload.get("search_modifier"):
                lines.append(f"Search Mode +{search}")
            if reply := payload.get("reciprocal"):
                lines.append(f"Reciprocal · {reply['adjusted']} · {reply['result']}")
                if search := reply.get("search_modifier"):
                    lines.append(f"Reciprocal Search Mode +{search}")
            return "\n".join((*lines, "R16a 9.I.1, printed pp63–64 / PDF pp65–66 · C16 p19"))
        if entry["kind"] == "naval_transit":
            lines = [entry["description"], f"Round {payload['round']} · {payload['range']} range", payload["ruling"]]
            for shot in payload["shots"]:
                lines.append(f"{payload['before_groups'][shot['group']]['name']} · {shot['result']} · {shot['hits']} hits")
                if calculation := shot.get("calculation"):
                    lines.append(f"Gunnery after hull damage {calculation['damage_adjusted']} · "
                                 f"range ×{calculation['range_factor']} · ship matchup ×{calculation['target_factor']} · "
                                 f"ammunition ×{calculation['ammunition_factor']} · effective {calculation['effective']} · "
                                 f"net {shot['net']} after protection")
            lines.append("R16a 13.A–J and 13.N, printed pp87–92 / PDF pp89–94 · C16 pp19, 22")
            return "\n".join(lines)
        if entry["kind"] == "naval_port_service":
            change = payload["counter_changes"][0]
            work = change["after"].get("naval_port_work")
            lines = [entry["description"], f"{payload['port_type']} · {payload['facility']}", payload["ruling"]]
            if work:
                if work["kind"] == "dockyard":
                    lines.append(f"2D10 sum {payload['roll']['value']} · ready game turn {work['ready']}")
                elif work["kind"] == "emergency_dockyard":
                    lines.append(f"1 FP from {payload['major_owner']} · capacity committed · ready Game Turn {work['ready']}")
                elif work["kind"] == "fuel_damage":
                    lines.append(f"Ready Game Turn {work['ready']}")
                else:
                    lines.append("Completes after one full naval segment")
            if repair := change["after"].get("naval_emergency_repair"):
                lines.append(f"90% capability · return by Game Turn {repair['return_by']}")
            return "\n".join((*lines, "R16a 13.M–N, 15.X.6–7 and 16.C.2.c · PDF pp93–94, 131–132, 137–138"))
        if entry["kind"] == "naval_refuel":
            before, after = payload["before_group"], payload["after_group"]
            work = after.get("refueling") or before["refueling"]
            return "\n".join((entry["description"], f"{payload['port_type']} · {payload['facility']}",
                              f"{work['points']} FP · {before['fuel']} to {work['full_fuel']} SMA",
                              payload["ruling"], "R16a 15.X.6–7, printed pp129–130 / PDF pp131–132 · C16 p23"))
        if entry["kind"] == "naval_reorganize":
            groups = [f"{group['name']} · {len(group['members'])} ships · {group['fuel']} SMA"
                      for group in payload["after_groups"].values()]
            return "\n".join((entry["description"], *groups, payload["ruling"], "R16a 9.A.2, printed p61 / PDF p63"))
        if entry["kind"] == "naval_ras":
            stock = payload["counter_changes"][0]["after"]["naval_oiler"]["fuel"]
            lines = [entry["description"], f"Oiler stock remaining · {stock} FP"]
            if payload["operation"] == "transfer":
                lines.append(f"{payload['points']} FP transferred · {payload['smp']} SMP · {payload['sea']}")
            return "\n".join((*lines, payload["ruling"], "R16a 15.X.7.b, printed p130 / PDF p132 · C16 pp14, 19"))
        if entry["kind"] == "airbase_strike":
            return "\n".join((entry["description"], f"{payload['points']} bombing factors · {len(payload['ground_changes'])} based-aircraft steps lost",
                              payload["ruling"], "R16a 8.F.2.d and 8.G.1/2.d · PDF pp51–52"))
        if entry["kind"] == "infrastructure_strike" and payload["target_kind"] == "yard":
            detail = f"{payload['points']} bombing factors · {payload['yard_hits']} SP capacity damage"
            lines = [entry["description"], detail]
            if payload["yard_break"]:
                lines.append("Rail break for the Player Turn of the strike")
            return "\n".join((*lines, payload["ruling"], "R16a 8.G.2.b · PDF p52"))
        if entry["kind"] == "port_repair":
            return "\n".join((entry["description"],
                              f"{payload['engineer']} · {payload['mp']} MP contributed · {payload['rate']} MP per hit",
                              payload["ruling"], "R16a 14.B.1–3 and 14.B.5, printed pp99–101 / PDF pp101–103"))
        if entry["kind"] in ("airborne_surprise", "ground_surprise"):
            return "\n".join((entry["description"],
                              f"D10 {payload['roll']['value']} {payload['modifier']:+d} · combat DRM {payload['combat_drm']:+d}",
                              payload["ruling"], "R16a 10.M, printed pp78–79 / PDF pp80–81 · C16 p11"))
        if entry["kind"] == "sea_ice_survival":
            lines = [f"D10 {check['roll']['value']} · {'survived' if check['survived'] else 'eliminated'}"
                     for check in payload["checks"]]
            return "\n".join((entry["description"], *lines, payload["ruling"]))
        if entry["kind"] == "sea_ice_thaw":
            names = [change["before"]["name"] for change in payload["counter_changes"]]
            return "\n".join((entry["description"], *names, payload["ruling"],
                              "Thaw gives no SRPs under R16a 3.B.5.b.v.6, printed p17 / PDF p19."))
        if entry["kind"] == "coastal_fire":
            lines = [entry["description"], payload["ruling"]]
            for shot in payload["shots"]:
                lines.append(f"{shot['range']} range · {payload['targets'][shot['target']]['name']} · {shot['hits']} hits")
            return "\n".join((*lines, "R16a 4.A.3 and 13.J, printed pp19, 89–90 / PDF pp21, 91–92"))
        if entry["kind"] == "close_air_support":
            where = self.view.mapped_hex_reference(tuple(payload["site"]))
            details = [entry["description"], f"{where} · terrain multiplier {payload['terrain_multiplier']}"]
            for shot in (payload.get("defense") or {}).get("shots", ()):
                details.append(f"{shot['kind'].replace('_', ' ').title()} · {shot['roll']['value']} · {shot['result']}")
            return "\n".join((*details, payload["ruling"], "R16a 8.G.2.j, 11.C and 12.D · PDF pp54, 83–85, 88"))
        if entry["kind"] == "convoy_engagement":
            return "\n".join((entry["description"], f"{payload['gunnery']} gunnery · {payload['rounds']} screening rounds",
                              f"{len(payload['ground_losses'])} embarked ground-unit losses to review for replacements",
                              payload["ruling"], "R16a 13.D and 13.M.5 · PDF pp89, 93"))
        if entry["kind"] == "naval_cargo":
            cargo = payload["cargo"]
            detail = (payload["counter_changes"][0]["before"]["name"] if cargo["kind"] == "unit"
                      else f"{cargo['nation'].title()} · {cargo['lp_thirds']} LP thirds · {cargo['gsp']} GSP")
            return "\n".join((entry["description"], detail, f"{payload['port_load']} port SP · {payload['smp']} SMP",
                              payload["ruling"], "R16a 9.J, printed pp66–68 / PDF pp68–70 · C16 pp10, 13, 19"))
        if entry["kind"] == SOVIET_AIR_PRODUCTION:
            return "\n".join((entry["description"], f"Active engine factories · {payload['engines']}",
                              payload["ruling"], "Soviet OB v1.7, §8 · printed p7 / PDF p8 · R16a 17.C.10.g/i"))
        if entry["kind"] in ("air_arp_post", "air_arp_receipt", "air_arp_schedule", "air_wing_allowance", "air_rebuild"):
            detail = payload.get("model") or f"{payload['limit_steps'] / 2:g} wings"
            lines = [entry["description"], f"{payload['theatre']} · {payload['service']} · {detail}"]
            if "amount" in payload:
                pool = "specialist" if payload.get("specialist") else "ordinary"
                lines.append(f"{payload['amount']} {pool} ARP")
            if "due" in payload:
                game_turn, side_index = payload["due"]
                side = self.view.turn_state["side_order"][side_index].title()
                lines.append(f"Due game turn {game_turn} · {side} · {payload['source_ref']}")
            if payload.get("specialist_used") not in (None, "0"):
                lines.append(f"{payload['specialist_used']} specialist ARP spent")
            return "\n".join((*lines, payload["ruling"], "R16a 16.B.3, 7–8, printed pp134–135 / PDF pp136–137"))
        if entry["kind"] == "air_supply":
            lines = [entry["description"], f"{payload['distance']} hexes · {payload['capacity']} cargo capacity", payload["ruling"]]
            if payload["operation"] == "airdrop":
                lines.append(f"Disruption DRM {payload['modifier']:+d} · rolls " +
                             ", ".join(str(roll["value"]) for roll in payload["rolls"]))
            if defense := payload.get("defense"):
                for shot in defense["shots"]:
                    result = f"{shot['engaging_aa']} AA fires" if shot["kind"] == "overflight" else shot["result"]
                    lines.append(f"{shot['kind'].capitalize()} · roll {shot['roll']['value']} · {result}")
            if route := payload.get("contact_route"):
                lines.append(f"Return leg · {route['return_distance']} hexes")
                for contact in route["contacts"]:
                    lines.append(f"{contact['leg'].title()} · {self.view.mapped_hex_reference(tuple(contact['site']))}")
                    for shot in contact["shots"]:
                        result = f"{shot['engaging_aa']} AA fires" if shot["kind"] == "overflight" else shot["result"]
                        lines.append(f"{shot['kind'].capitalize()} · roll {shot['roll']['value']} · {result}")
            return "\n".join((*lines, "R16a 8.M, 10.N.4.b and 15.T.2, printed pp59, 80, 127 / PDF pp61, 82, 129"))
        if entry["kind"] == "airbase_operation":
            state = payload["after_base"]
            return "\n".join((entry["description"], f"{state['side'].title()} · {state['hits']} hits on capacity {state['capacity']}",
                              payload["ruling"], "R16a 4.B.3–5, printed p21 / PDF p23"))
        if entry["kind"] == "naval_task_group":
            state = payload["after_group"]
            lines = [entry["description"], f"{state['kind']} · {state['spent']}/{state['allowance']} SMP · {state['fuel']} SMA",
                     " → ".join(payload["zones"]), payload["ruling"], "R16a 9.A–E, printed p61–62 / PDF pp63–64"]
            if search := payload.get("search"):
                lines.append(f"Search Mode · {search['fuel']} SMA · +{search['modifier']} spotting · R16a 9.I.2")
            if dkm := payload.get("dkm"):
                limit = dkm["orders"] or f"Discretionary departure · {dkm['interval']}-Game-Turn interval"
                lines.append(f"{limit} · R16a 17.C.4.e.xiii · printed p146 / PDF p148")
            return "\n".join(lines)
        if entry["kind"] == "infantry_air_stock":
            return "\n".join((entry["description"], f"{payload['amount']} Infantry SRPs · {payload['theatre']} · {payload['service']}",
                              payload["ruling"], "R16a 8.M and 16.A, printed pp59, 131 / PDF pp61, 133"))
        if entry["kind"] in ("air_aa_review", "air_atac_review"):
            is_atac = entry["kind"] == "air_atac_review"
            strength = f"{payload['differential']:+d} differential" if is_atac else f"{payload['aa']} AA"
            source = "R16a 11.C, printed pp81–82 / PDF pp83–84 · C16 p5" if is_atac else "R16a 12.C–D, printed p86 / PDF p88 · C16 p6"
            if acev := payload.get("soviet_acev"):
                source += (f"\nSoviet famine ACEV {acev['printed']:+d} → {acev['effective']:+d}"
                           " · R16a 17.C.10.k.iii")
            return "\n".join((entry["description"],
                              f"{payload['side'].title()} · {strength} · {payload['roll']['value']} "
                              f"{payload['modifier']:+d} → {payload['adjusted']}",
                              payload["ruling"], source))
        if entry["kind"] == "air_transport":
            aircraft = [change["before"] for change in payload["counter_changes"][1:]]
            names = ", ".join(unit["name"] for unit in aircraft)
            return "\n".join((entry["description"],
                              f"{names} returned to {aircraft[0]['air_base']['name']}.",
                              f"{payload['band']} Range · {payload['load']} of {payload['capacity']} SP · "
                              f"{payload['mode_mp']} {payload['mode']} MP",
                              payload["ruling"], "R16a 8.M and 7.D, printed pp59, 39 / PDF pp61, 41"))
        if entry["kind"] == "air_transfer":
            change = payload["counter_change"]
            start, end = (change[part]["air_base"]["name"] for part in ("before", "after"))
            maximum = 6 * to_fraction(payload["printed_range"])
            return "\n".join((f"{start} → {end} · {payload['distance']} of {maximum} hexes", payload["ruling"],
                              "R16a 8.A and 8.D, printed pp47–48 / PDF pp49–50"))
        if entry["kind"] == "air_readiness":
            available = max(0, payload["capacity"] - payload["hits"])
            used = sum(to_fraction(aircraft["wings"]) for aircraft in payload["aircraft"])
            return "\n".join((entry["description"], f"Available aircraft occupy {used} of {available} wing launch capacity.",
                              payload["ruling"], "R16a 4.B.3, 4.B.5.a and 6.3.a.iii, printed pp21, 34 / PDF pp23, 36"))
        if entry["kind"] == "sea_ice_review":
            return "\n".join((entry["description"], f"Game Turn {payload['game_turn']}", payload["ruling"],
                              "R16a 3.B.5.b.v, printed p17 / PDF p19"))
        if entry["kind"] == "ownership_ruling":
            lines = [payload["ruling"]]
            if payload["method"] == "isolation":
                lines.append(f"Claimant's confirmed LOC endpoint · {payload['claimant_endpoint']}")
            elif payload["method"] == "surrender":
                game_turn, slot = payload["last_loyal_turn"]
                lines.extend((f"{payload['outcome']} · {payload['territory']} → {payload['conqueror']}",
                              f"Last loyal regular unit departed or was removed on Game Turn {game_turn}, Player Turn {slot + 1}."))
            return "\n".join((*lines, "R16a 7.H.2.c–f and 7.H.3, printed p45 / PDF p47"))
        if entry["kind"] == FIELD_EVENT:
            if payload["operation"] == "build":
                start = payload["from_level"]
                lines = [f"Field fortification Level {start} → {start + payload['levels']}"]
                lines.extend(f"{row['before']['name']} · {row['mp']} MP at {row['rate']} MP per level"
                             for row in payload["counter_changes"])
            else:
                lines = [f"Level {payload['level']} · {payload['operation']}"]
            return "\n".join([*lines, payload["ruling"], "R16a 4.A.1 and 14.B.3.b, printed pp19, 99 / PDF pp21, 101"])
        if entry["kind"] == "ground_overrun":
            lines = [entry["description"], "R16a 7.E, printed pp39–40 / PDF pp41–42 and C16 printed/PDF p11",
                     f"Adjusted strength: attack {payload['factors'][0]}, defence {payload['factors'][1]}.",
                     f"Required attacker loss: {payload['required_sp']} SP."]
            if roll := payload["roll"]:
                lines.append(f"{roll['roll_type']} dice {roll['faces']} → {roll['value']}")
            if ase := payload["review"].get("opening_shock_ase"):
                lines.append(f"Opening shock with {ase} ASE · R16a 17.C.10.h.i.3, printed p159 / PDF p161")
            if crossing := payload["review"].get("river_check"):
                lines.append(f"Major River Success Table: {crossing['roll']['value']} {crossing['modifier']:+d} → S.")
            if payload["annihilate_attackers"] and payload["casualties"]:
                lines.append("Attacker casualties also count as DA.")
            july = payload["review"].get("july_shock")
            if july:
                lines.append("July shock · Axis losses at 10:1 · R16a 17.C.10.h.i.8.c.ii, printed p160 / PDF p162")
            lines.append("Defenders retreated before combat." if payload["retreat_first"] else
                         "Defenders retained the hex without losses." if july and to_fraction(july["defender_sp"]) <= 2 else
                         "Defenders annihilated. No standard combat replacement credit.")
            for change in payload["counter_changes"]:
                uid = change["unit_id"]
                if uid in payload["costs"] and change["after"] is not None:
                    cost = payload["costs"][uid]
                    if payload.get("attack_id"):
                        lines.append(f"{change['before']['name']}: half Pursuit allowance.")
                    else:
                        lines.append(f"{change['before']['name']}: {cost['entry']} MP entry + {cost['surcharge']} MP overrun.")
            return "\n".join(lines)
        if entry["kind"] == "combat_decisive":
            rule = {"AE": "10.D.1 (printed p73 / PDF p75)", "EX": "10.D.9 (printed p74 / PDF p76)",
                    "HX": "10.D.10 (printed p74 / PDF p76)", "DE": "10.D.13 (printed p74 / PDF p76)",
                    "DA": "10.D.14 (printed p74 / PDF p76)"}[payload["result"]]
            lines = [entry["description"], f"R16a {rule}"]
            for change in payload["counter_changes"]:
                lines.append(f"{change['before']['name']}: {', '.join(change['effects'])}")
            labels = {"annihilated": "no replacements (DA)",
                      "attacker_advanced": "standard defender credit excluded (attacker advanced)",
                      "review_required": "replacement eligibility to review"}
            for loss in payload["replacement_losses"]:
                lines.append(f"{loss['name']} · {loss['sp']} SP lost · {labels[loss['disposition']]}")
            if payload["advances"]:
                lines.append(f"{len(payload['advances'])} attacking counter(s) advanced.")
            return "\n".join(lines)
        if entry["kind"] == "reaction_overrun":
            return f"{entry['description']}\nR16a 7.C.2.h.ii, printed p38 / PDF p40"
        if entry["kind"] == "opening_ur":
            return (f"{entry['description']}\n"
                    "Soviet OB v1.7, printed p10 / PDF p11\n"
                    "Success Table, Charts v1.6, printed/PDF p11")
        if entry["kind"] == "supply_logistics":
            return f"{entry['description']}\n{payload.get('route', 'R16a 15.S–T, printed p127 / PDF p129')}"
        if entry["kind"] == "swedish_transit":
            return f"{entry['description']}\nR16a 17.C.9.d.i and 15.S.1, printed pp155 and 127."
        if entry["kind"] == SWEDISH_RAIL_CONCESSION:
            return (f"{entry['description']}\nConfirmed capacity: {payload['capacity']} SP. "
                    f"{payload['capacity_evidence']}\n{payload['route_evidence']}\nR16a 17.C.9.e.i.4, printed p155.")
        if entry["kind"] == "swedish_dominance":
            invasion = "Axis invasion confirmed" if payload["axis_invaded_ussr"] else "Axis invasion absent"
            surrender = ("Soviet surrender confirmed by July I 1943" if payload["soviet_surrender_by_deadline"]
                         else "Soviet surrender absent at the deadline")
            return f"{entry['description']}\n{invasion}. {surrender}.\nR16a 17.C.9.e.i.4.a, printed p155."
        if entry["kind"] == "axis_rail_boundary":
            return f"{entry['description']}\nR16a 17.C.4.e.viii, printed p146."
        if entry["kind"] == "rail_move":
            route = " → ".join(self.view.mapped_hex_reference(tuple(key)) for key in payload["path"])
            if "capacity_networks" in payload:
                charges = [f"{network_label(network)} · {payload['capacity_sp']} SP booked"
                           for network in payload["capacity_charges"]]
                capacity = "\n".join(charges) or "No additional capacity booked."
            else:
                capacity = f"Train load {payload['capacity_sp']} SP · network bookings require review."
            return "\n".join((entry["description"], route,
                              f"{payload['gauge'].title()} gauge · {sum(payload['points'])} rail points · {payload['mp']} MP",
                              capacity, payload["ruling"],
                              "R16a 7.F.2, printed pp40–41 / PDF pp42–43 · C16 printed/PDF p9"))
        if entry["kind"] == CAPACITY_EVENT:
            lines = [entry["description"], f"Game Turn {payload['window'][0]} · {payload['gauge'].title()} gauge"]
            if payload.get("limit") is not None:
                lines.append(f"Reviewed capacity · {payload['limit']} SP")
            if payload.get("carry_in") is not None:
                lines.append(f"Prior spending · {payload['carry_in']} SP")
            if payload.get("access"):
                lines.append(f"Nation granted access · {payload['access']}")
            if payload["sites"]:
                lines.append("Assigned hexes · " + ", ".join(self.view.mapped_hex_reference(tuple(site))
                                                             for site in payload["sites"]))
            return "\n".join([*lines, payload["ruling"], "R16a 7.F.2.f, printed p41 / PDF p43 · C16 printed/PDF p9"])
        if entry["kind"] == "rail_work":
            detail = payload.get("bridge", payload.get("gauge", payload["operation"]))
            if payload["operation"] in ("regauge", "repair"):
                detail += " · Available at the start of the next owning Player Turn"
            return "\n".join((entry["description"], f"{detail} · {payload['mp']} MP", payload["ruling"],
                              "R16a 7.F.2.g, 7.F.5 and 14.B.6, printed pp41–43, 101 / PDF pp43–45, 103"))
        if entry["kind"] in (WATER_SERVICE, WATER_DAMAGE, WATER_MOVE, WATER_CARGO):
            details = [entry["description"]]
            if entry["kind"] == WATER_SERVICE:
                details.append(f"{WATER_KINDS[payload['kind']]} · {payload['theatre']} · {payload['group']}")
                if payload["kind"] == "river_general":
                    details.append(f"{len(payload['path'])} reviewed river hexsides")
            elif entry["kind"] == WATER_DAMAGE:
                if payload["action"] == "hit":
                    details.append(f"{payload['hits']} hits · Naval movement segment {payload['nms']}")
            else:
                details.append(f"{self.view.mapped_hex_reference(tuple(payload['origin']))} → "
                               f"{self.view.mapped_hex_reference(tuple(payload['destination']))} · {payload['ferry_sp']} SP")
                if entry["kind"] == WATER_MOVE:
                    details.append(f"{payload['mp']} MP")
                    details.extend(f"{network_label(network)} · {payload['capacity_sp']} rail SP booked"
                                   for network in payload.get("capacity_charges", ()))
                else:
                    details.append(f"{payload['lp_thirds']} LP thirds · {payload['gsp']} GSP")
            return "\n".join([*details, payload["ruling"], "R16a 7.F.6, printed pp43–44 / PDF pp45–46"])
        if entry["kind"] == "stack_move":
            charges = [f"{change['after']['name']} · {change['mp']} MP" for change in payload["counter_changes"]]
            return "\n".join((entry["description"], *charges, "R16a 7.A, printed p37 / PDF p39"))
        if entry["kind"] == "motor_breakdown":
            return "\n".join((entry["description"], payload["ruling"],
                              "R16a 3.A.8.d.iii.2.a.i, printed p15 / PDF p17"))
        if entry["kind"] == "motor_restore":
            return "\n".join((entry["description"], " · ".join(payload[field] for field in ("theatre", "nation", "service")),
                              f"Spent · Armour {to_fraction(payload['armour_value']) / 2}", payload["ruling"],
                              "R16a 3.A.8.d.iii.2.a.i, printed p15 / PDF p17"))
        if entry["kind"] == "replacement_donation":
            values = donation_amounts(payload)
            return "\n".join((entry["description"], f"{payload['theatre']} · {payload['service']} → {payload['recipient_service']}",
                              f"Armour {values['armour']} · Artillery {values['artillery']}", payload["ruling"],
                              "R16a 16.A.2.e, printed p132 / PDF p134"))
        if entry["kind"] in ("replacement_post", "replacement_rebuild"):
            if entry["kind"] == "replacement_post":
                quantities = combat_credit(payload["basis"], payload["mode"], payload["divisor"],
                                           payload["share"], payload["disposition"])
                outcome = "Credit · " + payload["mode"].replace("_", " ")
                outcome += " · eligible to rebuild" if payload["replaceable"] else " · permanent loss"
            elif payload["step"] == "penal_return":
                quantities, outcome = dict.fromkeys(BRANCHES, 0), "Scheduled Penal return under 10.E.4"
            else:
                quantities = rebuild_cost(payload["basis"], payload["step"], payload["heavy"],
                                          payload["heavy_class"], payload["nation"])
                outcome = "Spent"
            amounts = " · ".join(f"{branch.replace('_', ' ').title()} {quantity}" for branch, quantity in quantities.items())
            return "\n".join((entry["description"], " · ".join(payload[field] for field in ("theatre", "nation", "service")),
                              f"{outcome} · {amounts}", payload["ruling"],
                              ("Carried reduced formation · R16a 17.C.4.f" if payload["source_id"] == CARRIED_REDUCED
                               else f"Combat action {payload['source_id']}"),
                              "R16a 16.A.2–3, printed pp131–132 / PDF pp133–134 · C16 printed/PDF p13"))
        if entry["kind"] == "supply_collapse":
            modifiers = payload["modifiers"]
            lines = [entry["description"], f"City {modifiers['city']:+d}, freezing {modifiers['freezing']:+d}, "
                     f"additional U3 rolls {modifiers['extended_u3']:+d}"]
            lines.extend(payload[field] for field in ("city_evidence", "weather_evidence") if field in payload)
            return "\n".join([*lines, "R16a 15.I.1.b–c, printed p119 / PDF p121"])
        if entry["kind"] == "supply_batch":
            findings = []
            for change in payload["counter_changes"]:
                unit = change["after"]
                trace = unit["ground_supply"].get("continental_trace")
                findings.append(f"{unit['name']}\n{trace}" if trace else unit["name"])
            return "\n\n".join([entry["description"], *findings])
        if entry["kind"] in ("combat_declaration", "combat_completion"):
            return f"{entry['description']}\nR16a 6.3.c, printed p35 / PDF p37"
        if entry["kind"] == "combat_losses":
            details = [
                entry["description"],
                f"Defending SP: {payload['defending_sp']} total, {payload['retreated_sp']} retreated in",
                f"Required attacker loss: {payload['required_sp']} SP",
            ]
            for change in payload["counter_changes"]:
                action = "Reduced" if change["after"] is not None else "Eliminated"
                details.append(f"{action} {change['before']['name']} ({change['sp']} SP)")
            details.append("R16a 10.D.2 / 10.E–F, printed pp73–74 / PDF pp75–76")
            return "\n".join(details)
        if entry["kind"] in ("combat_retreat", "combat_advance"):
            details = [entry["description"]]
            if "attacker_losses" in payload:
                losses = payload["attacker_losses"]
                details.append(f"Required attacker loss: {losses['required_sp']} SP")
                for change in losses["counter_changes"]:
                    action = "Reduced" if change["after"] is not None else "Eliminated"
                    details.append(f"{action} {change['before']['name']} ({change['sp']} SP)")
            for change in payload.get("counter_changes", []):
                name = change["before"]["name"]
                details.append(f"{name}: {', '.join(change['effects'])}")
            for change in payload.get("advances", []):
                details.append(f"{change['after']['name']}: advanced after combat")
            details.append("R16a 10.D.7 and 10.G.2, printed pp74–75 / PDF pp76–77")
            return "\n".join(details)
        if entry["kind"] == "initiative_check":
            check = payload["after_turn"]["initiative_check"]
            findings = [f"{item['location']}: {item['status'].replace('_', ' ')}. {item['detail']}"
                        for item in payload.get("evidence", ())]
            return "\n".join([entry["description"], *findings, f"R16a {check['rule']}, printed p8 / PDF p10"])
        if entry["kind"] == "hex_ownership":
            return "R16a 2.G.3 · printed p9 / PDF p11"
        if entry["kind"] == "dice_roll":
            return (f"Dice: {payload['faces']} | Result: {payload['value']}\n"
                    f"Controller: {payload['controller']} | {payload['method']}\n"
                    "v1.6a Rule 2.C.1, printed p8 / PDF p10")
        if entry["kind"] == "turn_advance":
            before = payload["before_turn"]
            after = payload["after_turn"]
            lines = [f"From: {turn_label(before)} — {current_substep(before)['title']}",
                     f"To: {turn_label(after)} — {current_substep(after)['title']}",
                     "v1.6a Rule 6, printed pp34-35 / PDF pp36-37"]
            for finding in payload.get("stacking_review", ()):
                lines.append(f"{finding['reference']} · Player confirmed stacking. {finding['explanation']}")
            for change in payload.get("norway_ssf_returns", ()):
                lines.append(f"{change['after']['name']} · returned at full strength to the Norway Holding Box")
            return "\n".join(lines)
        if entry["kind"] == "weather_roll":
            roll = payload["roll"]
            after = payload["after_turn"]
            cc = after["weather_state"]["zones"].get("CC", {})
            return (
                f"Turn: {turn_label(after)}\n"
                f"Dice [Temp, Weather]: {roll['faces']} ({roll['method']})\n"
                f"Continental Cold (CC): {cc.get('weather', '?')}/{cc.get('temperature', '?')}\n"
                "v1.6a Rule 3.A.4, printed p13 / PDF p15"
            )
        return (f"Attack: {payload['attack_id']}\nAttackers: {', '.join(payload['attacker_ids'])}\n"
                f"Defenders: {', '.join(payload['defender_ids'])}\n"
                f"Rolls: {', '.join(str(roll['value']) for roll in payload['rolls'])}\n"
                f"Notes: {payload['notes']}\nManually recorded; no combat effects applied.")
