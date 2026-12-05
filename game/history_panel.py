"""Chronological campaign actions with a persistent detail view."""
from datetime import datetime, timezone

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QSplitter,
    QVBoxLayout, QWidget,
)

from game.action_history import counter_changes, field_fortifications, history_action_index, ownership_changes
from rules.campaign_identity import IDENTITY_REVIEW
from rules.coastal_defence import coastal_range_exception
from rules.naval_combat import GUNNERY_SEA_SCALE
from rules.naval_gunfire import recorded_bombardments
from rules.antiaircraft import organic_ground_strength
from rules.positional_aa import POSITIONAL_AA_TRANSFER
from rules.interdiction import BAI_KINDS
from rules.field_fortifications import FIELD_EVENT
from rules.fortification_state import CD_BOMBING, FORT_STATUS
from rules.port_capture import PORT_RESTORATION, PORT_SHIPPING
from rules.air_replacements import AIR_DEAD_TRANSFER, ARP_INFANTRY_CONVERSION, SOVIET_AIR_PRODUCTION
from rules.naval_service import NRP_EVENT
from rules.rail_capacity import (CAPACITY_EVENT, INVADED_RAIL_NETWORK, INVADED_RAIL_YARD, SOVIET_FACTORY_CAPTURE,
                                 invaded_yard_capacity, network_label)
from rules.national_politics import SWEDISH_RAIL_CONCESSION
from rules.soviet_campaign import SOVIET_CAMPAIGN_REVIEW
from rules.ground_reconnaissance import GROUND_RECCE
from rules.grand_campaign_arrivals import OB_NAVAL_READINESS, POLYARNY_LABEL, URITSKIY_ORDER
from rules.opening_setup import NAVAL_READINESS_LABELS
from rules.soviet_guards import GUARDS_CONVERSION, GUARDS_FIXED_RIFLE_SCHEDULE, GUARDS_FORMATION, SOVIET_FORMATIONS
from rules.partisans import PARTISAN_ACTION, PARTISAN_ALLOCATION
from rules.national_surrender import NATIONAL_SURRENDER
from rules.strategic_strike import STRATEGIC_STRIKE
from rules.romanian_defection import ROMANIAN_DEFECTION
from rules.national_defection import FINNISH_DECISION, FINNISH_RETREAT
from rules.ground_intelligence import GROUND_NIM, GROUND_NIM_CONTACT
from rules.campaign_victory import VICTORY_EVENT
from rules.stack_reveals import STACK_REVEAL
from rules.soviet_special_units import SPECIAL_FORCES_STRANDED, SOVIET_SKI_CONVERSION, SOVIET_SPECIAL_ACTION
from rules.terminal_supply import QM_EMPLACEMENT, QM_REPLACEMENT, QM_WEATHER_LOSSES, TERMINAL_REPLACEMENT
from rules.air_quartermaster import AIR_QM_ASSIGNMENT, AIR_QM_COMBAT, AIR_QM_FIGHTERS, AIR_QM_INTERDICTION
from rules.soviet_recovery import SOVIET_MANPOWER, SOVIET_RECOVERY, WEATHER_STAGES
from rules.soviet_fuel import BAKU_AIR_REVIEW, BAKU_LOSS
from rules.soviet_politics import OPENING_AIR_REVIEW, SOVIET_POCKET_SURRENDER
from rules.soviet_factory_reconstruction import FACTORY_RECONSTRUCTION
from rules.soviet_naval_maintenance import SOVIET_NAVAL_MAINTENANCE
from rules.water_transport import WATER_SERVICE, WATER_DAMAGE, WATER_MOVE, WATER_CARGO, WATER_KINDS
from rules.foreign_aid import FOREIGN_AID, aid_quantity
from rules.strategic_map import STRATEGIC_RAIL_MOVE, STRATEGIC_REVIEW, STRATEGIC_SWITCH
from rules.replacements import (BRANCHES, CARRIED_REDUCED, DEAD_PILE_TRANSFER, FACTORY_SRP_PRODUCTION, FINNISH_EQUIPMENT_CAPTURE,
                                OB_CAVALRY_DISBAND,
                                OB_ENGINEER_CONVERSION, OB_MECH_CONVERSION, OB_NOVEMBER_WITHDRAWAL,
                                REPLACEMENT_GROUP, SCHEDULED_SRP_RECEIPT, SRP_SHIPMENT, combat_credit, donation_amounts, rebuild_cost)
from rules.foundations import OPTIONAL_RULES_CHANGE, OPTIONAL_RULES_REGISTRY, to_fraction
from rules.initial_phase import INITIAL_TASKS, NAVAL_AIR_ASSIGNMENT
from rules.turn_progress import TURN_REMINDER
from rules.national_supply import SOURCE_ROSTER
from rules.supply_profiles import SUPPLY_AQM, SUPPLY_FUND, SUPPLY_PROFILE, SUPPLY_RAIL, SUPPLY_USE
from rules.turn_sequence import current_substep, turn_label


ACTION_LABELS = {
    TURN_REMINDER: "Turn reminder",
    SOURCE_ROSTER: "National supply sources",
    SUPPLY_PROFILE: "Supply system profile",
    SUPPLY_FUND: "Supply system funding",
    SUPPLY_RAIL: "Supply rail commitment",
    SUPPLY_USE: "Profiled supply recipient",
    SUPPLY_AQM: "Air Quartermaster priority",
    TERMINAL_REPLACEMENT: "Supply Terminal replacement",
    QM_REPLACEMENT: "Motorised Quartermaster replacement",
    "movement_order": "Movement order",
    "combat_order": "Combat order",
    "combat_carpet_bombing": "Carpet bombing",
    "naval_air_spotting": "Naval air spotting",
    "air_recovery": "Air Return",
    AIR_QM_ASSIGNMENT: "Air Quartermaster assignment",
    AIR_QM_INTERDICTION: "Air Quartermaster interdiction",
    AIR_QM_FIGHTERS: "Air Quartermaster fighter interception",
    "turn_handoff_opened": "Turn handoff opened",
    "turn_end_review": "End Player Turn review",
    "naval_air_strike": "Naval air strike",
    NAVAL_AIR_ASSIGNMENT: "Naval Cooperation Assignment",
    OPTIONAL_RULES_CHANGE: "Optional Rules",
    IDENTITY_REVIEW: "Campaign Identity and Access",
    "place": "Placement", "flip": "Counter face", "move": "Movement", "ground_supply": "Ground supply",
    "movement_profile": "Movement profile",
    "supply_batch": "Supply review", "supply_logistics": "Supply spending", "supply_collapse": "Supply collapse",
    "soviet_attack_on_finland": "National ruling",
    "swedish_transit": "Swedish transit", "swedish_dominance": "Swedish dominance",
    "national_operation": "National operations review",
    "soviet_rail_capture": "Captured Soviet rail capacity", "norway_ssf_loss": "Norway SSF loss",
    "oranienbaum_supply": "Oranienbaum barge supply", "road_of_life_review": "Road of Life",
    "soviet_rail_transfer": "Soviet strategic rail", "soviet_factory_evacuation": "Soviet factory evacuation",
    "soviet_factory_commission": "Soviet factory commissioning",
    FACTORY_SRP_PRODUCTION: "Ground factory production",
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
    GUARDS_FORMATION: "Soviet formation",
    PARTISAN_ACTION: "Soviet partisan operation",
    PARTISAN_ALLOCATION: "Partisan raid loss allocation",
    NATIONAL_SURRENDER: "Government and national surrender",
    STRATEGIC_STRIKE: "Strategic bombing and oil repairs",
    ROMANIAN_DEFECTION: "Romanian instability and defection",
    FINNISH_DECISION: "Finnish armistice decision",
    FINNISH_RETREAT: "Finnish defection ground retreat",
    "defection_warship_prize": "Defection warship prize",
    "defection_port_escape": "Defection port escape",
    "defection_transport_release": "Defection transport prize",
    GROUND_NIM: "Ground NIM search",
    GROUND_NIM_CONTACT: "Ground NIM contact",
    VICTORY_EVENT: "Barbarossa victory review",
    STACK_REVEAL: "Ground stacking marker",
    SOVIET_SPECIAL_ACTION: "Soviet special action",
    SPECIAL_FORCES_STRANDED: "Stranded Special Forces",
    QM_WEATHER_LOSSES: "German Quartermaster weather checks",
    QM_EMPLACEMENT: "Quartermaster emplacement and packing",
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
    "subzone_weather": "Subzone weather",
    "regional_ice_roll": "Regional sea ice roll",
    "regional_ice_apply": "Regional sea ice markers",
    "air_readiness": "Air readiness",
    "air_transfer": "Air transfer",
    "air_transport": "Airlift",
    "air_supply": "Air supplies",
    "airbase_operation": "Airbase operation",
    POSITIONAL_AA_TRANSFER: "Positional AA redistribution",
    "naval_task_group": "Naval task group",
    "sea_route_review": "Sea-zone route",
    "naval_spotting": "Naval spotting",
    "river_qm_interdiction": "River Quartermaster interdiction",
    "terminal_qm_carriage": "Supply Terminal transport",
    "naval_transit": "Naval transit combat",
    "carrier_air_operation": "Carrier air operations",
    "naval_division_round": "Divisional transit combat",
    "naval_division_split": "Damaged division split",
    "naval_port_service": "Naval port work",
    NRP_EVENT: "Naval repair points",
    OB_NAVAL_READINESS: "Scheduled naval readiness",
    "naval_refuel": "Port refueling",
    "naval_reorganize": "Naval task-group reorganization",
    "naval_ras": "Oiler operations",
    "close_air_support": "Close air support",
    "airbase_strike": "Airbase attack",
    "naval_cargo": "Convoy cargo",
    "amphibious_evacuation": "Amphibious evacuation",
    "convoy_engagement": "Convoy scattering",
    "air_asw": "Air anti-submarine warfare",
    "naval_dispersal": "Dispersed naval divisions",
    "submarine_patrol": "Submarine patrol",
    "airborne_plan": "Airborne plan",
    "airborne_drop": "Airborne landing",
    "airborne_assault_result": "Occupied-hex airborne assault",
    "airborne_surprise": "Airborne tactical surprise",
    "ground_surprise": "Ground tactical surprise",
    "sea_ice_survival": "Sea-ice survival",
    "sea_ice_thaw": "Sea-ice thaw losses",
    "naval_gunfire": "Naval gunfire",
    "coastal_fire": "Coastal defence fire",
    "infrastructure_strike": "Operational bombing",
    "yard_repair": "Rail marshalling-yard repair",
    "port_repair": "Port repair",
    "air_arp_post": "Aircraft loss credit",
    "air_arp_receipt": "Air replacement receipt",
    "air_arp_transfer": "Air replacement transfer",
    AIR_DEAD_TRANSFER: "Aircraft dead-pool transfer",
    ARP_INFANTRY_CONVERSION: "Air-to-infantry replacement conversion",
    FOREIGN_AID: "Foreign aid",
    STRATEGIC_REVIEW: "Strategic map review",
    STRATEGIC_SWITCH: "Strategic map switch",
    STRATEGIC_RAIL_MOVE: "Strategic rail",
    SOVIET_AIR_PRODUCTION: "Soviet aircraft production",
    "air_arp_schedule": "Scheduled air replacement receipt",
    "air_wing_allowance": "Air Wing Allowance",
    "air_rebuild": "Aircraft rebuild",
    "reinforcement_arrival": "Reinforcement arrival",
    "infantry_air_stock": "Infantry SRP airbase stock",
    "air_aa_review": "Air defense AA",
    "organic_aa_destroyed": "Organic AA destruction",
    "air_atac_review": "Air-to-air combat",
    "initiative_check": "Initiative", "opening_ur": "Opening fortified region",
    "reaction_overrun": "Cleared overrun",
    "combat_decisive": "Decisive combat result",
    "ground_overrun": "Ground overrun",
    "replacement_post": "Combat SRP review",
    REPLACEMENT_GROUP: "Grouped combat SRP review",
    "replacement_rebuild": "Ground rebuild",
    "replacement_donation": "Ground SRP donation",
    SCHEDULED_SRP_RECEIPT: "Scheduled ground SRP receipt",
    FINNISH_EQUIPMENT_CAPTURE: "Finnish captured equipment",
    OB_CAVALRY_DISBAND: "Soviet cavalry disbanding",
    OB_NOVEMBER_WITHDRAWAL: "Soviet November withdrawal",
    OB_MECH_CONVERSION: "Soviet mechanised conversion",
    OB_ENGINEER_CONVERSION: "Soviet engineer conversion",
    SRP_SHIPMENT: "Ground SRP delivery",
    DEAD_PILE_TRANSFER: "Dead pile transfer",
    "stack_move": "Stack movement",
    "motor_breakdown": "Motor breakdown",
    "motor_restore": "Restored motorisation",
    "rail_work": "Railway work",
    "rail_move": "Rail movement",
    FIELD_EVENT: "Field fortification",
    FORT_STATUS: "Coastal or port fortification",
    PORT_RESTORATION: "Captured port restoration",
    PORT_SHIPPING: "Captured shipping",
    CAPACITY_EVENT: "Rail capacity ruling",
    INVADED_RAIL_YARD: "Invaded rail yard",
    INVADED_RAIL_NETWORK: "Invaded railway network",
    WATER_SERVICE: "Ferry service ruling",
    WATER_DAMAGE: "Ferry damage or repair",
    WATER_MOVE: "Ferry movement",
    WATER_CARGO: "Ferry cargo",
}


def escort_history_lines(payload):
    escorts = payload.get("escorts", ())
    if not escorts:
        return []
    names = {row["unit_id"]: row["before"]["name"] for row in payload["counter_changes"]}
    return [f"{names[uid]} with {names[escort['leader']]} · {result['roll']['value']} on 1D10 · {result['effect']}"
            for escort in escorts for uid, result in escort["members"].items()] + [
                "R16a 10.L.11.d, printed p78 / PDF p80, and C16 p11"]


def storm_cargo_details(entry):
    removed = {item["unit_id"]: item["before"] for item in counter_changes(entry) if item["after"] is None}
    result = []
    for barge in removed.values():
        cargo = barge.get("landing_barge_cargo", {}).get("cargo", {})
        if cargo.get("kind") == "unit":
            passenger = removed[cargo["unit_id"]]
            result.append(f"{barge['name']} lost {passenger['name']} without combat replacements.")
        elif cargo.get("kind") == "stock":
            result.append(f"{barge['name']} lost {cargo['lp_thirds']} LP thirds and {cargo['gsp']} GSP.")
    if result:
        result.append("R16a 3.A.5.d.iv.3.e, printed p14 / PDF p16.")
    return result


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
        self.redo_button.setToolTip(entries[history_action_index(history, True)]["description"] if cursor < len(entries)
                                 else "No undone actions to redo.")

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
        if entry["kind"] == IDENTITY_REVIEW:
            turn, index = payload["window"]
            when = "at the start" if index == -1 else f"Player Turn {index + 1}"
            lines.append(f"Game Turn {turn} · {when} · {payload['nation']}")
            if payload["operation"] == "allegiance":
                lines.append(f"Allegiance {payload['side'].title()} · controller {payload.get('player_id') or 'automatic when assigned'}")
            elif payload["operation"] == "access":
                key = self.view.mapped_hex_reference(tuple(payload["key"]))
                decision = "permitted" if payload["allowed"] else "denied"
                lines.append(f"{key} · {payload['mode'].title()} {decision} for this Game Turn")
            lines.extend((payload["source"], payload["ruling"]))
        if isinstance(payload, dict) and isinstance(chart := payload.get("chart"), dict) and "manual_column" in chart:
            ruling = " · player-selected column" if chart["manual_column"] else ""
            lines.append(f"CRT {chart['column']} · die face {chart['die_face']} · "
                         f"DRM {chart['modifier']:+d} · row {chart['row']} → {chart['result']}{ruling}")
            if factors := chart.get("factors"):
                lines.append(f"Adjusted strength used · {factors['attack']} attack / {factors['defence']} defence")
                breakdown = ", ".join(f"{label} {drm:+d}" for label, drm in factors["modifiers"] if drm)
                if breakdown:
                    lines.append(f"Calculated DRMs · {breakdown}")
                if factors["bai"]:
                    lines.append(f"Reviewed BAI · {factors['bai_source']}")
                if factors.get("heavy_aa"):
                    lines.append(f"{len(factors['heavy_aa'])} defending Heavy AA counters deployed as anti-tank")
                if factors.get("ade_ready"):
                    lines.append(f"National armour defence · {factors['ade_source']}")
                if factors.get("at_terrain_scale") is not None:
                    lines.append(f"Defending AT terrain ×{factors['at_terrain_scale']} · {factors['at_terrain_source']}")
                for side, nation in factors["contingent_leads"].items():
                    label = self.view.campaign_identity().nations.get(nation, {}).get("name", nation)
                    lines.append(f"{side} full-strength contingent · {label}")
            if fort := chart.get("field_fortification"):
                lines.append(f"Field works Level {fort['level']} · {fort['applied']} effective field levels + "
                             f"{fort['other_equivalent']} other levels · {fort['ruling']}")
            if batteries := chart.get("coastal_ammunition"):
                lines.append(f"{len(batteries)} isolated coastal batteries expended their ammunition in ground combat.")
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
        lines.append(f"Instance {entry['unit_id']}" if "unit_id" in entry else self.event_details(entry, view=self.view))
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
    def event_details(entry, *, view=None):
        def hex_reference(key):
            return view.mapped_hex_reference(tuple(key)) if view is not None else " ".join(map(str, key))

        payload = entry["payload"]
        if entry["kind"] == "terminal_qm_carriage":
            origin, destination = (hex_reference(payload[key]) for key in ("site", "destination"))
            movement = f"{origin} → {destination}" if origin != destination else origin
            mode = "River Quartermasters" if payload.get("river") else "Motorised Quartermasters"
            return f"{entry['description']}\n{mode} · {movement}\n{payload['ruling']}"
        if entry["kind"] == "river_qm_interdiction":
            parts = [entry["description"], f"{payload['zone']} · {hex_reference(payload['exposed'])}",
                     f"Convoy spotting {payload['adjusted']} · {payload['result']}"]
            if payload["spotted"]:
                parts.append(f"{payload['range']} range · Protection 1 · {payload['damage_sp']} SP damage")
                if "fire_assignments" in payload:
                    count = len(payload["fire_assignments"])
                    parts.append(f"Firing ships {count} · Interference DRM {payload['interference_drm']:+d}")
            return "\n".join([*parts, payload["ruling"]])
        sea = payload.get("gunnery_sea") if isinstance(payload, dict) else None
        sea_gunnery = f"{sea} seas · gunnery −{100 * (1 - GUNNERY_SEA_SCALE[sea])}%" if sea in GUNNERY_SEA_SCALE else None
        if entry["kind"] == TURN_REMINDER:
            turn, player, phase = payload["window"]
            return (f"{entry['description']}\nGame Turn {turn} · Player Turn {player + 1} · "
                    f"{phase.replace('_', ' ')}\nManual checklist acknowledgment")
        if entry["kind"] == SOURCE_ROSTER:
            return "\n".join([entry["description"], payload["citation"],
                              *(f"{city['name']} · {city['size']}" for city in payload["cities"])])
        if entry["kind"] == STRATEGIC_REVIEW:
            if payload["operation"] == "base":
                base = payload["base"]
                source = base["map_source"]
                evidence = f"{base['zone']} · {base['printed_reference']} · {source['edition']} · FBSZ{source['segment']}"
            elif payload["operation"] == "approach":
                evidence = f"{payload['base_id']} · R16a 18.F.5, printed p171 / PDF p173"
            else:
                evidence = (f"{payload['high_hexes']} high-capacity and {payload['low_hexes']} low-capacity strategic hexes "
                            f"· {payload['gauge']} gauge · {payload['network']}")
            return "\n".join((entry["description"], evidence, payload["ruling"]))
        if entry["kind"] == STRATEGIC_SWITCH:
            detail = "Location, basing and movement unchanged" if payload["notified"] else "Counter removed"
            if loss := payload.get("naval_group_loss"):
                detail += f" · {len(loss['after']['members'])} remaining in {loss['after']['name']}"
            return "\n".join((entry["description"], detail, payload["ruling"], "R16a 18.A.5, printed p169 / PDF p171"))
        if entry["kind"] == STRATEGIC_RAIL_MOVE:
            networks = ", ".join(payload["capacity_charges"])
            return "\n".join((entry["description"], " → ".join(payload["path"]),
                              f"{payload['points']} rail points at {payload['rate']} per MP · {payload['capacity_sp']} SP · {networks}",
                              payload["ruling"], "R16a 18.F.1.b, printed p170 / PDF p172"))
        if entry["kind"] == SUPPLY_AQM:
            route = []
            for leg in (*payload.get("upstream", ()), payload):
                route.extend(leg["path"] if not route or route[-1] != leg["path"][0] else leg["path"][1:])
            return "\n".join((entry["description"], " → ".join(hex_reference(site) for site in route),
                              payload["ruling"], "R16a 15.L.4.a.iii, printed p123 / PDF p125"))
        if entry["kind"] in (SUPPLY_PROFILE, SUPPLY_FUND, SUPPLY_RAIL, SUPPLY_USE):
            return "\n".join(filter(None, (entry["description"], payload["ruling"], payload.get("route"))))
        if entry["kind"] in ("air_recovery", "turn_end_review"):
            source = ("R16a 6.3.f and 8.B.5, printed pp35, 47 / PDF pp37, 49"
                      if entry["kind"] == "air_recovery"
                      else "R16a 6.3.g and 16.A.3.d, printed pp35, 132 / PDF pp37, 134")
            details = [entry["description"], payload["ruling"], source]
            if route := payload.get("return_aa"):
                details.append("R16a 8.J and 12.D, printed pp56, 86 / PDF pp58, 88")
                for contact in route["contacts"]:
                    key = tuple(route["path"][contact["index"]])
                    site = view.mapped_hex_reference(key) if view else str(key)
                    details.append(f"{site} · contact {contact['locate']['value']} · {contact['strength']} AA · {contact['result']}")
            if entry["kind"] == "turn_end_review":
                details.append(f"{len(payload['expiring_searches'])} non-phasing naval intelligence searches expire on advance.")
            return "\n".join(details)
        if entry["kind"] in ("combat_order", "combat_carpet_bombing"):
            details = [entry["description"], payload.get("ruling"), "R16a 6.3.c, printed p35 / PDF p37"]
            if paths := payload.get("los_paths"):
                details.append("Replacement LOS · R16a 15.A.30 and 15.H.1.b, printed pp114, 119 / PDF pp116, 121")
                for path in paths.values():
                    details.append(" → ".join(view.mapped_hex_reference(tuple(key)) if view else str(tuple(key)) for key in path))
            if entry["kind"] == "combat_carpet_bombing":
                details.append("R16a 8.H.7.e, printed p55 / PDF p57")
            return "\n".join(filter(None, details))
        if entry["kind"] == "naval_gunfire" and (bombardments := recorded_bombardments(payload)):
            lines = [entry["description"], payload["ruling"]]
            if sea_gunnery:
                lines.append(sea_gunnery)
            labels = {"rail": "Railway", "port": "Port", "coastal_battery": "Coastal battery", "airbase": "Airbase",
                      "ship_in_port": "Ship in port"}
            for attack in bombardments:
                result = ("Rail break" if attack["hits"] else "Rail intact") if attack["target"] == "rail" else (
                    f"{attack['hits']} hits")
                allocation = f" · {attack['points']} points" if "points" in attack else ""
                label = attack.get("facility") or labels[attack["target"]]
                if attack["target"] == "airbase":
                    result = f"{attack['airbase_hits']} hits · {len(attack['ground_changes'])} based-aircraft steps lost"
                if attack["target"] == "ship_in_port":
                    label = attack["ship_before"]["name"]
                    hits = sum(shot["hits"] + shot["critical_hits"] for shot in attack["shots"])
                    result = f"{attack['hits']} attempts · {hits} hull hits"
                    if reply := attack.get("reply"):
                        result += f" · return fire {reply['permission']} ({reply['hits'] + reply['critical_hits']} hull hits)"
                lines.append(f"{label} · {hex_reference(attack['site'])}{allocation} · {result}")
            for loss in payload.get("carrier_losses", ()):
                check = loss["check"]
                outcome = f"aircraft-loss check {check['result']}" if check else "carrier sunk"
                lines.append(f"{outcome} · {len(loss['changes'])} embarked aircraft counters affected")
            return "\n".join([*lines, "R16a 13.Q.4.a, printed p. 94 / PDF p. 96"])
        if entry["kind"] == "naval_gunfire" and sea_gunnery:
            return "\n".join([entry["description"], payload["ruling"], sea_gunnery, "R16a 3.A.5.d.iv, printed p. 14 / PDF p. 16"])
        if entry["kind"] == "naval_air_strike":
            details = [entry["description"], payload["ruling"], "R16a 8.K.4.d and 8.L, printed pp57–58 / PDF pp59–60"]
            fire = (payload.get("defense") or {}).get("aa_fire") or {}
            if access := fire.get("icebreaker_access"):
                details.append(f"Ship AA NEM {fire['nem']:+d} · fully replenished with {access['marker']} · "
                               f"W-line {access['distance']} hexes away · R16a 3.B.5.b.ii–iii")
            if wingmen := payload.get("wingmen"):
                names = {change["unit_id"]: change["before"]["name"] for change in payload["counter_changes"]}
                for uid, member in wingmen.items():
                    die = member.get("locate")
                    details.append(f"{names[uid]} · Location {die['value']}" if die else f"{names[uid]} · Escort")
            if cap := (payload.get("defense") or {}).get("cap"):
                outcomes = payload["defense"]["formation"]["result"]["outcomes"]
                for uid, patrol in cap.items():
                    name = next(change["before"]["name"] for change in payload["counter_changes"] if change["unit_id"] == uid)
                    result = outcomes[uid]
                    status = "eliminated" if not result["steps"] else f"returned ({result['return']})" if result["return"] else "on patrol"
                    details.append(f"CAP · {name} · {patrol['zone']} · {status}")
                details.append("R16a 8.K.4.e and 11.B–C, printed pp57, 81–83 / PDF pp59, 83–85")
            return "\n".join(details)
        if entry["kind"] in ("movement_order", "naval_air_spotting"):
            if entry["kind"] == "movement_order" and payload["operation"] == "naval_raid":
                lines = [entry["description"], payload["ruling"]]
                for force in payload["forces"].values():
                    lines.append(f"{force['type']} · {force['method']} · {force['distance']} hexes · Location {force['locate']['value']}")
                    for flight in force.get("wingmen", {}).values():
                        if die := flight.get("locate"):
                            lines.append(f"{flight['type']} · {flight['distance']} hexes · Location {die['value']}")
                        else:
                            lines.append(f"{flight['type']} · {flight['distance']} hexes · Escort")
                lines.append("R16a 8.K.3–4 and 9.H, printed pp57, 63 / PDF pp59, 65")
                return "\n".join(lines)
            source = "R16a 6.3.b · printed pp34–35 / PDF pp36–37"
            if entry["kind"] == "naval_air_spotting":
                source = "R16a 8.K.3–4.c and 9.I.10 · printed pp57, 65 / PDF pp59, 67"
            return "\n".join(filter(None, (entry["description"], payload.get("ruling"), source)))
        if entry["kind"] == NAVAL_AIR_ASSIGNMENT:
            lines = [entry["description"], payload["ruling"], "R16a 6.3.a.iii and 8.K · printed pp34, 57 / PDF pp36, 59"]
            if payload["range_band"]:
                lines.append(f"Spotting range · {payload['range_band']}")
            if payload["zone"]:
                lines.append(f"Starting sea zone · {payload['zone']}")
            return "\n".join(lines)
        if entry["kind"] == OPTIONAL_RULES_CHANGE:
            before = payload["before_turn"]["rules_profile"]["options"]
            after = payload["after_turn"]["rules_profile"]["options"]
            lines = [turn_label(payload["after_turn"])]
            for key, spec in OPTIONAL_RULES_REGISTRY.items():
                if before[key] != after[key]:
                    old, new = (("On" if value else "Off") if type(value) is bool else value.replace("_", " ").title()
                                for value in (before[key], after[key]))
                    lines.append(f"{spec['name']} · {old} → {new} · R16a {spec['source']['rule']}")
            return "\n".join(lines)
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
            if payload["target"] in GUARDS_FIXED_RIFLE_SCHEDULE:
                _, page = GUARDS_FIXED_RIFLE_SCHEDULE[payload["target"]]
                source = f"Soviet OB v1.7 · printed p{page} / PDF p{page + 1}"
            elif payload["target"] in ("LaGG-3/4", "IL-2"):
                source = "Soviet OB v1.7 · printed pp5, 42 / PDF pp6, 43"
            return "\n".join((entry["description"], payload["ruling"], source))
        if entry["kind"] == GUARDS_FORMATION:
            spec = SOVIET_FORMATIONS[payload["recipe"]]
            page = spec["page"]
            lines = [entry["description"], payload["ruling"], f"Soviet OB v1.7 · printed p{page} / PDF p{page + 1}"]
            for branch in ("artillery", "infantry"):
                if spec.get(branch, "0") != "0":
                    lines.append(f"{spec[branch]} {branch.title()} SRP · {payload['theatre']}")
            return "\n".join(lines)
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
            if payload["operation"] in ("petsamo", "finnish_neutrality"):
                return "\n".join((entry["description"], f"{len(payload['territory'])} recorded hexes",
                                  payload["ruling"], "R16a 17.C.3.e.vi.5 · printed p143 / PDF p145"))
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
        if entry["kind"] == FINNISH_DECISION:
            return "\n".join((entry["description"], payload["ruling"],
                              f"{len(payload['dispositions'])} unit dispositions · {len(payload['pending_separation'])} separation orders",
                              "R16a 17.B.4 and 17.C.3.e.vi · printed pp138, 143 / PDF pp140, 145"))
        if entry["kind"] == FINNISH_RETREAT:
            return "\n".join((entry["description"], payload["ruling"], ", ".join(payload["effects"]),
                              "R16a 17.B.4.c and 10.G.2 · printed pp138, 75 / PDF pp140, 77"))
        if entry["kind"] in (GROUND_NIM, GROUND_NIM_CONTACT):
            return "\n".join((entry["description"], payload["ruling"], "R16a 2.K.6 · printed p11 / PDF p13 · C16 p15"))
        if entry["kind"] == VICTORY_EVENT:
            if payload.get("method") == "agreed":
                return "\n".join((entry["description"], payload["result"], payload["terms"], payload["ruling"],
                                  "R16a 19.A.2.e · printed p173 / PDF p175"))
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
            lines = [entry["description"]]
            if arsenal := payload.get("arsenal"):
                lines.append(f"Reviewed naval-gun (N) arsenal · {hex_reference(arsenal['site'])}")
            return "\n".join((*lines, payload["ruling"],
                              "R16a 4.F.2.b and 17.C.10.l.iii · printed pp23, 162 / PDF pp25, 164"))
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
            if payload.get("capture_id"):
                if since := payload.get("isolated_since"):
                    destination = f"Local factory stock · isolated since Game Turn {since}"
                else:
                    start = tuple(payload["rail_path"][0])
                    source = view.mapped_hex_reference(start) if view else start
                    destination = f"German national pool · high-capacity railway from {source}"
                return "\n".join((entry["description"], destination, payload["ruling"],
                                  "R16a 4.F.2–3 and 17.C.10.g.vi, printed pp23, 159 / PDF pp25, 161"))
            return "\n".join((entry["description"], f"Reviewed capacity {payload['basis']} SRP · posted {payload['credit']} SRP",
                              payload["ruling"],
                              "R16a 4.F.2–3 and 17.C.10.g.i–iii, i.i.1 and k.ii.1.c · printed pp23, 158, 160–161 / PDF pp25, 160, 162–163"))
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
            label = payload["zone"] if payload["operation"] == "anchor" else " ↔ ".join(payload["zones"])
            if water := payload.get("water"):
                label += f" · {water}"
            return "\n".join((label, payload["ruling"]))
        if entry["kind"] == "nim_contact" and payload["operation"] == "submarine":
            return "\n".join((entry["description"], f"Submarine contact | {payload['zone']}", payload["ruling"],
                              "R16a 9.I.11.b, printed p66 / PDF p68 | C16 p20"))
        if entry["kind"] == "naval_spotting":
            from rules.naval_spotting import floatplane_drm

            lines = [entry["description"], f"{payload['zone']} · {payload['adjusted']} · {payload['result']}", payload["ruling"]]
            if search := payload.get("search_modifier"):
                lines.append(f"Search Mode +{search}")
            if floats := payload.get("floatplane_ships"):
                lines.append(f"Ship floatplanes +{floatplane_drm(floats)} · R16a 13.P.1.a")
            if reply := payload.get("reciprocal"):
                lines.append(f"Reciprocal · {reply['adjusted']} · {reply['result']}")
                if search := reply.get("search_modifier"):
                    lines.append(f"Reciprocal Search Mode +{search}")
                if floats := reply.get("floatplane_ships"):
                    lines.append(f"Reciprocal ship floatplanes +{floatplane_drm(floats)} · R16a 13.P.1.a")
            return "\n".join((*lines, "R16a 9.I.1, printed pp63–64 / PDF pp65–66 · C16 p19"))
        if entry["kind"] == "naval_division_split":
            before = payload["before_groups"][payload["primary"]]
            detached = payload["after_groups"][payload["division"]]
            names = ", ".join(change["before"]["name"] for change in payload["counter_changes"])
            return "\n".join((entry["description"], f"{before['name']} | {names}", f"{detached['fuel']} SMA remaining",
                              payload["ruling"], "R16a 13.F.1.g, printed p88 / PDF p90"))
        if entry["kind"] == "naval_division_round":
            groups = payload["before_groups"]
            lines = [entry["description"], payload["ruling"]]
            if sea_gunnery:
                lines.append(sea_gunnery)
            if payload.get("torpedo_sea") == "Stormy":
                lines.append("Stormy seas halve torpedo factors · R16a 3.A.5.d.iv.3.b")
            for joined in payload["joins"]:
                for gid in joined:
                    lines.append(f"{groups[gid]['name']} joined at {payload['bands'][gid]} range")
            for retreat in payload["retreats"]:
                lines.append(f"{groups[retreat['group']]['name']} · {retreat['result']} · screen {retreat['screen']:+d}")
            for shot in payload["shots"]:
                name = payload["counters"][shot["target"]]["name"]
                lines.append(f"{name} · gunnery {shot['result']} · {shot['hits']} hits · DRM {shot['drm']:+d}")
            if any(shot.get("floatplane_drm") for shot in payload["shots"]):
                launches = len(set(payload["floatplane_paid"]) - set(payload["prior_floatplanes"]))
                lines.append(f"Code F fall-of-shot +1 | {launches} SMA spent this round | R16a 13.P.1.c")
            for shot in payload["torpedoes"]:
                name = payload["counters"][shot["target"]]["name"]
                lines.append(f"{name} · torpedoes · {shot['hits']} hits")
            if payload.get("scattering"):
                lines.append(f"Convoy screening · {payload['screened_rounds']} qualifying rounds")
            lines.append("R16a 9.G and 13.D–K, printed pp63, 87–90 / PDF pp65, 89–92")
            return "\n".join(lines)
        if entry["kind"] == "naval_transit":
            lines = [entry["description"], f"Round {payload['round']} · {payload['range']} range", payload["ruling"]]
            if sea_gunnery:
                lines.append(sea_gunnery)
            if payload.get("torpedo_sea") == "Stormy":
                lines.append("Stormy seas halve torpedo factors · R16a 3.A.5.d.iv.3.b")
            for shot in payload["shots"]:
                lines.append(f"{payload['before_groups'][shot['group']]['name']} · {shot['result']} · {shot['hits']} hits")
                if shot.get("floatplane_drm"):
                    lines.append("Code F fall-of-shot +1")
                if calculation := shot.get("calculation"):
                    if "sources" in calculation:
                        lines.append(f"Pooled gunnery {calculation['effective']} | net {shot['net']} after protection")
                        continue
                    lines.append(f"Gunnery after hull damage {calculation['damage_adjusted']} · "
                                 f"range ×{calculation['range_factor']} · ship matchup ×{calculation['target_factor']} · "
                                 f"ammunition ×{calculation['ammunition_factor']} · effective {calculation['effective']} · "
                                 f"net {shot['net']} after protection")
            if any(shot.get("floatplane_drm") for shot in payload["shots"]):
                launches = len(set(payload["floatplane_paid"]) - set(payload["prior_floatplanes"]))
                lines.append(f"Code F launches | {launches} SMA spent this round | R16a 13.P.1.c")
            lines.append("R16a 13.A–J and 13.N, printed pp87–92 / PDF pp89–94 · C16 pp19, 22")
            return "\n".join(lines)
        if entry["kind"] == OB_NAVAL_READINESS:
            before = payload["counter_changes"][0]["before"]
            readiness = NAVAL_READINESS_LABELS[before["naval_readiness"]]
            transfer = f"\nScheduled transfer to {POLYARNY_LABEL} via Naval Task Groups" if (
                payload["opening_id"] == URITSKIY_ORDER.opening_id) else ""
            return f"{entry['description']}\n{readiness} → Operational{transfer}\n{payload['ruling']}"
        if entry["kind"] == NRP_EVENT:
            if payload["operation"] == "receipt":
                detail = f"{payload['nation']} · {payload['points']} NRP · {payload['reference']}"
            elif payload["operation"] == "restore_barge":
                return "\n".join((entry["description"], f"{payload['nation']} · {payload['points']} NRP",
                                  payload["ruling"], "R16a 9.K.5.b · printed p71 / PDF p73"))
            else:
                year, month = payload["month"]
                detail = f"{payload['nation']} · {payload['facility']} · {year:04d}-{month:02d} · ½ NRP"
            return "\n".join((entry["description"], detail, payload["ruling"],
                              "R16a 16.C.1 and 16.C.2.c · printed p135 / PDF p137"))
        if entry["kind"] == "naval_port_service":
            change = payload["counter_changes"][0]
            work = change["after"].get("naval_port_work")
            lines = [entry["description"], f"{payload['port_type']} · {payload['facility']}", payload["ruling"]]
            if work:
                if work["kind"] == "dockyard":
                    schedule = (f"{work['ready'] - work['start'][0]} paid repair turns" if work.get("paid_calendar")
                                else f"ready game turn {work['ready']}")
                    lines.append(f"2D10 sum {payload['roll']['value']} · {schedule}")
                elif work["kind"] == "emergency_dockyard":
                    lines.append(f"1 FP from {payload['major_owner']} · capacity committed · ready Game Turn {work['ready']}")
                elif work["kind"] == "fuel_damage":
                    lines.append(f"Ready Game Turn {work['ready']}")
                else:
                    lines.append("Completes after one full naval segment")
            if "nrp_paid_turns" in payload:
                required = change["before"]["naval_port_work"]
                lines.append(f"{required['ready'] - required['start'][0]} paid repair turns completed")
            if repair := change["after"].get("naval_emergency_repair"):
                lines.append(f"90% capability · return by Game Turn {repair['return_by']}")
            return "\n".join((*lines, "R16a 13.M–N, 15.X.6–7 and 16.C.2.c · PDF pp93–94, 131–132, 137–138"))
        if entry["kind"] == "naval_refuel":
            before, after = payload["before_group"], payload["after_group"]
            work = after.get("refueling") or before["refueling"]
            lines = [entry["description"], f"{payload['port_type']} · {payload['facility']}",
                     f"{work['points']} FP · {before['fuel']} to {work['full_fuel']} SMA"]
            if payload.get("small_nsp"):
                lines.append("Small Port allowance · one NSP in a full naval segment")
            if grace := (work.get("fuel_restriction") or {}).get("grace_port"):
                lines.append(f"Continental grace period · {grace} capacity")
            if nation := work.get("fuel_nation"):
                lines.append(f"Delivered FP stock · {nation}")
            return "\n".join((*lines, payload["ruling"], "R16a 15.I.4 and 15.X.6–7 · C16 p23"))
        if entry["kind"] == "air_asw" and payload.get("winter_line"):
            result = payload["effect"]
            details = ["W-line SSF detection −1 · R16a 3.B.5.b.i.2.f"]
            if result["detected"]:
                details.append("W-line air attack +2 · R16a 3.B.5.b.i.2.c")
            return "\n".join([entry["description"], payload["ruling"], *details])
        stormy_torpedoes = (entry["kind"] == "submarine_patrol"
                            and (payload.get("torpedo_environment") or {}).get("sea") == "Stormy")
        if entry["kind"] == "submarine_patrol" and (
                payload.get("nim_contact") or "escort_asw_points" in payload or payload.get("winter_line") or stormy_torpedoes):
            lines = [entry["description"], payload["ruling"]]
            if payload.get("nim_contact"):
                lines.append(f"Submarine already spotted by naval intelligence | {payload['zone']} | R16a 9.I.11.b")
            if payload.get("operation") in ("detect", "asw"):
                lines.append(f"Surface ASW {payload['drms']['asw']} points | {payload['result']}")
                if payload["drms"].get("escort_group"):
                    lines.append("Escort/Support Group +1 | R16a 9.A.4.d")
            if payload.get("winter_line") and payload["operation"] in ("detect", "attack"):
                action = "SSF detection" if payload["operation"] == "detect" else "SSF torpedoes"
                lines.append(f"W-line {action} −1 · R16a 3.B.5.b.i.2.f")
            if stormy_torpedoes:
                lines.append(f"Stormy sea halves torpedo factors · {payload['factors']} after modifiers · R16a 3.A.5.d.iv.3.b")
            return "\n".join(lines)
        if entry["kind"] == "naval_reorganize":
            groups = [f"{group['name']} · {len(group['members'])} ships · {group['fuel']} SMA"
                      for group in payload["after_groups"].values()]
            return "\n".join((entry["description"], *groups, payload["ruling"], "R16a 9.A.2, printed p61 / PDF p63"))
        if entry["kind"] == "naval_ras":
            lines = [entry["description"]]
            if payload["operation"] == "capital_transfer":
                lines.append(f"{payload['delivered']} SMA delivered · {payload['source_debit']} SMA spent by the supplying ship")
                return "\n".join((*lines, payload["ruling"], "R16a 15.X.7.c–d, printed p130 / PDF p132"))
            stock = payload["counter_changes"][0]["after"]["naval_oiler"]["fuel"]
            lines.append(f"Oiler stock remaining · {stock} FP")
            if payload["operation"] == "transfer":
                lines.append(f"{payload['points']} FP transferred · {payload['smp']} SMP · {payload['sea']}")
                for uid, balance in payload.get("ship_fuel_after", {}).items():
                    ship = view.units.get(uid, {}) if view else {}
                    lines.append(f"{ship.get('name', 'Receiving ship')} · {balance} SMA after transfer")
            return "\n".join((*lines, payload["ruling"], "R16a 15.X.7.b, printed p130 / PDF p132 · C16 pp14, 19"))
        if entry["kind"] == "airbase_strike":
            return "\n".join((entry["description"], f"{payload['points']} bombing factors · {len(payload['ground_changes'])} based-aircraft steps lost",
                              payload["ruling"], "R16a 8.F.2.d and 8.G.1/2.d · PDF pp51–52"))
        if entry["kind"] == "infrastructure_strike" and payload["target_kind"] in BAI_KINDS:
            area = ", ".join(view.mapped_hex_reference(tuple(site)) if view else str(tuple(site)) for site in payload["bai_area"])
            return "\n".join((entry["description"], f"{payload['points']} delivered operational bombing factors",
                              area, payload["ruling"], "R16a 8.G.2.i, printed pp51–52 / PDF pp53–54"))
        if entry["kind"] == "infrastructure_strike" and payload["target_kind"] == "yard":
            detail = f"{payload['points']} bombing factors · {payload['yard_hits']} SP capacity damage"
            lines = [entry["description"], detail]
            if payload["yard_break"]:
                lines.append("Rail break for the Player Turn of the strike")
            return "\n".join((*lines, payload["ruling"], "R16a 8.G.2.b · PDF p52"))
        if entry["kind"] == "infrastructure_strike":
            if strike := payload.get("bridge_strike"):
                target = view.mapped_hex_reference(tuple(strike["end"])) if view else tuple(strike["end"])
                detail = f"Other bank {target} · {strike['prior_hits']} → {strike['hits']} bridge hits"
                rule = "R16a 8.G.2.e, printed p51 / PDF p53"
            elif strike := payload.get("river_strike"):
                detail = f"{strike['water']} · {payload['points']} adjusted bombing factors"
                rule = "R16a 8.G.2.f and 14.H.13, printed pp51, 107 / PDF pp53, 109"
            elif strike := payload.get("facility_strike"):
                detail = f"{strike['facility']} · {strike['applied_hits']} applied hits · {2 * strike['applied_hits']} SP capacity penalty"
                checks = strike.get("ship_checks", {})
                for change in payload["counter_changes"]:
                    if check := checks.get(change["unit_id"]):
                        before, after = change["before"], change["after"]
                        rolls = ", ".join(str(die["value"]) for die in check["rolls"])
                        outcome = ("destroyed" if after is None else
                                   f"{after.get('naval_hits', 0) - before.get('naval_hits', 0)} extra hull hits")
                        detail += f"\n{before['name']} · {rolls} · {outcome}"
                rule = "R16a 8.G.2.k, printed p52 / PDF p54"
            elif payload.get("battery_strike"):
                detail = f"{payload['points']} delivered bombing factors · one level suppressed for each pair of hits"
                rule = "R16a 8.G.2.m, printed p52 / PDF p54"
            else:
                detail, rule = "", ""
            if detail:
                return "\n".join((entry["description"], detail, payload["ruling"], rule))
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
            if sea == "Stormy":
                lines.append("Stormy seas halve Level 1 gunnery" if payload["level"] == 1 else
                             "Stormy seas reduce the firing level by one" if payload["level"] else "Stormy seas")
            if (payload.get("torpedoes") or {}).get("sea") == "Stormy":
                lines.append("Stormy seas halve coastal torpedo factors · R16a 3.A.5.d.iv.3.b")
            if exception := coastal_range_exception(payload.get("ob_battery"), "front"):
                lines.append(f"{payload['long_range']} long / {payload['level']} short effective levels · {exception.reference}")
            for shot in payload["shots"]:
                lines.append(f"{shot['range']} range · {payload['targets'][shot['target']]['name']} · {shot['hits']} hits")
            return "\n".join((*lines, "R16a 4.A.3 and 13.J, printed pp19, 89–90 / PDF pp21, 91–92"))
        if entry["kind"] == "close_air_support":
            where = hex_reference(payload["site"])
            details = [entry["description"], f"{where} · terrain multiplier {payload['terrain_multiplier']}"]
            defense = payload.get("defense") or {}
            if formation := defense.get("formation"):
                names = {change["unit_id"]: change["before"]["name"] for change in payload["counter_changes"]}
                result = formation["result"]
                details.append(f"{'Night' if formation['plan'].get('night') else 'Daylight'} · fighter ratio DRM {result['ratio']:+d}")
                for engagement in result["engagements"]:
                    details.append({1: "Air superiority against escorts", 2: "Escorts against bomber destroyers",
                                    3: "Bomber destroyers against mission aircraft"}[engagement["stage"]])
                    for shot in engagement["shots"]:
                        details.append(f"{names[shot['source']]} → {names[shot['target']]} · "
                                       f"{shot['die']} {shot['modifier']:+d} · {shot['result']}")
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
            if beach := payload.get("beach_support"):
                sea = beach.get("sea")
                weather = {"Rough": "Rough seas · beach capacity −10%", "Stormy": "Stormy seas · beach capacity −50%"}.get(sea)
                if weather:
                    return "\n".join((entry["description"], detail, weather, payload["ruling"],
                                      "R16a 3.A.5.d.iv, printed p14 / PDF p16"))
            return "\n".join((entry["description"], detail, f"{payload['port_load']} port SP · {payload['smp']} SMP",
                              payload["ruling"], "R16a 9.J, printed pp66–68 / PDF pp68–70 · C16 pp10, 13, 19"))
        if entry["kind"] == SOVIET_AIR_PRODUCTION:
            lines = [entry["description"], f"Active engine factories \u00b7 {payload['engines']}"]
            if river := payload.get("river_engines"):
                lines.append(f"Connected by reviewed navigable waterways \u00b7 {len(river)}")
            if mixed := payload.get("mixed_engine_links"):
                lines.extend(f"Rail and river engine link · transfer at {hex_reference(link['transfer'])}"
                             for link in mixed.values())
            if omsk := payload.get("omsk_engine_link"):
                lines.append(f"Reviewed {omsk['gauge']}-gauge high-capacity rail to Omsk · {' → '.join(omsk['bases'])}")
            return "\n".join((*lines, payload["ruling"],
                              "Soviet OB v1.7, §8 \u00b7 printed p7 / PDF p8 \u00b7 R16a 4.F.1 and 17.C.10.g/i"))
        if entry["kind"] == ARP_INFANTRY_CONVERSION:
            payment = payload["payment"]
            models = ", ".join(f"{model} {amount}" for model, amount in payment["models"].items())
            pool = "specialist" if payment["specialist"] else "ordinary"
            return "\n".join((entry["description"], f"{payment['origin']} · {pool} ARP · {models}",
                              f"{payload['ground_service']} · {payload['theatre']} · {payload['infantry_srp']} Infantry SRP",
                              f"Due in the owning Initial Phase of Game Turn {payload['player_turn'][0] + 2}",
                              payload["ruling"], "R16a 17.B.10.b.vi · printed p139 / PDF p141"))
        if entry["kind"] in ("air_arp_post", "air_arp_receipt", "air_arp_schedule", "air_arp_transfer",
                             AIR_DEAD_TRANSFER, "air_wing_allowance", "air_rebuild"):
            detail = payload.get("model") or f"{payload['limit_steps'] / 2:g} wings"
            lines = [entry["description"], f"{payload['theatre']} · {payload['service']} · {detail}"]
            if "amount" in payload:
                pool = "specialist" if payload.get("specialist") else "ordinary"
                lines.append(f"{payload['amount']} {pool} ARP")
            if purchase := payload.get("purchase"):
                pool = "specialist" if purchase["specialist"] else "ordinary"
                payment = ", ".join(f"{model} {points}" for model, points in purchase["models"].items())
                lines.extend((f"{purchase['origin']} · {pool} ARP · {payment}",
                              "R16a 16.B.7 and 17.B.10.c.i · printed pp134, 139 / PDF pp136, 141"))
            if transfer := payload.get("transfer"):
                lines.append(f"{transfer['origin']} → {payload['theatre']} · {transfer['steps'] / 2:g} wings transferred")
                lines.append(f"{transfer['active_steps'] / 2:g} active wings at origin · {transfer['reference']}")
            if "due" in payload:
                game_turn, side_index = payload["due"]
                side = view.turn_state["side_order"][side_index].title() if view is not None else f"Player Turn {side_index + 1}"
                lines.append(f"Due game turn {game_turn} · {side} · {payload['source_ref']}")
            if entry["kind"] == "air_arp_transfer":
                lines.extend((f"{payload['from_theatre']} → {payload['theatre']}", payload["reference"]))
            if entry["kind"] == AIR_DEAD_TRANSFER:
                lines.extend((f"{payload['from_theatre']} → {payload['theatre']}",
                              "R16a 16.B.6.c · printed p134 / PDF p136"))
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
                    lines.append(f"{contact['leg'].title()} · {hex_reference(contact['site'])}")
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
            if joint := payload.get("joint_sailing"):
                lines.append(f"Joint sailing | {len(joint['groups'])} independent groups | R16a 9.A.2 and 9.D.1.b")
                if joint["interrupted"]:
                    remaining = " | ".join(joint["zones"][len(payload["zones"]) - 1:])
                    lines.append(f"Stopped for contact review in {state['zone']} | Remaining route {remaining}")
            if search := payload.get("search"):
                lines.append(f"Search Mode · {search['fuel']} SMA · +{search['modifier']} spotting · R16a 9.I.2")
            if approach := payload.get("strategic_approach"):
                lines.append("Strategic port approach · R16a 18.F.5, printed p171 / PDF p173")
                for change in payload["counter_changes"]:
                    before, after = change["before"], change["after"]
                    if change["unit_id"] in approach.get("unreviewed", ()):
                        lines.append(f"{before['name']} · navigation damage requires review")
                        continue
                    check = approach["checks"][change["unit_id"]]
                    dice = str(check["approach"]["value"])
                    if effect := check.get("effect"):
                        dice += f" / D10 {effect['value']}"
                    field, measure = ("nsp_losses", "NSP lost") if check["code"] == "NSP" else ("naval_hits", "hits")
                    outcome = ("sunk" if after is None else f"{after.get(field, 0) - before.get(field, 0)} {measure}")
                    lines.append(f"{before['name']} · {dice} · {outcome}")
                if loss := approach.get("cargo_loss"):
                    lines.append(f"Convoy cargo remaining · {len(loss['remaining'])} consignments")
            elif payload.get("unreviewed_strategic_approach"):
                lines.append("Review this manifest's navigation damage under R16a 18.F.5, printed p171 / PDF p173.")
            if dkm := payload.get("dkm"):
                limit = dkm["orders"] or f"Discretionary departure · {dkm['interval']}-Game-Turn interval"
                lines.append(f"{limit} · R16a 17.C.4.e.xiii · printed p146 / PDF p148")
            return "\n".join((*lines, *storm_cargo_details(entry)))
        if entry["kind"] == "infantry_air_stock":
            return "\n".join((entry["description"], f"{payload['amount']} Infantry SRPs · {payload['theatre']} · {payload['service']}",
                              payload["ruling"], "R16a 8.M and 16.A, printed pp59, 131 / PDF pp61, 133"))
        if entry["kind"] == "organic_aa_destroyed":
            assets = ", ".join(f"{feature} ({points} AA)" for feature, points in payload["assets"].items())
            return "\n".join((entry["description"], assets, payload["ruling"], "R16a 5.A.3.h, printed p25 / PDF p27"))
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
            changes = payload["counter_changes"]
            aircraft = [change["before"] for change in changes[1:1 + len(payload.get("aircraft_loads", [None]))]]
            names = ", ".join(unit["name"] for unit in aircraft)
            details = []
            stopped = False
            if fighter_route := payload.get("outbound_atac"):
                participants = {change["unit_id"]: change["before"]["name"] for change in changes[1:]}
                for contact in fighter_route["contacts"]:
                    site = tuple(fighter_route["path"][contact["index"]])
                    position = view.mapped_hex_reference(site) if view else str(site)
                    engagement = contact["formation"]["result"]["engagements"]
                    results = ", ".join(f"{participants[shot['source']]} → {participants[shot['target']]} {shot['result']}"
                                        for stage in engagement for shot in stage["shots"])
                    details.append(f"{position} · ATAC · {results or 'no pairing'}")
                stopped = fighter_route["stopped"] is not None
            if route := payload.get("outbound_aa"):
                for contact in route["contacts"]:
                    site = tuple(route["path"][contact["index"]])
                    position = view.mapped_hex_reference(site) if view else str(site)
                    results = ", ".join(f"{unit['name']} {shot['strength']} AA → {shot['result']}"
                                        for unit in aircraft if (shot := contact["shots"].get(unit["unit_id"])))
                    details.append(f"{position} · contact {contact['rolls'][0]['value']} · {results}")
                stopped |= not route["arrived"]
            if stopped:
                return "\n".join((entry["description"], *details, "Cargo remains at departure pending casualty review.",
                                  payload["ruling"], "R16a 8.I–J, 8.M.2, 11.C and 12.C–D"))
            return "\n".join((entry["description"],
                              f"{names} returned to {aircraft[0]['air_base']['name']}.",
                              f"{payload['band']} Range · {payload['load']} of {payload['capacity']} SP · "
                              f"{payload['mode_mp']} {payload['mode']} MP",
                              *details,
                              payload["ruling"], "R16a 8.M and 7.D, printed pp59, 39 / PDF pp61, 41"))
        if entry["kind"] == "air_transfer":
            change = payload["counter_change"]
            start, end = (change[part]["air_base"]["name"] for part in ("before", "after"))
            maximum = to_fraction(payload["printed_range"]) * (to_fraction("3/2") if payload.get("tow") else 6)
            return "\n".join((entry["description"], f"{start} → {end} · {payload['distance']} of {maximum} hexes",
                              payload["ruling"], "R16a 8.A and 8.D, printed pp47–48 / PDF pp49–50"))
        if entry["kind"] == AIR_QM_ASSIGNMENT:
            site = hex_reference(payload["site"])
            lines = [entry["description"], site]
            if payload["operation"] == "form":
                start = payload["window"][0] + 1
                lines.append(f"Available from Game Turn {start}.")
            for change in payload["counter_changes"][1:]:
                uid = change["unit_id"]
                name = change["before"]["name"]
                if uid in payload["lift"]:
                    lines.append(f"{name} · {payload['lift'][uid]} SP")
                else:
                    review = payload["displaced"][uid]
                    if review.get("site"):
                        lines.append(f"{name} transferred to {hex_reference(review['site'])} · {review['distance']} hexes")
                    else:
                        lines.append(f"{name} entered EFT without combat credit.")
            return "\n".join((*lines, payload["ruling"], "R16a 15.L.4, printed p123 / PDF p125"))
        if entry["kind"] in AIR_QM_COMBAT:
            lines = [entry["description"], hex_reference(payload["site"])]
            if entry["kind"] == AIR_QM_FIGHTERS:
                lines.append(f"Fighter contact · {hex_reference(payload['contact'])}")
                if roll := payload["strike_roll"]:
                    lines.append(f"Interdiction roll · {roll['value']}")
                else:
                    lines.append("No interceptor reached the Air Quartermaster after escort combat.")
            else:
                rolls = ", ".join(str(roll["value"]) for roll in payload["rolls"])
                lines.append(f"Area AA rolls · {rolls}")
            for change in payload["counter_changes"]:
                uid = change["unit_id"]
                name = change["before"]["name"]
                if uid in payload["recipients"]:
                    recipient = payload["recipients"][uid]
                    lines.append(f"{name} · {recipient['before']} → {recipient['after']} ({recipient['sp']} SP)")
                elif uid in payload["losses"]:
                    loss = payload["losses"][uid]
                    lines.append(f"{name} · {loss['steps']} air steps lost · {loss['lift']} SP lift remaining")
                elif loss := payload.get("fighter_losses", {}).get(uid):
                    lines.append(f"{name} · {loss['steps']} fighter steps lost · {loss['disposition']}")
            rule = "15.L.4.e" if entry["kind"] == AIR_QM_FIGHTERS else "15.L.4.f"
            return "\n".join((*lines, payload["ruling"], f"R16a {rule}, printed p124 / PDF p126"))
        if entry["kind"] == "air_readiness":
            available = max(0, payload["capacity"] - payload["hits"])
            used = sum(to_fraction(aircraft["wings"]) for aircraft in payload["aircraft"])
            lines = [entry["description"], f"Available aircraft occupy {used} of {available} wing launch capacity."]
            if route := payload.get("qm_supply"):
                if route.get("mixed_qm_legs"):
                    mode = "Mixed Quartermaster chain"
                elif route.get("asr_path"):
                    mode = "Air Quartermaster"
                else:
                    mode = "River Quartermaster" if route.get("rvsr_edges") else "Motorised Quartermaster"
                terminal = hex_reference(route["source"])
                lines.append(f"{mode} from {terminal} · R16a 15.D.1.d, printed p116 / PDF p118")
                limits = [to_fraction(leg["sp"]) for leg in route.get("mixed_qm_legs", ()) if leg["sp"] is not None]
                if limits:
                    lines.append(f"Lowest reviewed leg capacity {min(limits)} SP")
            return "\n".join((*lines, payload["ruling"],
                              "R16a 4.B.3, 4.B.5.a and 6.3.a.iii, printed pp21, 34 / PDF pp23, 36"))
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
        if entry["kind"] == PORT_RESTORATION and payload["operation"] == "supply":
            method = {"high_capacity_rail": "High-capacity rail", "delivered_gsp": "Delivered GSPs",
                      "delivered_fp": "Delivered Fuel Points", None: "Supply unavailable"}
            lines = [entry["description"], method[payload["method"]]]
            if path := payload.get("rail_path"):
                lines.append(" → ".join(hex_reference(key) for key in path))
            if delivery := payload.get("delivery_id"):
                lines.append(f"Delivery action {delivery}")
            return "\n".join((*lines, payload["ruling"], "R16a 4.C.7.a · printed p22 / PDF p24"))
        if entry["kind"] == PORT_SHIPPING:
            lines = [entry["description"], payload["ruling"], "R16a 4.C.7.c–e, printed p22 / PDF p24"]
            if payload["operation"] == "release":
                lines.extend(change["after"]["name"] for change in payload["counter_changes"])
            else:
                for ship in payload["fleet"]:
                    unit = ship["unit"]
                    result = payload["results"][unit["unit_id"]]
                    detail = f" · {result['captured']} transport captured" if result.get("captured") else ""
                    outcome = "lost in storm" if result["outcome"] == "storm_lost" else result["outcome"]
                    lines.append(f"{unit['name']} · {outcome}{detail}")
                for gid in payload.get("interrupted_refueling", ()):
                    lines.append(f"{payload['before_groups'][gid]['name']} · unfinished refueling interrupted")
                if sea := payload.get("barge_sea"):
                    lines.append(f"{sea} escape anchorage · R16a 3.A.5.d.iv.3.e, printed p14 / PDF p16")
            return "\n".join(lines)
        if entry["kind"] == FORT_STATUS:
            lines = [entry["description"], payload["ruling"], "R16a 4.A.3–4, printed pp19–20 / PDF pp21–22"]
            if "bombing_hits" in payload:
                lines.extend([f"{payload['bombing_hits']} suppression hits from {payload['delivered']} points this Player Turn.",
                              CD_BOMBING[payload["mission"]][1]])
            elif "levels" in payload:
                lines.append(f"{payload['levels']} suppressed levels · {payload['duration'] + 1} Player Turn(s).")
            if roll := payload.get("roll"):
                lines.append(f"Surrender roll {roll['value']} · {'surrendered' if payload['surrender'] else 'held'}.")
            return "\n".join(lines)
        if entry["kind"] == "ground_overrun":
            lines = [entry["description"], "R16a 7.E, printed pp39–40 / PDF pp41–42 and C16 printed/PDF p11",
                     f"Adjusted strength: attack {payload['factors'][0]}, defence {payload['factors'][1]}.",
                     f"Required attacker loss: {payload['required_sp']} SP."]
            if organic := payload.get("organic_defence"):
                result = "destroyed" if payload["organic_destroyed"] else "still operational"
                lines.append(f"Organic AA · {organic_ground_strength(organic)} defence · {result} · R16a 5.A.3.h")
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
            if payload.get("organic_destroyed"):
                lines.append("The fixed organic AA was destroyed and yields no SRPs (R16a 5.A.3.h).")
            for change in payload["counter_changes"]:
                lines.append(f"{change['before']['name']}: {', '.join(change['effects'])}")
            lines.extend(escort_history_lines(payload))
            labels = {"annihilated": "no combat replacements",
                      "escort_partial": "ordinary combat replacement credit",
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
            lines = [entry["description"], payload.get("route", "R16a 15.S–T, printed p127 / PDF p129")]
            if preparation := payload.get("offensive_preparation"):
                lines.append(f"{preparation['purpose'].title()} preparation · {preparation['ruling']} · R16a 6.3.a.ii")
            return "\n".join(lines)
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
            route = " → ".join(hex_reference(key) for key in payload["path"])
            mode = payload["counter_change"]["after"]["ground_movement"]["mode"]
            spending = f"{payload.get('mode_mp', payload['mp'])} {mode} MP"
            if "capacity_networks" in payload:
                charges = [f"{network_label(network)} · {payload['capacity_sp']} SP booked"
                           for network in payload["capacity_charges"]]
                capacity = "\n".join(charges) or "No additional capacity booked."
            else:
                capacity = f"Train load {payload['capacity_sp']} SP · network bookings require review."
            return "\n".join((entry["description"], route,
                              f"{payload['gauge'].title()} gauge · {sum(payload['points'])} rail points · {spending}",
                              capacity, payload["ruling"],
                              "R16a 7.F.2, printed pp40–41 / PDF pp42–43 · C16 printed/PDF p9"))
        if entry["kind"] == INVADED_RAIL_NETWORK:
            cities = ", ".join(hex_reference(key) for key in payload["cities"])
            return "\n".join((entry["description"], cities, payload["ruling"],
                              "R16a 7.F.2.f.iv.6 · printed p41 / PDF p43"))
        if entry["kind"] == INVADED_RAIL_YARD:
            amount = invaded_yard_capacity(payload["city"], payload["defender"])
            path = " → ".join(hex_reference(key) for key in payload["path"])
            return "\n".join((entry["description"], f"{network_label(payload['defender'])} loses {amount} SP",
                              path, payload["ruling"], "R16a 7.F.2.f.iv · printed p41 / PDF p43"))
        if entry["kind"] == CAPACITY_EVENT:
            lines = [entry["description"], f"Game Turn {payload['window'][0]} · {payload['gauge'].title()} gauge"]
            if payload.get("limit") is not None:
                lines.append(f"Reviewed capacity · {payload['limit']} SP")
            if payload.get("carry_in") is not None:
                lines.append(f"Prior spending · {payload['carry_in']} SP")
            if payload.get("access"):
                lines.append(f"Nation granted access · {payload['access']}")
            if payload["sites"]:
                lines.append("Assigned hexes · " + ", ".join(hex_reference(site) for site in payload["sites"]))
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
                details.append(f"{hex_reference(payload['origin'])} → {hex_reference(payload['destination'])} · {payload['ferry_sp']} SP")
                if entry["kind"] == WATER_MOVE:
                    mode = payload["counter_change"]["after"]["ground_movement"]["mode"]
                    details.append(f"{payload.get('mode_mp', payload['mp'])} {mode} MP")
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
        if entry["kind"] == FOREIGN_AID:
            lines = [entry["description"], payload["ruling"], "R16a 17.B.12, printed p139 / PDF p141"]
            if payload["operation"] == "deliver":
                amount, infantry = aid_quantity(payload)
                lines.extend((f"{payload['donor_nation']} → {payload['recipient_nation']} by {payload['mode']}",
                              f"{amount} {payload['branch']} · {infantry} Infantry SRP for activation" if infantry
                              else f"{amount} Fuel Points · No Infantry SRP charge for activation"))
            return "\n".join(lines)
        if entry["kind"] == OB_CAVALRY_DISBAND:
            scope = (f"Red Army theatre pool · {payload['theatre']}" if payload.get("theatre") else "Already absent")
            return "\n".join((entry["description"], scope, payload["reference"],
                              "R16a 16.A.9, printed p133 / PDF p135"))
        if entry["kind"] == OB_NOVEMBER_WITHDRAWAL:
            pool = payload.get("theatre")
            outcome = f"NKVD theatre pool · {pool}" if pool else "No SRP award"
            return "\n".join((entry["description"], outcome, payload["reference"]))
        if entry["kind"] == OB_MECH_CONVERSION:
            return "\n".join((entry["description"], f"Red Army theatre pool · {payload['theatre']}",
                              payload["reference"], payload["ruling"], "R16a 16.A.5, printed p132 / PDF p134"))
        if entry["kind"] == OB_ENGINEER_CONVERSION:
            return "\n".join((entry["description"], f"Red Army theatre pool · {payload['theatre']}",
                              payload["reference"], payload["ruling"], "R16a 16.A.5, printed p132 / PDF p134"))
        if entry["kind"] == FINNISH_EQUIPMENT_CAPTURE:
            quantities = " · ".join(f"{branch.title()} {amount} SRP" for branch, amount in payload["basis"].items()
                                    if to_fraction(amount))
            return "\n".join((entry["description"], f"Finnish Army · {payload['theatre']}", quantities,
                              payload["ruling"], "R16a 17.C.3.xi, printed pp144–145 / PDF pp146–147"))
        if entry["kind"] in (SCHEDULED_SRP_RECEIPT, SRP_SHIPMENT):
            quantities = " · ".join(f"{branch.replace('_', ' ').title()} {amount}"
                                    for branch, amount in payload["basis"].items() if to_fraction(amount))
            due = payload.get("due")
            timing = f"Due {' '.join(map(str, due))}" if due else f"Completed delivery by {payload['mode']}"
            return "\n".join((entry["description"], " · ".join(payload[field] for field in ("nation", "service", "theatre")),
                              timing, quantities, payload["ruling"], "R16a 16.A.2, printed p131 / PDF p133"))
        if entry["kind"] == DEAD_PILE_TRANSFER:
            return "\n".join((entry["description"], f"{payload['from_theatre']} → {payload['theatre']}",
                              payload["ruling"], "R16a 16.A.4.c, printed p132 / PDF p134"))
        if entry["kind"] == REPLACEMENT_GROUP:
            return "\n".join([entry["description"], *(f"{row.get('name') or row['unit_id']} · {row['theatre']} · {row['ruling']}"
                                                      for row in payload["posts"]),
                              "R16a 16.A.3.d, printed p132 / PDF p134"])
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
        if entry["kind"] == "reinforcement_arrival":
            arrival = payload["arrival_supply"]
            lines = [entry["description"], f"{arrival['category']} · {arrival['grade']} supply",
                     arrival["ruling"], "R16a 15.I.5, printed p120 / PDF p122"]
            if schedule := payload.get("ground_schedule"):
                lines.extend((schedule["reference"], f"OB date {' '.join(map(str, schedule['due']))} · {schedule['mode']}",
                              "R16a 16.A.1, printed p131 / PDF p133"))
            if payload.get("linked_withdrawal"):
                lines.append("DD Lenin was withdrawn at Liepaja as part of the same OB entry.")
            if commission := payload.get("naval_commission"):
                lines.append(commission["reference"])
            return "\n".join(lines)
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
            if payload.get("organic_destroyed"):
                details.append("The fixed organic AA was destroyed and yields no SRPs (R16a 5.A.3.h).")
            if "attacker_losses" in payload:
                losses = payload["attacker_losses"]
                details.append(f"Required attacker loss: {losses['required_sp']} SP")
                for change in losses["counter_changes"]:
                    action = "Reduced" if change["after"] is not None else "Eliminated"
                    details.append(f"{action} {change['before']['name']} ({change['sp']} SP)")
            for change in payload.get("counter_changes", []):
                name = change["before"]["name"]
                details.append(f"{name}: {', '.join(change['effects'])}")
            details.extend(escort_history_lines(payload))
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
            tasks = dict(INITIAL_TASKS.get(current_substep(before)["substep_id"], ()))
            for row in payload.get("initial_review", ()):
                finding = "Completed" if row["finding"] == "completed" else "Nothing due"
                lines.append(f"{tasks[row['task']]} · {finding}" + (f" · {row['evidence']}" if row["evidence"] else ""))
            for finding in payload.get("stacking_review", ()):
                lines.append(f"{finding['reference']} · Player confirmed stacking. {finding['explanation']}")
            for change in payload.get("norway_ssf_returns", ()):
                lines.append(f"{change['after']['name']} · returned at full strength to the Norway Holding Box")
            for loss in payload.get("lost_reinforcements", ()):
                lines.append(f"{loss['name']} · arrival lost at its enemy-owned destination · {loss['reference']}")
            if payload.get("lost_reinforcements"):
                lines.append("R16a 16.A.1.a · printed p131 / PDF p133")
            return "\n".join(lines)
        if entry["kind"] == "weather_roll":
            roll = payload["roll"]
            after = payload["after_turn"]
            cc = after["weather_state"]["zones"].get("CC", {})
            details = (
                f"Turn: {turn_label(after)}\n"
                f"Dice [Temp, Weather]: {roll['faces']} ({roll['method']})\n"
                f"Continental Cold (CC): {cc.get('weather', '?')}/{cc.get('temperature', '?')}\n"
                "v1.6a Rule 3.A.4, printed p13 / PDF p15"
            )
            if losses := payload.get("lake_thaw_losses"):
                names = ", ".join(change["before"]["name"] for change in losses)
                details += f"\nLake thaw eliminated {names} without SRPs (R16a 3.A.8.b.iii.4.d)."
            return "\n".join((details, *storm_cargo_details(entry)))
        if entry["kind"] != "attack_result":
            return entry["description"]
        return (f"Attack: {payload['attack_id']}\nAttackers: {', '.join(payload['attacker_ids'])}\n"
                f"Defenders: {', '.join(payload['defender_ids'])}\n"
                f"Rolls: {', '.join(str(roll['value']) for roll in payload['rolls'])}\n"
                f"Notes: {payload['notes']}\nManually recorded; no combat effects applied.")
