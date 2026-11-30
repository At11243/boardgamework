import json 
from copy import deepcopy
from collections import deque
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from rules.movement_range import reachable_routes
from rules.movement import evaluate_unit_climate_entry, resolve_terrain_tec_key
from rules.zoi import resolve_contested_zoi, supply_zoi_permission

from PySide6.QtCore import Qt, QRectF, QPoint, QPointF, Signal
from PySide6.QtGui import (
    QImageReader, 
    QImage,
    QPainter, 
    QPixmap, 
    QTransform, 
    QPen, 
    QBrush, 
    QPolygonF, 
    QColor,
    QShortcut,
    QPainterPath,
    QFont,
)
from PySide6.QtWidgets import (
    QGraphicsScene, 
    QGraphicsPixmapItem,
    QStyleOptionGraphicsItem,
    QGraphicsView, 
    QApplication,
    QInputDialog,
    QLabel,
    QMessageBox,
)
from maps.campaign_layout import barbarossa_boards
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import (
    hex_center, 
    nearest_hex, 
    printed_hex_number, 
    nearest_hexside,
    hex_vertices,
    is_playable_hex,
)
from maps.mapping_support import (
    merge_records,
    normalize_campaign,
    synchronize_sides,
    audit_sides,
    neighbor_side,
)
from maps.mapping_fields import (
    HEXSIDE_CHOICES, invalidate_terrain_component, terrain_component_verified, validate_extra_fields,
)
from maps.map_layers import (
    BORDER_COLOR, OWNERSHIP_COLORS, TERRAIN_COLORS, TERRAIN_UNREVIEWED, TRANSPORT_COLORS,
    TRANSPORT_UNREVIEWED, WEATHER_COLORS, WEATHER_UNMAPPED, MapLegend, TransportStroke,
    transport_pen,
)
from counters.counter_state import restore_units, stack_ids
from counters.counter_faces import face_pixmap, flipped_instance, identified_face, validate_assignment
from game.action_history import (
    COMBAT_TURN_ACTIONS, EVENT_ACTIONS, append_action, append_event, counter_changes, empty_history,
    ownership_changes, restore_history,
)
from game.combat_retreat import CombatRetreatPlan
from rules.overrun import OVERRUN_WINDOWS
from rules.rail import GAUGES, NATIONAL_GAUGES, RAIL_EVENTS, rail_segment
from game.rail_work import RailNetwork
from game.field_fortifications import FieldWorks
from rules.field_fortifications import FIELD_ASE, FIELD_DRM, FIELD_EVENT, FIELD_LEVELS, FIELD_PHASE, field_contribution, field_factor
from game.water_transport import WaterRoutes
from rules.water_transport import RAIL_FERRIES, WATER_EVENTS, WATER_MOVE
from rules.replacements import REPLACEMENT_ACTIONS
from rules.combat_odds import (
    DECISIVE_GROUND_RESULTS, decisive_loss_side, exchange_loss, ground_combat_losses,
    printed_ground_strength, supply_adjusted_ground_strength, validate_combat_loss_selection,
)
from rules.combat_modifiers import (
    GroundCombatFactors, CITY_ATTACK_FACTORS, TERRAIN_DRMS, combat_requires_road, hexside_combat_factors,
    terrain_combat_factor,
)
from rules.turn_sequence import (
    GROUND_SUPPLY_STATES, INITIATIVE_LOCATIONS, PHASE_END_STACKING_SUBSTEPS, StackingReviewRequired,
    apply_initiative_check, declare_ground_attack,
    initiative_required, initiative_rule,
    pending_ground_attacks, record_cleared_overrun, record_ground_combat_complete,
)
from rules.hex_control import REGULAR_COMBAT_TYPES, SIDES, occupation_status
from rules.supply import (
    LOC_LINK_STAGE, SUPPLY_FINDINGS, CollapseContext, ContinentalSupplyTrace, assess_supply_marker, collapse_modifiers,
    continental_hq_limit, continental_loc, ground_supply_effects, loc_path, msr_step_cost, pending_collapse, supply_marker_status,
    trace_direct_msr, trace_overland_los,
)
from rules.logistics import logistics_delta, supply_balances
from rules.terminal_supply import RAIL_CAPACITY, RMY_CITIES, TerminalVerification, rmy_exit_count, terminal_rail_path
from rules.scenario_setup import preview_national_region
from rules.opening_setup import (
    AIRFIELD_MARKER_DEFINITION, AIRFIELD_MARKER_ID, NAVAL_SHIPPING_POINTS, on_map_location_id, opening_airbase_capacity,
    opening_counter, opening_destination_key, opening_destinations, opening_location,
    RIVER_UNIT_TYPES, opening_movement_restriction, opening_port_basing, opening_progress,
    opening_river_basing, opening_seaplane_basing, validate_opening_state,
)

from rules import (
    DiceService,
    validate_attack_result,
    default_turn_state,
    validate_turn_state,
    advance_turn_state,
    current_substep,
    turn_label,
    phasing_side,
    non_phasing_side,
    unit_stacking_points,
    evaluate_hex_stacking,
    check_turn_advance_legality,
    advance_weather_state,
    hex_weather_status,
    parse_climate_zone_parts,
    to_fraction,
    format_fraction,
    floor_whole,
    pursuit_movement_allowance,
    MOVEMENT_MODES,
    classify_ground_unit_movement,
    evaluate_ground_step_cost,
    movement_allowance_for_mode,
    unit_projected_zoi,
    modify_zoi_across_hexside,
    evaluate_zoi_movement_cost,
)
from rules.sides import default_setup, nationality_key, validate_setup
from game.nation_roster import initial_roster
from collections import deque


@dataclass(frozen=True)
class CombatCasualty:
    unit_id: str
    name: str
    full_loss: Fraction
    reduction_loss: Fraction | None

    @property
    def possible_losses(self):
        return (self.full_loss,) if self.reduction_loss is None else (self.full_loss, self.reduction_loss)


class CampaignArtwork(QGraphicsPixmapItem):
    """Reuse smaller board pixmaps for campaign overview rendering."""

    def __init__(self, pixmap):
        super().__init__(pixmap)
        self.setShapeMode(self.ShapeMode.BoundingRectShape)
        self.previews = {}

    def paint(self, painter, option, widget=None):
        scale = QStyleOptionGraphicsItem.levelOfDetailFromTransform(painter.worldTransform())
        divisor = 16 if scale < .10 else 4 if scale < .32 else 1
        if divisor == 1:
            super().paint(painter, option, widget)
            return
        if divisor not in self.previews:
            pixmap = self.pixmap()
            self.previews[divisor] = pixmap.scaledToWidth(
                max(1, pixmap.width() // divisor), Qt.TransformationMode.SmoothTransformation)
        preview = self.previews[divisor]
        painter.drawPixmap(self.boundingRect(), preview, QRectF(preview.rect()))


class MapView(QGraphicsView):
    hex_selected = Signal(str, dict)
    edge_selected = Signal(int)
    transport_summary_changed = Signal(str)
    stack_changed = Signal()
    history_changed = Signal()
    turn_changed = Signal()
    opening_icon_activated = Signal(str)

    def __init__(self, parent = None):
        super().__init__(parent)

        self.map_scene = QGraphicsScene(self)
        self.setScene(self.map_scene)

        self.map_item = None
        self.map_path = None
        self.original_size = None
        self.board_records = {}
        self.opening_map_icons = []
        self.opening_icon_cursor = None
        self.debug_marker = None
        self.press_position = None
        self.drag_started = False
        self.hexes = {} # Store hex information
        self.units = {} #Store unit information
        self.unit_items = {} #Store graphic objects separately from units
        self.selected_unit_id = None
        self.msr_origin = None
        self.national_supply_origin = None
        self.moving_unit_id = None
        self.move_feedback = ""
        self.move_feedback_rejected = False
        self.movement_mode = "Tactical"
        self.move_origin_hex = None
        self.move_path = []
        self.move_steps = []
        self.reaction_target_draft = None
        self.move_total_mps = Fraction(0)
        self.move_spent_mps = Fraction(0)
        self.move_path_items = []
        self.move_preview_item = None
        self.move_preview_hex = None
        self.move_hint = QLabel(self)
        self.move_hint.setObjectName("map-move-hint")
        self.move_hint.setTextFormat(Qt.TextFormat.PlainText)
        self.move_hint.setWordWrap(True)
        self.move_hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.move_hint.setStyleSheet(
            "background: #222a32; color: #f1ece3; border: 1px solid #7393a4; border-radius: 4px; padding: 7px 10px;"
        )
        self.move_hint.hide()
        self.movement_range_items = []
        self.movement_range_signature = None
        self.movement_routes = {}
        self.movement_blocked_reasons = {}
        self.movement_unknown_reasons = {}
        self.hex_highlight = None
        self.highlighted_hex_key = None
        self.attack_target_items = []
        self.stack_changed.connect(self.refresh_hex_highlight)
        self.stack_changed.connect(self.refresh_movement_range)
        self.stack_changed.connect(self.clear_blocked_attack_selection)
        self.turn_changed.connect(self.refresh_movement_range)
        self.turn_changed.connect(self.cancel_ground_attack_selection)

        self.cancel_move_shortcut = QShortcut("Escape", self)
        self.cancel_move_shortcut.setEnabled(False)
        self.cancel_move_shortcut.activated.connect(self.cancel_counter_move)
        self.stop_border_shortcut = QShortcut("Escape", self)
        self.stop_border_shortcut.setEnabled(False)
        self.stop_border_shortcut.activated.connect(self.stop_border_tool)
        self.unit_highlight = None
        self.campaign_metadata = {}
        self.opening_choice_items = {}
        self.opening_choice_callback = None
        self.action_history = empty_history()
        self.player_setup = default_setup(initial_roster())
        self.dice_service = DiceService()
        self.counter_project_dir = Path(__file__).resolve().parents[1]
        self.hex_selected.connect(self.refresh_counter_selection)
        self.selected_hex_key = None 
        self.map_definitions = {}
        self.excluded_map_definitions = {}
        self._terrain_snapshot = None
        self.terrain_brush_enabled = False 
        self.terrain_brush_properties = {}
        self.terrain_brush_path = None 
        self.brush_before = None 
        self.brush_touched = set()
        self.brush_undo = None 
        self.brush_undo_stack = []
        self.edge_pick_mode = False
        self.border_tool = None
        self.border_overlay_enabled = False
        self.ownership_overlay_enabled = False
        self.overlay_cache = {}
        self.edge_highlight = None
        self.review_overlay_enabled = False
        self.weather_brush_enabled = False
        self.weather_fill_enabled = False
        self.weather_brush_zone = ""
        self.weather_overlay_enabled = False
        self.transport_review_overlay_enabled = False
        self.transport_lines_visible = True
        self.join_markers = []
        self.transport_draw_mode = False 
        self.transport_draw_type = "Tarmac Road"
        self.transport_anchor = None 
        self.transport_segments = {} 
        self.excluded_transport_connections = []
        self.transport_erase_mode = False 
        self.turn_state = default_turn_state()
        self.unit_definitions_cache = None

        self.transport_path = Path(__file__).resolve().parents[1] / "map_transport.json"
        self._transport_snapshot = None

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        #Drag the map by holding the left mouse button.
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.viewport().setMouseTracking(True)

        #Keep the point under the cursor steady when zooming.
        self.setTransformationAnchor(
            QGraphicsView.ViewportAnchor.AnchorUnderMouse
        )

        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setBackgroundBrush(Qt.GlobalColor.darkGray)
        self.map_legend = MapLegend(self)

    def load_map(self, path):
        self.show_opening_choices(())
        path = Path(path)

        if not path.is_file():
            raise FileNotFoundError(f"Map file not found:\n{path}")

        #The supplied maps are large, so allow their decoding.
        QImageReader.setAllocationLimit(1024)

        reader = QImageReader(str(path))
        original_size = reader.size()

        if not original_size.isValid():
            raise ValueError(
                f"Cannot read the map dimensions:\n{reader.errorString()}"
            )

        
        image = reader.read()

        if image.isNull():
            raise ValueError(
                f"Cannot load the map:\n{reader.errorString()}"
            )

        pixmap = QPixmap.fromImage(image)

        if pixmap.isNull():
            raise ValueError("Could not create the map display image.")

        #Replace the previous map only after loading succeeds.
        self.debug_marker = None
        self.edge_highlight = None
        self.join_markers = []
        self.transport_anchor = None 
        self.transport_segments = {}
        self.hex_selected.emit("", {})
        self.reset_counter_selection()
        self.map_scene.clear()
        self.board_records = {}
        self.hexes = {} 
        self.units = {} 
        self.unit_items = {}
        self.selected_hex_key = None 
        self.map_item = self.map_scene.addPixmap(pixmap)

        #Preserve original-image coordinates even with a preview. 
        scale_x = original_size.width() / image.width()
        scale_y = original_size.height() / image.height()

        self.map_item.setTransform(
            QTransform.fromScale(scale_x, scale_y)
        )

        self.map_scene.setSceneRect(
            QRectF(
                0,
                0,
                original_size.width(),
                original_size.height(),
            )
        )

        self.map_path = path
        self.original_size = original_size

        self.fit_map()

    def fit_map(self):
        if self.map_item is not None:
            self.fitInView(
                self.map_scene.sceneRect(),
                Qt.AspectRatioMode.KeepAspectRatio,
            )

    def jump_to_counter(self):
        if self.selected_hex_key is not None:
            display = self.campaign_hex_display_area(self.selected_hex_key)
            if display is not None:
                self.centerOn(display.center())
            else:
                _, x, y = self.hex_key_geometry(self.selected_hex_key)
                self.centerOn(x, y)
        elif self.debug_marker is not None:
            self.centerOn(self.debug_marker)
        else:
            self.window().statusBar().showMessage("Load the campaign to jump to a hex.")

    def wheelEvent(self, event):
        if self.map_item is None:
            super().wheelEvent(event)
            return

        delta = event.angleDelta().y()

        if delta == 0:
            event.ignore()
            return

        factor = 1.2 if delta > 0 else (1 / 1.2)
        proposed_scale = self.transform().m11() * factor

        #prevent zooming indefinitely in either direction.
        if 0.005 <= proposed_scale <= 8:
            self.scale(factor,factor)
            if self.moving_unit_id is not None:
                self.preview_move_at(self.mapToScene(event.position().toPoint()))

        event.accept()

    def load_campaign(self, maps_dir):
        maps_dir = Path(maps_dir)

        #Check every file and its dimensions before loading. 
        for board_id, filename, x, y, width, height in barbarossa_boards:
            path = maps_dir / filename

            if not path.is_file():
                raise FileNotFoundError(
                    f"Missing campaign image:\n{path}"
                )

            reader = QImageReader(str(path))
            size = reader.size()

            if size.width() != width or size.height() != height:
                raise ValueError(
                    f"Unexpected dimensions for {filename}.\n"
                    f"Expected: {width} x {height}\n"
                    f"Found: {size.width()} x {size.height()}\n"
                    "Use the original Barbarossa image without resizing."
                )

        #Release the previous map before loading the campaign.
        self.show_opening_choices(())
        self.debug_marker = None
        self.edge_highlight = None
        self.join_markers = []
        self.transport_anchor = None 
        self.transport_segments = {} 
        self.hex_selected.emit("", {})
        self.reset_counter_selection()
        self.map_scene.clear()
        self.map_item = None
        self.map_path = None
        self.original_size = None
        self.board_records = {}
        self.hexes = {} 
        self.units = {}
        self.unit_items = {}
        self.selected_hex_key = None 

        QImageReader.setAllocationLimit(1024)

        try:
            for board_id, filename, x, y, width, height in barbarossa_boards:
                path = maps_dir / filename

                #Read at original resolution: no setScaledSize
                reader = QImageReader(str(path))
                print(f"Loading {filename}...", flush = True)
                image = reader.read()

                if image.isNull():
                    raise ValueError(
                        f"Cannot load {filename}:\n"
                        f"{reader.errorString()}"
                    )

                pixmap = QPixmap.fromImage(image)

                if pixmap.isNull():
                    raise ValueError(
                        f"Cannot create the display image for {filename}."
                    )

                item = CampaignArtwork(pixmap)
                self.map_scene.addItem(item)
                item.setPos(x,y)
                print(f"Displayed {filename}", flush = True)

                self.board_records[board_id] = {
                    "filename" : filename,
                    "origin" : (x,y),
                    "size" : (width, height),
                    "item" : item,
                }

                # our existing fit_map method checks map_item
                if self.map_item is None:
                    self.map_item = item

                #The scene owns the pixmap item
                del image, pixmap

        except Exception:
            self.debug_marker = None
            self.edge_highlight = None
            self.join_markers = []
            self.transport_anchor = None 
            self.transport_segments = {} 
            self.hex_selected.emit("", {})
            self.map_scene.clear()
            self.map_item = None
            self.board_records = {}
            raise

        self.map_scene.setSceneRect(
            self.map_scene.itemsBoundingRect()
        )
        #Show one calculated hex center for alignment checking. 

        region = barbarossa_grids["Map 2"]["regions"][0]
        local_x, local_y = hex_center(region["grid"], 8, 45)

        origin_x, origin_y = self.board_records["Map 2"]["origin"]

        campaign_x = origin_x + local_x
        campaign_y = origin_y + local_y

        print(
            f"Marker : image = ({local_x:.1f}, {local_y:.1f}),"
            f"campaign=({campaign_x:.1f}, {campaign_y:.1f})",
            flush = True,
        )

        radius = 35

        marker = self.map_scene.addEllipse(
            -radius,
            -radius,
            radius * 2,
            radius * 2,
            QPen(Qt.GlobalColor.black),
            QBrush(Qt.GlobalColor.magenta),
        )
        marker.setPos(campaign_x, campaign_y)
        marker.setZValue(100)
        marker.hide()
        self.debug_marker = marker

        self.fit_map()

        #Temporarily zoom to the marker for this check. REMOVE LATER
        self.resetTransform()
        self.scale(1.5,1.5)
        self.centerOn(self.debug_marker)
        self.load_transport_connections()

        self.turn_changed.emit()
        self.stack_changed.emit()

        return len(self.board_records)

    def opening_placement_status(self, row, destination=None):
        definitions = self.load_unit_definitions_lookup()
        counter, counter_issue = opening_counter(row, definitions)
        progress = opening_progress(row, self.units, self.action_history)
        if progress:
            return ("Placed" if progress == "Placed" else "Review", progress, counter)
        if row.get("unresolved"):
            status = "Player choice" if row.get("placement_choice") else "Review"
            return status, row["unresolved"], counter
        if counter_issue:
            return "Review", counter_issue, counter
        options = opening_destinations(row)
        if not options:
            return "Review", "A source-confirmed destination is needed.", counter
        if not self.board_records:
            return "Review", "Open the Barbarossa campaign to place counters.", counter
        if not self.opening_window_available():
            return "Review", "Placement is available at June II 1941 setup, before the first Initial Phase.", counter
        if self.history_blocked():
            return "Review", "Finish the active movement or map editing tool first.", counter

        airfield = counter["type_id"] == AIRFIELD_MARKER_ID
        definition = AIRFIELD_MARKER_DEFINITION if airfield else definitions[counter["type_id"]]
        nationality = {"nationality": "Soviet Union"} if airfield and row["source"] == "soviet" else definition
        if self.campaign_unit_side(nationality) != row.get("side", "allied"):
            return "Review", "The campaign side assignment must agree with the opening roster.", counter
        try:
            if assignment := counter.get("face_assignment"):
                validate_assignment(assignment)
            face_pixmap(counter, self.counter_project_dir)
        except ValueError as error:
            return "Review", str(error), counter

        side = row.get("side", "allied")
        choice_status = lambda option: self.opening_choice_status(
            option, options, definition, definitions, counter["active_face"], side)
        if destination is None and (len(options) > 1 or row.get("placement_choice")):
            if any(choice_status(option)[0] == "Ready" for option in options):
                status = "Choose location" if any("off_map_id" in option for option in options) else "Choose hex"
                return status, "Choose an available destination.", counter
            return "Review", "Each listed hex has a placement issue. See the destination list.", counter
        destination = opening_destination_key(options[0]) if destination is None else destination
        if isinstance(destination, list):
            destination = tuple(destination)
        option = next((item for item in options if opening_destination_key(item) == destination), None)
        if option is None:
            return "Review", "Choose one of the destinations listed in the opening review.", counter
        status, reason = choice_status(option)
        return status, reason, counter

    def opening_window_available(self):
        turn = self.turn_state
        return ((turn["year"], turn["month"], turn["half"], turn["game_turn"]) == (1941, 6, "II", 1)
                and not turn["substep_index"] and not turn["player_turn_index"]
                and turn["at_game_turn_start"] and not turn["weather_determined"])

    def opening_choice_status(self, option, options, definition, definitions, active_face, side):
        if option.get("only_if_no_space"):
            primary = options[0]
            status, reason = self.opening_destination_status(primary, definition, definitions, active_face, side)
            if status == "Ready":
                return "Prohibited", f"{primary['label']} has room. The OB allows this fallback only when short of space."
            if status != "Prohibited" or not reason.startswith("Stacking limit"):
                return "Review", f"Shortage of space at {primary['label']} is unconfirmed. {reason}"
        return self.opening_destination_status(option, definition, definitions, active_face, side)

    def opening_destination_status(self, option, definition, definitions, active_face, side):
        if "off_map_id" in option and option.get("label") and option.get("reference"):
            return "Ready", "The order of battle names this off-map location."
        key = tuple(option["hex"])
        if key[0] not in self.board_records or not is_playable_hex(*key):
            return "Review", "The reviewed destination is unavailable in the loaded map layout."
        reference = self.mapped_hex_reference(key).split("-", 1)[-1]
        if self.canonical_hex_key(key) != key or reference != option.get("map_reference", option["reference"]):
            return "Review", "The loaded map no longer agrees with the reviewed destination."
        if self.campaign_hex_display_area(key) is None:
            return "Review", "The reviewed hex has no usable area on the active campaign map."
        if self.hexes.get(key, {}).get("owner_side") not in (None, side):
            return "Prohibited", "The campaign ownership of this hex conflicts with the opening side."
        terrain = self.map_definitions.get(key, {})
        if terrain_component_verified(terrain) and terrain.get("surface") == "Water":
            return "Prohibited", "Verified water cannot be used for this land placement."
        if option.get("require_verified_land") and (
                not terrain_component_verified(terrain) or terrain.get("surface") not in ("Land", "Mixed land/water")):
            return "Review", "This destination needs a saved, terrain-verified land or mixed hex."
        if border := option.get("required_border"):
            edge = str(border["edge"])
            hexside = (terrain.get("hexsides") or {}).get(edge, {})
            verified = terrain.get("review_status") == "Verified" or terrain.get("details_review_status") == "Verified"
            if not verified or hexside.get("border") in (None, "Unknown"):
                return "Review", f"The border on hexside {edge} needs verification."
            if hexside["border"] != border["type"]:
                return "Prohibited", f"Hexside {edge} lacks the required {border['type'].lower()}."

        occupants = [self.units[uid] for uid in stack_ids(self.units, key)]
        entries = [{"definition": definition, "active_face": active_face}]
        for unit in occupants:
            resident = definitions.get(unit["type_id"])
            airfield = unit.get("airfield")
            if airfield and definition is AIRFIELD_MARKER_DEFINITION:
                return "Review", "An opening airfield counter is already present in this hex."
            resident_side = airfield["side"] if airfield else self.campaign_unit_side(resident)
            if resident_side != side:
                return ("Prohibited" if resident_side else "Review"), "Resolve the allegiance or placement of the counter already in this hex."
            entries.append({"definition": resident, "active_face": self.effective_unit_face(unit),
                            "port_based": (unit.get("air_base") or {}).get("kind") == "port"})
        if definition.get("unit_type") in RIVER_UNIT_TYPES:
            return opening_river_basing(terrain, entries)
        if definition.get("counter_category") == "Naval unit":
            return opening_port_basing(terrain, entries)
        if option.get("seaplane_port"):
            return opening_seaplane_basing(terrain, definition, active_face)
        if definition.get("counter_category") == "Air unit":
            capacity, reason = opening_airbase_capacity(option, occupants)
            if reason:
                return "Review", reason
            total = Fraction()
            for entry in entries:
                air = entry["definition"]
                if air.get("counter_category") != "Air unit" or entry.get("port_based"):
                    continue
                face = air.get("faces", {}).get(entry["active_face"], {})
                size = face.get("unit_size_override") or air.get("unit_size")
                if air.get("review_status") != "Verified" or size not in ("Wing", "Squadron"):
                    return "Review", "An aircraft at this airbase needs a reviewed wing or squadron size."
                total += 1 if size == "Wing" else Fraction(1, 2)
            return ("Ready", f"After placement, {total} wing equivalents are based here. The base can launch "
                    f"{capacity} wings per player-turn (R16a 4.B.3.a).")
        if occupants:
            ground_stack = [entry for entry in entries
                            if entry["definition"].get("unit_type") not in RIVER_UNIT_TYPES
                            and entry["definition"].get("unit_type") != NAVAL_SHIPPING_POINTS]
            stacking = evaluate_hex_stacking(terrain, ground_stack)
            if stacking["status"] == "prohibited":
                return "Prohibited", f"Stacking limit · {stacking['explanation']}"
            return ("Ready" if stacking["status"] == "allowed" else "Review"), stacking["explanation"]
        points = unit_stacking_points(definition, active_face=active_face)
        if points["status"] != "allowed":
            return "Review", points["explanation"]
        value = points["value"]
        if to_fraction(value["sp"] if isinstance(value, dict) else value) > 4:
            stacking = evaluate_hex_stacking(terrain, [{"definition": definition, "active_face": active_face}])
            return ("Ready" if stacking["status"] == "allowed" else "Review"), stacking["explanation"]
        return "Ready", "The counter fits the empty land hex (R16a 5.A.6–8, printed p. 26 / PDF p. 28)."

    def place_opening_entry(self, row, destination=None, *, opening=None):
        status, reason, counter = self.opening_placement_status(row, destination)
        if status != "Ready":
            raise ValueError(reason)
        options = opening_destinations(row)
        destination = opening_destination_key(options[0]) if destination is None else destination
        if isinstance(destination, list):
            destination = tuple(destination)
        option = next(item for item in options if opening_destination_key(item) == destination)
        location = opening_location(row, option, opening) if opening is not None else None
        if (counter["category"] == "Air unit" or counter["type_id"] == AIRFIELD_MARKER_ID) and location is None:
            raise ValueError("Air setup needs a source-backed base assignment.")
        conditions = row.get("starting_conditions")
        if "off_map_id" in option:
            if location is None:
                raise ValueError("The off-map placement needs a named location and source.")
            return self.place_counter(counter, opening_entry_id=row["id"], setup_location=location,
                                      opening_conditions=conditions)
        key = tuple(option["hex"])
        area = self.campaign_hex_display_area(key)
        if area is None or not self.select_campaign_point(area.center()) or self.selected_hex_key != key:
            raise ValueError("The map could not select the reviewed opening hex.")
        return self.place_counter(counter, opening_entry_id=row["id"], setup_location=location,
                                  opening_conditions=conditions)

    def place_counter(self, counter, *, opening_entry_id=None, setup_location=None, opening_conditions=None):
        if self.moving_unit_id is not None:
            raise ValueError("Finish or cancel the move before placing another counter.")
        off_map = setup_location is not None and setup_location["hex_key"] is None
        if (
            not self.board_records
            or (self.selected_hex_key is None and not off_map)
        ):
            raise ValueError(
                "Load the campaign and select a hex first."
            )

        if (
            self.terrain_brush_enabled 
            or self.weather_brush_enabled 
            or self.transport_draw_mode
            or self.weather_fill_enabled
            ):
            raise ValueError(
                "Turn off terrain painting and transport drawing "
                "before placing counters."
            )
    
        key = None if off_map else self.canonical_hex_key(self.selected_hex_key)

        image_path = self.counter_project_dir / counter["image_path"]

        pixmap = QPixmap(str(image_path))

        if pixmap.isNull():
            raise ValueError(
                f"Cannot load counter image:\n{image_path}"
            )

        unit_id = uuid4().hex

        #Store ordinary data separately from the graphics item.
        unit = {
            "unit_id": unit_id,
            "type_id": counter["type_id"],
            "name": counter["name"],
            "image_path": counter["image_path"],
            "hex_key": key,
            # Placement currently chooses an imported image, not a reviewed face.
            "active_face": "unassigned",
            "stack_order": max((u["stack_order"] for u in self.units.values()
                                if u["hex_key"] == key), default=-1) + 1,
        }
        if opening_entry_id is not None:
            unit.update(opening_entry_id=opening_entry_id, active_face=counter["active_face"])
            if counter.get("face_assignment"):
                unit["face_assignment"] = counter["face_assignment"]
        if counter["type_id"] == AIRFIELD_MARKER_ID and setup_location is not None:
            unit["airfield"] = deepcopy(setup_location)
        if opening_conditions:
            instance_fields = ("entrained", "opening_movement_lock", "opening_manual_release")
            unit.update((field, deepcopy(opening_conditions[field]))
                        for field in instance_fields if field in opening_conditions)
        if opening_entry_id is not None and counter["category"] in ("Air unit", "Naval unit"):
            unit["mission"] = None
            if counter["category"] == "Air unit":
                unit["air_base"] = deepcopy(setup_location)
            else:
                unit["naval_home_port"] = None
                if setup_location is not None:
                    unit["naval_start_location"] = deepcopy(setup_location)
                if opening_conditions and "naval_readiness" in opening_conditions:
                    unit["naval_readiness"] = opening_conditions["naval_readiness"]
        if off_map:
            unit["off_map_location"] = setup_location
        self.units[unit_id] = unit

        if not off_map:
            self.render_counter(unit_id, pixmap)
            self.layout_stack(key)
            self.select_unit(unit_id)
        else:
            self.stack_changed.emit()
        destination_label = setup_location["name"] if off_map else self.hex_reference(key)
        action = "Opening setup: placed" if opening_entry_id is not None else "Placed"
        self.record_counter_action("place", None, unit, f"{action} {counter['name']} at {destination_label}")
        self.window().statusBar().showMessage(f"Placed {counter['name']} at {destination_label}")
        return unit_id

    def counter_housed(self, unit):
        key = unit["hex_key"]
        if key is None:
            return False
        location = unit.get("air_base") or unit.get("naval_start_location") or {}
        if tuple(location.get("hex_key") or ()) == key:
            return True
        if "naval_home_port" in unit:
            port_id = on_map_location_id("port", key)
            return any(identity == port_id for identity, _, _ in self.opening_map_icons)
        return False

    def render_counter(self, unit_id, pixmap):
        unit = self.units[unit_id]
        grid, center_x, center_y = self.hex_key_geometry(unit["hex_key"])
        if airfield := unit.get("airfield"):
            pixmap = pixmap.copy()
            painter = QPainter(pixmap)
            font = painter.font()
            font.setPixelSize(round(pixmap.height() * 0.39))
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor("black"))
            painter.drawText(QRectF(0, pixmap.height() * 0.45, pixmap.width(), pixmap.height() * 0.55),
                             Qt.AlignmentFlag.AlignCenter, str(airfield["capacity"]))
            painter.end()

        item = self.map_scene.addPixmap(pixmap)

        item.setOffset(
            -pixmap.width() / 2,
            -pixmap.height() / 2,
        )

        #Display width in original campaign-image pixels.
        item.setScale(80 / pixmap.width())
        item.setPos(center_x, center_y)
        item.setZValue(200)

        item.setTransformationMode(
            Qt.TransformationMode.SmoothTransformation
        )

        #Keep ordinary map selection working beneath the counter.
        item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)

        self.unit_items[unit_id] = item
        item.setData(0, unit_id)
        item.setToolTip(unit["name"])
        item.setVisible(not self.counter_housed(unit))

    def layout_stack(self, key):
        ids = stack_ids(self.units, key)
        _, x, y = self.hex_key_geometry(key)
        display = self.campaign_hex_display_area(key)
        if display is not None:
            # Clipped hexes use their visible placement point at normal counter size.
            x, y = display.center().x(), display.center().y()
        index = 0
        for uid in ids:
            item = self.unit_items[uid]
            housed = self.counter_housed(self.units[uid])
            item.setVisible(not housed)
            if housed:
                continue
            # A small fan exposes the stack without spreading across the hex.
            item.setScale(80 / item.pixmap().width())
            offset = min(index, 5) * 6
            item.setPos(x + offset, y - offset)
            item.setZValue(200 + index * 0.001)
            index += 1

    def reset_counter_selection(self):
        self.cancel_ground_attack_selection()
        self.stop_border_tool()
        self.msr_origin = None
        self.national_supply_origin = None
        self.clear_movement_range()
        self.clear_move_path_graphics()
        self.clear_hex_highlight()
        self.selected_hex_key = None
        self.moving_unit_id = None
        self.cancel_move_shortcut.setEnabled(False)
        if self.unit_highlight is not None:
            self.map_scene.removeItem(self.unit_highlight)
            self.unit_highlight = None
        self.selected_unit_id = None
        self.campaign_metadata = {}
        self.units = {}
        self.unit_items = {}
        self.action_history = empty_history()
        self.player_setup = default_setup(initial_roster())
        self.turn_state = default_turn_state()
        self.unit_definitions_cache = None
        self.turn_changed.emit()
        self.history_changed.emit()
        self.stack_changed.emit()

    def refresh_counter_selection(self, *_):
        if (self.selected_unit_id in self.units
                and self.units[self.selected_unit_id]["hex_key"] != self.selected_hex_key):
            self.select_unit(None)
        self.stack_changed.emit()

    def clear_hex_highlight(self):
        if self.hex_highlight is not None:
            self.map_scene.removeItem(self.hex_highlight)
        self.hex_highlight = None
        self.highlighted_hex_key = None

    def inset_hex_path(self, key, inset):
        grid, x, y = self.hex_key_geometry(key)
        path = QPainterPath()
        path.addPolygon(QPolygonF([
            QPointF(x + (px - x) * inset, y + (py - y) * inset)
            for px, py in hex_vertices(grid, x, y)
        ]))
        path.closeSubpath()
        return path

    def refresh_hex_highlight(self, *_):
        key = self.selected_hex_key
        if key == self.highlighted_hex_key:
            return
        self.clear_hex_highlight()
        if key is not None and key[0] in self.board_records:
            pen = QPen(QColor("#b4dced"), 2)
            pen.setCosmetic(True)
            self.hex_highlight = TransportStroke(self.inset_hex_path(key, .96), pen)
            self.hex_highlight.setZValue(99)
            self.map_scene.addItem(self.hex_highlight)
            self.highlighted_hex_key = key

    def select_unit(self, unit_id, *, emit=True):
        if unit_id is not None and (unit_id not in self.units or self.units[unit_id]["hex_key"] is None):
            return
        if unit_id is not None and self.counter_housed(self.units[unit_id]):
            unit_id = None
        if unit_id != self.selected_unit_id:
            self.cancel_ground_attack_selection()
            self.move_feedback = ""
        if self.unit_highlight is not None:
            self.map_scene.removeItem(self.unit_highlight)
            self.unit_highlight = None
        self.selected_unit_id = unit_id
        if unit_id is not None:
            item = self.unit_items[unit_id]
            # Draw the outline above the stack without changing stack order.
            rect = item.sceneBoundingRect().adjusted(-2, -2, 2, 2)
            pen = QPen(QColor("#f0d39a"), 2)
            pen.setCosmetic(True)
            path = QPainterPath()
            path.addRect(rect)
            self.unit_highlight = TransportStroke(path, pen)
            self.map_scene.addItem(self.unit_highlight)
            self.unit_highlight.setZValue(201)
            self.unit_highlight.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        if emit:
            self.stack_changed.emit()

    def flip_unavailable_reason(self):
        if self.moving_unit_id is not None:
            return "Finish or cancel the counter move before flipping."
        if self.selected_unit_id not in self.units:
            return "Select a counter to flip."
        if self.units[self.selected_unit_id].get("airfield"):
            return "This airfield has a single playable face."
        if self.terrain_brush_enabled or self.transport_draw_mode or self.edge_pick_mode:
            return "Turn off terrain painting, transport drawing, and edge picking before flipping."
        try:
            flipped_instance(self.units[self.selected_unit_id], self.counter_project_dir)
        except ValueError as error:
            return str(error)
        return ""

    def flip_selected_counter(self, *_):
        reason = self.flip_unavailable_reason()
        if reason:
            self.window().statusBar().showMessage(reason)
            return False
        uid = self.selected_unit_id
        # Resolve and render completely before changing the current instance.
        try:
            updated, pixmap = flipped_instance(self.units[uid], self.counter_project_dir)
        except ValueError as error:
            self.window().statusBar().showMessage(str(error))
            return False
        before = deepcopy(self.units[uid])
        self.units[uid] = updated
        item = self.unit_items[uid]
        item.setPixmap(pixmap)
        item.setOffset(-pixmap.width() / 2, -pixmap.height() / 2)
        self.layout_stack(updated["hex_key"])
        self.select_unit(uid)
        self.record_counter_action("flip", before, updated,
                                   f"Flipped {updated['name']} to {updated['active_face']}")
        self.window().statusBar().showMessage(
            f"Flipped {updated['name']} to {updated['active_face']} | No gameplay effects applied"
        )
        return True

    def move_unavailable_reason(self):
        if self.moving_unit_id is not None:
            return self.move_feedback or "Click a highlighted destination. Press Escape to cancel, or click Done Move."
        if self.selected_unit_id not in self.units:
            return "Select a counter to move."
        if (
            self.terrain_brush_enabled
            or self.weather_brush_enabled
            or self.weather_fill_enabled
            or self.transport_draw_mode
            or self.edge_pick_mode
            or self.border_tool
        ):
            return "Turn off mapping tools before moving counters."

        defs = self.load_unit_definitions_lookup()
        unit = self.units[self.selected_unit_id]
        if unit.get("entrained"):
            return "Use Railway Operations to travel by rail or record detraining before a ground move."
        if self.overrun_movement_ended(unit):
            return "This counter must stop after the overrun."
        udef = defs.get(unit["type_id"])
        if reason := opening_movement_restriction(unit, self.turn_state):
            return reason

        # Enforce Rule 6 phase and side restrictions when campaign boards are active
        if self.board_records:
            sub = current_substep(self.turn_state)
            sub_id = sub["substep_id"]
            valid_phases = ("movement_ground_and_air", "reaction_movement", "pursuit_movement")
            if sub_id not in valid_phases:
                return f"Ground movement is not permitted during {sub['title']} (R16a 6.3)."

            if udef and udef.get("review_status") == "Verified":
                cat = udef.get("counter_category", "Ground unit")
                if cat == "Ground unit":
                    u_info = classify_ground_unit_movement(udef, active_face=self.effective_unit_face(unit))
                    if u_info["status"] != "allowed":
                        return u_info["explanation"]
                    if u_info["value"].get("is_rail_only"):
                        return "Use Railway Operations for this rail-only counter."

                p_side = phasing_side(self.turn_state)
                np_side = non_phasing_side(self.turn_state)
                u_side = self.campaign_unit_side(udef)

                if sub_id in ("movement_ground_and_air", "pursuit_movement") and u_side != p_side and u_side in ("axis", "allied"):
                    return f"Only {p_side.title()} units may move during {sub['phase']} (R16a 6.3)."
                if sub_id == "reaction_movement" and u_side != np_side and u_side in ("axis", "allied"):
                    return f"Only non-phasing ({np_side.title()}) units may move during Reaction Phase (R16a 6.3.d)."
            if sub_id == "pursuit_movement":
                if self.campaign_unit_side(udef) != phasing_side(self.turn_state):
                    return "Pursuit requires a verified phasing ground counter (R16a 6.3.e)."
                _, mode = self.counter_movement_allowance(unit)
                pursuit = self.pursuit_allowance_for_unit(unit, udef, road_only=mode == "Road Pursuit")
                if pursuit["status"] != "allowed":
                    return pursuit["explanation"]
            supply = self.ground_supply_status(unit)
            if sub_id == "reaction_movement":
                reacting_side = non_phasing_side(self.turn_state)
                if (not udef or udef.get("review_status") != "Verified" or udef.get("counter_category") != "Ground unit"
                        or self.campaign_unit_side(udef) != reacting_side):
                    return "Reaction requires a verified non-phasing ground counter (R16a 6.3.d)."
                proximity = self.reaction_start_proximity(self.reaction_origin(unit), reacting_side, defs)
                if not self.committed_movement(unit) and proximity == "enemy":
                    return "Reaction must start at least three hexes from enemy ground units (R16a 7.C.2.h.ii)."
                if not self.committed_movement(unit) and proximity == "unknown":
                    return "Reaction is pending. Verify the allegiance and classification of nearby counters."
                if not self.reaction_distances(unit, defs):
                    return "Reaction needs a resolved attack or recorded overrun that cleared a hex 3–7 hexes from the start (R16a 7.C.2.h.ii)."
                if supply is None:
                    return "Record the counter's supply before Reaction Movement (R16a 7.C.2.h)."
                if supply not in ("General", "Offensive"):
                    return f"Units at {supply} cannot use Reaction Movement (R16a 15.I.1)."
                if self.counter_movement_allowance(unit)[0] == 0:
                    return "This counter has no Reaction MPs after rounding down half its allowance (R16a 7.C.2.h)."
            if sub_id == "movement_ground_and_air" and supply == "U3":
                return "Units at U3 have no Ground Movement allowance (R16a 15.I.1.b.iii)."
        if self.committed_movement(unit):
            allowance, _ = self.counter_movement_allowance(unit)
            if self.movement_points_spent(unit) >= allowance:
                return "This counter has spent its movement allowance for this window."
        return ""

    def detrain_unavailable_reason(self, unit):
        if not unit or not unit.get("entrained"):
            return "Select an entrained counter."
        if self.history_blocked():
            return "Finish the active map action before recording detraining."
        definition = self.load_unit_definitions_lookup().get(unit["type_id"])
        side = self.campaign_unit_side(definition)
        info = classify_ground_unit_movement(definition, active_face=self.effective_unit_face(unit))
        if (info.get("value") or {}).get("is_rail_only"):
            return "Rail-only counters cannot detrain to move across a break or change trains (R16a 7.G.7)."
        if (not self.board_records or current_substep(self.turn_state)["substep_id"] != "movement_ground_and_air"
                or side != phasing_side(self.turn_state)):
            return "Record detraining during the owning side’s Movement Phase (R16a 7.F.2.d.ii)."
        return ""

    def detrain_selected_counter(self, *_):
        unit = self.units.get(self.selected_unit_id)
        if reason := self.detrain_unavailable_reason(unit):
            self.window().statusBar().showMessage(reason)
            return False
        answer = QMessageBox.question(self, "Record Detraining",
                                      f"Confirm that {unit['name']} has detrained in its current hex. "
                                      "Any unused rail points on this trip are discarded.",
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                                      QMessageBox.StandardButton.Cancel)
        if answer != QMessageBox.StandardButton.Yes:
            return False
        before = deepcopy(unit)
        unit["entrained"] = False
        unit.pop("rail_travel", None)
        self.record_counter_action("detrain", before, unit, f"Recorded detraining for {unit['name']}")
        self.stack_changed.emit()
        return True

    def movement_window(self):
        state = self.turn_state
        return [state["game_turn"], state["player_turn_index"], current_substep(state)["substep_id"]]

    def committed_movement(self, unit):
        movement = unit.get("ground_movement")
        return movement if movement and movement["window"] == self.movement_window() else None

    def movement_points_spent(self, unit):
        movement = self.committed_movement(unit)
        return Fraction(movement["spent"]) if movement else Fraction(0)

    def allows_minimum_move(self, unit):
        substep = current_substep(self.turn_state)["substep_id"]
        return (
            not self.committed_movement(unit)
            and substep != "reaction_movement"
            and self.ground_supply_status(unit) != "U3"
            and (substep != "pursuit_movement" or self.pursuit_allowance_for_unit(unit)["status"] == "allowed")
            and (self.moving_unit_id != unit["unit_id"] or len(self.move_path) == 1)
        )

    def ground_supply_status(self, unit):
        record = unit.get("ground_supply", {})
        if record.get("player_turn") == self.movement_window()[:2]:
            return record["status"]
        marker = unit.get("supply_marker")
        return supply_marker_status(marker) if marker else None

    def set_selected_ground_supply(self, status):
        self.set_ground_supply(self.selected_unit_id, status)

    def set_ground_supply(self, unit_id, status):
        self._record_ground_supply(unit_id, status, initial_review=False)

    def review_ground_supply(self, unit_id, finding):
        self._record_ground_supply(unit_id, finding, initial_review=True)

    def _ground_supply_assessment(self, unit, status, *, trace=None):
        updated = unit.copy()
        prior = unit.get("ground_supply", {})
        window = self.movement_window()[:2]
        updated["ground_supply"] = {**prior, "player_turn": window, "status": status}
        if trace is not None:
            updated["ground_supply"]["continental_trace"] = trace.report
        elif (prior.get("player_turn"), prior.get("status")) != (window, status):
            updated["ground_supply"].pop("continental_trace", None)
        if status in ("General", "Offensive"):
            updated.pop("supply_marker", None)
        check = updated.get("collapse_check")
        if status != "U3" and check and check["u3_rolls"]:
            updated["collapse_check"] = {**check, "u3_rolls": 0}
        return updated

    def _record_ground_supply(self, unit_id, status, *, initial_review):
        unit = self.units.get(unit_id)
        valid = (None, "General", "Offensive", *SUPPLY_FINDINGS) if initial_review else (None, *GROUND_SUPPLY_STATES)
        substep = current_substep(self.turn_state)["substep_id"]
        if (unit is None or not self.board_records or self.history_blocked()
                or self.turn_state["at_game_turn_start"] or status not in valid
                or (initial_review and substep != "initial_supply_and_events")):
            raise ValueError("Select a ground counter in a Player Turn before confirming supply.")
        definition = self.load_unit_definitions_lookup().get(unit["type_id"], {})
        if definition.get("counter_category") != "Ground unit" or definition.get("review_status") != "Verified":
            raise ValueError("Select a verified ground counter.")
        if substep == "pursuit_movement" and self.committed_movement(unit):
            raise ValueError("Supply is locked after the counter moves in Pursuit.")
        updated = unit.copy()
        marker = unit.get("supply_marker")
        if initial_review and status in SUPPLY_FINDINGS:
            marker = assess_supply_marker(marker, status, self.turn_state,
                                          legacy_status=unit.get("ground_supply", {}).get("status"))
            updated["supply_marker"] = marker
            status = supply_marker_status(marker)
        elif status is not None and (marker is None or status != supply_marker_status(marker)):
            updated.pop("supply_marker", None)
        if status is None:
            updated.pop("ground_supply", None)
        else:
            updated = self._ground_supply_assessment(updated, status)
        if updated == unit:
            return
        self.units[unit["unit_id"]] = updated
        effective = self.ground_supply_status(updated) or "Unknown"
        self.record_counter_action("ground_supply", unit, updated,
                                   f"Recorded supply for {unit['name']}: {effective}")
        self.stack_changed.emit()

    def ground_collapse_context(self, uid):
        if (not self.board_records or self.history_blocked()
                or current_substep(self.turn_state)["substep_id"] != "initial_supply_and_events"):
            raise ValueError("Check ground collapse in the Initial Phase after supply review.")
        unit = self.units.get(uid)
        details = pending_collapse(unit, self.movement_window()[:2]) if unit else None
        if details is None:
            raise ValueError("Confirm a U2 or U3 assessment for this phase before rolling. Each counter rolls once.")
        definition = self.load_unit_definitions_lookup().get(unit["type_id"], {})
        if definition.get("counter_category") != "Ground unit" or definition.get("review_status") != "Verified":
            raise ValueError("Collapse needs a verified ground counter.")
        key = unit["hex_key"]
        city, city_evidence = self.collapse_city_evidence(key, self.campaign_unit_side(definition))
        weather = self.evaluate_hex_weather(key).get("value") or {}
        temperature = weather.get("temperature")
        freezing = temperature == "F" if temperature in ("F", "C", "W", "H") else None
        weather_evidence = (
            f"Current campaign weather: {'freezing' if freezing else 'not freezing'}."
            if freezing is not None else "Current temperature is unverified. Confirm weather if it affects the roll."
        )
        return CollapseContext(*details, city, freezing, city_evidence, weather_evidence)

    def collapse_city_evidence(self, key, side):
        """Use verified settlement details and applied gameplay ownership changes (R16a 15.I.1.c)."""
        props = self.map_definitions.get(key, {})
        settlement = props.get("settlement") or {}
        kind = settlement.get("type")
        ref = self.mapped_hex_reference(key)
        if not (props.get("review_status") == "Verified" or props.get("details_review_status") == "Verified"):
            return None, f"{ref}: Settlement details need verification before city protection can be determined."
        if kind in ("None", "Small City", "Large Town", "Town", "Point of Interest"):
            return "none", f"{ref}: Verified settlement type is {kind}. City protection requires a Major or Great City."
        if kind not in ("Major City", "Great City"):
            return None, f"{ref}: The verified details lack a usable settlement type."
        place = f"{settlement.get('name') or ref} ({kind})"
        owner = self.hexes.get(key, {}).get("owner_side")
        if side not in ("axis", "allied") or owner not in SIDES:
            return None, f"{place}: Counter allegiance or current city ownership is unknown."
        if owner != side:
            return "none", f"{place}: Current campaign owner is {owner.title()}."
        history = self.action_history
        for entry in reversed(history["entries"][:history["cursor"]]):
            change = next((item for item in ownership_changes(entry) if tuple(item["key"]) == key), None)
            if change is None:
                continue
            if (entry["kind"] in ("move", "combat_retreat", "combat_advance")
                    and {change["before"], change["after"]} == {"axis", "allied"} and change["after"] == side):
                return "captured", f"{place}: Captured by {side.title()} in campaign history. {entry['description']}."
            break
        return None, (
            f"{place}: Owned by {side.title()}. Applied campaign history does not establish capture "
            "or continuous ownership since September I 1939. Confirm from scenario history or a player ruling."
        )

    def roll_ground_collapse(self, uid, *, city, freezing, manual_faces=None):
        context = self.ground_collapse_context(uid)
        if context.city is not None and context.city != city:
            raise ValueError("The city condition must agree with the verified campaign evidence.")
        if context.freezing is not None and context.freezing != freezing:
            raise ValueError("The weather must agree with the current campaign result.")
        status, prior = context.status, context.prior_rolls
        threshold, modifiers = collapse_modifiers(status, prior, city, freezing)
        before = self.units[uid]
        definition = self.load_unit_definitions_lookup()[before["type_id"]]
        assignment = before.get("face_assignment") or definition
        face = identified_face(before, assignment, self.counter_project_dir)
        other = "back" if face == "front" else "front"
        faces = definition.get("faces", {})
        active_status = faces.get(face, {}).get("status")
        other_status = faces.get(other, {}).get("status")
        if (active_status != "Reduced" and assignment.get("back_appearance") == "Printed image"
                and other_status in (None, "", "Unknown")):
            raise ValueError("Review the other printed face before rolling for reduction or elimination.")
        other_reduced = other_status == "Reduced"
        if other_reduced and active_status not in ("Full strength", "Reduced"):
            raise ValueError("Verify the active face before applying collapse.")
        can_reduce = other_reduced and active_status == "Full strength"
        # Both faces must render before rolling, so a bad assignment cannot hide a roll.
        pixmap = face_pixmap(before, self.counter_project_dir)
        if can_reduce:
            if assignment.get("back_appearance") != "Printed image":
                raise ValueError("Collapse reduction requires a reviewed printed reduced face.")
            reduced, reduced_pixmap = flipped_instance(before, self.counter_project_dir)
        roll = self.dice_service.roll("1D10", manual_faces=manual_faces, purpose=f"Ground collapse: {before['name']}")
        adjusted = roll["value"] + sum(modifiers.values())
        if adjusted < threshold:
            after, outcome = before.copy(), "survived"
        elif can_reduce:
            after, outcome, pixmap = reduced, "reduced", reduced_pixmap
        else:
            after, outcome = None, "eliminated"
        window = self.movement_window()[:2]
        if after is not None:
            after["collapse_check"] = {"player_turn": window, "u3_rolls": prior + 1 if status == "U3" else 0}
        changes = [{"unit_id": uid, "before": before, "after": after}]
        payload = {"player_turn": window, "roll": roll, "city": city, "freezing": freezing,
                   "modifiers": modifiers, "adjusted": adjusted, "outcome": outcome, "counter_changes": changes}
        payload["city_evidence"] = (context.city_evidence if context.city is not None
                                    else f"Player confirmed city condition. {context.city_evidence}")
        payload["weather_evidence"] = (
            context.weather_evidence if context.freezing is not None else
            "Weather modifier does not apply under the September I 1939 city protection."
            if freezing is None else "Player confirmed temperature."
        )
        note = f"{before['name']} {outcome} on {status} collapse ({roll['value']} adjusted to {adjusted}, threshold {threshold})"
        append_event(self.action_history, "supply_collapse", payload, note)
        self.apply_combat_counter_snapshots(changes, "after", {uid: pixmap})
        self.history_changed.emit()
        return note

    def trace_ground_supply_side(self, side, source, *, national_source=False, rail_gauge=None):
        """Check each distinct ground-counter hex once for one confirmed origin."""
        definitions = self.load_unit_definitions_lookup()
        traces, by_hex = {}, {}
        for uid, unit in self.units.items():
            definition = definitions.get(unit["type_id"], {})
            if (definition.get("counter_category") != "Ground unit" or definition.get("review_status") != "Verified"
                    or self.campaign_unit_side(definition) != side):
                continue
            key = unit["hex_key"]
            if key not in by_hex:
                by_hex[key] = self.trace_counter_supply(uid, source, national_source=national_source, rail_gauge=rail_gauge)
            traces[uid] = by_hex[key]
        return traces

    def confirm_traced_general_supply(self, traces):
        if (not self.board_records or self.history_blocked()
                or self.turn_state["at_game_turn_start"]
                or current_substep(self.turn_state)["substep_id"] != "initial_supply_and_events"):
            raise ValueError("Confirm the supply traces in the Initial Phase.")
        changes = []
        for uid, trace in traces.items():
            before = self.units.get(uid)
            if before is None or not trace.found or self.ground_supply_status(before) == "Offensive":
                continue
            after = self._ground_supply_assessment(before, "General", trace=trace)
            if before != after:
                changes.append({"unit_id": uid, "before": before, "after": after})
        if changes:
            payload = {"player_turn": self.movement_window()[:2], "counter_changes": changes}
            append_event(self.action_history, "supply_batch", payload, f"Confirmed General Supply for {len(changes)} ground counters")
            self.units.update((change["unit_id"], change["after"]) for change in changes)
            self.stack_changed.emit()
            self.history_changed.emit()
        return len(changes)

    def pursuit_allowance_for_unit(self, unit, definition=None, *, road_only=False):
        if definition is None:
            definition = self.load_unit_definitions_lookup().get(unit["type_id"], {})
        face = self.effective_unit_face(unit)
        classification = classify_ground_unit_movement(definition, active_face=face)
        if classification["status"] != "allowed" or classification["value"].get("is_rail_only"):
            return pursuit_movement_allowance(None, self.ground_supply_status(unit))
        info = classification["value"]
        kind = classification["inputs"].get("unit_type")
        nationality = nationality_key(definition.get("nationality") or "")
        special_semi_mot = (info["is_semi_motorised"] and kind in ("Armour", "Light Armour", "Mechanised")
                            and (self.campaign_unit_side(definition) == "axis"
                                 or nationality in {"soviet union", "soviet", "ussr", "the soviet union"}))
        return pursuit_movement_allowance(
            info["printed_ma"], self.ground_supply_status(unit),
            is_cavalry_or_motorised=(info["is_cavalry"] or info["is_motorised"]) and not info["is_semi_motorised"],
            is_special_semi_mot_arm_mech=special_semi_mot,
            along_road_or_track_for_semi_mot=road_only and info["is_semi_motorised"],
            is_bicycle_on_road_in_good_weather=road_only and kind == "Bicycle Infantry",
        )

    def pursuit_road_option(self, unit):
        definition = self.load_unit_definitions_lookup().get(unit["type_id"], {})
        base = self.pursuit_allowance_for_unit(unit, definition)
        road = self.pursuit_allowance_for_unit(unit, definition, road_only=True)
        return (base["status"] == road["status"] == "allowed"
                and road["value"]["movement_points"] > base["value"]["movement_points"])

    def counter_movement_allowance(self, unit):
        mode = self.movement_mode if self.movement_mode in ("Tactical", "Operational", "Administrative") else "Tactical"
        committed = self.committed_movement(unit)
        if committed:
            mode = committed["mode"]
        defs = self.load_unit_definitions_lookup()
        udef = defs.get(unit["type_id"])
        sub_id = current_substep(self.turn_state)["substep_id"]
        if sub_id == "pursuit_movement":
            wants_road = committed["mode"] == "Road Pursuit" if committed else self.movement_mode == "Road Pursuit"
            road_only = wants_road and self.pursuit_road_option(unit)
            pursuit = self.pursuit_allowance_for_unit(unit, udef or {}, road_only=road_only)
            allowance = pursuit["value"]["movement_points"] if pursuit["status"] == "allowed" else 0
            if self.current_overrun_effects(unit).get("pursuit_half"):
                allowance = floor_whole(to_fraction(allowance) / 2)
            return Fraction(allowance), "Road Pursuit" if road_only else "Pursuit"

        u_info_dict = None
        if udef and udef.get("review_status") == "Verified":
            u_res = classify_ground_unit_movement(udef, active_face=self.effective_unit_face(unit))
            if u_res["status"] == "allowed":
                u_info_dict = u_res["value"]

        if u_info_dict:
            if sub_id == "reaction_movement":
                allowance = Fraction(
                    floor_whole(to_fraction(u_info_dict["effective_base_ma"]) * Fraction(1, 2))
                )
                mode = "Reaction"
            else:
                allow_res = movement_allowance_for_mode(u_info_dict["effective_base_ma"], mode)
                allowance = to_fraction(allow_res["value"])
        else:
            allowance = Fraction(10)
            mode = "Tactical"

        supply_factor, _ = ground_supply_effects(self.ground_supply_status(unit))
        return allowance * supply_factor, mode

    def begin_counter_move(self, *_):
        reason = self.move_unavailable_reason()
        if reason:
            self.window().statusBar().showMessage(reason)
            return False

        uid = self.selected_unit_id
        unit = self.units[uid]
        self.move_total_mps, self.movement_mode = self.counter_movement_allowance(unit)
        self.reaction_target_draft = None
        if self.movement_mode == "Reaction":
            target = self.confirmed_reaction_target(unit)
            if target is None:
                origins = self.reaction_targets(unit, self.load_unit_definitions_lookup())
                labels = [f"{self.mapped_hex_reference(key)} · {distance} hexes from start"
                          for key, distance in origins.items()]
                if not labels:
                    return False
                label, accepted = QInputDialog.getItem(self, "Choose Reaction Target", "Qualifying enemy operation",
                                                       labels, editable=False)
                if not accepted:
                    return False
                target = list(origins)[labels.index(label)]
                answer = QMessageBox.question(
                    self, "Confirm Reaction Isolation",
                    f"Confirm {unit['name']} is un-isolated for Reaction Movement (R16a 7.C.2.h.i).",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return False
            self.reaction_target_draft = target

        self.moving_unit_id = uid
        self.move_feedback = ""
        self.move_origin_hex = unit["hex_key"]
        self.move_path = [unit["hex_key"]]
        self.move_steps = []
        self.move_spent_mps = self.movement_points_spent(unit)
        self.clear_move_path_graphics()
        self.cancel_move_shortcut.setEnabled(True)
        self.setFocus()
        self.stack_changed.emit()
        self.window().statusBar().showMessage(
            f"Moving {unit['name']} ({self.movement_mode} mode): "
            f"{format_fraction(self.move_total_mps - self.move_spent_mps)} MP available. Click a highlighted destination to move."
        )
        return True

    def reaction_origin(self, unit):
        if movement := self.committed_movement(unit):
            if "reaction_origin" in movement:
                return tuple(movement["reaction_origin"])
        if self.moving_unit_id == unit["unit_id"]:
            return self.move_origin_hex
        return unit["hex_key"]

    def confirmed_reaction_target(self, unit):
        movement = self.committed_movement(unit) or {}
        key = movement.get("reaction_target")
        return tuple(key) if key is not None else None

    def record_selected_cleared_overrun(self):
        key = self.selected_hex_key
        if not self.board_records or self.history_blocked() or key not in self.hexes:
            raise ValueError("Select the cleared overrun hex and finish any active move first.")
        terrain = self.map_definitions.get(key, {})
        if terrain_component_verified(terrain) and terrain.get("surface") == "Water":
            raise ValueError("A ground overrun cannot be recorded in verified open water.")
        side = phasing_side(self.turn_state)
        works = FieldWorks(self)
        if works.level(key) >= 3 and works.ledger.works[key]["side"] != side:
            raise ValueError("Recorded Level 3 or 4 field works prohibit an overrun under Rule 7.E.")
        definitions = self.load_unit_definitions_lookup()
        for uid in stack_ids(self.units, key):
            definition = definitions.get(self.units[uid]["type_id"], {})
            if (definition.get("counter_category") in (None, "", "Ground unit")
                    and (definition.get("review_status") != "Verified" or self.campaign_unit_side(definition) != side)):
                raise ValueError("Resolve opposing or unverified ground occupants before recording the overrun.")
        before = self.turn_state
        after = record_cleared_overrun(before, key)
        self.commit_combat_turn_action("reaction_overrun", before, after,
                                       f"Player confirmed a cleared overrun at {self.mapped_hex_reference(key)}")

    def current_overrun_effects(self, unit):
        effects = unit.get("overrun_effects", {})
        return effects if effects.get("player_turn") == self.movement_window()[:2] else {}

    def overrun_movement_ended(self, unit):
        effects = self.current_overrun_effects(unit)
        return effects.get("airborne_stop") or self.movement_window()[2] in effects.get("ended", ())

    def overrun_opportunities(self):
        window = current_substep(self.turn_state)["substep_id"]
        if not self.board_records or self.history_blocked() or window not in OVERRUN_WINDOWS:
            return {}
        definitions = self.load_unit_definitions_lookup()
        side = phasing_side(self.turn_state)
        enemies = self.enemy_ground_hexes(side, definitions)

        def eligible(uid):
            unit = self.units.get(uid)
            if unit is None:
                return False
            definition = definitions.get(unit["type_id"], {})
            return (definition.get("review_status") == "Verified" and definition.get("counter_category") == "Ground unit"
                    and self.campaign_unit_side(definition) == side and not self.overrun_movement_ended(unit))

        if window == "combat_resolution":
            resolved = self.turn_state["resolved_attack_ids"]
            if not resolved:
                return {}
            attack = next(item for item in self.turn_state["declared_attacks"] if item["attack_id"] == resolved[-1])
            target = tuple(attack["target_hex"])
            if target not in enemies:
                return {}
            neighbors = {key for key, _ in self.movement_neighbors(target, {})}
            attackers = [uid for uid in attack["attacker_ids"] if eligible(uid) and self.units[uid]["hex_key"] in neighbors]
            return {target: attackers} if attackers else {}
        origin = self.selected_hex_key
        if origin is None:
            return {}
        attackers = [uid for uid in stack_ids(self.units, origin) if eligible(uid)]
        return ({key: attackers for key, _ in self.movement_neighbors(origin, {}) if key in enemies}
                if attackers else {})

    def apply_ground_overrun(self, plan, roll, selections, *, retreat=None):
        """Commit the adjudicated outcome, spending, and Reaction evidence as one action."""
        if self.history_blocked() or plan.turn != self.turn_state or plan.original != self.units:
            raise ValueError("The turn or the overrun participants changed during review.")
        required, annihilate = plan.losses(roll)
        projected = self.units.copy()
        paths = {}
        if plan.retreat_first:
            if (retreat is None or retreat.view is not self or retreat.target != plan.target or retreat.pending
                    or retreat.turn != self.turn_state or retreat.original != self.units
                    or set(retreat.paths) != set(plan.defenders)
                    or any(uid not in retreat.units or retreat.units[uid]["hex_key"] == plan.target
                           for uid in plan.defenders)):
                raise ValueError("Every defender must complete a legal retreat before combat.")
            for uid in plan.defenders:
                projected[uid] = retreat.units[uid]
                paths[uid] = retreat.paths[uid]
        else:
            for uid in plan.defenders:
                projected.pop(uid)
        options = self.combat_casualty_options(
            plan.attackers, plan.definitions, decisive=True, annihilated=annihilate,
        )
        if required and required == plan.attacking_sp:
            selections = {option.unit_id: "eliminate" for option in options}
        casualties, _ = self.prepare_combat_casualties(required, options, selections)
        for change in casualties:
            uid = change["unit_id"]
            if change["after"] is None:
                projected.pop(uid)
            else:
                projected[uid] = change["after"]
        survivors = [uid for uid in plan.attackers if uid in projected]
        plan.check_stacking(self, survivors, projected)
        for order, uid in enumerate(survivors, 1 + max(
            (u["stack_order"] for u in projected.values() if u["hex_key"] == plan.target), default=-1
        )):
            before = self.units[uid]
            after = {**projected[uid], "hex_key": plan.target, "stack_order": order}
            effects = {**self.current_overrun_effects(before), "player_turn": self.movement_window()[:2]}
            if plan.attack_id:
                effects["pursuit_half"] = True
            else:
                spent = self.movement_points_spent(before) + to_fraction(plan.costs[uid]["total"])
                after["ground_movement"] = {"window": self.movement_window(), "mode": plan.modes[uid], "spent": str(spent)}
            if plan.ends_movement:
                effects["ended"] = list(dict.fromkeys([*effects.get("ended", ()), plan.window]))
            if uid in plan.airborne_stop:
                effects["airborne_stop"] = True
            if len(effects) > 1:
                after["overrun_effects"] = effects
            projected[uid] = after
            paths[uid] = [before["hex_key"], plan.target]

        changes, pixmaps, added_hexes = [], {}, {}
        for uid in (*plan.attackers, *plan.defenders):
            before, after = self.units[uid], projected.get(uid)
            path = paths.get(uid, [before["hex_key"]])
            for key in path:
                if key not in self.hexes:
                    added_hexes[key] = self.movement_hex_record(key)
            face_pixmap(before, self.counter_project_dir)
            if after is not None:
                pixmaps[uid] = face_pixmap(after, self.counter_project_dir)
            changes.append({"unit_id": uid, "before": before, "after": after, "path": path})
        after_turn = self.turn_state
        if plan.window == "movement_ground_and_air" and list(plan.target) not in self.turn_state.get("cleared_overruns", []):
            after_turn = record_cleared_overrun(self.turn_state, plan.target)
        _, claimant = self.assess_hex_occupation(plan.target, units_by_id=projected)
        owners = [{"key": list(plan.target), "before": self.hexes[plan.target]["owner_side"], "after": claimant}] if claimant else []
        payload = {
            "before_turn": self.turn_state, "after_turn": after_turn, "attack_id": plan.attack_id,
            "target": list(plan.target), "attackers": plan.attackers, "defenders": plan.defenders,
            "factors": list(map(str, plan.factors)), "odds": str(plan.odds), "costs": plan.costs, "modes": plan.modes,
            "review": plan.review,
            "roll": roll, "weak_defence": plan.weak_defence, "attacking_sp": str(plan.attacking_sp),
            "required_sp": str(required), "annihilate_attackers": annihilate, "retreat_first": plan.retreat_first,
            "ends_movement": plan.ends_movement, "airborne_stop": sorted(plan.airborne_stop),
            "casualties": [{"unit_id": change["unit_id"], "sp": change["sp"]} for change in casualties],
            "counter_changes": changes, "ownership_changes": owners,
        }
        note = f"Ground overrun at {self.mapped_hex_reference(plan.target)} ({format_fraction(plan.odds)}:1)"
        append_event(self.action_history, "ground_overrun", payload, note)
        self.hexes.update(added_hexes)
        self.turn_state = after_turn
        self.apply_hex_ownership(owners, "after")
        self.apply_combat_counter_snapshots(changes, "after", pixmaps)
        self.turn_changed.emit()
        self.history_changed.emit()
        return note

    def cancel_counter_move(self, *_):
        if self.moving_unit_id is None:
            return
        uid = self.moving_unit_id
        unit = self.units[uid]
        origin = self.move_origin_hex
        if reason := opening_movement_restriction(unit, self.turn_state):
            self.report_move_feedback(reason, rejected=True)
            return False
        curr = unit["hex_key"]
        if curr != origin:
            unit["hex_key"] = origin
            self.layout_stack(curr)
            self.layout_stack(origin)
        self.clear_move_path_graphics()
        self.moving_unit_id = None
        self.move_feedback = ""
        self.move_origin_hex = None
        self.move_path = []
        self.move_steps = []
        self.reaction_target_draft = None
        self.cancel_move_shortcut.setEnabled(False)
        self.selected_hex_key = origin
        self.select_unit(uid)
        self.stack_changed.emit()
        self.window().statusBar().showMessage("Counter move cancelled; returned to starting hex.")

    def finish_counter_move(self, destination=None):
        """Finalize the completed route and commit to Action History."""
        if self.moving_unit_id is None:
            return False
        uid = self.moving_unit_id
        unit = self.units[uid]
        origin = self.move_origin_hex

        # If a destination argument is provided directly (e.g. from tests or teleport fallback):
        if destination is not None:
            dest = self.canonical_hex_key(destination)
            if self.movement_mode == "Reaction" and dest != unit["hex_key"]:
                return False
            if dest != unit["hex_key"]:
                unit["hex_key"] = dest
                self.layout_stack(origin)
                self.layout_stack(dest)
                if dest not in self.move_path:
                    self.move_path.append(dest)
        else:
            dest = unit["hex_key"]

        reaction_origin = self.reaction_origin(unit) if self.movement_mode == "Reaction" else None
        before = deepcopy(unit)
        before["hex_key"] = origin
        prior_spent = self.movement_points_spent(unit)
        if len(self.move_path) > 1:
            # R16a 7.A, 7.C.2.a and 7.D.1.d, printed pp37–39 / PDF pp39–41.
            unit["ground_movement"] = {
                "window": self.movement_window(),
                "mode": self.movement_mode,
                "spent": str(self.move_spent_mps),
            }
            if reaction_origin is not None:
                unit["ground_movement"]["reaction_origin"] = list(reaction_origin)
                unit["ground_movement"]["reaction_target"] = list(self.reaction_target_draft)
                unit["ground_movement"]["reaction_unisolated"] = True

        # A round trip keeps its original stack position even when it spent MPs.
        if dest != origin:
            unit["stack_order"] = max(
                (u["stack_order"] for u in self.units.values() if u["hex_key"] == dest and u["unit_id"] != uid),
                default=-1,
            ) + 1

        changes = self.route_ownership_changes(unit) if destination is None else []
        self.apply_hex_ownership(changes, "after")
        self.clear_move_path_graphics()
        self.moving_unit_id = None
        self.move_feedback = ""
        self.cancel_move_shortcut.setEnabled(False)
        self.selected_hex_key = dest
        self.select_unit(uid)

        desc = (
            f"Moved {unit['name']} ({self.movement_mode}): {len(self.move_path) - 1} hex(es) "
            f"from {self.hex_reference(origin)} to {self.hex_reference(dest)} "
            f"({format_fraction(self.move_spent_mps - prior_spent)} MP spent)"
        )
        if changes:
            desc += f". Gained ownership of {len(changes)} hex(es)"
        route = {"path": self.move_path, "steps": self.move_steps} if len(self.move_path) > 1 and (
            len(self.move_steps) == len(self.move_path) - 1
        ) else None
        self.record_counter_action("move", before, unit, desc, ownership=changes, route=route)
        self.move_origin_hex = None
        self.move_path = []
        self.move_steps = []
        self.reaction_target_draft = None
        self.stack_changed.emit()
        self.window().statusBar().showMessage(f"Finished move: {desc}.")
        return True

    def hex_reference(self, key):
        return self.hexes.get(key, {}).get("game_reference", str(key))

    def record_counter_action(self, kind, before, after, description, *, ownership=None, route=None):
        append_action(self.action_history, kind, before, after, description, ownership=ownership, route=route)
        self.history_changed.emit()

    def campaign_unit_side(self, definition):
        name = (definition or {}).get("nationality")
        if not isinstance(name, str) or not name.strip():
            return None
        label = nationality_key(name)
        return next((nation["allegiance"] for nation in self.player_setup["nations"]
                     if any(label == nationality_key(alias)
                            for alias in (nation["name"], *nation.get("aliases", ())))), None)

    def regular_occupation_face(self, unit, definition):
        face = self.effective_unit_face(unit)
        face_data = (definition.get("ground") or {}).get(face) or {}
        unit_type = face_data.get("unit_type_override") or definition.get("unit_type")
        if (definition.get("review_status") == "Verified" and definition.get("counter_category") == "Ground unit"
                and unit_type in REGULAR_COMBAT_TYPES):
            return face
        return None

    def assess_hex_occupation(self, key, moving_unit=None, *, units_by_id=None):
        """Evaluate only the verified occupation cases of R16a 7.H.2.a–b."""
        owner = self.hexes.get(key, {}).get("owner_side")
        terrain = self.map_definitions.get(key, {})
        if (owner not in ("axis", "allied") or not terrain_component_verified(terrain)
                or terrain.get("surface") not in ("Land", "Mixed land/water")):
            return None, None

        units_by_id = self.units if units_by_id is None else units_by_id
        units = [unit for unit in units_by_id.values() if unit["hex_key"] == key
                 and (moving_unit is None or unit["unit_id"] != moving_unit["unit_id"])]
        if moving_unit is not None:
            units.append(moving_unit)
        definitions = self.load_unit_definitions_lookup()
        points_by_side = {}
        occupying_sides = set()
        for unit in units:
            definition = definitions.get(unit["type_id"], {})
            if definition.get("review_status") != "Verified":
                return None, None
            if definition.get("counter_category") != "Ground unit":
                continue
            side = self.campaign_unit_side(definition)
            if side not in ("axis", "allied"):
                return None, None
            occupying_sides.add(side)
            face = self.regular_occupation_face(unit, definition)
            if face is None:
                continue
            stacking = unit_stacking_points(definition, active_face=face)
            if stacking["status"] != "allowed":
                return None, None
            points_by_side[side] = points_by_side.get(side, Fraction(0)) + to_fraction(stacking["value"]["sp"])
        if len(occupying_sides) > 1:
            return None, None
        return occupation_status(owner, points_by_side)

    def route_ownership_changes(self, unit):
        definition = self.load_unit_definitions_lookup().get(unit["type_id"], {})
        if self.regular_occupation_face(unit, definition) is None:
            return []
        changes = []
        for key in dict.fromkeys(self.move_path[1:]):
            _, claimant = self.assess_hex_occupation(key, moving_unit=unit)
            if claimant:
                changes.append({"key": list(key), "before": self.hexes[key]["owner_side"], "after": claimant})
        return changes

    def apply_hex_ownership(self, changes, field):
        if changes:
            self.movement_range_signature = None
        for change in changes:
            properties = self.hexes[tuple(change["key"])]
            if change[field] is None:
                properties.pop("owner_side", None)
            else:
                properties["owner_side"] = change[field]
        if changes:
            self.overlay_cache.pop("ownership", None)
            if self.ownership_overlay_enabled:
                self.viewport().update()

    def field_fortification_level(self, key):
        return FieldWorks(self).level(key)

    def set_selected_hex_owner(self, side):
        key = self.selected_hex_key
        if key not in self.hexes or self.history_blocked() or side not in (*SIDES, None):
            return False
        before = self.hexes[key].get("owner_side")
        if before == side:
            return False
        changes = [{"key": list(key), "before": before, "after": side}]
        append_event(self.action_history, "hex_ownership", changes,
                     f"Set ownership at {self.hex_reference(key)} to {(side or 'unknown').title()}")
        self.apply_hex_ownership(changes, "after")
        self.history_changed.emit()
        self.stack_changed.emit()
        return True

    def starting_region(self, start):
        cache = {}

        def neighbors(key):
            _, cx, cy = self.hex_key_geometry(key)
            for adjacent, side in self.movement_neighbors(key, cache):
                grid, nx, ny = self.hex_key_geometry(adjacent)
                reverse, _, _ = nearest_hexside(grid, nx, ny, cx, cy)
                yield adjacent, side, reverse

        return preview_national_region(start, self.map_definitions, neighbors, outlined=True)

    def starting_region_report(self):
        start = self.selected_hex_key
        if start is None or not self.board_records:
            return "Select a land hex inside a marked starting border."
        region, reason = self.starting_region(start)
        if reason:
            return reason
        return f"The enclosed region at {self.hex_reference(start)} contains {len(region):,} land hexes."

    def history_blocked(self):
        return bool(
            self.moving_unit_id is not None
            or self.terrain_brush_enabled
            or self.weather_brush_enabled
            or self.weather_fill_enabled
            or self.transport_draw_mode
            or self.edge_pick_mode
            or self.border_tool
        )

    def set_border_tool(self, tool):
        if tool:
            if (not self.board_records or self.terrain_brush_path is None
                    or (self.history_blocked() and not self.border_tool)):
                self.window().statusBar().showMessage("Load a campaign and finish the active edit or move first.")
                return False
        self.border_tool = tool
        self.stop_border_shortcut.setEnabled(bool(tool))
        instructions = {
            "mark": "Click a hexside to mark an international border. Esc exits.",
            "erase": "Click an international border to erase it. Esc exits.",
            "fill": "Click verified land inside the marked border. Esc exits.",
            None: "Border editing off.",
        }
        self.window().statusBar().showMessage(instructions[tool])
        self.stack_changed.emit()
        self.viewport().update()
        return True

    def stop_border_tool(self):
        if self.border_tool:
            self.set_border_tool(None)

    def save_border_edit(self, definitions, description):
        self.write_terrain_records(definitions)
        self.brush_undo_stack.append(self.map_definitions)
        del self.brush_undo_stack[:-20]
        self.brush_undo = self.map_definitions
        self.map_definitions = definitions
        self.overlay_cache.clear()
        self.refresh_selected_terrain()
        self.stack_changed.emit()
        self.viewport().update()
        self.window().statusBar().showMessage(description)

    def edit_international_border(self, key, side, erase=False):
        opposite = neighbor_side(self, key, side)
        if not opposite or opposite[0][0] not in self.board_records:
            raise ValueError("This hexside has no mapped neighbor.")
        definitions = self.map_definitions.copy()
        changed = False
        value = "None" if erase else "International Border"
        for target, edge in ((key, side), opposite):
            props = definitions.get(target, {})
            sides = props.get("hexsides", {})
            old_side = sides.get(str(edge), {})
            old_value = old_side.get("border")
            if old_value not in (None, "Unknown", "None", "International Border"):
                raise ValueError("This edge has another printed border type. Edit it in the hex editor.")
            if old_value != value:
                changed = True
                updated_side = {"waterway": "Unknown", "navigation": "Unknown", **old_side, "border": value}
                definitions[target] = {**props, "hexsides": {**sides, str(edge): updated_side}}
        if changed and (not erase or any(
                self.map_definitions.get(target, {}).get("hexsides", {}).get(str(edge), {}).get("border") ==
                "International Border" for target, edge in ((key, side), opposite))):
            self.save_border_edit(definitions, "International border removed." if erase else "International border marked.")

    def apply_starting_nation(self, region, nation):
        if not region or (nation is not None and (not isinstance(nation, str) or not nation.strip())):
            raise ValueError("Choose a nation and an enclosed region.")
        definitions = self.map_definitions.copy()
        for key in region:
            props = definitions[key].copy()
            if nation is None:
                props.pop("starting_nation", None)
            else:
                if props.get("starting_nation") not in (None, "", nation):
                    raise ValueError("Some hexes already have a different starting nationality. Clear that assignment first.")
                props["starting_nation"] = nation
            definitions[key] = props
        if definitions != self.map_definitions:
            message = f"Assigned {len(region):,} hexes to {nation}." if nation else "Starting nationality cleared."
            self.save_border_edit(definitions, message)

    def click_border_tool(self, point):
        record = self.find_hex_at(point)
        if record is None:
            return
        key = self.canonical_hex_key(record["key"])
        try:
            if self.border_tool == "fill":
                region, reason = self.starting_region(key)
                if reason:
                    raise ValueError(reason)
                nations = sorted(n["name"] for n in self.player_setup["nations"] if n.get("kind") != "control_group")
                if not nations:
                    raise ValueError("Add a nation in player setup first.")
                clear = "— Clear starting nationality —"
                nation, accepted = QInputDialog.getItem(
                    self, "Starting Nationality", f"Assign nationality to {len(region):,} verified land hexes?",
                    [*nations, clear], editable=False,
                )
                if accepted:
                    self.apply_starting_nation(region, None if nation == clear else nation)
            else:
                grid, x, y = self.hex_key_geometry(key)
                side, a, b = nearest_hexside(grid, x, y, point.x(), point.y())
                dx, dy = b[0] - a[0], b[1] - a[1]
                distance = abs(dx * (point.y() - a[1]) - dy * (point.x() - a[0])) / (dx*dx + dy*dy)**.5
                if distance > min(grid["dx"], grid["dy"]) * .16:
                    raise ValueError("Click closer to the printed hexside.")
                self.edit_international_border(key, side, erase=self.border_tool == "erase")
        except (OSError, ValueError, TypeError) as error:
            self.window().statusBar().showMessage(str(error))

    def record_dice_roll(self, roll_type, *, controller="human", manual_faces=None, purpose="", rng=None):
        if not self.board_records or self.history_blocked():
            raise ValueError("Load a campaign and finish movement/mapping before recording dice.")
        service = self.dice_service if rng is None else DiceService(rng=rng)
        record = service.roll(roll_type, controller=controller, manual_faces=manual_faces,
                              purpose=purpose)
        append_event(self.action_history, "dice_roll", record,
                     f"{roll_type}: {record['value']} ({record['method']})"
                     + (f" - {record['purpose']}" if record["purpose"] else ""))
        self.history_changed.emit()
        return record

    def record_attack_result(self, record):
        """Future combat/AAR entry point; records results without changing units."""
        if not self.board_records or self.history_blocked():
            raise ValueError("Load a campaign and finish movement/mapping before recording results.")
        record = validate_attack_result(record)
        # Historical participants can later be eliminated; snapshots are not fabricated.
        key = self.canonical_hex_key(record["target_hex"])
        if key not in self.hexes:
            raise ValueError("Attack target is not recorded in the campaign.")
        record["target_hex"] = list(key)
        append_event(self.action_history, "attack_result", record,
                     f"Attack at {self.hex_reference(key)}: {record['result']} (manual)")
        self.history_changed.emit()
        return record

    def enemy_ground_hexes(self, side, definitions, *, units=None):
        if side not in ("axis", "allied"):
            return set()
        enemy = "allied" if side == "axis" else "axis"
        locations = set()
        for resident in (self.units if units is None else units).values():
            definition = definitions.get(resident["type_id"], {})
            if (definition.get("review_status") == "Verified"
                    and definition.get("counter_category") == "Ground unit"
                    and self.campaign_unit_side(definition) == enemy):
                locations.add(resident["hex_key"])
        return locations

    def ground_attack_findings(self):
        unit = self.units.get(self.selected_unit_id)
        if (unit is None or self.history_blocked() or not self.board_records
                or current_substep(self.turn_state)["substep_id"] != "combat_declare_all_attacks"
                or any(unit["unit_id"] in attack["attacker_ids"] for attack in self.turn_state["declared_attacks"])):
            return {}
        definitions = self.load_unit_definitions_lookup()
        definition = definitions.get(unit["type_id"], {})
        side = phasing_side(self.turn_state)
        if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit"
                or self.campaign_unit_side(definition) != side):
            return {}
        enemies = self.enemy_ground_hexes(side, definitions)
        return {key: self.ground_attack_eligibility(unit, key, definitions)
                for key, _ in self.movement_neighbors(unit["hex_key"], {}) if key in enemies}

    def ground_attack_targets(self):
        return sorted(key for key, (status, _) in self.ground_attack_findings().items() if status == "allowed")

    def ground_attack_eligibility(self, unit, target, definitions, *, support=True):
        """R16a 10.A, printed p73 / PDF p75. Check terrain without movement-window costs."""
        origin = unit["hex_key"]
        definition = definitions.get(unit["type_id"], {})
        if definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit":
            return "pending", "Verify the attacker's ground counter definition."
        try:
            face = identified_face(unit, unit.get("face_assignment") or definition, self.counter_project_dir)
        except ValueError as error:
            return "pending", str(error)
        unit_type = definition.get("ground", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type", "")
        artillery = ("Artillery" in unit_type or "Mortar" in unit_type) and unit_type != "Coastal Defense"
        if artillery and support:
            for attack in self.turn_state["declared_attacks"]:
                if tuple(attack["target_hex"]) != target:
                    continue
                for uid in attack["attacker_ids"]:
                    lead = self.units.get(uid)
                    if lead and self.ground_attack_eligibility(lead, target, definitions, support=False)[0] == "allowed":
                        return "allowed", "Artillery support for a separate eligible attacker under Rule 10.A."
        info = classify_ground_unit_movement(definition, active_face=face)
        if info["status"] != "allowed":
            if artillery and support and info["status"] == "prohibited":
                return "pending", "Declare an eligible lead attack before adding artillery support."
            return ("blocked" if info["status"] == "prohibited" else "pending"), info["explanation"]
        props = self.map_definitions.get(target, {})
        source = self.map_definitions.get(origin, {})
        if not (terrain_component_verified(props) and terrain_component_verified(source)):
            return "pending", "Verify the attacker and defender hex terrain."
        forward = [side for key, side in self.movement_neighbors(origin, {}) if key == target]
        reverse = [side for key, side in self.movement_neighbors(target, {}) if key == origin]
        if len(forward) != 1 or len(reverse) != 1:
            return "pending", "Verify the shared attack hexside."
        edges = [
            record.get("hexsides", {}).get(str(side), {})
            for record, side in ((source, forward[0]), (props, reverse[0]))
            if record.get("review_status") == "Verified" or record.get("details_review_status") == "Verified"
        ]
        if not edges:
            return "pending", "Verify the map details for the shared attack hexside."
        crossing = {}
        for field in ("high_mountain", "relief", "waterway", "escarpment", "coastal_cliff"):
            values = {edge.get(field) for edge in edges} - {None, "Unknown"}
            values = {"None" if value == "Absent" else value for value in values}
            if len(values) != 1:
                return "pending", f"Verify {field.replace('_', ' ')} on the shared attack hexside."
            crossing[field] = values.pop()
            if field == "high_mountain" and crossing[field] == "Present":
                if artillery:
                    return "pending", "High Mountain crossing. Declare an eligible lead attack before adding artillery support."
                return "blocked", "High Mountain hexside is prohibited under Rule 10.A and C16 p8."
        dest_weather = self.evaluate_hex_weather(target)
        source_weather = self.evaluate_hex_weather(origin)
        if any(result["status"] != "allowed" for result in (dest_weather, source_weather)):
            return "pending", "Confirm current weather for both sides of the attack hexside."
        unit_class = info["value"]
        terrain = [
            resolve_terrain_tec_key(record.get("terrain"), frozen_tier=weather["value"]["frozen_tier"])
            for record, weather in ((source, source_weather), (props, dest_weather))
        ]
        if None in terrain:
            return "pending", "Confirm the TEC terrain class for both sides of the attack hexside."
        # Artillery may use the Others combat column (10.L.10). Ordinary
        # entry still uses its actual movement class below.
        combat_class = "Others" if artillery else unit_class["tec_class"]
        road_required = combat_requires_road(terrain[0], source_weather["value"]["weather"], combat_class)
        road_required |= combat_requires_road(terrain[1], dest_weather["value"]["weather"], combat_class,
                                              relief=crossing["relief"])
        verified_transport = all(record.get("transport_review_status") == "Verified" for record in (source, props))
        links = [link["type"] for link in self.transport_segments.values()
                 if {link["source_key"], link["target_key"]} == {origin, target}] if verified_transport else []
        if road_required and not any(link in ("Tarmac Road", "Metalled Road", "Gravel Road") for link in links):
            if not verified_transport:
                return "pending", "Verify transport across this road-only attack hexside."
            if artillery:
                return "pending", "No eligible road. Declare an eligible lead attack before adding artillery support."
            return "blocked", "This attack requires a road across the shared hexside (R16a 10.A, C16 pp7–8)."
        result = evaluate_ground_step_cost(
            unit_class, props, self.turn_state["weather_state"], hexside_properties=crossing,
            crossed_transports=links, weather_result=dest_weather,
        )
        if result["status"] == "prohibited":
            if not verified_transport and "road" in result["explanation"].lower():
                return "pending", "Verify transport to determine whether the attacker could enter the defending hex."
            if artillery:
                return "pending", "Declare an eligible lead attack before adding artillery support."
            return "blocked", result["explanation"]
        if result["status"] != "allowed":
            return "pending", result["explanation"]
        return "allowed", "Terrain and crossing allow this attack under Rule 10.A."

    def begin_ground_attack_selection(self):
        findings = self.ground_attack_findings()
        if not findings or self.attack_target_items:
            return False
        for key, (status, _) in findings.items():
            color = QColor({"allowed": "#5fc99a", "pending": "#f0c984", "blocked": "#ec8188"}[status])
            pen = QPen(color, 2, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            color.setAlpha(55)
            item = self.map_scene.addPath(self.inset_hex_path(key, .94), pen, QBrush(color))
            item.setZValue(198)
            item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self.attack_target_items.append(item)
        self.setFocus()
        self.window().statusBar().showMessage("Green: declare. Amber: pending. Red: blocked. Click a hex for its finding.")
        self.stack_changed.emit()
        return True

    def cancel_ground_attack_selection(self):
        if self.attack_target_items:
            for item in self.attack_target_items:
                self.map_scene.removeItem(item)
            self.attack_target_items.clear()
            self.stack_changed.emit()

    def clear_blocked_attack_selection(self):
        if self.attack_target_items and self.history_blocked():
            self.cancel_ground_attack_selection()

    def declare_attack_at(self, point):
        # A fanned counter can be clicked near or outside its own hex centre.
        unit = next((self.units[item.data(0)] for item in self.map_scene.items(point)
                     if isinstance(item.data(0), str) and item.data(0) in self.units), None)
        record = self.find_hex_at(point) if unit is None else None
        target = unit["hex_key"] if unit is not None else record["key"] if record else None
        finding = self.ground_attack_findings().get(self.canonical_hex_key(target)) if target is not None else None
        if finding is None:
            self.window().statusBar().showMessage("Choose a highlighted defending hex or press Esc to cancel.")
            return False
        status, reason = finding
        if status != "allowed":
            self.window().statusBar().showMessage(f"{status.title()}: {reason}")
            return False
        self.cancel_ground_attack_selection()
        self.declare_selected_ground_attack(target)
        self.window().statusBar().showMessage(f"Attack declared against {self.mapped_hex_reference(self.canonical_hex_key(target))}.")
        return True

    def declare_selected_ground_attack(self, target):
        target = self.canonical_hex_key(target)
        finding = self.ground_attack_findings().get(target)
        if finding is None:
            raise ValueError("Select an eligible phasing ground counter and an adjacent enemy ground hex.")
        if finding[0] != "allowed":
            raise ValueError(f"{finding[0].title()}: {finding[1]}")
        before = self.turn_state
        after = declare_ground_attack(before, target, self.selected_unit_id, uuid4().hex)
        unit = self.units[self.selected_unit_id]
        self.commit_combat_turn_action("combat_declaration", before, after,
                                       f"{unit['name']} declared an attack on {self.hex_reference(target)}. {finding[1]}")

    def ground_attack_hexsides(self, attack):
        edges = self.ground_attacker_edges(attack)
        return set(edges.values()) if edges is not None else None

    def ground_attacker_edges(self, attack):
        """Locate all declared attackers around the target, or flag uncertain geometry."""
        target = self.canonical_hex_key(attack["target_hex"])
        neighbors = {}
        for key, side in self.movement_neighbors(target, {}):
            # A physical origin appearing on two sides is ambiguous.
            neighbors[key] = side if key not in neighbors else None
        sides = {}
        for unit_id in attack["attacker_ids"]:
            unit = self.units.get(unit_id)
            if unit is None:
                return None
            side = neighbors.get(self.canonical_hex_key(unit["hex_key"]))
            if side is None:
                return None
            sides[unit_id] = side
        return sides

    def ground_combat_factors(self, attack, *, edges=None, assume_full_supply=False, other_fortification_level=None):
        """Calculate supported components and keep unresolved inputs visible."""
        target = tuple(attack["target_hex"])
        definitions = self.load_unit_definitions_lookup()
        props = self.map_definitions.get(target, {})
        weather_state = self.evaluate_hex_weather(target).get("value") or {}
        weather, temperature = weather_state.get("weather"), weather_state.get("temperature")
        terrain = None
        if terrain_component_verified(props) and weather_state.get("frozen_tier") is not None:
            terrain = resolve_terrain_tec_key(props.get("terrain"), frozen_tier=weather_state["frozen_tier"])
        details, modifiers = [], []
        works = FieldWorks(self)
        fort = works.level(target)
        field_level = fort
        if fort and works.needs_combination(target, edges):
            field_level = (field_contribution(fort, other_fortification_level)
                           if other_fortification_level is not None else None)
        if field_level is None:
            details.append(f"Level {fort} field fortification. Review other defenses and the Level 4 cap.")
        elif fort:
            modifiers.append((FIELD_LEVELS[fort], FIELD_DRM[field_level]))
            details.append(f"Level {fort} field fortification · effective contribution {field_level} · "
                           f"DRM {FIELD_DRM[field_level]:+d} · {FIELD_ASE[field_level]} ASE from this contribution (C16 p8).")
        freezing = weather_state.get("combat_drm")
        if freezing is not None:
            modifiers.append(("freezing", freezing))
        else:
            details.append("Temperature is unresolved. Check the freezing DRM manually.")
        if terrain in TERRAIN_DRMS and weather in ("G", "P", "S"):
            modifiers.append((terrain, TERRAIN_DRMS[terrain]))
        else:
            details.append("Check the target terrain and weather DRM manually.")

        settlement = (props.get("settlement") or {}).get("type")
        city = CITY_ATTACK_FACTORS.get(settlement) if terrain_component_verified(props) else None
        city_factor = city[0] if city else Fraction(1)
        if city:
            modifiers.append((settlement, city[1]))
            details.append(f"{settlement}: attack strength × {format_fraction(city_factor)}, DRM {city[1]:+d} (Charts v1.6, p9).")

        def ground_rating(unit, attacking):
            definition = definitions.get(unit["type_id"], {})
            face = identified_face(unit, unit.get("face_assignment") or definition, self.counter_project_dir)
            status = self.ground_supply_status(unit)
            if status is None and assume_full_supply:
                status = "Offensive"
            factor = supply_adjusted_ground_strength(definition, face, status, attacking=attacking)
            printed = printed_ground_strength(definition, face, attacking=attacking)
            return definition, face, printed, factor

        attack_values, side_modifiers = [], []
        printed_attack, printed_defence = [], []
        attack_adjustments_known = field_level is not None
        has_unknown_attack = False
        for uid in attack["attacker_ids"]:
            unit = self.units.get(uid)
            if unit is None:
                details.append("A declared attacker is unavailable.")
                has_unknown_attack = True
                printed_attack.append(None)
                side_modifiers.append(None)
                continue
            name = unit["name"]
            try:
                definition, face, printed, supplied = ground_rating(unit, True)
            except ValueError as error:
                details.append(f"{name}: {error}")
                has_unknown_attack = True
                printed_attack.append(None)
                side_modifiers.append(None)
                continue
            classification = classify_ground_unit_movement(definition, active_face=face)
            unit_class = (classification.get("value") or {}).get("tec_class")
            terrain_factor = terrain_combat_factor(terrain, weather, unit_class)
            edge = props.get("hexsides", {}).get(str(edges[uid]), {}) if edges is not None else {}
            crossing = hexside_combat_factors(edge, weather, temperature, unit_class,
                                              frozen=(weather_state.get("frozen_tier") or 0) >= 2)
            side_modifiers.append(crossing[1] if crossing is not None else None)
            printed_attack.append(printed)
            works_factor = (Fraction(1) if field_level == 0 else None if field_level is None
                            else field_factor(field_level, weather, unit_class))
            attack_adjustments_known &= terrain_factor is not None and crossing is not None and works_factor is not None
            if supplied is None:
                details.append(f"{name}: printed attack {format_fraction(printed)}. Review supply."
                               if printed is not None else f"{name}: verify printed attack and supply.")
                has_unknown_attack = True
                continue
            subtotal = (supplied * (terrain_factor if terrain_factor is not None else 1)
                        * (crossing[0] if crossing else 1) * city_factor * (works_factor if works_factor is not None else 1))
            attack_values.append(subtotal)
            terrain_label = format_fraction(terrain_factor) if terrain_factor is not None else "review"
            crossing_label = format_fraction(crossing[0]) if crossing is not None else "review"
            work_label = format_fraction(works_factor) if works_factor is not None else "review"
            details.append(f"{name}: {format_fraction(supplied)} after supply × {terrain_label} terrain × "
                           f"{crossing_label} hexside × {format_fraction(city_factor)} settlement × "
                           f"{work_label} field works = {format_fraction(subtotal)} so far.")

        if side_modifiers and None not in side_modifiers:
            modifiers.append(("strongest hexside", min(side_modifiers)))
        else:
            details.append("Check unresolved hexsides before choosing the strongest hexside DRM.")

        retreated = self.recorded_retreat_ids(target)
        defence_values = []
        has_unknown_defence = False
        for uid in stack_ids(self.units, target):
            unit = self.units[uid]
            definition = definitions.get(unit["type_id"], {})
            category = definition.get("counter_category")
            if uid in retreated:
                details.append(f"{unit['name']}: previously retreated here and contributes zero defence.")
                continue
            if category and category not in ("Ground unit", "Unknown"):
                continue
            if (definition.get("review_status") == "Verified"
                    and (definition.get("unit_type") or "").endswith("HQ")):
                continue
            try:
                _, _, printed, supplied = ground_rating(unit, False)
            except ValueError:
                printed = supplied = None
            defending = self.campaign_unit_side(definition) == non_phasing_side(self.turn_state)
            printed_defence.append(printed if defending else None)
            if supplied is None or not defending:
                details.append(f"{unit['name']}: printed defence {format_fraction(printed)}. Review supply."
                               if printed is not None and defending else
                               f"{unit['name']}: verify printed defence, supply and allegiance.")
                has_unknown_defence = True
            else:
                defence_values.append(supplied)
                details.append(f"{unit['name']}: {format_fraction(supplied)} defence after supply.")
        attack_total = sum(attack_values, Fraction(0)) if attack_values and not has_unknown_attack else None
        defence_total = sum(defence_values, Fraction(0)) if defence_values and not has_unknown_defence else None
        if city is None:
            details.append("Check the target settlement class and its combat effects.")
        details.append("Review CEV, national contingents, other fortifications, special units and optional Going.")
        return GroundCombatFactors(
            attack_total, defence_total, tuple(modifiers), tuple(details),
            sum(printed_attack, Fraction(0)) if printed_attack and None not in printed_attack else None,
            sum(printed_defence, Fraction(0)) if printed_defence and None not in printed_defence else None,
            attack_adjustments_known,
        )

    def complete_manual_ground_combat(self, attack_id, outcome, *, advance_ids=(), chart=None):
        if not self.board_records or self.history_blocked():
            raise ValueError("Finish movement or map editing before recording combat.")
        outcome = " ".join(outcome.split())
        if not outcome:
            raise ValueError("Enter the manually resolved combat outcome.")
        before = self.turn_state
        after = record_ground_combat_complete(before, attack_id)
        attack = next(item for item in after["declared_attacks"] if item["attack_id"] == attack_id)
        target = tuple(attack["target_hex"])
        reference = self.hex_reference(target)
        if advance_ids:
            advances, owners = self.prepare_combat_advance(attack_id, advance_ids)
            pixmaps = {change["unit_id"]: face_pixmap(change["after"], self.counter_project_dir) for change in advances}
            payload = {"attack_id": attack_id, "before_turn": before, "after_turn": after,
                       "outcome": outcome, "advances": advances, "ownership_changes": owners}
            if chart is not None:
                payload["chart"] = chart
            append_event(self.action_history, "combat_advance", payload,
                         f"Manual result at {reference}: {outcome}, {len(advances)} advanced")
            self.turn_state = after
            self.apply_hex_ownership(owners, "after")
            self.apply_combat_counter_snapshots(advances, "after", pixmaps)
            self.turn_changed.emit()
            self.history_changed.emit()
            return
        self.commit_combat_turn_action("combat_completion", before, after,
                                       f"Manual combat result at {reference}: {outcome}", chart=chart)

    def combat_advance_options(self, attack_id, *, units=None):
        """Check one-hex advance eligibility under R16a 10.G.3 (p75 / PDF p77)."""
        if self.history_blocked() or current_substep(self.turn_state)["substep_id"] != "combat_resolution":
            raise ValueError("Resolve advance during combat resolution.")
        attack = next((item for item in pending_ground_attacks(self.turn_state) if item["attack_id"] == attack_id), None)
        if attack is None:
            raise ValueError("The attack is no longer pending.")
        if units is None:
            units = self.units
        target = tuple(attack["target_hex"])
        definitions = self.load_unit_definitions_lookup()
        side = phasing_side(self.turn_state)
        for uid in stack_ids(units, target):
            definition = definitions.get(units[uid]["type_id"], {})
            if self.campaign_unit_side(definition) != side and definition.get("counter_category") != "Marker":
                return target, {}, "The attacked hex is not clear of opposing or unidentified counters."
        props = self.map_definitions.get(target, {})
        if not terrain_component_verified(props) or props.get("surface") not in ("Land", "Mixed land/water"):
            return target, {}, "The attacked hex needs verified land terrain."
        options = {}
        context = {"definitions": definitions, "mode": "Tactical", "unit_side": side, "ezoi": {},
                   "enemy_ground_hexes": self.enemy_ground_hexes(side, definitions) - {target},
                   "ignore_zoi_cost": True}
        neighbor_cache = {}
        for uid in attack["attacker_ids"]:
            unit = units.get(uid)
            if unit is None:
                continue
            definition = definitions.get(unit["type_id"], {})
            if definition.get("counter_category") != "Ground unit" or self.campaign_unit_side(definition) != side:
                options[uid] = "Needs a verified friendly ground counter."
                continue
            try:
                face = identified_face(unit, unit.get("face_assignment") or definition, self.counter_project_dir)
            except ValueError as error:
                options[uid] = str(error)
                continue
            movement = classify_ground_unit_movement(definition, active_face=face)
            if movement["status"] != "allowed":
                options[uid] = movement["explanation"]
                continue
            origin = unit["hex_key"]
            edges = neighbor_cache.get(origin)
            if edges is None:
                edges = neighbor_cache[origin] = dict(self.movement_neighbors(origin, {}))
            if target not in edges:
                options[uid] = "Advance must start from an adjacent attacking hex."
                continue
            cost, _, reason = self.movement_edge_cost({**unit, "active_face": face}, origin, target, edges[target], context)
            options[uid] = "" if cost is not None else reason
        return target, options, "" if options else "No surviving declared attackers are available."

    def prepare_combat_advance(self, attack_id, advance_ids, *, units=None):
        if not advance_ids:
            return [], []
        if units is None:
            units = self.units
        target, options, issue = self.combat_advance_options(attack_id, units=units)
        if issue:
            raise ValueError(issue)
        if len(set(advance_ids)) != len(advance_ids):
            raise ValueError("Select each advancing counter only once.")
        definitions = self.load_unit_definitions_lookup()
        occupants = [units[uid] for uid in stack_ids(units, target)]
        order = max((unit["stack_order"] for unit in occupants), default=-1) + 1
        changes = []
        for uid in advance_ids:
            if uid not in options or options[uid]:
                raise ValueError(options.get(uid) or "Only eligible declared attackers may advance.")
            before = units[uid]
            after = {**before, "hex_key": target, "stack_order": order}
            order += 1
            occupants.append(after)
            changes.append({"unit_id": uid, "before": before, "after": after})
        entries, projected = [], units.copy()
        for unit in occupants:
            definition = definitions.get(unit["type_id"], {})
            face = self.effective_unit_face(unit)
            if definition.get("counter_category") == "Ground unit":
                face = identified_face(unit, unit.get("face_assignment") or definition, self.counter_project_dir)
            entries.append({"definition": definition, "active_face": face})
            projected[unit["unit_id"]] = {**unit, "active_face": face}
        props = {**self.map_definitions[target], "review_status": "Verified"}
        stacking = evaluate_hex_stacking(props, entries)
        if stacking["status"] != "allowed":
            raise ValueError(stacking["explanation"])
        _, owner = self.assess_hex_occupation(target, units_by_id=projected)
        owners = [{"key": target, "before": self.hexes[target]["owner_side"], "after": owner}] if owner else []
        return changes, owners

    def combat_attacker_loss_context(self, attack_id):
        """Resolve the participants and their current stacking points for AH or AQ."""
        if not self.board_records or self.history_blocked():
            raise ValueError("Finish movement or map editing before resolving combat.")
        after = record_ground_combat_complete(self.turn_state, attack_id)
        attack = next(item for item in after["declared_attacks"] if item["attack_id"] == attack_id)
        if self.ground_attack_hexsides(attack) is None:
            raise ValueError("A declared attacker is missing or its attack direction is uncertain.")
        target = tuple(attack["target_hex"])
        definitions = self.load_unit_definitions_lookup()
        attacker_side = phasing_side(self.turn_state)
        defending_points = self.combat_defending_points(target)
        if defending_points <= 0:
            raise ValueError("This result needs a defending ground force with known, positive stacking points.")

        for uid in attack["attacker_ids"]:
            unit = self.units[uid]
            definition = definitions.get(unit["type_id"], {})
            if definition.get("counter_category") != "Ground unit" or self.campaign_unit_side(definition) != attacker_side:
                raise ValueError(f"Cannot confirm {unit['name']} is an attacking ground counter.")
        options = self.combat_casualty_options(attack["attacker_ids"], definitions)
        return target, after, defending_points, options

    def combat_casualty_options(self, unit_ids, definitions, *, decisive=False, annihilated=False):
        options = []
        for uid in unit_ids:
            unit = self.units[uid]
            definition = definitions.get(unit["type_id"], {})
            assignment = unit.get("face_assignment") or definition
            face = identified_face(unit, assignment, self.counter_project_dir)
            name = unit["name"]
            points = self.combat_stacking_points(definition, face, name)
            if not points and not decisive:
                continue
            other = "back" if face == "front" else "front"
            faces = definition.get("faces", {})
            reduced = None
            if (decisive and not annihilated and points and assignment.get("back_appearance") == "Printed image"
                    and faces.get(face, {}).get("status") != "Reduced"
                    and faces.get(other, {}).get("status") in (None, "", "Unknown")):
                raise ValueError(f"Review the alternate face of {name} before applying combat losses.")
            if (not annihilated and assignment.get("back_appearance") == "Printed image"
                    and faces.get(face, {}).get("status") == "Full strength"
                    and faces.get(other, {}).get("status") == "Reduced"):
                remaining = self.combat_stacking_points(definition, other, name)
                if 0 < remaining < points:
                    reduced = points - remaining
            options.append(CombatCasualty(uid, name, points, reduced))
        return options

    def combat_defending_points(self, target):
        definitions = self.load_unit_definitions_lookup()
        defender_side = non_phasing_side(self.turn_state)
        total = Fraction(0)
        for uid in stack_ids(self.units, target):
            unit = self.units[uid]
            definition = definitions.get(unit["type_id"], {})
            category = definition.get("counter_category")
            if not category or category == "Unknown":
                raise ValueError(f"Confirm the counter type for {unit['name']}.")
            if category != "Ground unit":
                continue
            if self.campaign_unit_side(definition) != defender_side:
                raise ValueError(f"Cannot confirm {unit['name']} is a defending counter.")
            face = identified_face(unit, unit.get("face_assignment") or definition, self.counter_project_dir)
            total += self.combat_stacking_points(definition, face, unit["name"])
        return total

    @staticmethod
    def combat_stacking_points(definition, face, name):
        finding = unit_stacking_points(definition, active_face=face)
        if finding["status"] != "allowed":
            raise ValueError(f"Cannot determine stacking points for {name}.")
        value = finding["value"]
        return to_fraction(value["sp"] if isinstance(value, dict) else value)

    def recorded_retreat_ids(self, target):
        ids = set()
        window = self.movement_window()[:2]
        for entry in self.action_history["entries"][:self.action_history["cursor"]]:
            if entry["kind"] not in ("combat_retreat", "combat_decisive") or entry["payload"].get("hold"):
                continue
            payload = entry["payload"]
            turn = payload["before_turn"]
            if [turn["game_turn"], turn["player_turn_index"]] != window:
                continue
            defenders = set(payload["decisive"]["defender_ids"]) if entry["kind"] == "combat_decisive" else None
            for change in payload["counter_changes"]:
                if (change["after"] is not None and tuple(change["after"]["hex_key"]) == target
                        and len(change.get("path", ())) > 1
                        and (defenders is None or change["unit_id"] in defenders)):
                    ids.add(change["unit_id"])
        return ids.intersection(stack_ids(self.units, target))

    def recorded_retreat_sp(self, target):
        """Retreated defenders do not contribute to later defence this combat phase (10.G.2.a.iv)."""
        definitions = self.load_unit_definitions_lookup()
        points = Fraction(0)
        for uid in self.recorded_retreat_ids(target):
            unit = self.units[uid]
            definition = definitions.get(unit["type_id"], {})
            face = identified_face(unit, unit.get("face_assignment") or definition, self.counter_project_dir)
            points += self.combat_stacking_points(definition, face, unit["name"])
        return points

    def combat_retreat_context(self, attack_id):
        if not self.board_records or self.history_blocked():
            raise ValueError("Finish movement or map editing before resolving a retreat.")
        after = record_ground_combat_complete(self.turn_state, attack_id)
        attack = next(entry for entry in after["declared_attacks"] if entry["attack_id"] == attack_id)
        target = tuple(attack["target_hex"])
        side = non_phasing_side(self.turn_state)
        definitions = self.load_unit_definitions_lookup()
        defenders = []
        for uid in stack_ids(self.units, target):
            unit = self.units[uid]
            definition = definitions.get(unit["type_id"], {})
            category = definition.get("counter_category")
            if not category or category == "Unknown":
                raise ValueError(f"Confirm the counter type for {unit['name']} before applying a retreat.")
            if category != "Ground unit":
                continue
            if definition.get("review_status") != "Verified" or self.campaign_unit_side(definition) != side:
                raise ValueError(f"Cannot confirm {unit['name']} is a defending ground counter.")
            defenders.append(uid)
        if not defenders:
            raise ValueError("A retreat needs a defending ground force.")
        return target, side, definitions, defenders

    def plan_combat_retreat(self, attack_id, *, result="DR", retreated_points=0,
                            selections=None, defender_selections=None, hold=False):
        if result not in ("DR", "QR", "HR", "QH", "HQ", "DQ", "DH") or (hold and result != "HQ"):
            raise ValueError("Choose a supported result that requires a retreat.")
        target, side, definitions, defenders = self.combat_retreat_context(attack_id)
        losses = None
        if result != "DR":
            _, _, losses, _ = self.prepare_combat_attacker_losses(attack_id, result, retreated_points, selections)
        plan = CombatRetreatPlan(self, attack_id, target, side, definitions, defenders,
                                 result=result, losses=losses, hold=hold)
        if result in ("QH", "HQ", "DQ", "DH"):
            _, required, _ = ground_combat_losses(result, losses["defending_sp"], retreated_points, hold=hold)
            options = self.combat_casualty_options(defenders, definitions)
            casualties, _ = self.prepare_combat_casualties(required, options, defender_selections)
            for change in casualties:
                uid = change["unit_id"]
                if change["after"] is None:
                    plan.units.pop(uid)
                    plan.pending.remove(uid)
                    plan.effects[uid].append("combat loss elimination")
                else:
                    plan.units[uid] = change["after"]
                    plan.effects[uid].append("combat loss reduction")
            if hold:
                plan.pending.clear()
                plan.paths = {uid: path for uid, path in plan.paths.items() if plan.effects[uid]}
        return plan

    def plan_decisive_combat(self, attack_id, result):
        target, side, definitions, defenders = self.combat_retreat_context(attack_id)
        attack = next(item for item in pending_ground_attacks(self.turn_state) if item["attack_id"] == attack_id)
        attackers = attack["attacker_ids"]
        if self.ground_attack_hexsides(attack) is None or any(
            self.campaign_unit_side(definitions.get(self.units[uid]["type_id"])) != phasing_side(self.turn_state)
            for uid in attackers
        ):
            raise ValueError("Verify the declared attacking counters before resolving combat.")
        plan = CombatRetreatPlan(self, attack_id, target, side, definitions, (), result=result)
        prior = self.recorded_retreat_ids(target)
        forces = {
            "attacker": self.combat_casualty_options(attackers, definitions, decisive=True,
                                                    annihilated=result in ("DE", "DA")),
            "defender": self.combat_casualty_options(defenders, definitions, decisive=True,
                                                    annihilated=result in ("AE", "DA")),
        }
        attacking = sum(item.full_loss for item in forces["attacker"])
        defending = sum(item.full_loss for item in forces["defender"] if item.unit_id not in prior)
        loser = decisive_loss_side(result, attacking, defending)
        plan.forces = forces
        plan.decisive = {
            "attacking_sp": str(attacking), "contributing_defending_sp": str(defending),
            "loss_side": loser, "attacker_ids": list(attackers), "defender_ids": list(defenders),
            "previously_retreated": sorted(prior), "initial_losses": {}, "exchange_losses": {},
        }
        return plan

    def stage_decisive_casualties(self, plan, options, selections):
        for option in options:
            uid = option.unit_id
            choice = selections.get(uid)
            if choice is None:
                continue
            before = plan.units[uid]
            if choice == "reduce" and option.reduction_loss is not None:
                after, _ = flipped_instance(before, self.counter_project_dir)
                effect, points = "combat loss reduction", option.reduction_loss
                plan.units[uid] = after
            elif choice == "eliminate":
                effect, points = "combat loss elimination", option.full_loss
                plan.units.pop(uid)
            else:
                raise ValueError(f"That casualty choice is unavailable for {option.name}.")
            plan.paths[uid] = [before["hex_key"]]
            plan.effects[uid] = [effect]
            yield uid, str(points)

    def stage_decisive_eliminations(self, plan, selections):
        if plan.decisive["initial_losses"]:
            raise ValueError("The eliminated force's losses have already been staged.")
        loser = plan.decisive["loss_side"]
        sides = ("attacker", "defender") if loser == "both" else (loser,)
        options = [option for side in sides for option in plan.forces[side]]
        if set(selections) != {item.unit_id for item in options}:
            raise ValueError("Choose elimination or a reviewed reduction for every counter in the eliminated force.")
        losses = dict(self.stage_decisive_casualties(plan, options, selections))
        plan.decisive["initial_losses"] = losses
        if plan.result in ("EX", "HX") and loser != "both":
            prior = set(plan.decisive["previously_retreated"])
            actual = sum(to_fraction(sp) for uid, sp in losses.items() if uid not in prior)
            return exchange_loss(plan.result, actual)
        return Fraction(0)

    def finish_decisive_plan(self, plan, reciprocal, selections, *, defender_retires=False):
        loser = plan.decisive["loss_side"]
        if not plan.decisive["initial_losses"] or "required_exchange_sp" in plan.decisive:
            raise ValueError("Stage initial decisive losses once before completing the plan.")
        if reciprocal:
            other = "defender" if loser == "attacker" else "attacker"
            options = [option for option in plan.forces[other] if option.full_loss]
            self.prepare_combat_casualties(reciprocal, options, selections)
            plan.decisive["exchange_losses"] = dict(self.stage_decisive_casualties(plan, options, selections))
        elif selections:
            raise ValueError("This result has no reciprocal losses.")
        plan.decisive["required_exchange_sp"] = str(reciprocal)
        attacker_survives = any(uid in plan.units for uid in plan.decisive["attacker_ids"])
        may_retire = plan.result == "HX" and loser == "attacker" and not attacker_survives
        if defender_retires and not may_retire:
            raise ValueError("The defender's HX election requires complete attacker elimination.")
        plan.decisive["defender_retires"] = defender_retires
        retreat_force = ()
        if plan.result == "AE":
            plan.side = phasing_side(plan.turn)
            retreat_force = plan.decisive["attacker_ids"]
        elif (plan.result in ("DE", "EX", "HX") and loser == "defender") or defender_retires:
            retreat_force = plan.decisive["defender_ids"]
        plan.advance_allowed = loser == "defender" and plan.result != "AE"
        for uid in retreat_force:
            if uid in plan.units:
                plan.pending.append(uid)
                plan.paths.setdefault(uid, [plan.units[uid]["hex_key"]])
                plan.effects.setdefault(uid, [])

    def hq_retreat_warning(self, attack_id, retreated_points):
        """Preview forced losses and routes without committing any combat action."""
        try:
            _, _, points, attackers = self.combat_attacker_loss_context(attack_id)
            _, _, definitions, defenders = self.combat_retreat_context(attack_id)
            defending = self.combat_casualty_options(defenders, definitions)
            if len(attackers) != 1 or len(defending) != 1 or len(defenders) != 1:
                return "Retreat survival depends on casualty selection and retreat order."
            attacker_loss, defender_loss, _ = ground_combat_losses("HQ", points, retreated_points)
            selections = []
            for options, required in ((attackers, attacker_loss), (defending, defender_loss)):
                option = options[0]
                if not required:
                    selections.append({})
                elif option.reduction_loss is not None and option.reduction_loss >= required:
                    selections.append({option.unit_id: "reduce"})
                else:
                    selections.append({option.unit_id: "eliminate"})
            plan = self.plan_combat_retreat(attack_id, result="HQ", retreated_points=retreated_points,
                                            selections=selections[0], defender_selections=selections[1])
            if not plan.pending:
                return "The defender would be eliminated by the required losses before retreating."
            choices = plan.choices(plan.pending[0], allow_ezoi=True)
        except (ValueError, ZeroDivisionError):
            return "Retreat availability needs review."
        if all(choice.destination is None or choice.effect == "enemy ZOI elimination" for choice in choices):
            return "No surviving retreat under the general rules after losses. Consider holding the hex."
        return ""

    def apply_combat_retreat(self, plan, *, advance_ids=(), chart=None):
        if (plan.view is not self or plan.pending or self.history_blocked()
                or plan.turn != self.turn_state or plan.original != self.units):
            raise ValueError("Finish all retreat choices with the current combat and counter state.")
        after_turn = record_ground_combat_complete(self.turn_state, plan.attack_id)
        decisive = plan.result in DECISIVE_GROUND_RESULTS
        if decisive and "required_exchange_sp" not in plan.decisive:
            raise ValueError("Finish choosing both sides' combat losses before applying the result.")
        if not plan.advance_allowed and advance_ids:
            raise ValueError("This result does not allow an advance.")
        advances, owners = self.prepare_combat_advance(plan.attack_id, advance_ids, units=plan.units)
        changes, pixmaps, new_hexes = [], {}, {}
        for uid, path in plan.paths.items():
            before = self.units[uid]
            after = plan.units.get(uid)
            face_pixmap(before, self.counter_project_dir)
            if after is not None:
                pixmaps[uid] = face_pixmap(after, self.counter_project_dir)
            for key in path:
                if key not in self.hexes and key not in new_hexes:
                    new_hexes[key] = self.movement_hex_record(key)
            changes.append({"unit_id": uid, "before": before, "after": after,
                            "path": path, "effects": plan.effects[uid]})
        survivors = sum(change["after"] is not None for change in changes)
        description = f"{plan.result} at {self.hex_reference(plan.target)}: {survivors} retreated, {len(changes) - survivors} eliminated"
        if plan.hold:
            description = f"HQ at {self.hex_reference(plan.target)}: defender held"
        if advances:
            description += f", {len(advances)} advanced"
        payload = {"attack_id": plan.attack_id, "before_turn": self.turn_state, "after_turn": after_turn,
                   "result": plan.result, "counter_changes": changes, "advances": advances, "ownership_changes": owners}
        if chart is not None:
            payload["chart"] = chart
        if plan.hold:
            payload["hold"] = True
        if plan.losses is not None:
            payload["attacker_losses"] = plan.losses
            actual = sum(to_fraction(change["sp"]) for change in plan.losses["counter_changes"])
            description += f", attacker lost {format_fraction(actual)} SP"
        kind = "combat_decisive" if decisive else "combat_retreat"
        if decisive:
            payload["decisive"] = plan.decisive
            payload["replacement_losses"] = self.decisive_replacement_losses(plan, changes, bool(advances))
            description = f"{plan.result} at {self.hex_reference(plan.target)}"
            if advances:
                description += f", {len(advances)} advanced"
        combined = counter_changes({"kind": kind, "payload": payload})
        for change in combined:
            if change["after"] is not None and change["unit_id"] not in pixmaps:
                pixmaps[change["unit_id"]] = face_pixmap(change["after"], self.counter_project_dir)
        append_event(self.action_history, kind, payload, description)
        self.hexes.update(new_hexes)
        self.turn_state = after_turn
        self.apply_hex_ownership(owners, "after")
        self.apply_combat_counter_snapshots(combined, "after", pixmaps)
        self.turn_changed.emit()
        self.history_changed.emit()

    def decisive_replacement_losses(self, plan, changes, advanced):
        """Retain actual SP and known exclusions for the later Rule 16.A.3 calculation."""
        attackers = set(plan.decisive["attacker_ids"])
        evidence = []
        for change in changes:
            old, new = change["before"], change["after"]
            definition = plan.definitions[old["type_id"]]

            def points(unit):
                if unit is None:
                    return Fraction(0)
                face = identified_face(unit, unit.get("face_assignment") or definition, self.counter_project_dir)
                return self.combat_stacking_points(definition, face, unit["name"])

            loss = points(old) - points(new)
            if loss == 0 and new is not None:
                continue
            side = "attacker" if change["unit_id"] in attackers else "defender"
            if plan.result == "DA" and side == "defender":
                disposition = "annihilated"
            elif side == "defender" and advanced:
                disposition = "attacker_advanced"
            else:
                disposition = "review_required"
            evidence.append({"unit_id": change["unit_id"], "name": old["name"], "side": side,
                             "sp": str(loss), "disposition": disposition})
        return evidence

    def apply_combat_attacker_losses(self, attack_id, result, retreated_points, selections, *, chart=None):
        """Apply AH or AQ casualties and complete the attack as one undoable action."""
        if result not in ("AH", "AQ"):
            raise ValueError("Choose AH or AQ to apply attacker losses.")
        target, after, losses, pixmaps = self.prepare_combat_attacker_losses(attack_id, result, retreated_points, selections)
        changes = losses["counter_changes"]
        actual = sum(to_fraction(change["sp"]) for change in changes)
        description = f"{result} at {self.hex_reference(target)}: attacker lost {format_fraction(actual)} SP"
        payload = {**losses, "attack_id": attack_id, "result": result,
                   "before_turn": self.turn_state, "after_turn": after}
        if chart is not None:
            payload["chart"] = chart
        append_event(self.action_history, "combat_losses", payload, description)
        self.turn_state = after
        self.apply_combat_counter_snapshots(changes, "after", pixmaps)
        self.turn_changed.emit()
        self.history_changed.emit()

    def prepare_combat_attacker_losses(self, attack_id, result, retreated_points, selections):
        target, after, defending_points, options = self.combat_attacker_loss_context(attack_id)
        retreated_points = to_fraction(retreated_points)
        if retreated_points < self.recorded_retreat_sp(target):
            raise ValueError("Previously retreated SP cannot be lower than the recorded retreat into this hex.")
        required, _, _ = ground_combat_losses(result, defending_points, retreated_points)
        changes, pixmaps = self.prepare_combat_casualties(required, options, selections)
        losses = {
            "required_sp": str(required),
            "defending_sp": str(defending_points), "retreated_sp": str(retreated_points),
            "counter_changes": changes,
        }
        return target, after, losses, pixmaps

    def prepare_combat_casualties(self, required, options, selections):
        choices = {option.unit_id: option for option in options}
        changes, pixmaps = [], {}
        if not isinstance(selections, dict) or selections.keys() - choices.keys():
            raise ValueError("Choose casualties among the eligible ground counters.")
        actual = Fraction(0)
        for uid, selection in selections.items():
            option = choices[uid]
            before = self.units[uid]
            snapshot = None
            if selection == "reduce" and option.reduction_loss is not None:
                points = option.reduction_loss
                snapshot, pixmaps[uid] = flipped_instance(before, self.counter_project_dir)
            elif selection == "eliminate":
                points = option.full_loss
                # Keep the original counter renderable when the casualty is undone or loaded.
                face_pixmap(before, self.counter_project_dir)
            else:
                raise ValueError(f"That loss is unavailable for {option.name}.")
            changes.append({"unit_id": uid, "before": before, "after": snapshot, "sp": str(points)})
            actual += points
        validate_combat_loss_selection(required, actual, (option.possible_losses for option in options))
        return changes, pixmaps

    def apply_combat_counter_snapshots(self, changes, field, pixmaps):
        if not changes:
            return
        selected = self.selected_unit_id
        self.select_unit(None, emit=False)
        affected = set()
        for change in changes:
            uid = change["unit_id"]
            affected.update(snapshot["hex_key"] for snapshot in (change["before"], change["after"])
                            if snapshot is not None)
            item = self.unit_items.pop(uid, None)
            if item is not None:
                self.map_scene.removeItem(item)
            self.units.pop(uid, None)
            snapshot = change[field]
            if snapshot is not None:
                affected.add(snapshot["hex_key"])
                self.units[uid] = deepcopy(snapshot)
                self.render_counter(uid, pixmaps[uid])
        for key in affected:
            self.layout_stack(key)
        self.select_unit(selected if selected in self.units and self.units[selected]["hex_key"] == self.selected_hex_key else None)

    def commit_combat_turn_action(self, kind, before, after, description, *, chart=None):
        payload = {"before_turn": before, "after_turn": after}
        if chart is not None:
            payload["chart"] = chart
        append_event(self.action_history, kind, payload, description)
        self.turn_state = after
        self.turn_changed.emit()
        self.history_changed.emit()

    def load_unit_definitions_lookup(self):
        path = self.counter_project_dir / "assets" / "counters" / "unit_definitions.json"
        if not path.is_file():
            self.unit_definitions_cache = None
            return {}
        try:
            stat = path.stat()
            stamp = (str(path), stat.st_mtime_ns, stat.st_size)
            if self.unit_definitions_cache is not None and self.unit_definitions_cache[0] == stamp:
                return self.unit_definitions_cache[1]
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict) or not isinstance(data.get("definitions"), dict):
            return {}
        definitions = data["definitions"]
        definitions[AIRFIELD_MARKER_ID] = AIRFIELD_MARKER_DEFINITION
        self.unit_definitions_cache = (stamp, definitions)
        return definitions

    def effective_unit_face(self, unit):
        face = unit.get("active_face", "front")
        return "back" if face == "back" else "front"

    def evaluate_unit_stacking(self, unit):
        definitions = self.load_unit_definitions_lookup()
        definition = definitions.get(unit["type_id"])
        return unit_stacking_points(definition, active_face=self.effective_unit_face(unit))

    def evaluate_selected_hex_stacking(self, key=None):
        target = self.canonical_hex_key(key or self.selected_hex_key)
        definitions = self.load_unit_definitions_lookup()
        return self.evaluate_stacking_at(target, stack_ids(self.units, target), definitions)

    def evaluate_stacking_at(self, target, ids, definitions):
        entries = []
        for uid in ids:
            unit = self.units[uid]
            definition = definitions.get(unit["type_id"], {})
            category = definition.get("counter_category")
            if definition.get("review_status") == "Verified" and category not in (None, "", "Unknown", "Ground unit"):
                continue
            entry = {"definition": definition, "name": unit["name"]}
            if category in (None, "", "Unknown"):
                entry["problem"] = f"{unit['name']}: Verify the counter category."
            if category == "Ground unit" and definition.get("review_status") == "Verified":
                try:
                    entry["active_face"] = identified_face(
                        unit, unit.get("face_assignment") or definition, self.counter_project_dir,
                    )
                except ValueError:
                    entry["problem"] = f"{unit['name']}: Verify which face is in play."
                if entry.get("active_face") == "back":
                    details = definition.get("faces", {}).get("back", {})
                    if details.get("status") in (None, "", "Unknown") and not details.get("printed_size_status"):
                        entry["problem"] = f"{unit['name']}: Verify the reverse-face strength or printed size."
            entries.append(entry)
        if not entries:
            return {"status": "allowed", "explanation": "No ground counters count toward this stack."}
        return evaluate_hex_stacking(self.map_definitions.get(target), entries)

    def campaign_stacking_findings(self):
        definitions = self.load_unit_definitions_lookup()
        occupied = {}
        for uid, unit in self.units.items():
            if unit["hex_key"] is not None:
                occupied.setdefault(unit["hex_key"], []).append(uid)
        return {key: self.evaluate_stacking_at(key, occupied[key], definitions) for key in sorted(occupied)}

    def audit_campaign_stacking(self):
        overstacked = []
        unknown = []
        for key, res in self.campaign_stacking_findings().items():
            ref = self.hex_reference(key)
            if res["status"] == "prohibited":
                overstacked.append(ref)
            elif res["status"] == "insufficient_information":
                unknown.append(ref)
        return overstacked, unknown

    def roll_turn_weather(self, *, controller="human", manual_faces=None):
        if self.campaign_metadata.get("opening_setup", {}).get("stage") not in (None, "complete"):
            raise ValueError("Finish the opening deployment before determining weather.")
        if not self.board_records or self.history_blocked():
            raise ValueError("Load a campaign and finish movement/mapping before rolling weather.")
        if not self.turn_state.get("at_game_turn_start") or self.turn_state.get("weather_determined"):
            raise ValueError("Weather has already been determined for this Game Turn.")
        before = deepcopy(self.turn_state)
        roll = self.dice_service.roll(
            "percentile",
            controller=controller,
            manual_faces=manual_faces,
            purpose=f"Weather determination: {turn_label(before)}",
        )
        after = deepcopy(before)
        after["weather_state"] = advance_weather_state(
            before["weather_state"],
            before["month"],
            faces=roll["faces"],
            roll_id=roll["roll_id"],
        )
        after["weather_determined"] = True
        after = validate_turn_state(after)
        self.turn_state = after
        append_event(
            self.action_history,
            "weather_roll",
            {"roll": roll, "before_turn": before, "after_turn": after},
            f"Weather rolled for {turn_label(after)}: [{roll['faces'][0]}, {roll['faces'][1]}] ({roll['method']})",
        )
        self.turn_changed.emit()
        self.history_changed.emit()
        if self.window() and self.window().statusBar():
            self.window().statusBar().showMessage(
                f"Weather rolled for {turn_label(after)}: "
                f"Temp die {roll['faces'][0] or 10}, Weather die {roll['faces'][1] or 10}"
            )
        return roll

    def evaluate_hex_weather(self, key=None):
        target_key = key or self.selected_hex_key
        if target_key is None:
            return hex_weather_status(None, self.turn_state["weather_state"])
        target = self.canonical_hex_key(target_key)
        props = self.map_definitions.get(target)
        return hex_weather_status(props, self.turn_state["weather_state"])

    def initiative_location_evidence(self):
        rule = initiative_rule(self.turn_state)
        side = phasing_side(self.turn_state)
        locations = INITIATIVE_LOCATIONS.get(rule, ())
        matches = {name.casefold(): [] for name in locations}
        for key, props in self.map_definitions.items():
            if (key[0] not in self.board_records
                    or not (props.get("review_status") == "Verified" or props.get("details_review_status") == "Verified")):
                continue
            name = (props.get("settlement") or {}).get("name", "").strip().casefold()
            if name in matches:
                canonical = self.canonical_hex_key(key)
                if canonical not in matches[name]:
                    matches[name].append(canonical)
        evidence = []
        for location in locations:
            keys = matches[location.casefold()]
            status = "pending"
            if len(keys) == 1:
                owner = self.hexes.get(keys[0], {}).get("owner_side")
                detail = f"{self.mapped_hex_reference(keys[0])} · Campaign owner: {owner.title() if owner else 'unknown'}."
                if owner in SIDES:
                    status = "owned" if owner == side else "not_owned"
            elif len(keys) > 1:
                detail = "Multiple verified map matches. Confirm the intended location and its ownership."
            elif location in ("A hex adjacent to the Suez Canal", "A Major City in the British Isles", "Guadalcanal"):
                detail = "Check the geographic condition on the scenario maps and confirm ownership or scope."
            else:
                detail = "No unique verified map match. Confirm the location and its ownership or scenario scope."
            evidence.append({"location": location, "status": status, "detail": detail})
        return evidence

    def record_turn_initiative(self, evidence, *, manual_faces=None):
        if not self.board_records or self.history_blocked():
            raise ValueError("Finish movement or map editing before checking initiative.")
        before = self.turn_state
        if not initiative_rule(before) or not before["weather_determined"] or "initiative_check" in before:
            raise ValueError("An initiative check is available once at an applicable Game Turn start, after weather.")
        required = initiative_required(initiative_rule(before), evidence)
        if required is None:
            raise ValueError("Resolve the missing scope or ownership before confirming that no roll is required.")
        roll = None
        if required:
            roll = self.dice_service.roll("percentile", manual_faces=manual_faces, purpose=f"Initiative: {turn_label(before)}")
        after = apply_initiative_check(before, roll["value"] if roll else None)
        first = after["side_order"][0].title()
        note = f"Initiative rolled {roll['value']} — {first} moves first" if roll else f"Initiative roll not required — {first} moves first"
        append_event(self.action_history, "initiative_check",
                     {"roll": roll, "before_turn": before, "after_turn": after, "evidence": evidence}, note)
        self.turn_state = after
        self.turn_changed.emit()
        self.history_changed.emit()
        self.window().statusBar().showMessage(note)
        return roll

    def set_msr_origin(self):
        """Set a session-only, player-confirmed Continental LOC point."""
        key = self.selected_hex_key
        if self.history_blocked() or self.hexes.get(key, {}).get("owner_side") not in ("axis", "allied"):
            return False
        self.msr_origin = key
        self.national_supply_origin = None
        self.stack_changed.emit()
        return True

    def set_national_supply_origin(self):
        if not self.set_msr_origin():
            return False
        self.national_supply_origin = self.msr_origin
        self.stack_changed.emit()
        return True

    def selected_msr_report(self):
        return self.trace_counter_supply(
            self.selected_unit_id, self.msr_origin, national_source=self.national_supply_origin is not None,
        ).report

    def trace_counter_supply(self, unit_id, source, *, national_source=False, hq_nation=None, adjacent_only=False,
                             rail_gauge=None):
        unit = self.units.get(unit_id)
        if source is None or unit is None or self.history_blocked():
            return ContinentalSupplyTrace("Choose a confirmed friendly LOC hex or national source and a ground counter.")
        definitions = self.load_unit_definitions_lookup()
        definition = definitions.get(unit["type_id"], {})
        side = self.campaign_unit_side(definition)
        if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit"
                or side not in ("axis", "allied")):
            return ContinentalSupplyTrace("Trace needs a verified ground counter with known allegiance.")
        target = unit["hex_key"]
        water = WaterRoutes(self)
        network = water.rail
        gauge = rail_gauge or NATIONAL_GAUGES.get(nationality_key(definition.get("nationality") or ""))

        weather_cache, zoi_cache, canonical_cache = {}, {}, {}
        influence_gaps = {}
        occupants = {}
        for resident in self.units.values():
            occupants.setdefault(resident["hex_key"], []).append(resident)
        corridor = {}
        for link in self.transport_segments.values():
            corridor.setdefault(frozenset((link["source_key"], link["target_key"])), []).append(link["type"])

        def admissible(key):
            owner = self.hexes.get(key, {}).get("owner_side")
            if owner not in ("axis", "allied", "neutral"):
                return "Hex ownership is unknown.", False
            if owner != side:
                return "Hex is outside friendly ownership.", True
            for resident in occupants.get(key, ()):
                resident_def = definitions.get(resident["type_id"], {})
                if resident_def.get("review_status") != "Verified":
                    return "An occupying counter is unverified.", False
                if resident_def.get("counter_category") != "Ground unit":
                    continue
                resident_side = self.campaign_unit_side(resident_def)
                if resident_side != side:
                    return ("Enemy ground counter occupies the hex.", True) if resident_side in (
                        "axis", "allied"
                    ) else ("Occupying ground counter has unknown allegiance.", False)
            props = self.map_definitions.get(key, {})
            if not terrain_component_verified(props) or props.get("surface") in (None, "Unknown"):
                return "Land-bearing terrain is unverified.", False
            if props["surface"] not in ("Land", "Mixed land/water"):
                return "Verified surface is outside the overland trace.", True
            return "", False

        for role, key in (("Source", source), ("Recipient", target)):
            reason, blocked = admissible(key)
            if reason:
                label = "Blocked" if blocked else "Pending"
                return ContinentalSupplyTrace(
                    f"{label} — {role} {self.mapped_hex_reference(key)}. {reason}\n"
                    "Supply status remains unresolved.", blocked=blocked,
                )

        def conditions_at(end):
            props = self.map_definitions[end]
            zone = props.get("weather_zone")
            if zone not in weather_cache:
                weather_cache[zone] = self.evaluate_hex_weather(end).get("value") or {}
            return weather_cache[zone]

        limit = Fraction(6)
        if hq_nation is not None:
            conditions = conditions_at(source)
            limit = continental_hq_limit(hq_nation, self.turn_state["year"], conditions.get("weather"),
                                         conditions.get("temperature"))
            if limit is None:
                return ContinentalSupplyTrace("The HQ leg needs verified weather and a year covered by the MSR Chart.")
        missing_edges = set()
        missing_hexsides = set()
        blocked_reasons = set()

        def influence(key):
            if key not in zoi_cache:
                zoi_cache[key] = self.hex_zoi_contest(
                    key, side, supply_evidence=(definitions, occupants), evidence_gaps=influence_gaps,
                )
            return zoi_cache[key]

        def influence_permission(key, *, overland=False):
            level, contested = influence(key)
            if level in ("None", "Unknown"):
                return level, ("allowed" if level == "None" else "pending")
            props = self.map_definitions.get(key, {})
            exception = (
                parse_climate_zone_parts(props.get("weather_zone") or "")[0] in ("A", "SA")
                or bool({"Jungle", "Mountain", "Swamp", "Wooded Hills"} & set(props.get("terrain") or ()))
                or resolve_terrain_tec_key(props.get("terrain")) == "Wooded Hills"
            )
            points, unknown = Fraction(0), False
            for resident in occupants.get(key, ()):
                definition = definitions.get(resident["type_id"], {})
                if self.campaign_unit_side(definition) != side or definition.get("counter_category") != "Ground unit":
                    continue
                face = self.effective_unit_face(resident)
                info = classify_ground_unit_movement(definition, active_face=face)
                if info["status"] != "allowed":
                    unknown = True
                    continue
                if info["value"].get("is_support_unit"):
                    continue
                stacking = unit_stacking_points(definition, active_face=face)
                if stacking["status"] == "allowed":
                    value = stacking["value"]
                    points += to_fraction(value["sp"] if isinstance(value, dict) else value)
                else:
                    unknown = True
            check = supply_zoi_permission(level, contested, points, overland=overland, reduced_exception=exception)
            if check == "blocked" and unknown:
                return level, "pending"
            return level, check

        def influence_issue(key, level, status):
            if level == "Unknown":
                return f"Enemy influence is unknown. {influence_gaps.get(key, '')}"
            if status == "pending":
                return f"{level} enemy ZOI. Verify friendly non-support stacking points for supply negation."
            return f"{level} enemy ZOI blocks supply through this hex without enough friendly non-support SP."

        def step(start, end, edge):
            reason, blocked = admissible(end)
            if reason:
                if blocked:
                    blocked_reasons.add(reason)
                    return None, ""
                return None, f"{self.mapped_hex_reference(end)}: {reason}"
            props = self.map_definitions[end]
            conditions = conditions_at(end)
            start_props = self.map_definitions[start]
            hexside = start_props.get("hexsides", {}).get(str(edge), {})
            edge_key = tuple(sorted((start, end)))
            if any(hexside.get(field) in (None, "Unknown")
                   for field in ("waterway", "escarpment", "high_mountain")):
                missing_hexsides.add(edge_key)
            links = corridor.get(frozenset((start, end)))
            if links is None:
                missing_edges.add(edge_key)
            transport_reviewed = all(
                p.get("transport_review_status") == "Verified" for p in (start_props, props)
            )
            if transport_reviewed:
                links = links or []
            else:
                links = None
            level, permission = influence_permission(end, overland=True) if end != target else ("None", "allowed")
            if permission != "allowed":
                note = f"{self.mapped_hex_reference(end)}: {influence_issue(end, level, permission)}"
                if permission == "blocked":
                    blocked_reasons.add(note)
                    return None, ""
                return None, note
            cost, reason = msr_step_cost(
                props.get("terrain"), conditions.get("weather"), conditions.get("temperature"),
                hexside, links, passing_zoi=level,
            )
            if reason:
                reason = f"{self.mapped_hex_reference(start)} → {self.mapped_hex_reference(end)}: {reason}"
            return cost, reason

        def neighbors(key):
            if adjacent_only and key != source:
                return ()
            return self.movement_neighbors(key, canonical_cache)
        endpoints, previous = {}, {}
        loc_notes = set()
        ferry_origins = {}
        if hq_nation is None:
            level, permission = influence_permission(source)
            if permission != "allowed":
                reason = influence_issue(source, level, permission)
                return ContinentalSupplyTrace(
                    f"{permission.title()} — source {self.mapped_hex_reference(source)}. {reason}\n"
                    "Supply status remains unresolved.", blocked=permission == "blocked",
                )
        if national_source:
            def usable_links(start):
                for end, edge in neighbors(start):
                    kinds = corridor.get(frozenset((start, end)), ())
                    lines = {kind for kind in kinds if kind in LOC_LINK_STAGE}
                    if not lines:
                        reason, blocked = admissible(end)
                        if not kinds and not blocked and any(
                            self.map_definitions.get(key, {}).get("transport_review_status") != "Verified"
                            for key in (start, end)
                        ):
                            loc_notes.add(
                                f"{self.mapped_hex_reference(start)} → {self.mapped_hex_reference(end)}: "
                                "LOC transport review is incomplete."
                            )
                        continue
                    reason, blocked = admissible(end)
                    if reason:
                        if not blocked:
                            loc_notes.add(f"{self.mapped_hex_reference(end)}: {reason}")
                        continue
                    if any(self.map_definitions[key].get("transport_review_status") != "Verified" for key in (start, end)):
                        loc_notes.add("LOC transport review is incomplete.")
                        continue
                    level, permission = influence_permission(end)
                    if permission != "allowed":
                        notes = loc_notes if permission == "pending" else blocked_reasons
                        notes.add(f"{self.mapped_hex_reference(end)}: {influence_issue(end, level, permission)}")
                        continue
                    stages = set()
                    for line in sorted(lines):
                        if line in RAIL_CAPACITY:
                            use = network.use(start, end, line)
                            if use.supply:
                                notes = loc_notes if use.pending else blocked_reasons
                                notes.add(f"{self.mapped_hex_reference(start)} → {self.mapped_hex_reference(end)}: {use.supply}")
                            elif gauge not in GAUGES:
                                loc_notes.add("Confirm the national supply network gauge.")
                            elif use.gauge != gauge:
                                blocked_reasons.add(f"A {use.gauge}-gauge rail link is outside the {gauge}-gauge supply network.")
                            else:
                                stages.add(use.stage)
                        elif network.crossing(start, end) == "clear":
                            stages.add(2)
                        else:
                            loc_notes.add("A road LOC crossing requires confirmation of hexside or bridge conditions.")
                    if lines.intersection(RAIL_CAPACITY) and network.crossing(start, end) == "clear":
                        # A railway still has its accompanying road under 7.F.3.e.
                        stages.add(2)
                    temperature = conditions_at(end).get("temperature")
                    for stage in sorted(stages):
                        if stage and temperature is None:
                            loc_notes.add("Limited LOC link needs known temperature.")
                            continue
                        yield end, stage, temperature == "F"
                yield from self.ferry_loc_links(water, start, side, gauge, admissible, influence_permission, conditions_at,
                                                loc_notes, blocked_reasons)

            endpoints, previous = continental_loc(source, usable_links)
        if hq_nation is None:
            for service in water.ledger.services.values():
                if service["kind"] != "open_general" or not service["continental"] or service["side"] != side:
                    continue
                ports = [tuple(key) for key in service["ends"]]
                for start, end in (ports, ports[::-1]):
                    if start != source and start not in endpoints:
                        continue
                    if admissible(end)[0] or influence_permission(end)[1] != "allowed":
                        continue
                    if reason := water.issue(service, side, supply=True):
                        notes = blocked_reasons if water.ledger.hits(service) else loc_notes
                        notes.add(reason)
                        continue
                    ferry_origins[end] = start
        origins = set(endpoints) | set(ferry_origins)
        if ferry_origins and not endpoints:
            origins.add(source)
        result = trace_direct_msr(source, target, neighbors, step, origins=origins or None, limit=limit)
        limit_label = format_fraction(limit)
        rule = ("R16a 15.C.1–3 (printed p115 / PDF p117), "
                "15.G.3 (printed pp118–119 / PDF pp120–121), and C16 printed/PDF p14.")
        source_label = "National source" if national_source else "LOC point"
        origin = f"{source_label}: {self.mapped_hex_reference(source)}"
        if result["path"] is None:
            blocked = not (loc_notes or result["unresolved"])
            label = "Blocked" if blocked else "Pending"
            notes = [
                f"{label} — {origin}. No direct Continental MSR found within {limit_label} points. "
                "Supply status remains unresolved."
            ]
            if national_source:
                los_zoi = {}

                def los_crossing(start, end, edge):
                    if admissible(end)[0]:
                        return False
                    props = self.map_definitions[end]
                    terrain = props.get("terrain") or []
                    if not terrain or any(item not in ("Clear", "Steppe", "Desert", "Woods", "Hills")
                                          for item in terrain):
                        return False
                    crossing = self.map_definitions[start].get("hexsides", {}).get(str(edge), {})
                    if not all(crossing.get(field) in ("None", "Absent")
                               for field in ("waterway", "escarpment", "high_mountain")):
                        return False
                    if (crossing.get("relief") not in (None, "None", "Absent")
                            or crossing.get("coastal_cliff") not in (None, "None", "Absent")):
                        return False
                    if end not in los_zoi:
                        los_zoi[end] = influence_permission(end)[1]
                    return los_zoi[end] == "allowed"

                los = trace_overland_los(source, target, neighbors, los_crossing)
                if los is not None:
                    route = " → ".join(self.mapped_hex_reference(key) for key in los)
                    notes.extend([
                        f"Direct overland LOS found (R16a 15.A.30, printed p114 / PDF p116): {route}.",
                        "Confirm that no other supply route applies before recording Overextended.",
                    ])
                else:
                    notes.append("No LOS confirmed by the supported overland trace. Check other LOS routes and exceptions before recording Isolated.")
            evidence = sorted(loc_notes | set(result["unresolved"]))
            notes.extend(evidence[:12])
            if len(evidence) > 12:
                notes.append(f"{len(evidence) - 12} additional evidence gaps on other candidate steps.")
            notes.extend(sorted(blocked_reasons))
            if missing_edges or missing_hexsides:
                nearby = {key for key, _ in neighbors(target)} | {target}
                for edges, label in (
                    (missing_hexsides, "Edges with unverified crossing details"),
                    (missing_edges, "Edges with no saved link (may be valid off-road edges)"),
                ):
                    if edges:
                        priority = sorted(edges, key=lambda edge: (nearby.isdisjoint(edge), edge))
                        examples = [f"{self.mapped_hex_reference(a)} ↔ {self.mapped_hex_reference(b)}"
                                    for a, b in priority[:4]]
                        notes.append(f"{label}: {', '.join(examples)}.")
                if missing_edges:
                    notes.append("If the artwork shows a connection, review that edge before deciding supply.")
            return ContinentalSupplyTrace("\n".join([*notes, rule]), blocked=blocked)
        route = " → ".join(self.mapped_hex_reference(key) for key in result["path"])
        off_road = any(frozenset((a, b)) not in corridor for a, b in zip(result["path"], result["path"][1:]))
        transport_note = "The route includes off-road steps where there are no saved links.\n" if off_road else ""
        zoi_notes = []
        for key in result["path"][1:-1]:
            level, contested = influence(key)
            if level in ("Full", "Reduced"):
                label = "Contested Reduced" if contested else ("Negated Full" if level == "Full" else "Permitted Reduced")
                multiplier = "×2" if level == "Full" else "×1.5"
                zoi_notes.append(f"{self.mapped_hex_reference(key)}: {label} enemy ZOI ({multiplier}).\n")
        loc = ""
        head = result["path"][0]
        ferry_start = ferry_origins.get(head) if head not in endpoints else None
        loc_head = ferry_start or head
        if loc_head in endpoints:
            endpoint = endpoints[loc_head]
            points = endpoint[2] + 2 * endpoint[3]
            traced = " → ".join(self.mapped_hex_reference(key) for key in loc_path(endpoint, previous))
            loc = (
                f"Continental LOC (low rail {endpoint[2]}/20, road {endpoint[3]}/10, "
                f"combined {points}/40; freezing limited steps count double): {traced}\n"
            )
            if gauge in GAUGES:
                loc += f"Rail network gauge reviewed: {gauge}.\n"
        if ferry_start:
            loc += (f"Reviewed port-to-port ferry: {self.mapped_hex_reference(ferry_start)} → "
                    f"{self.mapped_hex_reference(head)} (15.C.3.d, printed p116 / PDF p118).\n")
        scope = ("Confirm source eligibility, Friendly territory and transport serviceability for this route.\n"
                 if hq_nation is None else "")
        return ContinentalSupplyTrace(
            f"{origin}\n{loc}Direct Continental MSR costs {format_fraction(result['cost'])} of {limit_label}.\n"
            f"{route}\n{transport_note}{''.join(zoi_notes)}{scope}{rule}",
            found=True,
        )

    def ferry_loc_links(self, water, start, side, gauge, admissible, influence, conditions, issues, blocked=None):
        if gauge not in GAUGES:
            return
        for service in water.ledger.services.values():
            if service["kind"] not in RAIL_FERRIES or not service["continental"] or service["gauge"] != gauge:
                continue
            ends = tuple(tuple(key) for key in service["ends"])
            if start not in ends or service["side"] != side:
                continue
            end = ends[1] if ends[0] == start else ends[0]
            if reason := water.issue(service, side, supply=True):
                notes = blocked if blocked is not None and water.ledger.hits(service) == 3 else issues
                notes.add(reason)
                continue
            if admissible(end)[0] or influence(end)[1] != "allowed":
                continue
            stage = max(min(line.stage for line in water.shore_lines(a, b, gauge)) for a, b in (ends, ends[::-1]))
            temperature = conditions(end).get("temperature")
            if stage and temperature is None:
                issues.add("The low-capacity rail ferry needs reviewed weather.")
                continue
            yield end, stage, temperature == "F"

    def supply_stock(self, nation, key):
        history = self.action_history
        stock = supply_balances(history["entries"][:history["cursor"]])
        return stock.get((phasing_side(self.turn_state), nation, key), (0, Fraction(0)))

    def supply_logistics_targets(self, nation):
        definitions = self.load_unit_definitions_lookup()
        side = phasing_side(self.turn_state)
        result = {}
        for uid, unit in self.units.items():
            definition = definitions.get(unit["type_id"], {})
            if (definition.get("review_status") == "Verified" and definition.get("counter_category") == "Ground unit"
                    and self.campaign_unit_side(definition) == side
                    and nationality_key(definition.get("nationality") or "") == nation):
                face = self.effective_unit_face(unit)
                result[uid] = (definition.get("ground", {}).get(face, {}).get("unit_type_override")
                               or definition.get("unit_type", "Unknown"))
        return result

    def verify_continental_terminal(self, nation, terminal_hex, national_source, *, rail_gauge=None):
        """Check active OP and a supported rail-only LOC. Site checks are prospective."""
        candidates = [uid for uid, role in self.supply_logistics_targets(nation).items()
                      if role == "Supply Terminal" and self.units[uid]["hex_key"] == terminal_hex]
        terminal = None
        rule = "R16a 4.D, 15.C.2 and 15.K.1 (printed pp22, 115, 121 / PDF pp24, 117, 123)."

        def unresolved(message):
            return TerminalVerification(terminal, (), f"{message}\n{rule}")

        if not candidates:
            return unresolved("Choose a verified Supply Terminal of the selected nation.")
        definitions = self.load_unit_definitions_lookup()
        ratings = set()
        for uid in candidates:
            unit = self.units[uid]
            definition = definitions[unit["type_id"]]
            try:
                face = identified_face(unit, unit.get("face_assignment") or definition, self.counter_project_dir)
            except ValueError:
                ratings.add("")
                continue
            rating = (definition.get("ground", {}).get(face, {}).get("printed_rating") or "").strip().upper()
            if rating == "OP":
                terminal = uid
                break
            ratings.add(rating)
        if terminal is None:
            detail = "The available terminal faces show ST." if ratings == {"ST"} else "The active terminal face is unresolved."
            return unresolved(f"{detail} This workflow requires an emplaced OP terminal.")
        if national_source is None:
            return unresolved("Confirmed OP face. Select the nation's confirmed national supply source.")
        side = phasing_side(self.turn_state)
        enemies = self.enemy_ground_hexes(side, definitions)
        for key in (national_source, terminal_hex):
            if self.hexes.get(key, {}).get("owner_side") != side:
                return unresolved("Both the terminal and national source need confirmed friendly ownership.")
        gauge = rail_gauge or NATIONAL_GAUGES.get(nation)
        if gauge not in GAUGES:
            return unresolved("Confirm the supply network gauge for this nation.")
        water = WaterRoutes(self)
        rail = water.rail
        issues = set()
        blocked = {}
        temperatures = {}

        def can_use(key):
            if key not in blocked:
                if self.hexes.get(key, {}).get("owner_side") != side:
                    blocked[key] = "Some rail hexes lack confirmed friendly ownership."
                elif key in enemies or self.get_hex_ezoi_level(key, side) != "None":
                    blocked[key] = "Enemy occupation or ZOI obstructs a rail hex. Review any permitted exception."
                elif self.map_definitions.get(key, {}).get("transport_review_status") != "Verified":
                    blocked[key] = "Some rail hexes have unresolved transport review."
                else:
                    blocked[key] = ""
            if blocked[key]:
                issues.add(blocked[key])
            return not blocked[key]

        def usable_links(key):
            if not can_use(key):
                return
            for end, line in sorted(rail.links.get(key, ())):
                if not rail.reviewed(key, end) or not can_use(end):
                    issues.add("Some rail crossings need bridge, transport or hexside review.")
                    continue
                use = rail.use(key, end, line)
                if use.supply:
                    issues.add(use.supply)
                    continue
                if use.gauge != gauge:
                    issues.add("Some rail links use a different gauge. Check re-gauging or transfer rules.")
                    continue
                stage = use.stage
                if stage and end not in temperatures:
                    conditions = self.evaluate_hex_weather(end).get("value") or {}
                    temperatures[end] = conditions.get("temperature")
                if stage and temperatures.get(end) is None:
                    issues.add("Some low-capacity rail hexes need confirmed weather.")
                    continue
                yield end, stage, temperatures.get(end) == "F"
            yield from self.ferry_loc_links(
                water, key, side, gauge,
                lambda end: ("" if can_use(end) else "Unreviewed rail port.", False),
                lambda end: ("None", "allowed"),
                lambda end: self.evaluate_hex_weather(end).get("value") or {},
                issues,
            )

        path = terminal_rail_path(national_source, terminal_hex, usable_links)
        if not path:
            return unresolved("\n".join(["OP face confirmed. No supported rail-only LOC was verified.",
                                         *sorted(issues), "Review missing links or unsupported exceptions before spending LP."]))
        props = self.map_definitions.get(terminal_hex, {})

        def is_yard(key):
            info = self.map_definitions.get(key, {})
            return info.get("review_status") == "Verified" and (info.get("settlement") or {}).get("type") in RMY_CITIES

        high_port = (is_yard(terminal_hex) and (props.get("port") or {}).get("type") in ("Large Port", "Great Port")
                     and terminal_rail_path(national_source, terminal_hex, usable_links, high_only=True))
        exits = rmy_exit_count(terminal_hex, lambda key: (end for end, _, _ in usable_links(key)), is_yard) if is_yard(terminal_hex) else 0
        if high_port:
            site = "New site criterion verified: city with a Large or Great Port on a high-capacity route."
        elif exits >= 3:
            site = f"New site criterion verified: {exits} distinct rail exits to other verified yards."
        else:
            site = f"New site eligibility remains unconfirmed ({exits} distinct rail exits to verified yards). Existing OP terminals may remain in place."
        route = " → ".join(self.mapped_hex_reference(key) for key in path)
        return TerminalVerification(terminal, path,
                                    f"OP face and rail-only LOC verified: {route}.\nGauge: {gauge}.\n{site}\n{rule}")

    def trace_continental_hq(self, nation, source, army_id, *, corps_ids=None, national_source=None,
                             require_terminal=False, rail_gauge=None):
        targets = self.supply_logistics_targets(nation)
        terminal = next((uid for uid, role in targets.items()
                         if role == "Supply Terminal" and self.units[uid]["hex_key"] == source), None)
        if terminal is None or not targets.get(army_id, "").endswith("Army HQ"):
            raise ValueError("Choose a verified Supply Terminal and Army HQ of the same nation.")
        verification = None
        if require_terminal or national_source is not None:
            verification = self.verify_continental_terminal(nation, source, national_source, rail_gauge=rail_gauge)
            if not verification.operational:
                raise ValueError(verification.report)
            terminal = verification.terminal_id
        first = self.trace_counter_supply(army_id, source, hq_nation=nation)
        if verification is not None:
            first = ContinentalSupplyTrace(f"{verification.report}\n\n{first.report}", first.found)
        corps = {}
        if first.found:
            army_hex = self.units[army_id]["hex_key"]
            for uid, role in targets.items():
                if (role.endswith("Corps HQ") and "Engineer" not in role
                        and (corps_ids is None or uid in corps_ids)):
                    corps[uid] = self.trace_counter_supply(uid, army_hex, hq_nation=nation)
        return terminal, first, corps

    def record_supply_logistics(self, nation, key, operation, *, lp_thirds=0, gsp=0, unit_id=None,
                                terminal_confirmed=False, army_id=None, corps_id=None, national_source=None,
                                rail_gauge=None):
        substep = current_substep(self.turn_state)["substep_id"]
        permitted = {
            "receipt": {"initial_supply_and_events", "initial_administration"},
            "convert": {"initial_supply_and_events", "initial_administration"},
            "army_lp": {"initial_supply_and_events", "initial_administration"},
            "gsp_general": {"initial_supply_and_events"},
            "gsp_offensive": {"combat_declare_all_attacks"},
            "hq_offensive": {"combat_declare_all_attacks"},
        }
        side = phasing_side(self.turn_state)
        nations = {nationality_key(row["name"]) for row in self.player_setup["nations"] if row["allegiance"] == side}
        if (not self.board_records or self.history_blocked() or substep not in permitted.get(operation, ())
                or nation not in nations or self.hexes.get(key, {}).get("owner_side") != side):
            raise ValueError("This supply operation needs the appropriate phase and a phasing-side stockpile hex.")
        payload = {"operation": operation, "side": side, "nation": nation, "hex_key": key,
                   "player_turn": self.movement_window()[:2], "lp_thirds": lp_thirds, "gsp": str(gsp)}
        changes = []
        location = self.mapped_hex_reference(key)
        if operation == "receipt":
            logistics_delta(payload)
            description = f"Recorded {format_fraction(Fraction(lp_thirds, 3))} LP and {gsp} GSP received at {location}"
        elif operation == "convert":
            logistics_delta(payload)
            description = f"Converted {format_fraction(Fraction(lp_thirds, 3))} LP to {7 * lp_thirds} GSP at {location}"
        elif operation == "army_lp":
            if terminal_confirmed is not True:
                raise ValueError("Confirm the national source, completed emplacement and HQ assignments before allocating LP.")
            terminal, route, _ = self.trace_continental_hq(
                nation, key, unit_id, corps_ids=(), national_source=national_source, require_terminal=True, rail_gauge=rail_gauge,
            )
            if not route.found:
                raise ValueError(route.report)
            payload.update(army_id=unit_id, terminal_id=terminal, national_source=list(national_source), route=route.report)
            if rail_gauge is not None:
                payload["rail_gauge"] = rail_gauge
            description = f"Allocated 1/3 LP at {location} to {self.units[unit_id]['name']}"
        elif operation == "hq_offensive":
            if terminal_confirmed is not True:
                raise ValueError("Confirm the national source, completed emplacement and HQ assignments before distributing Offensive Supply.")
            targets = self.supply_logistics_targets(nation)
            recipient = self.units.get(unit_id)
            if unit_id not in targets or self.ground_supply_status(recipient) != "General":
                raise ValueError("Choose a ground counter of this nation already in General Supply.")
            definition = self.load_unit_definitions_lookup()[recipient["type_id"]]
            face = identified_face(recipient, recipient.get("face_assignment") or definition, self.counter_project_dir)
            if self.combat_stacking_points(definition, face, recipient["name"]) <= 0:
                raise ValueError("Choose a recipient with positive stacking points.")
            terminal, first, corps = self.trace_continental_hq(
                nation, key, army_id, corps_ids=(corps_id,), national_source=national_source, require_terminal=True,
                rail_gauge=rail_gauge,
            )
            if not first.found:
                raise ValueError(first.report)
            route = [first.report]
            if corps_id is None:
                if recipient["hex_key"] != self.units[army_id]["hex_key"]:
                    raise ValueError("A direct Army HQ recipient must be stacked with the Army HQ.")
            else:
                if corps_id not in corps or not corps[corps_id].found:
                    raise ValueError("The selected Corps HQ needs a verified supply leg from this Army HQ.")
                corps_hex = self.units[corps_id]["hex_key"]
                if recipient["hex_key"] != corps_hex:
                    if not any(neighbor == recipient["hex_key"] for neighbor, _ in self.movement_neighbors(corps_hex, {})):
                        raise ValueError("The recipient must stack with or be adjacent to the selected Corps HQ.")
                    adjacent = self.trace_counter_supply(unit_id, corps_hex, adjacent_only=True)
                    if not adjacent.found:
                        raise ValueError(adjacent.report)
                    route.append(adjacent.report)
                route.insert(1, corps[corps_id].report)
            payload.update(army_id=army_id, corps_id=corps_id, terminal_id=terminal,
                           national_source=list(national_source), route="\n\n".join(route))
            if rail_gauge is not None:
                payload["rail_gauge"] = rail_gauge
            changes.append({"unit_id": unit_id, "before": recipient,
                            "after": self._ground_supply_assessment(recipient, "Offensive")})
            description = f"Distributed Offensive Supply through {self.units[army_id]['name']} to {recipient['name']}"
        else:
            definitions = self.load_unit_definitions_lookup()
            targets = self.supply_logistics_targets(nation)
            if unit_id not in targets:
                raise ValueError("Choose an eligible ground counter of the stockpile's nation.")
            before = self.units[unit_id]
            if before["hex_key"] != key and not any(neighbor == before["hex_key"]
                                                     for neighbor, _ in self.movement_neighbors(key, {})):
                raise ValueError("Direct GSP spending requires the unit to stack with or be adjacent to the stockpile.")
            current = self.ground_supply_status(before)
            status = "General" if operation == "gsp_general" else "Offensive"
            if (status == "General" and current in ("General", "Offensive")
                    or status == "Offensive" and current != "General"):
                raise ValueError("General spending requires an unsupplied or unresolved counter. Offensive spending requires General Supply.")
            definition = definitions[before["type_id"]]
            face = identified_face(before, before.get("face_assignment") or definition, self.counter_project_dir)
            points = self.combat_stacking_points(definition, face, before["name"])
            if points <= 0:
                raise ValueError("Direct GSP spending needs a ground counter with positive stacking points.")
            payload["gsp"] = str(points)
            after = self._ground_supply_assessment(before, status)
            changes.append({"unit_id": unit_id, "before": before, "after": after})
            description = f"Spent {format_fraction(points)} GSP at {location} for {before['name']} ({status})"
        payload["counter_changes"] = changes
        history = self.action_history
        supply_balances([*history["entries"][:history["cursor"]], {"kind": "supply_logistics", "payload": payload}])
        append_event(history, "supply_logistics", payload, description)
        self.units.update((change["unit_id"], change["after"]) for change in changes)
        self.stack_changed.emit()
        self.history_changed.emit()
        return description

    def advance_turn_phase(self, *, stacking_review=()):
        if self.campaign_metadata.get("opening_setup", {}).get("stage") not in (None, "complete"):
            raise ValueError("Finish the guided opening deployment before starting the first turn.")
        if not self.board_records or self.history_blocked():
            raise ValueError("Load a campaign and finish movement/mapping before advancing the phase.")
        if current_substep(self.turn_state)["substep_id"] == "initial_supply_and_events":
            window = self.movement_window()[:2]
            unreviewed, pending = [], []
            for unit in self.units.values():
                if not unit.get("supply_marker") and self.ground_supply_status(unit) not in ("U2", "U3"):
                    continue
                if unit.get("ground_supply", {}).get("player_turn") != window:
                    unreviewed.append(unit["name"])
                elif pending_collapse(unit, window):
                    pending.append(unit["name"])
            for names, task in ((unreviewed, "Reassess carried E/U supply"), (pending, "Resolve pending collapse checks")):
                if names:
                    extra = f" and {len(names) - 3} more" if len(names) > 3 else ""
                    raise ValueError(f"{task} in Supply Review for {', '.join(names[:3])}{extra}.")
        field_decay = []
        if current_substep(self.turn_state)["substep_id"] == FIELD_PHASE:
            findings = FieldWorks(self).initial_findings()
            pending = [site for site, finding in findings.items() if finding["status"] == "pending"]
            if pending:
                raise ValueError("Review pending works in Field Fortification Maintenance before advancing.")
            field_decay = [{"site": site, "side": finding["side"], "level": finding["level"],
                            "reason": finding["reason"]}
                           for site, finding in findings.items() if finding["status"] == "remove"]
        before = deepcopy(self.turn_state)
        stacking_end = current_substep(before)["substep_id"] in PHASE_END_STACKING_SUBSTEPS
        findings = self.campaign_stacking_findings() if stacking_end else {}
        overstacked = [self.mapped_hex_reference(key) for key, finding in findings.items()
                       if finding["status"] == "prohibited"]
        legality = check_turn_advance_legality(
            before,
            overstacked_refs=overstacked,
            require_weather=True,
        )
        if legality["status"] == "prohibited":
            raise ValueError(legality["explanation"])
        unresolved = [
            {"hex": list(key), "reference": self.mapped_hex_reference(key), "explanation": finding["explanation"]}
            for key, finding in findings.items() if finding["status"] == "insufficient_information"
        ]
        if unresolved and list(stacking_review) != unresolved:
            raise StackingReviewRequired(unresolved)
        after = advance_turn_state(before)
        sub = current_substep(after)
        payload = {"before_turn": before, "after_turn": after}
        if field_decay:
            payload["field_decay"] = field_decay
        if unresolved:
            payload["stacking_review"] = unresolved
        append_event(
            self.action_history,
            "turn_advance",
            payload,
            f"Turn/Phase -> {turn_label(after)} | {phasing_side(after).title()} | {sub['phase']}: {sub['substep_id']}",
        )
        self.turn_state = after
        self.turn_changed.emit()
        if field_decay:
            self.stack_changed.emit()
        self.history_changed.emit()
        if self.window() and self.window().statusBar():
            self.window().statusBar().showMessage(
                f"{turn_label(after)} | {phasing_side(after).title()} | {sub['title']}"
            )
        return after

    def can_undo_counter_action(self):
        return not self.history_blocked() and self.action_history["cursor"] > 0

    def can_redo_counter_action(self):
        return (not self.history_blocked()
                and self.action_history["cursor"] < len(self.action_history["entries"]))

    def undo_counter_action(self, *_):
        return self.apply_history_action(False)

    def redo_counter_action(self, *_):
        return self.apply_history_action(True)

    def apply_history_action(self, redo):
        available = self.can_redo_counter_action() if redo else self.can_undo_counter_action()
        if not available:
            return False
        cursor = self.action_history["cursor"]
        entry = self.action_history["entries"][cursor if redo else cursor - 1]
        changes = ownership_changes(entry)
        expected_owner, target_owner = ("before", "after") if redo else ("after", "before")
        if any(tuple(change["key"]) not in self.hexes
               or self.hexes[tuple(change["key"])].get("owner_side") != change[expected_owner]
               for change in changes):
            self.window().statusBar().showMessage("Cannot apply history: hex ownership has changed.")
            return False
        if entry["kind"] in ("combat_losses", "combat_retreat", "combat_advance", "combat_decisive", "ground_overrun",
                             "supply_collapse", "supply_batch", "supply_logistics",
                             FIELD_EVENT, *REPLACEMENT_ACTIONS, *RAIL_EVENTS, *WATER_EVENTS):
            expected, target = ("before", "after") if redo else ("after", "before")
            payload = entry["payload"]
            losses = counter_changes(entry)
            phase_local_action = entry["kind"] in ("supply_collapse", "supply_batch", "supply_logistics",
                                                  FIELD_EVENT, *REPLACEMENT_ACTIONS, *RAIL_EVENTS, *WATER_EVENTS)
            if entry["kind"] in RAIL_EVENTS + WATER_EVENTS + (FIELD_EVENT,):
                wrong_turn = self.movement_window() != payload["window"]
            elif entry["kind"] in REPLACEMENT_ACTIONS:
                wrong_turn = self.movement_window() != [*payload["player_turn"], "initial_administration"]
            elif phase_local_action:
                wrong_turn = self.movement_window()[:2] != payload["player_turn"]
            else:
                wrong_turn = self.turn_state != payload[f"{expected}_turn"]
            if (wrong_turn
                    or any(self.units.get(change["unit_id"]) != change[expected] for change in losses)):
                self.window().statusBar().showMessage("Cannot apply history: turn or counter state has changed.")
                return False
            if entry["kind"] in ("supply_batch", "supply_logistics"):
                self.units.update((change["unit_id"], deepcopy(change[target])) for change in losses)
                self.action_history["cursor"] += 1 if redo else -1
                self.stack_changed.emit()
                self.history_changed.emit()
                return True
            try:
                pixmaps = {change["unit_id"]: face_pixmap(change[target], self.counter_project_dir)
                           for change in losses if change[target] is not None}
            except ValueError as error:
                self.window().statusBar().showMessage(str(error))
                return False
            if not phase_local_action:
                self.turn_state = validate_turn_state(payload[f"{target}_turn"])
            self.apply_hex_ownership(changes, target_owner)
            self.action_history["cursor"] += 1 if redo else -1
            if entry["kind"] in ("rail_move", WATER_MOVE):
                self.selected_hex_key = losses[0][target]["hex_key"]
            self.apply_combat_counter_snapshots(losses, target, pixmaps)
            if entry["kind"] in RAIL_EVENTS + WATER_EVENTS + (FIELD_EVENT,):
                self.stack_changed.emit()
            self.turn_changed.emit()
            self.history_changed.emit()
            self.window().statusBar().showMessage(f"{'Redid' if redo else 'Undid'}: {entry['description']}")
            return True
        if entry["kind"] in EVENT_ACTIONS:
            if entry["kind"] in ("turn_advance", "weather_roll", "initiative_check", "reaction_overrun", *COMBAT_TURN_ACTIONS):
                target_turn = entry["payload"]["after_turn" if redo else "before_turn"]
                self.turn_state = validate_turn_state(target_turn)
                self.turn_changed.emit()
                if entry["payload"].get("field_decay"):
                    self.stack_changed.emit()
            if entry["kind"] == "hex_ownership":
                self.apply_hex_ownership(changes, target_owner)
                self.stack_changed.emit()
            # Results are stored facts: redo reactivates the record, never rerolls.
            self.action_history["cursor"] += 1 if redo else -1
            self.history_changed.emit()
            self.window().statusBar().showMessage(
                f"{'Redid' if redo else 'Undid'} record: {entry['description']}"
            )
            return True
        uid = entry["unit_id"]
        expected = entry["before"] if redo else entry["after"]
        target = deepcopy(entry["after"] if redo else entry["before"])
        if self.units.get(uid) != expected:
            self.window().statusBar().showMessage("Cannot apply history: counter state has changed.")
            return False
        # Missing artwork must not partially apply an Undo/Redo.
        try:
            pixmap = face_pixmap(target, self.counter_project_dir) if target else None
        except ValueError as error:
            self.window().statusBar().showMessage(str(error))
            return False
        affected = {snapshot["hex_key"] for snapshot in (expected, target)
                    if snapshot and snapshot["hex_key"] is not None}
        self.select_unit(None)
        if uid in self.unit_items:
            self.map_scene.removeItem(self.unit_items.pop(uid))
        self.units.pop(uid, None)
        if target is not None:
            self.units[uid] = target
            if target["hex_key"] is not None:
                self.render_counter(uid, pixmap)
        self.apply_hex_ownership(changes, target_owner)
        for key in affected:
            self.layout_stack(key)
        key = (target or expected)["hex_key"]
        if key is not None:
            self.selected_hex_key = key
            grid, x, y = self.hex_key_geometry(key)
            properties = self.map_definitions.get(key, {}).copy()
            properties["_grid_sideways"] = grid["sideways"]
            self.hex_selected.emit(self.hex_reference(key), properties)
            if self.debug_marker is not None:
                self.debug_marker.setPos(x, y)
            self.select_unit(uid if target else None)
        else:
            self.stack_changed.emit()
        self.action_history["cursor"] += 1 if redo else -1
        self.history_changed.emit()
        self.window().statusBar().showMessage(
            f"{'Redid' if redo else 'Undid'}: {entry['description']}"
        )
        return True
    
    def save_campaign(self, path):
        if not self.board_records:
            raise ValueError("Load the campaign before saving.")
        if self.moving_unit_id is not None:
            raise ValueError("Choose Done Move or Cancel Move before saving the campaign.")

        #JSON cannot use tuples as dictionary keys.
        #Store the key alongside each hex's properties instead
        hex_records = [
            {
                "key": list(key),
                "properties": properties
            }
            for key, properties in self.hexes.items()
        ]

        data = {
            **self.campaign_metadata,
            "format" : "tsww-barbarossa-campaign",
            "version" : 1, 
            "units": list(self.units.values()),
            "action_history": self.action_history,
            "player_setup": validate_setup(self.player_setup),
            "selected_unit_id": self.selected_unit_id,
            "boards" : list(self.board_records),
            "hexes" : hex_records,
            "selected_hex_key" : (
                list(self.selected_hex_key)
                if self.selected_hex_key is not None
                else None
            ),
            "turn_state" : validate_turn_state(self.turn_state)
        }

        path = Path(path)
        temporary_path = path.with_name(path.name + ".tmp")

        try: 
            temporary_path.write_text(
                json.dumps(data, indent = 2, ensure_ascii = False),
                encoding = "utf-8",
            )

            #Replace the destination after writing completes.
            temporary_path.replace(path)
        finally:
            if temporary_path.exists():
                temporary_path.unlink()

    def load_campaign_save(self, path, maps_dir):
        path = Path(path)

        try: 
            data = json.loads(path.read_text(encoding = "utf-8"))
        except json.JSONDecodeError as error:
            raise ValueError(
                "The save file contains invalid JSON."
            ) from error

        if not isinstance(data, dict):
            raise ValueError("Invalid campaign save.")

        if data.get("format") != "tsww-barbarossa-campaign":
            raise ValueError("This is not a Barbarossa campaign save.")

        if data.get("version") != 1:
            raise ValueError("This save version is not supported.")
        expected_boards = [
            board[0] for board in barbarossa_boards
        ]

        if data.get("boards") != expected_boards:
            raise ValueError("The save uses a different campaign layout.")

        records = data.get("hexes")

        if not isinstance(records, list):
            raise ValueError("The save is missing its hex records.")

        #Validate the saved data before replacing current campaign
        restored_hexes = {} 

        board_layout = {
            board_id: (x,y) 
            for board_id, filename, x, y, width, height 
            in barbarossa_boards
        }            

        for record in records:
            if not isinstance(record, dict):
                raise ValueError("Invalid hex record.")

            saved_key = record.get("key")
            properties = record.get("properties")

            if (
                not isinstance(saved_key, list)
                or len(saved_key) != 4
                or not isinstance(properties, dict)
            ):
                raise ValueError("Invalid hex key or properties.")

            board_id, region_name, column, row = saved_key

            if (
                not isinstance(board_id, str)
                or not isinstance(region_name, str)
                or type(column) is not int
                or type(row) is not int
                or board_id not in board_layout 
            ):
                raise ValueError("Invalid board or grid coordinates.")

            region = next(
                (
                    region 
                    for region in barbarossa_grids[board_id]["regions"]
                    if region["name"] == region_name
                ),
                None,
            )

            if region is None:
                raise ValueError(f"Unknown grid region: {region_name}")

            key = (board_id, region_name, column, row)

            if key in restored_hexes:
                raise ValueError("Duplicate hex record in the save.")

            local_x, local_y = hex_center(
                region["grid"], column, row
            )
            origin_x, origin_y = board_layout[board_id]

            number = printed_hex_number(region, column, row)

            #Preserve properties, but recalculate derived values
            restored = properties.copy()
            restored.update({
                "board_id" : board_id,
                "region" : region_name,
                "column" : column, 
                "row" : row,
                "printed_number" : number,
                "game_reference" : f"{region_name}:{number}",
                "center" : (origin_x + local_x , origin_y + local_y),
            })

            if not isinstance(restored.get("units"), list):
                raise ValueError("Invalid units list in a hex record.")
            if restored.get("owner_side") not in (*SIDES, None):
                raise ValueError("Invalid hex owner in the campaign save.")

            restored_hexes[key] = restored

        restored_hexes = normalize_campaign(
            self, restored_hexes
        )
        
        #All hex records have now been restored.
        saved_selection = data.get("selected_hex_key")
        selected_key = None

        if saved_selection is not None:
            if (
                not isinstance(saved_selection, list)
                or len(saved_selection) != 4
                or not isinstance(saved_selection[0], str)
                or not isinstance(saved_selection[1], str)
                or type(saved_selection[2]) is not int
                or type(saved_selection[3]) is not int
                ):
                    raise ValueError("Invalid selected hex key.")

            selected_key = self.canonical_hex_key(
                saved_selection
            )

            if selected_key not in restored_hexes:
                raise ValueError(
                    "The selected hex is missing from the save."
                )

            
        try:
            restored_units = restore_units(
                data.get("units", []), self.canonical_hex_key, restored_hexes
            )
        except (KeyError, TypeError, StopIteration) as error:
            raise ValueError("Invalid counter board or grid region.") from error
        restored_pixmaps = {}
        for uid, unit in restored_units.items():
            pixmap = face_pixmap(unit, self.counter_project_dir)
            restored_pixmaps[uid] = pixmap
        selected_unit = data.get("selected_unit_id")
        if (selected_unit is not None
                and (not isinstance(selected_unit, str) or selected_unit not in restored_units)):
            raise ValueError("Invalid selected counter instance.")
        if selected_unit is not None and (
                selected_key is None or restored_units[selected_unit]["hex_key"] != selected_key):
            raise ValueError("Selected counter does not belong to the selected hex.")

        restored_history = restore_history(data.get("action_history"), restored_units,
                                           self.canonical_hex_key, restored_hexes)
        # Validate every stored face assignment before replacing the campaign.
        for entry in restored_history["entries"]:
            for change in counter_changes(entry):
                for snapshot in (change["before"], change["after"]):
                    if snapshot is not None:
                        face_pixmap(snapshot, self.counter_project_dir)

        restored_setup = (validate_setup(data["player_setup"]) if "player_setup" in data
                          else default_setup(initial_roster()))

        restored_turn = (
            validate_turn_state(data["turn_state"])
            if "turn_state" in data
            else default_turn_state()
        )
        if "opening_setup" in data:
            validate_opening_state(data["opening_setup"])


        self.load_campaign(maps_dir)

        self.hexes = restored_hexes
        self.selected_hex_key = selected_key
        self.campaign_metadata = {key: value for key, value in data.items()
                                  if key not in ("format", "version", "boards", "hexes",
                                                 "units", "selected_hex_key", "selected_unit_id",
                                                 "action_history", "player_setup", "turn_state")}
        self.units = restored_units
        self.player_setup = restored_setup
        self.action_history = restored_history
        self.turn_state = restored_turn 
        self.turn_changed.emit()
        self.history_changed.emit()
        for uid, pixmap in restored_pixmaps.items():
            if self.units[uid]["hex_key"] is not None:
                self.render_counter(uid, pixmap)
        for key in {unit["hex_key"] for unit in self.units.values() if unit["hex_key"] is not None}:
            self.layout_stack(key)
        self.select_unit(selected_unit)

        if selected_key is not None:
            board_id, region_name, column, row = selected_key

            selected_region = next(
                region for region in barbarossa_grids[board_id]["regions"]
                if region["name"] == region_name
            )

            display_properties = self.map_definitions.get(
                selected_key, {}
            ).copy()

            display_properties["_grid_sideways"] = (
                selected_region["grid"]["sideways"]
            )

            self.hex_selected.emit(
                self.hexes[selected_key]["game_reference"],
                display_properties,
            )
        else:
            self.hex_selected.emit("", {})

        if selected_key is not None:
            center_x, center_y = self.hexes[selected_key]["center"]
            display = self.campaign_hex_display_area(selected_key)
            self.debug_marker.setPos(display.center() if display is not None else QPointF(center_x, center_y))
            self.centerOn(self.debug_marker)

        return len(self.hexes)

    def select_hex(self, event):
        if self.map_item is None:
            return 

        point = self.mapToScene(event.position().toPoint())

        if self.attack_target_items:
            self.declare_attack_at(point)
            return

        if self.border_tool:
            self.click_border_tool(point)
            return

        if self.moving_unit_id is not None:
            target_rec = self.find_hex_at(point)
            if target_rec:
                self.move_counter_to(target_rec["key"])
            else:
                self.report_move_feedback("Click a playable destination hex.", rejected=True)
            return

        if self.weather_fill_enabled:
            self.flood_fill_weather_zone(point)
            return 

        if self.transport_draw_mode:
            self.draw_transport_to(point)
            return 

        
        if self.edge_pick_mode:
            if self.selected_hex_key is None:
                self.window().statusBar().showMessage(
                    "Turn off Pick Hex Edge and select a hex first."
                )
                return

            board_id, region_name, column, row = self.selected_hex_key

            region = next(
                region
                for region in barbarossa_grids[board_id]["regions"]
                if region["name"] == region_name
            )

            origin_x, origin_y = self.board_records[board_id]["origin"]

            center_x, center_y = hex_center(
                region["grid"], column, row
            )

            side, start, end = nearest_hexside(
                region["grid"],
                center_x,
                center_y,
                point.x() - origin_x,
                point.y() - origin_y,
            )

            #Ignore clicks far from the selected hex's edge
            start_x = origin_x + start[0]
            start_y = origin_y + start[1]
            end_x = origin_x + end[0]
            end_y = origin_y + end[1]

            vx = end_x - start_x 
            vy = end_y - start_y

            fraction = (
                (point.x() - start_x) * vx 
                + (point.y() - start_y) * vy
            ) / (vx * vx + vy * vy)

            fraction = max(0, min(1, fraction))

            closest_x = start_x + fraction * vx
            closest_y = start_y + fraction * vy

            click_position = event.position().toPoint()
            edge_position = self.mapFromScene(
                QPointF(closest_x, closest_y)
            )

            distance_squared = (
                (click_position.x() - edge_position.x()) ** 2 
                + (click_position.y() - edge_position.y()) ** 2 
            )

            if distance_squared > 20 ** 2: 
                self.window().statusBar().showMessage(
                    "Click near an edge of the selected hex."
                )
                return

            if self.edge_highlight is not None:
                self.map_scene.removeItem(self.edge_highlight)

            pen = QPen(Qt.GlobalColor.yellow)
            pen.setWidth(6) 
            pen.setCosmetic(True)

            self.edge_highlight = self.map_scene.addLine(
                start_x, start_y, end_x, end_y, pen
            )
            self.edge_highlight.setZValue(101)
            self.edge_selected.emit(side)

            self.window().statusBar().showMessage(
                f"{self.hexes[self.selected_hex_key]['game_reference']}"
                f" | Selected side {side}"
            )
            return 
         
        location_id = self.opening_icon_at(point)
        if location_id is not None:
            self.opening_icon_activated.emit(location_id)
            return

        # Preserve mapping modes and drag-to-pan; only plain clicks pick counters.
        for item in self.map_scene.items(point):
            uid = item.data(0)
            if isinstance(uid, str) and uid in self.units:
                key = self.units[uid]["hex_key"]
                display = self.campaign_hex_display_area(key)
                if display is not None:
                    self.select_campaign_point(display.center(), center=False)
                else:
                    _, x, y = self.hex_key_geometry(key)
                    self.select_campaign_point(QPointF(x, y), center=False)
                self.select_unit(uid)
                return
        if self.movement_blocked_reasons or self.movement_unknown_reasons:
            target = self.find_hex_at(point)
            if target:
                key = self.canonical_hex_key(target["key"])
                reason = self.movement_blocked_reasons.get(key) or self.movement_unknown_reasons.get(key)
                if reason:
                    self.report_move_feedback(reason, rejected=True)
                    return
        self.select_unit(None)
        self.select_campaign_point(point, center=False)

    def opening_icon_at(self, point):
        if self.history_blocked() or self.attack_target_items or self.campaign_metadata.get("scenario_title"):
            return None
        for item in self.map_scene.items(point, Qt.ItemSelectionMode.IntersectsItemBoundingRect):
            unit = self.units.get(item.data(0))
            if unit and unit.get("airfield"):
                return unit["airfield"]["id"]
        for location_id, board_id, rect in self.opening_map_icons:
            board = self.board_records.get(board_id)
            if board is None:
                continue
            x, y = board["origin"]
            if QRectF(*rect).translated(x, y).contains(point):
                return location_id
        return None

    def update_opening_icon_cursor(self, point=None):
        on_icon = point is not None and self.opening_icon_at(point) is not None
        if on_icon and self.opening_icon_cursor is None:
            self.opening_icon_cursor = self.viewport().cursor()
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        elif not on_icon and self.opening_icon_cursor is not None:
            self.viewport().setCursor(self.opening_icon_cursor)
            self.opening_icon_cursor = None

    def set_terrain_brush(self, enabled, properties):
        if enabled:
            self.stop_border_tool()
            self.cancel_counter_move()
            self.weather_brush_enabled = False
        self.terrain_brush_enabled = enabled
        self.stack_changed.emit()
        self.terrain_brush_properties = {
            "terrain": list(properties["terrain"]),
            "surface": properties["surface"],
            "review_status": "Verified",
        }

        self.setDragMode(
            QGraphicsView.DragMode.NoDrag
            if (self.terrain_brush_enabled or self.weather_brush_enabled)
            else QGraphicsView.DragMode.ScrollHandDrag
        )

        self.window().statusBar().showMessage(
            "Terrain brush : drag to paint; release to save."
            if enabled
            else "Terrain brush off."
        )

    def set_weather_brush(self, enabled, zone_code):
        if enabled:
            self.stop_border_tool()
            self.cancel_counter_move()
            self.terrain_brush_enabled = False
        self.weather_brush_enabled = enabled
        self.weather_brush_zone = zone_code
        self.stack_changed.emit()

        self.setDragMode(
            QGraphicsView.DragMode.NoDrag
            if (self.terrain_brush_enabled or self.weather_brush_enabled)
            else QGraphicsView.DragMode.ScrollHandDrag
        )

        label = zone_code or "(Blank)"
        self.window().statusBar().showMessage(
            f"Weather Zone brush ({label}): drag to paint; release to save."
            if enabled
            else "Weather Zone brush off."
        )

    def set_weather_fill(self, enabled, zone_code):
        if enabled:
            self.stop_border_tool()
            self.cancel_counter_move()
            self.terrain_brush_enabled = False
            self.weather_brush_enabled = False
        self.weather_fill_enabled = enabled
        self.weather_brush_zone = zone_code
        self.stack_changed.emit()

        self.setDragMode(
            QGraphicsView.DragMode.NoDrag
            if (self.terrain_brush_enabled or self.weather_brush_enabled)
            else QGraphicsView.DragMode.ScrollHandDrag
        )

        label = zone_code or "(Blank)"
        self.window().statusBar().showMessage(
            f"Weather Zone fill ({label}): click an unassigned hex inside an enclosed boundary."
            if enabled
            else "Weather Zone fill off."
        )

    def flood_fill_weather_zone(self, point):
        zone_code = self.weather_brush_zone
        if not zone_code:
            self.window().statusBar().showMessage(
                "Select a Climate Zone (not Blank) before filling."
            )
            return

        start_rec = self.find_hex_at(point)
        if start_rec is None:
            return
        start_key = self.canonical_hex_key(start_rec["key"])
        if self.map_definitions.get(start_key, {}).get("weather_zone", "").strip():
            self.window().statusBar().showMessage(
                "Click an unassigned (blank) hex inside the enclosed boundary to fill."
            )
            return

        queue = deque([start_key])
        visited = {start_key}
        point_to_key = {}

        while queue:
            key = queue.popleft()
            grid, cx, cy = self.hex_key_geometry(key)
            vertices = hex_vertices(grid, cx, cy)
            for idx in range(6):
                v1 = vertices[idx]
                v2 = vertices[(idx + 1) % 6]
                nx = v1[0] + v2[0] - cx
                ny = v1[1] + v2[1] - cy
                bucket = (round(nx / 16), round(ny / 16))
                if bucket in point_to_key:
                    nkey = point_to_key[bucket]
                else:
                    rec = self.find_hex_at(QPointF(nx, ny))
                    nkey = self.canonical_hex_key(rec["key"]) if rec is not None else None
                    point_to_key[bucket] = nkey
                if nkey is None or nkey in visited:
                    continue
                if self.map_definitions.get(nkey, {}).get("weather_zone", "").strip():
                    continue
                visited.add(nkey)
                queue.append(nkey)

        reply = QMessageBox.question(
            self,
            "Fill Weather Zone Region",
            f"Fill {len(visited)} unassigned hex(es) with Climate Zone '{zone_code}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        before = self.map_definitions.copy()
        for key in visited:
            updated = self.map_definitions.get(key, {}).copy()
            updated["weather_zone"] = zone_code
            self.map_definitions[key] = updated

        try:
            self.write_terrain_records(self.map_definitions)
        except (OSError, ValueError, TypeError) as error:
            self.map_definitions = before
            QMessageBox.critical(self, "Weather fill saving failed", str(error))
        else:
            self.brush_undo_stack.append(before)
            if len(self.brush_undo_stack) > 20:
                self.brush_undo_stack.pop(0)
            self.brush_undo = self.brush_undo_stack[-1]
            self.window().statusBar().showMessage(
                f"Filled {len(visited)} hexes with weather zone '{zone_code}' and saved."
            )

        self.refresh_selected_terrain()
        self.viewport().update()

    def paint_terrain_point(self, point):
        record = self.find_hex_at(point)

        if record is None:
            return

        key = self.canonical_hex_key(record["key"])

        if key in self.brush_touched:
            return

        self.brush_touched.add(key)

        previous = self.map_definitions.get(key, {})
        updated = previous.copy()
        if self.weather_brush_enabled:
            updated["weather_zone"] = self.weather_brush_zone
        else:
            updated.update(self.terrain_brush_properties)
            invalidate_terrain_component(previous, updated)
        self.map_definitions[key] = updated
        self.overlay_cache.clear()

        self.viewport().update()

    def write_terrain_records(self, definitions):
        if self.terrain_brush_path is None:
            raise ValueError("The terrain save path is not configured.")

        path = Path(self.terrain_brush_path)
        records_to_save = self.excluded_map_definitions.copy()
        records_to_save.update(definitions)
        
        data = {
            "format" : "tsww-barbarossa-map-terrain",
            "version" : 1,
            "hexes" : [
                {
                    "key" : list(key),
                    "properties" : properties 
                }
                for key, properties in records_to_save.items()
            ],
        }

        self._terrain_snapshot = self._write_mapping_file(path, data, self._terrain_snapshot)

    @staticmethod
    def _check_mapping_snapshot(path, snapshot):
        path = path.resolve()
        expected = snapshot[1] if snapshot and snapshot[0] == path else None
        try:
            current = sha256(path.read_bytes()).digest()
        except FileNotFoundError:
            current = None
        if current != expected:
            raise ValueError(f"{path.name} has changed or has not been loaded. Reload Map Data before saving.")

    def _write_mapping_file(self, path, data, snapshot):
        path = path.resolve()
        self._check_mapping_snapshot(path, snapshot)
        payload = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
        temporary = None
        try:
            with NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".tmp",
                                    delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(payload)
            self._check_mapping_snapshot(path, snapshot)
            temporary.replace(path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return path, sha256(payload).digest()

    def refresh_selected_terrain(self): 
        key = self.selected_hex_key

        if key is None or key not in self.hexes:
            return 

        properties = self.map_definitions.get(key, {}).copy()
        grid, _, _ = self.hex_key_geometry(key)
        properties["_grid_sideways"] = grid["sideways"]

        self.hex_selected.emit(
            self.hexes[key]["game_reference"],
            properties,
        )

    def finish_terrain_stroke(self):
        before = self.brush_before
        count = len(self.brush_touched)
        self.brush_before = None
        self.brush_touched = set()

        if before is None or count == 0:
            return

        try:
            self.write_terrain_records(self.map_definitions)
        except (OSError, ValueError, TypeError) as error:
            self.map_definitions = before
            QMessageBox.critical(
                self,
                "Brush saving failed",
                str(error),
            )
        else:
            self.brush_undo_stack.append(before)
            if len(self.brush_undo_stack) > 20:
                self.brush_undo_stack.pop(0)
            self.brush_undo = self.brush_undo_stack[-1]
            if self.weather_brush_enabled:
                label = self.weather_brush_zone or "(Blank)"
                self.window().statusBar().showMessage(
                    f"Set weather zone '{label}' on {count} hexes and saved."
                )
            else:
                self.window().statusBar().showMessage(
                    f"Painted, verified, and saved {count} hexes."
                )

        self.refresh_selected_terrain()
        self.viewport().update()

    def undo_terrain_brush(self):
        if self.brush_before is not None:
            return

        if not self.brush_undo_stack:
            self.window().statusBar().showMessage(
                "No brush stroke or fill to undo."
            )
            return

        previous = self.brush_undo_stack[-1]
        try:
            self.write_terrain_records(previous)
        except (OSError, ValueError, TypeError) as error:
            QMessageBox.critical(
                self,
                "Brush undo failed",
                str(error),
            )
            return

        self.brush_undo_stack.pop()
        self.brush_undo = (
            self.brush_undo_stack[-1] if self.brush_undo_stack else None
        )
        self.map_definitions = previous
        self.refresh_selected_terrain()
        self.viewport().update()

        self.window().statusBar().showMessage(
            f"Last stroke/fill undone and saved ({len(self.brush_undo_stack)} undo steps left)."
        )

    def mousePressEvent(self, event):
        self.update_opening_icon_cursor()
        if (
            (self.terrain_brush_enabled or self.weather_brush_enabled)
            and event.button() == Qt.MouseButton.LeftButton
        ):
            if not self.board_records:
                self.window().statusBar().showMessage(
                    "Load the campaign before painting."
                )
                event.accept()
                return

            self.setFocus()
            self.brush_before = self.map_definitions.copy()
            self.brush_touched = set()

            self.paint_terrain_point(
                self.mapToScene(event.position().toPoint())
            )
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
            self.press_position = event.position().toPoint()
            self.drag_started = False
            self.clear_move_preview()

        super().mousePressEvent(event)
    
    def mouseMoveEvent(self, event):
        if self.brush_before is not None:
            self.paint_terrain_point(
                self.mapToScene(event.position().toPoint())
            )
            event.accept()
            return 

        if self.press_position is not None:
            position = event.position().toPoint()
            distance = (
                position - self.press_position
            ).manhattanLength()

            if distance >= QApplication.startDragDistance():
                self.drag_started = True

        super().mouseMoveEvent(event)
        if not event.buttons():
            point = self.mapToScene(event.position().toPoint())
            self.update_opening_icon_cursor(point)
            if self.moving_unit_id is not None:
                self.preview_move_at(point)

    def leaveEvent(self, event):
        self.update_opening_icon_cursor()
        self.clear_move_preview()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if (
            self.brush_before is not None
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.paint_terrain_point(
                self.mapToScene(event.position().toPoint())
            )
            self.finish_terrain_stroke()
            event.accept()
            return 

        should_select = (
            event.button() == Qt.MouseButton.LeftButton
            and self.press_position is not None
            and not self.drag_started
            and (
                event.position().toPoint() - self.press_position
            ).manhattanLength() < QApplication.startDragDistance()
        )

        #Finish panning before selecting and centering a hex.
        super().mouseReleaseEvent(event)

        self.press_position = None
        self.drag_started = False 

        if should_select:
            if self.opening_choice_callback is not None:
                target = self.find_hex_at(self.mapToScene(event.position().toPoint()))
                key = self.canonical_hex_key(target["key"]) if target else None
                if key in self.opening_choice_items:
                    self.opening_choice_callback(key)
                    return
            self.select_hex(event)

    def show_opening_choices(self, choices, callback=None):
        for item in self.opening_choice_items.values():
            self.map_scene.removeItem(item)
        self.opening_choice_items.clear()
        self.opening_choice_callback = callback
        for key, color, hatched in choices:
            if key[0] not in self.board_records:
                continue
            fill = QColor(color)
            fill.setAlpha(190 if hatched else 95)
            pattern = Qt.BrushStyle.BDiagPattern if hatched else Qt.BrushStyle.SolidPattern
            pen = QPen(QColor(color), 2)
            pen.setCosmetic(True)
            item = self.map_scene.addPath(self.inset_hex_path(key, .97), pen, QBrush(fill, pattern))
            item.setZValue(210)
            item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self.opening_choice_items[key] = item
            
    def load_map_definitions(self, path):
        path = Path(path).resolve()
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return
        data = json.loads(raw.decode("utf-8"))

        if (
            not isinstance(data, dict)
            or data.get("format") != "tsww-barbarossa-map-terrain"
            or data.get("version") != 1
            or not isinstance(data.get("hexes"), list)
        ):
            raise ValueError("Invalid map terrain file.")

        definitions = {}
        excluded_definitions = {}

        for record in data["hexes"]:
            if not isinstance(record, dict):
                raise ValueError("Invalid terrain record.")

            key = record.get("key")
            properties = record.get("properties")

            if (
                not isinstance(key, list)
                or len(key) != 4 
                or not isinstance(key[0], str)
                or not isinstance(key[1], str)
                or type(key[2]) is not int 
                or type(key[3]) is not int
                or not isinstance(properties, dict)
            ):
                raise ValueError("Invalid terrain key or properties.")

            terrain = properties.get("terrain")
            settlement = properties.get("settlement")

            if terrain is not None and (
                not isinstance(terrain, list)
                or not all(isinstance(value, str) for value in terrain)
            ):
                raise ValueError("Invalid terrain list.")

            if settlement is not None and (
                not isinstance(settlement, dict)
                or not isinstance(settlement.get("type"), str)
                or not isinstance(settlement.get("name"), str)
            ):
                raise ValueError("Invalid settlement information.")

            if properties.get("review_status", "Unknown") not in (
                "Unknown", "Suggested", "In progress", "Verified"
            ):
                raise ValueError("Invalid reveiw status.")

            if properties.get("surface", "Unknown") not in (
                "Unknown",
                "Land",
                "Water",
                "Mixed land/water"
            ):
                raise ValueError("Invalid hex surface classification.")

            port = properties.get("port")

            if port is not None:
                if not isinstance(port, dict):
                    raise ValueError("Invalid port information.")

                if port.get("type") not in (
                    "Unknown", "None", "Great Port",
                    "Large Port", "General Port", "Small Port"
                ):
                    raise ValueError("Invalid port class.")

                if not isinstance(port.get("name"), str):
                    raise ValueError("Invalid port name.")

                for field in ("facilities", "anchorage"):
                    if port.get(field) not in (
                        "Unknown", "Absent", "Present"
                    ):
                        raise ValueError(f"Invalid port {field}.")

                for field in (
                    "naval_base_type",
                    "shipbuilding_capacity",
                ):
                    value = port.get(field)

                    if value is not None and not isinstance(value, str):
                        raise ValueError(f"Invalid port {field}.")

            hexsides = properties.get("hexsides", {})

            if not isinstance(hexsides, dict):
                raise ValueError("Invalid hexside information.")

            for side, values in hexsides.items():
                if side not in ("0", "1", "2", "3", "4", "5"):
                    raise ValueError("Invalid hexside number.")

                if not isinstance(values, dict):
                    raise ValueError("Invalid hexside record.")

                for field, choices in HEXSIDE_CHOICES.items():
                    # A paired feature edit can save only one field on a side.
                    # Validate supplied values without replacing omitted fields.
                    value = values.get(field, "Unknown")
                    if value not in choices:
                        raise ValueError(f"Invalid {field} at {tuple(key)}, side {side}: {value!r}.")

                for field in (
                    "escarpment", 
                    "coastal_cliff",
                    "high_mountain",
                    ):
                    if values.get(field, "Unknown") not in (
                        "Unknown", "Absent", "Present"
                    ):
                        raise ValueError(f"Invalid hexside {field}.")

                if values.get("fortification", "Unknown") not in(
                    "Unknown",
                    "None",
                    "Fortifications",
                    "Major Fortifications"
                ):
                    raise ValueError("Invalid hexside fortification.")

            validate_extra_fields(properties)

            if not is_playable_hex(
                key[0], key[1], key[2], key[3]
            ):
                excluded_key = tuple(key)
                excluded_definitions[excluded_key] = merge_records(
                    excluded_definitions.get(excluded_key, {}),
                    properties, 
                    str(excluded_key),
                )
                continue 

            shared_key = self.canonical_hex_key(key)

            definitions[shared_key] = merge_records(
                definitions.get(shared_key, {}),
                properties,
                str(shared_key),
            )

        self.map_definitions = definitions
        self.excluded_map_definitions = excluded_definitions
        self._terrain_snapshot = path, sha256(raw).digest()

    def save_map_definition(self, path, properties):
        key = self.selected_hex_key

        if key is None:
            raise ValueError("Select a hex first.")

        key = self.canonical_hex_key(key)
        validate_extra_fields(properties)

        previous = self.map_definitions.get(key, {})

        definitions = self.map_definitions.copy()
        updated = previous.copy()
        updated.update(properties)
        invalidate_terrain_component(previous, updated)
        if updated.get("port") != previous.get("port"):
            updated.pop("port_component_verification_source", None)
        definitions[key] = updated

        definitions = synchronize_sides(
            self, 
            definitions,
            key,
            previous,
        )

        #Use the same atomic writer as the brush.
        self.terrain_brush_path = Path(path)
        self.write_terrain_records(definitions)

        #Update memory only after the file is saved.
        self.map_definitions = definitions
        self.brush_undo = None
        self.brush_undo_stack.clear()
        self.refresh_selected_terrain()
        self.viewport().update()

    def transport_pen(self, transport_type):
        return transport_pen(transport_type)

    def add_transport_stroke(self, path, pen, transport_type):
        item = TransportStroke(path, pen)
        item.setZValue(92 if "Railway" in transport_type or "RR" in transport_type else 90)
        item.setVisible(self.transport_lines_visible)
        self.map_scene.addItem(item)
        return item

    def refresh_transport_summary(self, *_):
        key = self.selected_hex_key

        if key is None:
            self.transport_summary_changed.emit("Select a hex.")
            return

        key = self.canonical_transport_key(key)

        connections = [] 

        for segment in self.transport_segments.values(): 
            if segment["source_key"] == key:
                side = segment["source_side"]
                other_key = segment["target_key"]
            elif segment["target_key"] == key:
                side = segment["target_side"]
                other_key = segment["source_key"]
            else:
                continue

            board_id, region_name, column, row = other_key

            region = next(
                entry
                for entry in barbarossa_grids[board_id]["regions"]
                if entry["name"] == region_name
            )

            number = printed_hex_number(region, column, row)

            connections.append(
                f"Side {side} : {segment['type']}"
                f" -> {board_id} : {region_name}:{number}"
            )

        self.transport_summary_changed.emit(
            "\n".join(sorted(connections))
            if connections
            else "No transport connections recorded."
        )

    def set_transport_erase_mode(self, enabled):
        self.transport_erase_mode = enabled
        self.transport_anchor = None

        self.window().statusBar().showMessage(
            "Erase mode: click both ends of a connection."
            if enabled
            else "Draw mode: click a starting hex."
        )

    def save_transport_connections(self):
        data = {
            "format" : "tsww-barbarossa-transport",
            "version" : 1,
            "connections" : [
                {
                    "source_key" : list(segment["source_key"]),
                    "source_side" : segment["source_side"],
                    "target_key" : list(segment["target_key"]),
                    "target_side" : segment["target_side"],
                    "type" : segment["type"],
                }
                for segment in self.transport_segments.values()
            ],
        }

        data["connections"].extend(
            self.excluded_transport_connections
        )

        if self.terrain_brush_path is not None:
            self._check_mapping_snapshot(Path(self.terrain_brush_path), self._terrain_snapshot)
        self._transport_snapshot = self._write_mapping_file(
            self.transport_path, data, self._transport_snapshot
        )

    def canonical_hex_key(self, key):
        """Give matching physical hexes one shared key."""


        grid, campaign_x, campaign_y = self.hex_key_geometry(key)
        key = tuple(key)


        candidates = [key]

        for (
            board_id, filename, origin_x, origin_y, width, height
        ) in barbarossa_boards:

            image_x = campaign_x - origin_x 
            image_y = campaign_y - origin_y

            if not (
                0 <= image_x < width
                and 0 <= image_y < height
            ):
                continue
            for region in barbarossa_grids[board_id]["regions"]:
                column, row, center_x, center_y = nearest_hex(
                    region["grid"], image_x, image_y  
                )

                tolerance = min(
                    grid["dx"],
                    grid["dy"],
                    region["grid"]["dx"],
                    region["grid"]["dy"], 
                ) * 0.05

                distance = (
                    (center_x - image_x ) ** 2 
                    + (center_y - image_y) ** 2
                ) ** 0.5

                if distance > tolerance:
                    continue

                if not is_playable_hex(
                    board_id, region["name"], column, row
                ):
                    continue

                boundary = QPolygonF([
                    QPointF(x,y)
                    for x,y in region["boundary"]
                ])

                if not boundary.containsPoint(
                    QPointF(center_x, center_y),
                    Qt.FillRule.OddEvenFill,
                ):
                    continue 

                candidates.append((
                    board_id,
                    region["name"],
                    column,
                    row
                ))

        #Deterministic choice, regardless of click position.
        return min(candidates)

    def canonical_transport_key(self, key):
        return self.canonical_hex_key(key)

    def normalize_transport_hex(self, record):
        key = self.canonical_transport_key(record["key"])

        grid, center_x, center_y = (
            self.transport_key_geometry(list(key))
        )

        board_id, region_name, column, row = key

        region = next(
            entry
            for entry in barbarossa_grids[board_id]["regions"]
            if entry["name"] == region_name
        )

        number = printed_hex_number(region, column, row)

        return {
            "key" : key,
            "grid" : grid,
            "center" : (center_x, center_y),
            "reference" : f"{region_name}:{number}",
        }

    def hex_key_geometry(self, key):
        "Get a hex's grid and center in campaign coordinates."

        if (
            not isinstance(key, (list, tuple))
            or len(key) != 4 
            or not isinstance(key[0], str)
            or not isinstance(key[1], str)
            or type(key[2]) is not int
            or type(key[3]) is not int
        ):
            raise ValueError("Invalid hex key.")

        board_id, region_name, column, row = key

        board = next(
            (
                entry for entry in barbarossa_boards 
                if entry[0] == board_id
            ),
            None,
        )

        if board is None or board_id not in barbarossa_grids:
            raise ValueError(f"Unknown campaign board: {board_id}")

        region = next(
            (
                entry for entry in barbarossa_grids[board_id]["regions"]
                if entry["name"] == region_name
            ),
            None,
        )

        if region is None:
            raise ValueError(
                f"Unknown region on {board_id} : {region_name}"
            )

        if not is_playable_hex(
            board_id, region_name, column, row
        ):
            raise ValueError("The key references an excluded hex.")

        local_x, local_y = hex_center(
            region["grid"], column, row
        )

        origin_x, origin_y = board[2], board[3]

        return (
            region["grid"],
            origin_x + local_x, 
            origin_y + local_y
        )

    def transport_key_geometry(self, key):
        return self.hex_key_geometry(key)
    
    def load_transport_connections(self):
        path = self.transport_path.resolve()
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return
        data = json.loads(raw.decode("utf-8"))

        if (
            not isinstance(data, dict)
            or data.get("format") != "tsww-barbarossa-transport"
            or data.get("version") != 1
            or not isinstance(data.get("connections"), list)
        ):
            raise ValueError("Invalid transport file.")

        #Validate everything before adding display items.
        prepared = [] 
        seen = set()
        excluded_connections = []

        for record in data["connections"]:
            if not isinstance(record, dict):
                raise ValueError("Invalid transport connection.")

            source_key = record.get("source_key")
            target_key = record.get("target_key")
            transport_type = record.get("type")
            source_side = record.get("source_side")
            target_side = record.get("target_side")

            if (
                type(source_side) is not int
                or not 0 <= source_side < 6
                or type(target_side) is not int
                or not 0 <= target_side < 6 
                or not isinstance(transport_type, str)
            ):
                raise ValueError("Invalid transport type or side.")

            for endpoint in (source_key, target_key):
                if (
                    not isinstance(endpoint, list)
                    or len(endpoint) != 4 
                    or not isinstance(endpoint[0], str)
                    or not isinstance(endpoint[1], str)
                    or type(endpoint[2]) is not int 
                    or type(endpoint[3]) is not int
                ):
                    raise ValueError("Invalid transport hex key,")

            if any(
                not is_playable_hex(*endpoint)
                for endpoint in (source_key, target_key)
            ):
                excluded_connections.append(record.copy())
                continue 

            source_key = list(
                self.canonical_transport_key(source_key)
            )
            target_key = list(
                self.canonical_transport_key(target_key)
            )


            source_grid, sx, sy = self.transport_key_geometry(
                source_key
            )
            target_grid, tx, ty = self.transport_key_geometry(
                target_key
            )

            source_key = tuple(source_key)
            target_key = tuple(target_key)

            if source_key == target_key:
                raise ValueError("Transport connects a hex to itself.")

            #Recaculate sides using the normalized grids.
            source_side, _, _ = nearest_hexside(
                source_grid, sx, sy, tx, ty
            )
            target_side, _, _ = nearest_hexside(
                target_grid, tx, ty, sx, sy
            )



            source_vertices = hex_vertices(source_grid, sx, sy)
            target_vertices = hex_vertices(target_grid, tx, ty)

            start = source_vertices[source_side]
            end = source_vertices[(source_side + 1) % 6]
            other_start = target_vertices[target_side]
            other_end = target_vertices[(target_side + 1) % 6]

            mx = (start[0] + end[0]) / 2
            my = (start[1] + end[1]) / 2
            other_mx = (other_start[0] + other_end[0]) / 2
            other_my = (other_start[1] + other_end[1]) / 2 

            tolerance = min(
                source_grid["dx"], source_grid["dy"],
                target_grid["dx"], target_grid["dy"],
            ) * 0.05

            if (
                ((tx - (2 * mx - sx)) ** 2
                 + (ty - (2 * my - sy)) ** 2) ** 0.5 > tolerance 
                or ((mx - other_mx) ** 2 
                    + (my - other_my) ** 2) ** 0.5 > tolerance  
            ):
                raise ValueError(
                    "Saved transport hexes do not share an edge."
                )

            try:
                pen = self.transport_pen(transport_type)
            except KeyError:
                raise ValueError(
                    f"Unknown transport type: {transport_type}"
                ) from None 

            segment_key = (
                transport_type,
                tuple(sorted([source_key, target_key])),
            )

            if segment_key in seen:
                # Alternate region keys can describe
                # an already-loaded physical connection.
                continue

            seen.add(segment_key)

            path = QPainterPath()
            path.moveTo(sx, sy)
            path.lineTo(
                (mx + other_mx) / 2,
                (my + other_my) / 2,
            )
            path.lineTo(tx, ty)

            prepared.append((
                segment_key,
                {
                    "source_key" : source_key,
                    "source_side" : source_side,
                    "target_key" : target_key,
                    "target_side" : target_side,
                    "type" : transport_type,
                },
                path,
                pen,
            ))

        self.excluded_transport_connections = excluded_connections

        for segment in self.transport_segments.values():
            self.map_scene.removeItem(segment["item"])
        self.transport_segments.clear()

        for segment_key, segment, path, pen in prepared:
            segment["item"] = self.add_transport_stroke(path, pen, segment["type"])
            self.transport_segments[segment_key] = segment
        self._transport_snapshot = path, sha256(raw).digest()
        self.viewport().update()

    def draw_transport_to(self, point):
        target = self.find_hex_at(point)

        if target is None:
            self.window().statusBar().showMessage(
                "Choose a playable hex."
            )
            return 

        target = self.normalize_transport_hex(target)

        #First click: choose starting hex.
        if self.transport_anchor is None:
            self.transport_anchor = target
            self.window().statusBar().showMessage(
                f"Route starts at {target['reference']}"
                " | Click a neighboring hex"
            )
            return 

        source = self.transport_anchor 

        if source["key"] == target["key"]:
            return 

        source_x, source_y = source["center"]
        target_x, target_y = target["center"]

        #Find the source edge facing the target. 
        side, start, end = nearest_hexside(
            source["grid"],
            source_x,
            source_y,
            target_x, 
            target_y
        )

        midpoint_x = (start[0] + end[0]) / 2
        midpoint_y = (start[1] + end[1]) / 2

        #Expected neighbor center across this edge.
        expected_x = 2 * midpoint_x - source_x
        expected_y = 2 * midpoint_y - source_y

        tolerance = min(
            source["grid"]["dx"],
            source["grid"]["dy"],
            target["grid"]["dx"],
            target["grid"]["dy"],
        ) * 0.05

        center_error = (
            (target_x - expected_x) ** 2 
            + (target_y - expected_y) ** 2
        ) ** 0.5

        #Find the target edge facing the source 
        opposite, other_start, other_end = nearest_hexside(
            target["grid"],
            target_x, 
            target_y, 
            source_x,
            source_y
        )

        other_midpoint_x = (
            other_start[0] + other_end[0]
        ) / 2 
        other_midpoint_y = (
            other_start[1] + other_end[1]
        ) / 2 

        edge_error = (
            (midpoint_x - other_midpoint_x) ** 2 
            + (midpoint_y - other_midpoint_y) ** 2 
        ) ** 0.5

        if center_error > tolerance or edge_error > tolerance :
            self.window().statusBar().showMessage(
                "Choose an adjoining hex."
                " | Toggle Draw Transport off and on"
                " to start a separate route"
            )
            return 

        #Same connection in either direction has the same key.
        connection = tuple(sorted([
            source["key"],
            target["key"],
        ]))

        segment_key = (
            self.transport_draw_type,
            connection,
        )

        if self.transport_erase_mode:
            segment = self.transport_segments.pop(
                segment_key, None
            )

            if segment is None:
                self.window().statusBar().showMessage(
                    "No connection of the selected type"
                    " between these hexes."
                )
                self.transport_anchor = None
                return 

            try:
                self.save_transport_connections()
            except (OSError, ValueError, TypeError) as error:
                #Restore the record if saving failed.
                self.transport_segments[segment_key] = segment
                self.window().statusBar().showMessage(
                    f"Connection was not erased: {error}"
                )
                return 

            self.map_scene.removeItem(segment["item"])
            self.transport_anchor = None 
            self.refresh_transport_summary()
            self.viewport().update()

            self.window().statusBar().showMessage(
                f"Erased {self.transport_draw_type} connection"
                " | Saved"
            )
            return 

        if segment_key not in self.transport_segments:
            crossing_x = (
                midpoint_x + other_midpoint_x
            ) / 2 
            crossing_y = (
                midpoint_y + other_midpoint_y
            ) / 2 

            path = QPainterPath()
            path.moveTo(source_x, source_y)
            path.lineTo(crossing_x, crossing_y)
            path.lineTo(target_x, target_y)

            pen = self.transport_pen(self.transport_draw_type)

            item = self.add_transport_stroke(path, pen, self.transport_draw_type)

            self.transport_segments[segment_key] = {
                "source_key" : source["key"],
                "source_side" : side,
                "target_key" : target["key"],
                "target_side" : opposite,
                "type" : self.transport_draw_type,
                "item" : item
            }

            try: 
                self.save_transport_connections()
            except (OSError, ValueError,  TypeError) as error:
                self.transport_segments.pop(segment_key)
                self.map_scene.removeItem(item)

                self.window().statusBar().showMessage(
                    f"Connection was not added: {error}"
                )
                return

        #Next click extends the route from this hex.
        self.transport_anchor = target

        self.window().statusBar().showMessage(
            f"{self.transport_draw_type}: "
            f"{source['reference']} -> {target['reference']}"
            " | Saved"
        )

        self.refresh_transport_summary()

    def start_transport_branch(self):
        if not self.transport_draw_mode:
            return 

        self.transport_anchor = None 

        self.window().statusBar().showMessage(
            "New branch | Click its starting hex,"
            " then neighboring hexes"
        )

    def set_transport_draw_mode(self, enabled, transport_type):
        if enabled:
            self.stop_border_tool()
        if enabled:
            self.cancel_counter_move()
        self.transport_draw_mode = enabled
        self.stack_changed.emit()
        self.transport_draw_type = transport_type
        self.transport_anchor = None 

        if enabled:
            self.set_edge_pick_mode(False)
            message = (
                f"{transport_type} drawing enabled"
                " | Click a starting hex"
            )
        else:
            message = "Transport drawing disabled"

        self.window().statusBar().showMessage(message)

    def set_edge_pick_mode(self, enabled):
        if enabled:
            self.stop_border_tool()
            self.cancel_counter_move()
        self.edge_pick_mode = enabled
        self.stack_changed.emit()

        if not enabled and self.edge_highlight is not None:
            self.map_scene.removeItem(self.edge_highlight)
            self.edge_highlight = None
    
    def campaign_hex_display_area(self, key):
        """Find room for a counter inside the visible portion of a clipped hex."""
        grid, x, y = self.hex_key_geometry(key)
        board_id, region_name, _, _ = key
        region = next(region for region in barbarossa_grids[board_id]["regions"] if region["name"] == region_name)
        _, _, ox, oy, width, height = next(board for board in barbarossa_boards if board[0] == board_id)
        board_rect = QRectF(ox, oy, width, height)
        boundary = QPolygonF([QPointF(ox + px, oy + py) for px, py in region["boundary"]])
        full_display = QRectF(x - 40, y - 40, 80, 80)
        region_path = QPainterPath()
        region_path.addPolygon(boundary)
        if board_rect.contains(full_display) and region_path.contains(full_display):
            return full_display
        board_path = QPainterPath()
        board_path.addRect(board_rect)
        hex_path = QPainterPath()
        hex_path.addPolygon(QPolygonF([QPointF(px, py) for px, py in hex_vertices(grid, x, y)]))
        fragment = hex_path.intersected(region_path).intersected(board_path)
        bounds = fragment.boundingRect()
        center = bounds.center()
        size = min(bounds.width(), bounds.height(), 79)
        while size >= 2:
            area = QRectF(center.x() - size / 2, center.y() - size / 2, size, size)
            if fragment.contains(area):
                return area
            size *= 0.75
        return None

    def select_campaign_point(self, point, *, center=True):
        """Select the hex at a campaign position."""

        for board_id, record in self.board_records.items():
            origin_x, origin_y = record["origin"]
            width, height = record["size"]

            image_x = point.x() - origin_x
            image_y = point.y() - origin_y

            if not (0 <= image_x < width and 0 <= image_y < height):
                continue

            for region in barbarossa_grids[board_id]["regions"]:
                boundary = QPolygonF([
                    QPointF(x,y)
                    for x,y in region["boundary"]
                ])

                if not boundary.containsPoint(
                    QPointF(image_x, image_y),
                    Qt.FillRule.OddEvenFill,
                ):
                    continue 

                column, row, center_x, center_y = nearest_hex(
                    region["grid"], image_x, image_y
                )

                if not is_playable_hex(
                    board_id, region["name"], column, row
                ): 
                    self.window().statusBar().showMessage(
                        "That position is outside the playable map."
                    )
                    return False

                key = self.canonical_hex_key(
                    (board_id, region["name"], column, row)
                )

                board_id, region_name, column, row = key

                region = next(
                    entry 
                    for entry in barbarossa_grids[board_id]["regions"]
                    if entry["name"] == region_name
                )

                number= printed_hex_number(region, column, row)

                grid, campaign_x, campaign_y = ( 
                    self.hex_key_geometry(key)
                )

                if key not in self.hexes:
                    self.hexes[key] = {
                        "board_id" : board_id,
                        "region" : region["name"],
                        "column" : column,
                        "row" : row,
                        "printed_number" : number,
                        "game_reference" : f"{region['name']}:{number}",
                        "center" : (campaign_x, campaign_y),
                        "terrain" : None,
                        "units" : [],
                    }

                self.selected_hex_key = key
                self.refresh_transport_summary()

                if self.edge_highlight is not None:
                    self.map_scene.removeItem(self.edge_highlight)
                    self.edge_highlight = None

                properties = self.map_definitions.get(key, {}).copy()
                properties["_grid_sideways"] = region["grid"]["sideways"]

                self.hex_selected.emit(
                    self.hexes[key]["game_reference"],
                    properties,
                )

                display = self.campaign_hex_display_area(key)
                marker = display.center() if display is not None else QPointF(campaign_x, campaign_y)
                if self.debug_marker is not None:
                    self.debug_marker.setPos(marker)
                if center:
                    self.centerOn(marker)

                self.window().statusBar().showMessage(
                    f"{board_id} | {region['name']}:{number}"
                    f" | Grid ({column}, {row})"
                )
                return True

            self.window().statusBar().showMessage(
                f"{board_id} | No grid region at this position"
            )
            return False

        return False 

    def keyPressEvent(self, event):
        if self.attack_target_items and event.key() == Qt.Key.Key_Escape:
            self.cancel_ground_attack_selection()
            self.window().statusBar().showMessage("Attack selection cancelled.")
            event.accept()
            return
        if self.moving_unit_id is not None:
            if event.key() == Qt.Key.Key_Escape:
                self.cancel_counter_move()
            elif event.key() == Qt.Key.Key_F8:
                self.finish_counter_move()
            elif event.key() not in (Qt.Key.Key_Up, Qt.Key.Key_Down,
                                     Qt.Key.Key_Left, Qt.Key.Key_Right):
                super().keyPressEvent(event)
                return
            event.accept()
            return

        
        if event.key() == Qt.Key.Key_F8:
            self.check_selected_hex_joins()
            event.accept()
            return
        
        arrows = {
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
        }

        if event.key() not in arrows:
            super().keyPressEvent(event)
            return

        if self.selected_hex_key is None:
            self.window().statusBar().showMessage(
                "Select a hex before using the arrow keys."
            )
            event.accept()
            return

        if self.edge_pick_mode:
            self.window().statusBar().showMessage(
                "Turn off Pick Hex Edge before moving between hexes."
            )
            event.accept()
            return

        board_id, region_name, column, row = self.selected_hex_key

        region = next(
            region
            for region in barbarossa_grids[board_id]["regions"]
            if region["name"] == region_name
        )

        grid = region["grid"]
        origin_x, origin_y = self.board_records[board_id]["origin"]

        local_x, local_y = hex_center(grid, column, row)
        center_x = origin_x + local_x
        center_y = origin_y + local_y

        vertices = hex_vertices(grid, center_x, center_y)

        if grid["sideways"]:
            directions = {
                Qt.Key.Key_Up: 5, 
                Qt.Key.Key_Down : 2,
                Qt.Key.Key_Left : 4,
                Qt.Key.Key_Right : 1,
            }
        else:
            directions = {
                Qt.Key.Key_Up : 0,
                Qt.Key.Key_Down : 3, 
                Qt.Key.Key_Left : 4, 
                Qt.Key.Key_Right : 1,
            }

        side = directions[event.key()]
        start = vertices[side]
        end = vertices[(side + 1) % 6]

        #Reflect the center through the shared edge's midpoint.
        target = QPointF(
            start[0] + end[0] - center_x,
            start[1] + end[1] - center_y,
        )

        if not self.select_campaign_point(target):
            self.window().statusBar().showMessage(
                "No mapped neighboring hex in that direction."
            )

        event.accept()

    def set_review_overlay(self, enabled):
        self.review_overlay_enabled = enabled
        self.viewport().update()

    def set_transport_review_overlay(self, enabled):
        self.transport_review_overlay_enabled = enabled
        self.viewport().update()

    def set_transport_lines_visible(self, visible):
        self.transport_lines_visible = bool(visible)
        for segment in self.transport_segments.values():
            item = segment.get("item")
            if item is not None:
                item.setVisible(self.transport_lines_visible)
        self.viewport().update()

    def set_ownership_overlay(self, enabled):
        self.ownership_overlay_enabled = enabled
        self.viewport().update()

    def set_border_overlay(self, enabled):
        self.border_overlay_enabled = enabled
        self.viewport().update()

    def overlay_paths(self, mode):
        boards = tuple((key, record["origin"]) for key, record in self.board_records.items())
        links = tuple(self.transport_segments) if mode == "transport" else ()
        token = (boards, links)
        records = self.hexes if mode == "ownership" else self.map_definitions
        cached = self.overlay_cache.get(mode)
        if cached and cached[0] is records and cached[1] == token:
            return cached[2]

        linked = {segment[field] for segment in self.transport_segments.values()
                  for field in ("source_key", "target_key")} if mode == "transport" else set()
        grids = {(board, region["name"]): region["grid"]
                 for board, _ in boards for region in barbarossa_grids[board]["regions"]}
        origins = dict(boards)
        tiles = {}
        labels = {}
        base = QPainterPath()
        base.setFillRule(Qt.FillRule.WindingFill)
        if mode not in ("ownership", "border"):
            for board, (ox, oy) in boards:
                for region in barbarossa_grids[board]["regions"]:
                    base.addPolygon(QPolygonF([QPointF(ox + x, oy + y) for x, y in region["boundary"]]))
                    base.closeSubpath()

        for key, props in records.items():
            grid = grids.get(key[:2])
            if grid is None or not is_playable_hex(*key):
                continue
            if mode == "terrain":
                value = "Verified" if terrain_component_verified(props) else props.get("review_status")
                value = {"Verified": "Verified", "Suggested": "Draft", "In progress": "Draft"}.get(value)
            elif mode == "transport":
                value = props.get("transport_review_status")
                value = ("Linked" if key in linked else "Empty") if value == "Verified" else (
                    "Draft" if value == "In progress" else None)
            elif mode == "weather":
                value = props.get("weather_zone", "").strip()
            elif mode == "ownership":
                value = props.get("owner_side")
            else:
                value = tuple(int(side) for side, entry in props.get("hexsides", {}).items()
                              if side in "012345" and len(side) == 1 and entry.get("border") == "International Border")
            if not value:
                continue
            ox, oy = origins[key[0]]
            x, y = hex_center(grid, *key[2:])
            x, y = x + ox, y + oy
            tile = int(x // 1500), int(y // 1500)
            vertices = hex_vertices(grid, x, y)
            style = "Border" if mode == "border" else value
            layer_key = (*tile, style)
            layer = tiles.get(layer_key)
            if layer is None:
                layer = tiles[layer_key] = QPainterPath()
                layer.setFillRule(Qt.FillRule.WindingFill)
            if mode == "border":
                for side in value:
                    layer.moveTo(*vertices[side])
                    layer.lineTo(*vertices[(side + 1) % 6])
            else:
                layer.addPolygon(QPolygonF([QPointF(*vertex) for vertex in vertices]))
                layer.closeSubpath()
            if mode == "weather":
                labels.setdefault(tile, []).append((x, y, value))

        geometry = (base, [(style, layer.boundingRect(), layer) for (*_, style), layer in tiles.items()], labels, {})
        self.overlay_cache[mode] = (records, token, geometry)
        return geometry

    def draw_review_layer(self, painter, rect, mode, colors, background=None):
        base, tiles, labels, rasters = self.overlay_paths(mode)
        scale = QStyleOptionGraphicsItem.levelOfDetailFromTransform(painter.worldTransform())
        overview = mode != "border" and scale < .12
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        if background is not None:
            painter.fillPath(base, background)
        if mode == "border":
            pen = QPen(BORDER_COLOR, 2)
            pen.setCosmetic(True)
            painter.setPen(pen)
        clip = rect.adjusted(-2, -2, 2, 2)
        for index, (style, bounds, path) in enumerate(tiles):
            if not clip.intersects(bounds.adjusted(-1, -1, 1, 1)):
                continue
            if mode == "border":
                painter.drawPath(path)
            elif overview:
                if index not in rasters:
                    rasters[index] = self.raster_overlay_path(path, bounds, colors[style])
                target, image = rasters[index]
                painter.drawImage(target, image, QRectF(image.rect()))
            else:
                painter.fillPath(path, colors[style])
        if labels and scale >= 0.12:
            painter.setFont(QFont("Arial", 22, QFont.Weight.Bold))
            painter.setPen(QColor(15, 24, 35, 220))
            for (tx, ty), entries in labels.items():
                if not QRectF(tx * 1500 - 45, ty * 1500 - 45, 1590, 1590).intersects(rect):
                    continue
                for x, y, label in entries:
                    bounds = QRectF(x - 45, y - 25, 90, 50)
                    if bounds.intersects(rect):
                        painter.drawText(bounds, Qt.AlignmentFlag.AlignCenter, label)
        painter.restore()

    @staticmethod
    def raster_overlay_path(path, bounds, color):
        # Store tiles at roughly one-eighth scale and keep scene coordinates.
        # Align tile sample origins so smaller raster tiles have no seams.
        step = 8
        left, top = floor(bounds.left() / step) - 1, floor(bounds.top() / step) - 1
        width = ceil(bounds.right() / step) + 1 - left
        height = ceil(bounds.bottom() / step) + 1 - top
        image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.translate(-left, -top)
        painter.scale(1 / step, 1 / step)
        painter.fillPath(path, color)
        painter.end()
        return QRectF(left * step, top * step, width * step, height * step), image

    def draw_transport_review(self, painter, rect):
        if self.transport_review_overlay_enabled:
            self.draw_review_layer(painter, rect, "transport", TRANSPORT_COLORS, TRANSPORT_UNREVIEWED)

    def drawForeground(self, painter, rect):
        super().drawForeground(painter, rect)
        if self.weather_overlay_enabled:
            self.draw_weather_overlay(painter, rect)
        elif self.transport_review_overlay_enabled:
            self.draw_transport_review(painter, rect)
        elif self.review_overlay_enabled:
            self.draw_review_layer(painter, rect, "terrain", TERRAIN_COLORS, TERRAIN_UNREVIEWED)
        elif self.ownership_overlay_enabled:
            self.draw_review_layer(painter, rect, "ownership", OWNERSHIP_COLORS)
        if self.border_tool or self.border_overlay_enabled:
            self.draw_review_layer(painter, rect, "border", {})

    def paintEvent(self, event):
        super().paintEvent(event)
        sections = self.map_legend_sections() if self.board_records else []
        self.map_legend.show_sections(self.viewport().geometry(), sections)

    def map_legend_sections(self):
        sections = []
        if self.weather_overlay_enabled:
            sections.append(("Weather zones", [*WEATHER_COLORS.items(), ("Unmapped", WEATHER_UNMAPPED)]))
        elif self.transport_review_overlay_enabled:
            sections.append(("Transport review", [
                ("Verified · saved routes", TRANSPORT_COLORS["Linked"]),
                ("Verified · no saved routes", TRANSPORT_COLORS["Empty"]),
                ("In progress", TRANSPORT_COLORS["Draft"]),
                ("Unreviewed", TRANSPORT_UNREVIEWED),
            ]))
        elif self.review_overlay_enabled:
            sections.append(("Terrain review", [
                ("Terrain verified", TERRAIN_COLORS["Verified"]),
                ("In progress", TERRAIN_COLORS["Draft"]),
                ("Unreviewed", TERRAIN_UNREVIEWED),
            ]))
        elif self.ownership_overlay_enabled:
            sections.append(("Recorded hex ownership", [
                *((side.title(), color) for side, color in OWNERSHIP_COLORS.items()),
                ("Unassigned", None),
            ]))
        if self.transport_lines_visible and self.transport_segments:
            entries = (
                ("Road", "Tarmac Road"), ("Track", "Track"), ("Standard-gauge rail", "High Capacity Railway"),
                ("Broad-gauge rail", "Broad Gauge High Cap RR"), ("Ferry", "Ferry"),
                ("Low-capacity rail", "Low Capacity Railway"),
            )
            sections.append(("Saved transport lines", [(label, transport_pen(kind)) for label, kind in entries]))
        if self.border_tool or self.border_overlay_enabled:
            sections.append(("Borders", [("International border", QPen(BORDER_COLOR, 2))]))
        return sections

    def find_hex_at(self, point): 
        """Look up a hex without selecting or modifying it."""


        for board_id, record in self.board_records.items():
            origin_x, origin_y = record["origin"]
            width, height = record["size"]

            image_x = point.x() - origin_x 
            image_y = point.y() - origin_y

            if not (0 <= image_x < width and 0 <= image_y < height):
                continue

            for region in barbarossa_grids[board_id]["regions"]:
                boundary = QPolygonF([
                    QPointF(x,y)
                    for x,y in region["boundary"]
                ])

                if not boundary.containsPoint(
                    QPointF(image_x, image_y),
                    Qt.FillRule.OddEvenFill,
                ):
                    continue

                column, row, local_x, local_y = nearest_hex(
                    region["grid"], image_x, image_y
                )

                if not is_playable_hex(
                    board_id, region["name"], column, row
                ):
                    continue

                return {
                    "key" : (board_id, region["name"], column, row),
                    "reference" : (
                        f"{region['name']}:"
                        f"{printed_hex_number(region, column, row)}"
                    ),
                    "grid" : region["grid"],
                    "center" : (
                        origin_x + local_x, 
                        origin_y + local_y
                    ),
                }
        return None 

    def audit_mapping_edges(self):
        if not self.board_records:
            QMessageBox.information(
                self,
                "Mapping Audit",
                "Load the campaign first."
            )
            return 

        messages = audit_sides(self)

        if not messages:
            QMessageBox.information(
                self,
                "Mapping Audit",
                "No disagreements found on recorded shared "
                "features with mapped neighbors.\n\n"
                "This does not verify the printed map or"
                "unrecorded features.",
            )
            return 

        dialog = QMessageBox(self)
        dialog.setWindowTitle("Mapping Audit")
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setText(
            f"Found {len(messages)} shared-feature differences."
        )
        dialog.setInformativeText(
            "Open Show Details to see the affected hexes. \n"
            "Unknown on one side means it has not been recorded there. \n"
            "The audit does not change your data."
        )
        dialog.setDetailedText("\n".join(messages))
        dialog.exec()

    def check_selected_hex_joins(self):
        if self.selected_hex_key is None:
            self.window().statusBar().showMessage(
                "Select a hex first."
            )
            return 

        for item in self.join_markers:
            self.map_scene.removeItem(item)

        self.join_markers = [] 

        board_id, region_name, column, row = self.selected_hex_key

        region = next(
            region 
            for region in barbarossa_grids[board_id]["regions"]
            if region["name"] == region_name
        )

        grid = region["grid"]
        origin_x, origin_y = self.board_records[board_id]["origin"]

        local_x, local_y = hex_center(grid, column, row)
        center_x = origin_x + local_x 
        center_y = origin_y + local_y

        vertices = hex_vertices(grid, center_x, center_y)

        #Allow small differences in the original grid calibrations.
        tolerance = min(grid["dx"], grid["dy"]) * 0.05


        reference = printed_hex_number(region, column, row)
        print(
            f"\n Join check: {board_id} {region_name} : {reference}",
            flush = True
        )

        warnings = 0

        for side in range(6):
            start = vertices[side]
            end = vertices[(side + 1) % 6]

            expected_x = start[0] + end[0] - center_x
            expected_y = start[1] + end[1] - center_y

            neighbor = self.find_hex_at(
                QPointF(expected_x, expected_y)
            )

            if neighbor is None:
                print(f"Side {side}: no mapped neighbor", flush = True)
                continue

            neighbor_x, neighbor_y = neighbor["center"]

            center_error = (
                (neighbor_x - expected_x) ** 2 
                + (neighbor_y - expected_y) ** 2
            ) ** 0.5

            #Find the neighbor edge facing the selected hex.
            opposite, other_start, other_end = nearest_hexside(
                neighbor["grid"],
                neighbor_x,
                neighbor_y,
                center_x,
                center_y,
            )

            edge_error = (
                (
                    (start[0] + end[0]) / 2
                    - (other_start[0] + other_end[0]) / 2
                ) ** 2
                + (
                    (start[1] + end[1]) / 2 
                    - (other_start[1] + other_end[1]) / 2
                ) ** 2
            ) ** 0.5

            okay = (
                neighbor["key"] != self.selected_hex_key
                and center_error <= tolerance
                and edge_error <= tolerance
            )

            if not okay:
                warnings += 1

            color = (
                Qt.GlobalColor.green
                if okay 
                else Qt.GlobalColor.red
            )

            marker = self.map_scene.addEllipse(
                neighbor_x - 10,
                neighbor_y - 10,
                20,
                20,
                QPen(color),
                QBrush(color),
            )
            marker.setZValue(102)
            marker.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self.join_markers.append(marker)

            crossing = (
                " [board/region join]"
                if neighbor["key"][:2] != self.selected_hex_key[:2]
                else ""
            )

            print(
                f"Side {side} -> {neighbor['key'][0]} "
                f"{neighbor['reference']} / side {opposite}"
                f" | center error {center_error:.2f}px"
                f" | edge error {edge_error:.2f}px"
                f" | {'OK' if okay else 'CHECK'}{crossing}",
                flush = True,
            )

            self.window().statusBar().showMessage(
                f"Join check: {warnings} alignment warnigns"
                " | Details in terminal"
            )

    def set_weather_overlay(self, enabled):
        self.weather_overlay_enabled = enabled
        self.viewport().update()

    def draw_weather_overlay(self, painter, rect):
        _, tiles, _, _ = self.overlay_paths("weather")
        colors = {}
        for zone, _, _ in tiles:
            if zone in colors:
                continue
            parent, subzone = parse_climate_zone_parts(zone)
            color = QColor(WEATHER_COLORS.get(parent or zone, QColor(200, 200, 200, 95)))
            if subzone and parent and color.hsvHue() >= 0:
                hue = (color.hsvHue() + (int(subzone[len(parent):]) % 5) * 14) % 360
                color.setHsv(hue, color.saturation(), color.value(), 105)
            colors[zone] = color
        self.draw_review_layer(painter, rect, "weather", colors, WEATHER_UNMAPPED)

    def get_hex_ezoi_level(self, key, moving_side, *, units=None, supply_evidence=None, evidence_gaps=None):
        return self.hex_zoi_contest(key, moving_side, units=units, supply_evidence=supply_evidence,
                                   evidence_gaps=evidence_gaps)[0]

    def hex_zoi_contest(self, key, side, *, units=None, supply_evidence=None, evidence_gaps=None):
        if side not in ("axis", "allied"):
            return "None", False
        enemy_side = "allied" if side == "axis" else "axis"
        enemy = self.projected_hex_zoi(key, enemy_side, units, supply_evidence, evidence_gaps)
        if enemy in ("None", "Unknown"):
            return enemy, False
        friendly = self.projected_hex_zoi(key, side, units, supply_evidence, evidence_gaps)
        return resolve_contested_zoi(friendly, enemy)

    def projected_hex_zoi(self, key, projecting_side, units, supply_evidence, evidence_gaps):
        """Aggregate all eligible projections for one side, including the occupied hex."""
        target = self.canonical_hex_key(key)
        defs, occupants = supply_evidence if supply_evidence is not None else (
            self.load_unit_definitions_lookup(), None
        )
        units = self.units if units is None else units
        target_props = self.map_definitions.get(target, {})
        is_target_mtn = bool({"Mountain", "Desert Mountain"} & set(target_props.get("terrain") or ()))
        target_zone = parse_climate_zone_parts(target_props.get("weather_zone") or "")[0]

        reduced = 0
        gaps = set()
        weather = None
        verified_details = (target_props.get("review_status") == "Verified"
                            or target_props.get("details_review_status") == "Verified")
        for nkey, side_idx in dict([(target, None), *self.movement_neighbors(target, {})]).items():
            hs = target_props.get("hexsides", {}).get(str(side_idx), {})
            if hs.get("high_mountain") == "Present" and (verified_details or supply_evidence is None):
                continue
            residents = (occupants.get(nkey, ()) if occupants is not None
                         else (units[uid] for uid in stack_ids(units, nkey)))
            for u in residents:
                uid = u["unit_id"]
                udef = defs.get(u["type_id"])
                allegiance = self.campaign_unit_side(udef)
                if allegiance in ("axis", "allied", "neutral") and allegiance != projecting_side:
                    continue
                if supply_evidence is not None:
                    if not udef or udef.get("review_status") != "Verified":
                        gaps.add(f"{u['name']}: counter definition needs verification.")
                        continue
                    if udef.get("counter_category") != "Ground unit":
                        continue
                    if self.campaign_unit_side(udef) not in ("axis", "allied"):
                        gaps.add(f"{u['name']}: allegiance is unknown.")
                        continue
                if not udef:
                    continue
                if allegiance != projecting_side:
                    continue

                u_info = classify_ground_unit_movement(udef, active_face=self.effective_unit_face(u))
                if u_info["status"] != "allowed":
                    if supply_evidence is not None:
                        gaps.add(f"{u['name']}: active-face ZOI classification needs review.")
                    continue
                info = u_info["value"]
                if (supply_evidence is not None and not (info.get("is_rail_only") or info.get("is_support_unit"))
                        and (not target_zone or info.get("unit_size_symbol") == "None")):
                    gaps.add(f"{u['name']}: unit size or weather zone needs review.")
                    continue
                is_arc = target_zone in ("A", "SA")
                zoi = unit_projected_zoi(info, is_mountain_hex=is_target_mtn, is_arctic_zone=is_arc)
                status = self.ground_supply_status(u)
                _, supply_cap = ground_supply_effects(status)
                committed = self.committed_movement(u)
                using_administrative = (
                    (self.moving_unit_id == uid and self.movement_mode == "Administrative")
                    or (committed and committed["mode"] == "Administrative")
                )
                if using_administrative or supply_cap == "None":
                    zoi = "None"
                elif supply_cap == "Reduced":
                    if zoi == "Full":
                        zoi = "Reduced"
                    else:
                        zoi = "None"
                if supply_evidence is not None and zoi != "None" and (
                    status is None or not terrain_component_verified(target_props)
                    or (side_idx is not None and (
                        not verified_details
                        or hs.get("waterway") not in ("None", "Absent", "Minor River", "Major River", "Wadi", "Canal")
                        or hs.get("high_mountain") not in ("None", "Absent")
                        or hs.get("escarpment") in (None, "Unknown")
                        or any(hs.get(field) == "Unknown" for field in ("coastal_cliff", "relief"))
                    ))
                ):
                    detail = ("supply is unrecorded" if status is None
                              else "projection terrain or hexside needs review")
                    gaps.add(f"{u['name']}: {detail}.")
                    continue
                if zoi != "None" and side_idx is not None and terrain_component_verified(target_props):
                    if weather is None:
                        weather = self.evaluate_hex_weather(target)
                    transport_verified = all(
                        self.map_definitions.get(k, {}).get("transport_review_status") == "Verified"
                        for k in (nkey, target)
                    )
                    links = [link["type"] for link in self.transport_segments.values()
                             if {link["source_key"], link["target_key"]} == {nkey, target}
                             ] if transport_verified or supply_evidence is None else []
                    entry = evaluate_ground_step_cost(
                        info, target_props, self.turn_state["weather_state"], hexside_properties=hs,
                        crossed_transports=links, weather_result=weather,
                    )
                    if entry["status"] == "prohibited":
                        road_issue = "road" in entry["explanation"].lower()
                        if road_issue and supply_evidence is not None and not transport_verified:
                            gaps.add(f"{u['name']}: verify road or track access for projection.")
                        continue
                    if entry["status"] != "allowed" and supply_evidence is not None:
                        gaps.add(f"{u['name']}: {entry['explanation']}")
                        continue
                zoi = modify_zoi_across_hexside(zoi, hexside_waterway=hs.get("waterway", "None"))

                if zoi == "Full":
                    return "Full"
                if zoi == "Reduced":
                    reduced += 1
                    if reduced == 2:
                        return "Full"

        if gaps:
            if evidence_gaps is not None:
                evidence_gaps[target] = " ".join(sorted(gaps))
            return "Unknown"
        return "Reduced" if reduced else "None"

    def clear_move_path_graphics(self):
        self.clear_move_preview()
        for item in self.move_path_items:
            self.map_scene.removeItem(item)
        self.move_path_items = []

    def clear_movement_range(self):
        self.clear_move_preview()
        for item in self.movement_range_items:
            self.map_scene.removeItem(item)
        self.movement_range_items = []
        self.movement_routes = {}
        self.movement_blocked_reasons = {}
        self.movement_unknown_reasons = {}
        self.movement_range_signature = None

    def clear_move_preview(self):
        if self.move_preview_item is not None:
            self.map_scene.removeItem(self.move_preview_item)
            self.move_preview_item = None
        self.move_preview_hex = None
        self.move_hint.hide()

    def add_move_trace(self, keys, *, preview=False):
        path = QPainterPath()
        for index, key in enumerate(keys):
            _, x, y = self.hex_key_geometry(key)
            if index == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        pen = QPen(QColor("#b8e9ff" if preview else "#f0c984"), 2.5)
        pen.setCosmetic(True)
        if preview:
            pen.setStyle(Qt.PenStyle.DashLine)
        item = TransportStroke(path, pen)
        item.setZValue(198 if preview else 199)
        self.map_scene.addItem(item)
        return item

    def preview_move_at(self, point):
        unit = self.units.get(self.moving_unit_id)
        target = self.find_hex_at(point) if unit else None
        raw_key = target["key"] if target else None
        if raw_key == self.move_preview_hex:
            return
        self.clear_move_preview()
        self.move_preview_hex = raw_key
        if raw_key is None:
            return
        key = self.canonical_hex_key(raw_key)
        if key == unit["hex_key"]:
            return
        route = self.movement_routes.get(key)
        if route is None:
            reason = self.movement_blocked_reasons.get(key) or self.movement_unknown_reasons.get(key)
            if reason:
                self.show_move_hint(f"{target['reference']} · {reason}")
            return
        self.move_preview_item = self.add_move_trace(route["path"], preview=True)
        steps = len(route["path"]) - 1
        suffix = " · Minimum move" if route.get("minimum_move") else " · Estimated" if route["estimated"] else ""
        self.show_move_hint(f"{target['reference']} · {format_fraction(route['cost'])} MP · "
                            f"{steps} {'hex' if steps == 1 else 'hexes'}{suffix}")

    def show_move_hint(self, message):
        self.move_hint.setMaximumWidth(max(1, min(390, self.viewport().width() - 24)))
        self.move_hint.setText(message)
        self.move_hint.adjustSize()
        self.move_hint.move(self.viewport().pos() + QPoint(12, 12))
        self.move_hint.show()
        self.move_hint.raise_()

    def movement_neighbors(self, key, canonical_cache):
        grid, x, y = self.hex_key_geometry(key)
        vertices = hex_vertices(grid, x, y)
        for side in range(6):
            a, b = vertices[side], vertices[(side + 1) % 6]
            nx, ny = a[0] + b[0] - x, a[1] + b[1] - y
            record = self.find_hex_at(QPointF(nx, ny))
            if record is None:
                continue
            raw = record["key"]
            if raw not in canonical_cache:
                canonical_cache[raw] = self.canonical_hex_key(raw)
            neighbor = canonical_cache[raw]
            _, dx, dy = self.hex_key_geometry(neighbor)
            # Retain calibrated joins without accepting jumps to a second ring.
            if neighbor != key and ((dx - nx) ** 2 + (dy - ny) ** 2) ** .5 <= min(grid["dx"], grid["dy"]) * .15:
                yield neighbor, side

    def calculate_movement_routes(self, unit, blocked=None, unknown=None):
        active = self.moving_unit_id == unit["unit_id"]
        if active:
            budget, mode = self.move_total_mps - self.move_spent_mps, self.movement_mode
        else:
            budget, mode = self.counter_movement_allowance(unit)
            budget -= self.movement_points_spent(unit)
        context = {"definitions": self.load_unit_definitions_lookup(), "ezoi": {}, "mode": mode}
        canonical_cache = {}
        prohibited, uncalculated, passable = {}, {}, set()

        def cost(source, destination, side):
            mp, estimated, reason = self.movement_edge_cost(unit, source, destination, side, context)
            if reason.startswith("Cannot enter hex:"):
                prohibited[destination] = reason
            elif reason:
                uncalculated[destination] = reason
            elif not reason:
                passable.add(destination)
            return None if reason else (mp, estimated)

        routes = reachable_routes(
            unit["hex_key"], budget,
            lambda key: self.movement_neighbors(key, canonical_cache), cost,
            allow_first_hex=self.allows_minimum_move(unit),
        )
        if blocked is not None:
            blocked.update({key: reason for key, reason in prohibited.items()
                            if key not in routes and key not in passable})
        if unknown is not None:
            unknown.update({key: reason for key, reason in uncalculated.items()
                            if key not in routes and key not in prohibited and key not in passable})
        return routes

    def movement_range_report(self):
        """Describe the live range inputs without saving or changing campaign data."""
        unit = self.units.get(self.selected_unit_id)
        if unit is None:
            return "Select a counter to inspect its movement range."
        allowance, mode = self.counter_movement_allowance(unit)
        spent = self.movement_points_spent(unit)
        if self.moving_unit_id == unit["unit_id"]:
            allowance, mode, spent = self.move_total_mps, self.movement_mode, self.move_spent_mps
        definition = self.load_unit_definitions_lookup().get(unit["type_id"])
        classification = classify_ground_unit_movement(definition, active_face=self.effective_unit_face(unit))
        reason = self.move_unavailable_reason() if self.moving_unit_id is None else ""
        blocked, unknown = {}, {}
        routes = {} if reason else self.calculate_movement_routes(unit, blocked, unknown)
        max_steps = max((len(route["path"]) - 1 for route in routes.values()), default=0)
        lines = [
            "TSWW movement range details",
            f"Counter: {unit['name']} | type_id: {unit['type_id']}",
            f"Hex: {self.hex_reference(unit['hex_key'])} | key: {unit['hex_key']}",
            f"Phase: {current_substep(self.turn_state)['title']} | phasing side: {phasing_side(self.turn_state)}",
            f"Mode: {mode} | face: {unit.get('active_face', 'unassigned')}",
            f"Unit classification: {classification['explanation']}",
            f"Allowance: {format_fraction(allowance)} MP | spent: {format_fraction(spent)} MP | remaining: {format_fraction(max(Fraction(0), allowance - spent))} MP",
            f"Range: {max(0, len(routes) - 1)} destination hexes; longest affordable route: {max_steps} steps",
            f"Overlay: {sum(bool(r.get('minimum_move')) for r in routes.values())} one-hex minimum moves; "
            f"{len(unknown)} yellow (missing information); {len(blocked)} red (prohibited)",
            f"Weather at origin: {hex_weather_status(self.map_definitions.get(unit['hex_key'], {}), self.turn_state['weather_state'])['explanation']}",
        ]
        if reason:
            lines.append(f"Movement unavailable: {reason}")
        lines.append("Direct neighbors (a costly first hex may be allowed by the minimum-move exception):")
        context = {"definitions": self.load_unit_definitions_lookup(), "ezoi": {}, "mode": mode}
        for neighbor, side in self.movement_neighbors(unit["hex_key"], {}):
            cost, estimated, error = self.movement_edge_cost(unit, unit["hex_key"], neighbor, side, context)
            properties = self.map_definitions.get(neighbor, {})
            result = error or f"{format_fraction(cost)} MP" + (" (estimated)" if estimated else "")
            lines.append(f"  {neighbor}: {result}; terrain={properties.get('terrain')}; climate={properties.get('weather_zone', 'blank')}")
        return "\n".join(lines)

    def refresh_movement_range(self, *_):
        unit = self.units.get(self.selected_unit_id)
        mapping = (self.terrain_brush_enabled or self.weather_brush_enabled or self.weather_fill_enabled
                   or self.transport_draw_mode or self.edge_pick_mode or self.border_tool)
        if not unit or not self.board_records or mapping or (self.moving_unit_id is None and self.move_unavailable_reason()):
            self.clear_movement_range()
            return
        self.load_unit_definitions_lookup()
        signature = (
            repr(unit), self.moving_unit_id, self.movement_mode, self.move_total_mps, self.move_spent_mps,
            len(self.move_path), repr(self.turn_state), repr(self.player_setup),
            tuple((uid, repr(value)) for uid, value in self.units.items()),
            id(self.map_definitions), len(self.map_definitions), id(self.transport_segments), len(self.transport_segments),
            self.unit_definitions_cache[0] if self.unit_definitions_cache else None,
        )
        if signature == self.movement_range_signature:
            return
        self.clear_movement_range()
        self.movement_routes = self.calculate_movement_routes(
            unit, self.movement_blocked_reasons, self.movement_unknown_reasons)
        paths = {status: QPainterPath() for status in ("reachable", "estimated", "minimum", "blocked", "unknown")}
        tiles = [(key, "estimated" if route["estimated"] else "reachable")
                 for key, route in self.movement_routes.items()]
        tiles = [(key, "minimum" if self.movement_routes[key].get("minimum_move") else status)
                 for key, status in tiles]
        tiles.extend((key, "blocked") for key in self.movement_blocked_reasons)
        tiles.extend((key, "unknown") for key in self.movement_unknown_reasons)
        for key, status in tiles:
            if key == unit["hex_key"]:
                continue
            paths[status].addPath(self.inset_hex_path(key, .90))
        for status, path in paths.items():
            if path.isEmpty():
                continue
            color = QColor(210, 70, 70, 73) if status == "blocked" else QColor(63, 177, 109, 72)
            outline = QColor(163, 55, 55, 205) if status == "blocked" else QColor(40, 139, 82, 205)
            if status == "unknown":
                color, outline = QColor(245, 206, 69, 69), QColor(159, 120, 21, 225)
            pen = QPen(outline, 1)
            if status in ("estimated", "unknown"):
                pen.setStyle(Qt.PenStyle.DashLine)
            if status == "minimum":
                pen.setStyle(Qt.PenStyle.DotLine)
            pen.setCosmetic(True)  # Keep individual hex borders visible when zoomed out.
            item = self.map_scene.addPath(path, pen, QBrush(color))
            item.setZValue(95)
            item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            item.setData(1, status)
            self.movement_range_items.append(item)
        self.movement_range_signature = signature

    def move_counter_to(self, destination):
        """Move along a complete affordable route, leaving Done/Cancel available."""
        uid = self.moving_unit_id
        if uid not in self.units:
            return False
        self.clear_move_preview()
        destination = self.canonical_hex_key(destination)
        unit = self.units[uid]
        origin = unit["hex_key"]
        if destination == origin:
            self.report_move_feedback("This is the current hex. Click a highlighted destination.", rejected=True)
            return False
        blocked, unknown = {}, {}
        routes = self.calculate_movement_routes(unit, blocked, unknown)
        route = routes.get(destination)
        if route is None:
            if destination in blocked:
                self.report_move_feedback(blocked[destination], rejected=True)
                return False
            if destination in unknown:
                self.report_move_feedback(unknown[destination], rejected=True)
                return False
            # For an adjacent rejection retain its specific terrain/weather reason.
            if any(key == destination for key, _ in self.movement_neighbors(origin, {})):
                return self.step_counter_move(destination)
            self.report_move_feedback("No affordable route to this hex. Choose a highlighted destination or change movement mode.",
                                      rejected=True)
            return False
        # Validate the complete route before changing any instance state.
        for key in route["path"][1:]:
            if key not in self.hexes:
                self.hexes[key] = self.movement_hex_record(key)
        self.move_path_items.append(self.add_move_trace(route["path"]))
        self.move_path.extend(route["path"][1:])
        self.move_steps.extend(route["steps"])
        self.move_spent_mps += route["cost"]
        unit["hex_key"] = destination
        self.layout_stack(origin)
        self.layout_stack(destination)
        self.selected_hex_key = destination
        self.select_unit(uid)
        remaining = max(Fraction(0), self.move_total_mps - self.move_spent_mps)
        estimate = " Estimated costs on unverified data; check manually." if route["estimated"] else ""
        if route.get("minimum_move"):
            if self.movement_mode == "Pursuit" and self.pursuit_allowance_for_unit(unit)["value"].get("one_hex_only"):
                estimate += " The counter used its one permitted Pursuit hex (R16a 7.C.2.b)."
            elif self.ground_supply_status(unit) == "U2":
                estimate += " The counter used its one permitted Ground Movement hex at U2 (R16a 15.I.1.b.ii)."
            else:
                estimate += (f" One-hex minimum move: terrain costs {format_fraction(route['terrain_cost'])} MP; "
                             "all remaining MPs spent (R16a 7.C.2.a).")
        self.report_move_feedback(
            f"Moved {len(route['path']) - 1} hex(es), spent {format_fraction(route['cost'])} MP; "
            f"{format_fraction(remaining)} MP remaining. Done Move (F8) confirms; Escape cancels.{estimate}")
        return True

    def report_move_feedback(self, message, *, rejected=False):
        """Keep movement feedback visible in Hex Stack as well as the status bar."""
        self.move_feedback = message
        self.move_feedback_rejected = rejected
        self.window().statusBar().showMessage(message)
        self.stack_changed.emit()

    def movement_hex_record(self, key):
        board, region, column, row = key
        _, x, y = self.hex_key_geometry(key)
        region_def = next(r for r in barbarossa_grids[board]["regions"] if r["name"] == region)
        number = printed_hex_number(region_def, column, row)
        return {"board_id": board, "region": region, "column": column, "row": row,
                "printed_number": number, "game_reference": f"{region}:{number}",
                "center": (x, y), "terrain": None, "units": []}

    def mapped_hex_reference(self, key):
        if key in self.hexes:
            return self.hex_reference(key)
        return self.movement_hex_record(key)["game_reference"]

    def movement_edge_cost(self, unit, curr, destination, step_side, context):
        """Evaluate an edge without changing position, history or UI."""
        if reason := opening_movement_restriction(unit, self.turn_state):
            return None, False, reason
        defs = context["definitions"]
        udef = defs.get(unit["type_id"])
        if "unit_side" not in context:
            context["unit_side"] = self.campaign_unit_side(udef)
        u_side = context["unit_side"]
        if "enemy_ground_hexes" not in context:
            context["enemy_ground_hexes"] = self.enemy_ground_hexes(u_side, defs)
        if destination in context["enemy_ground_hexes"]:
            # R16a 7.C.2.c, printed p38 / PDF p40. Overruns and assaults
            # use separate procedures from the normal movement tools.
            return None, False, "Cannot enter hex: An enemy ground force occupies it (R16a 7.C.2.c)."
        if context["mode"] == "Reaction":
            if "reaction_distances" not in context:
                context["reaction_distances"] = self.reaction_distances(unit, defs)
            distances = context["reaction_distances"]
            if distances.get(destination, 8) >= distances.get(curr, 8):
                return None, False, "Cannot enter hex: Reaction must move toward a qualifying attack hex (R16a 7.C.2.h)."
        if context["mode"] == "Administrative":
            owners = [self.hexes.get(key, {}).get("owner_side") for key in (curr, destination)]
            if u_side in ("axis", "allied") and any(owner is not None and owner != u_side for owner in owners):
                return None, False, "Cannot enter hex: Administrative Movement requires friendly-owned hexes (R16a 7.D.2.c.i)."
            if u_side not in ("axis", "allied") or None in owners:
                return None, False, "Cannot calculate movement cost: Administrative Movement needs known friendly ownership (R16a 7.D.2.c.i)."
            # R16a 7.D.2.c.i, printed p39 / PDF p41. Even a force with no ZOI
            # blocks Administrative Movement in its neighboring hexes.
            proximity = [self.administrative_enemy_proximity(key, u_side, context) for key in (curr, destination)]
            if "enemy" in proximity:
                return None, False, "Cannot enter hex: Administrative Movement cannot start, end, or pass adjacent to enemy forces (R16a 7.D.2.c.i)."
            if "unknown" in proximity:
                return None, False, "Cannot calculate movement cost: Verify nearby counters and their allegiance for Administrative Movement (R16a 7.D.2.c.i)."
        if udef:
            u_res = classify_ground_unit_movement(udef, active_face=self.effective_unit_face(unit))
            u_info = u_res["value"] if u_res["status"] == "allowed" else {
                "tec_class": "Others", "is_motorised": False, "is_cavalry": False,
                "is_special_forces": False, "is_ski_unit": False, "is_mountain_unit": False,
                "is_light_infantry": False,
            }
        else:
            u_info = {
                "tec_class": "Others", "is_motorised": False, "is_cavalry": False,
                "is_special_forces": False, "is_ski_unit": False, "is_mountain_unit": False,
                "is_light_infantry": False,
            }

        dest_props = self.map_definitions.get(destination, {})
        weather_cache = context.setdefault("weather", {})
        zone = dest_props.get("weather_zone", "")
        entry = evaluate_unit_climate_entry(u_info, dest_props)
        if entry["status"] == "prohibited":
            return None, False, f"Cannot enter hex: {entry['explanation']}"
        curr_props = self.map_definitions.get(curr, {})
        hs = context.get("overrun_crossing", curr_props.get("hexsides", {}).get(str(step_side), {}))

        # Transport along edge
        conns = [s["type"] for s in self.transport_segments.values()
                 if (s["source_key"] == curr and s["target_key"] == destination)
                 or (s["target_key"] == curr and s["source_key"] == destination)]
        conns = context.get("overrun_links", conns)
        if RAIL_CAPACITY.keys() & set(conns) and hs.get("waterway") not in (None, "None", "Absent"):
            if "rail_bridge_rulings" not in context:
                context["rail_bridge_rulings"] = RailNetwork(self).state.bridges
            rulings = context["rail_bridge_rulings"]
            conns = [kind for kind in conns if kind not in RAIL_CAPACITY
                     or rulings.get(rail_segment(curr, destination, kind), {}).get("bridge") not in
                     ("destroyed", "soviet_major", "special")]
        if context["mode"] == "Road Pursuit":
            if any(props.get("transport_review_status") != "Verified" for props in (curr_props, dest_props)):
                return None, False, "Cannot calculate movement cost: Road Pursuit needs verified transport on both sides."
            bicycle = (u_info.get("is_semi_motorised") is False
                       and u_res["inputs"].get("unit_type") == "Bicycle Infantry")
            eligible = {"Tarmac Road", "Metalled Road", "Gravel Road"}
            if not bicycle:
                eligible.add("Track")
            if not eligible.intersection(conns):
                return None, False, "Cannot enter hex: Road Pursuit requires an eligible road or track connection (R16a 5.A.3.b, 7.G.5)."
            if bicycle:
                if zone not in weather_cache:
                    weather_cache[zone] = hex_weather_status(dest_props, self.turn_state["weather_state"])
                conditions = weather_cache[zone].get("value") or {}
                if conditions.get("weather") is None:
                    return None, False, "Cannot calculate movement cost: Bicycle Road Pursuit needs confirmed weather."
                if conditions["weather"] != "G":
                    return None, False, "Cannot enter hex: Bicycle Road Pursuit requires Good weather (R16a 7.G.5)."

        if hs.get("high_mountain") == "Present":
            return None, False, "Cannot enter hex: High Mountain hexsides are prohibited to ground units (C16 p8)."
        # Unreviewed terrain stays unknown for calculated range. Never replace
        # missing movement information with an invented 1-MP cost.
        if dest_props.get("terrain"):
            if zone not in weather_cache:
                weather_cache[zone] = hex_weather_status(dest_props, self.turn_state["weather_state"])
            cost_res = evaluate_ground_step_cost(
                u_info,
                dest_props,
                self.turn_state["weather_state"],
                hexside_properties=hs,
                crossed_transports=conns,
                weather_result=weather_cache[zone],
            )
            if cost_res["status"] == "prohibited":
                return None, False, f"Cannot enter hex: {cost_res['explanation']}"
            if cost_res["status"] == "insufficient_information":
                return None, False, f"Cannot calculate movement cost: {cost_res['explanation']}"
            step_mp = to_fraction(cost_res["value"]["total_mp"])
            if context.get("overrun_road"):
                step_mp *= 2
        else:
            return None, False, "Cannot calculate movement cost: destination terrain is unknown."

        # ZOI evaluation
        def ezoi(key):
            units = context.get("zoi_units", self.units)
            if len(units) <= 1:
                return "None"
            if context.get("retreat_check"):
                if key not in context["ezoi"]:
                    context["ezoi"][key] = self.get_hex_ezoi_level(key, u_side, units=units)
                return context["ezoi"][key]
            if "zoi_evidence" not in context:
                occupants = {}
                for resident in units.values():
                    occupants.setdefault(resident["hex_key"], []).append(resident)
                context["zoi_evidence"] = defs, occupants
            if key not in context["ezoi"]:
                context["ezoi"][key] = self.get_hex_ezoi_level(key, u_side, supply_evidence=context["zoi_evidence"])
            return context["ezoi"][key]
        ignore_zoi = context["mode"] == "Administrative" or context.get("ignore_zoi_cost")
        curr_ezoi, dest_ezoi = ("None", "None") if ignore_zoi else (ezoi(curr), ezoi(destination))
        if "Unknown" in (curr_ezoi, dest_ezoi):
            return None, False, "Cannot calculate movement cost: enemy influence needs verified counters, supply, and crossings."
        if context["mode"] == "Operational" and dest_ezoi != "None" and not context.get("overrun_entry"):
            # R16a 7.D.2.b.i, printed p39 / PDF p41. The exception opens
            # the destination to entry; normal EZOI MP charges still apply.
            support = self.operational_entry_status(unit, destination, u_side, context)
            if support == "blocked":
                return None, False, "Cannot enter hex: Operational Movement into an enemy ZOI needs a friendly non-support unit of at least 1 SP (R16a 7.D.2.b.i)."
            if support == "unknown":
                return None, False, "Cannot calculate movement cost: Verify the friendly occupant's eligibility for Operational Movement into this enemy ZOI (R16a 7.D.2.b.i)."

        zoi_action = "ezoi_to_ezoi" if (curr_ezoi != "None" and dest_ezoi != "None") else ("leave_ezoi" if curr_ezoi != "None" else None)
        zoi_mp = Fraction(0)
        if zoi_action:
            zoi_level = "Full" if "Full" in (curr_ezoi, dest_ezoi) else "Reduced"
            zoi_res = evaluate_zoi_movement_cost(zoi_action, zoi_level, is_special_forces=u_info["is_special_forces"])
            zoi_mp = to_fraction(zoi_res["value"])

        estimated = not udef or udef.get("review_status") != "Verified" or dest_props.get("review_status") != "Verified"
        return step_mp + zoi_mp, estimated, ""

    def operational_entry_status(self, moving_unit, destination, side, context):
        cache = context.setdefault("operational_entry", {})
        if destination in cache:
            return cache[destination]
        result = "blocked"
        for uid in stack_ids(self.units, destination):
            if uid == moving_unit["unit_id"]:
                continue
            unit = self.units[uid]
            definition = context["definitions"].get(unit["type_id"], {})
            if definition.get("counter_category") not in (None, "", "Ground unit"):
                continue
            allegiance = self.campaign_unit_side(definition)
            if allegiance and allegiance != side:
                continue
            if allegiance is None or definition.get("review_status") != "Verified":
                result = "unknown"
                continue
            face = self.effective_unit_face(unit)
            stacking = unit_stacking_points(definition, active_face=face)
            if stacking["status"] != "allowed":
                result = "unknown"
                continue
            points = stacking["value"]
            if to_fraction(points["sp"] if isinstance(points, dict) else points) < 1:
                continue
            movement = classify_ground_unit_movement(definition, active_face=face)
            if movement["status"] != "allowed" or "is_support_unit" not in movement["value"]:
                result = "unknown"
            elif not movement["value"]["is_support_unit"]:
                result = "allowed"
                break
        cache[destination] = result
        return result

    def reaction_start_proximity(self, origin, side, definitions):
        # R16a 7.C.2.h.ii, printed p38 / PDF p40. Count hexes through
        # the campaign grid, independent of movement cost or passability.
        nearby = self.hex_distances({origin}, 2)
        if nearby.keys() & self.enemy_ground_hexes(side, definitions):
            return "enemy"
        for resident in self.units.values():
            if resident["hex_key"] not in nearby:
                continue
            definition = definitions.get(resident["type_id"], {})
            ally = self.campaign_unit_side(definition)
            if (ally not in (side, "neutral") and definition.get("counter_category") in (None, "", "Ground unit")
                    and (ally is None or definition.get("review_status") != "Verified")):
                return "unknown"
        return "clear"

    def hex_distances(self, origins, limit):
        """Count campaign hexes across board joins without terrain costs."""
        cache = {}
        frontier = set(origins)
        distances = dict.fromkeys(frontier, 0)
        for distance in range(1, limit + 1):
            if not frontier:
                break
            frontier = {key for source in frontier for key, _ in self.movement_neighbors(source, cache)} - distances.keys()
            distances.update(dict.fromkeys(frontier, distance))
        return distances

    def reaction_targets(self, unit, definitions):
        # Only resolved attacks from this Player Turn can qualify. Ignore units
        # that entered an already cleared hex during this Reaction window.
        resolved = set(self.turn_state["resolved_attack_ids"])
        targets = {self.canonical_hex_key(attack["target_hex"]) for attack in self.turn_state["declared_attacks"]
                   if attack["attack_id"] in resolved}
        targets.update(self.canonical_hex_key(key) for key in self.turn_state.get("cleared_overruns", ()))
        if not targets:
            return {}
        phasing = phasing_side(self.turn_state)
        for resident in self.units.values():
            key = resident["hex_key"]
            if key not in targets or self.moving_unit_id == resident["unit_id"]:
                continue
            if self.committed_movement(resident):
                continue
            definition = definitions.get(resident["type_id"], {})
            if (definition.get("counter_category") in (None, "", "Ground unit")
                    and (definition.get("review_status") != "Verified" or self.campaign_unit_side(definition) != phasing)):
                targets.discard(key)
        from_start = self.hex_distances({self.reaction_origin(unit)}, 7)
        return {key: from_start[key] for key in sorted(targets) if 3 <= from_start.get(key, 8) <= 7}

    def reaction_distances(self, unit, definitions):
        eligible = self.reaction_targets(unit, definitions)
        selected = self.reaction_target_draft if self.moving_unit_id == unit["unit_id"] else None
        selected = selected or self.confirmed_reaction_target(unit)
        if selected is not None:
            return self.hex_distances({selected}, 7) if selected in eligible else {}
        return self.hex_distances(eligible, 7)

    def administrative_enemy_proximity(self, key, side, context):
        cache = context.setdefault("administrative_proximity", {})
        if key in cache:
            return cache[key]
        if "administrative_units" not in context:
            occupants = {}
            for unit in self.units.values():
                occupants.setdefault(unit["hex_key"], []).append(unit)
            context["administrative_units"] = occupants
        occupants = context["administrative_units"]
        cache[key] = ""
        if len(self.units) <= 1:
            return ""
        canonical = context.setdefault("administrative_neighbors", {})
        near = [key, *(adjacent for adjacent, _ in self.movement_neighbors(key, canonical))]
        for hex_key in near:
            for unit in occupants.get(hex_key, ()):
                definition = context["definitions"].get(unit["type_id"], {})
                if definition and definition.get("counter_category") not in (None, "", "Ground unit", "Air unit", "Naval unit"):
                    continue
                allegiance = self.campaign_unit_side(definition)
                if allegiance in (side, "neutral"):
                    continue
                if definition.get("review_status") != "Verified" or allegiance is None:
                    cache[key] = "unknown"
                    continue
                face = (definition.get("ground") or {}).get(self.effective_unit_face(unit)) or {}
                unit_type = face.get("unit_type_override") or definition.get("unit_type") or ""
                if unit_type.casefold() not in ("partisan", "partisans"):
                    cache[key] = "enemy"
                    return "enemy"
        return cache[key]

    def step_counter_move(self, destination):
        """Step moving counter into an adjacent hex, deducting exact MP cost."""
        uid = self.moving_unit_id
        if uid not in self.units:
            return False

        destination = self.canonical_hex_key(destination)
        unit = self.units[uid]
        curr = unit["hex_key"]
        if destination == curr:
            self.report_move_feedback("This is the current hex. Click a neighboring hex to step.", rejected=True)
            return False

        # Adjacency check
        grid, cx, cy = self.hex_key_geometry(curr)
        verts = hex_vertices(grid, cx, cy)
        d_grid, dx, dy = self.hex_key_geometry(destination)
        step_side, _, _ = nearest_hexside(grid, cx, cy, dx, dy)
        v1, v2 = verts[step_side], verts[(step_side + 1) % 6]
        expected_nx, expected_ny = v1[0] + v2[0] - cx, v1[1] + v2[1] - cy
        tol = min(grid["dx"], grid["dy"]) * 0.15
        if ((dx - expected_nx) ** 2 + (dy - expected_ny) ** 2) ** 0.5 > tol:
            self.report_move_feedback("Must move to an immediately adjacent hex (step by step).", rejected=True)
            return False

        context = {"definitions": self.load_unit_definitions_lookup(), "ezoi": {}, "mode": self.movement_mode}
        total_step_cost, estimated, reason = self.movement_edge_cost(unit, curr, destination, step_side, context)
        if reason:
            self.report_move_feedback(reason, rejected=True)
            return False
        rem_mps = self.move_total_mps - self.move_spent_mps

        # R16a 7.C.2.a Minimum Movement: can always move 1 hex into permitted terrain if it lacks MPs
        if rem_mps < total_step_cost and not self.allows_minimum_move(unit):
            self.report_move_feedback(
                f"Insufficient MPs: step costs {format_fraction(total_step_cost)} MP, but only {format_fraction(rem_mps)} MP remain.",
                rejected=True,
            )
            return False
        terrain_cost = total_step_cost
        if rem_mps < total_step_cost:
            total_step_cost = max(Fraction(0), rem_mps)

        # Apply step
        self.move_spent_mps += total_step_cost
        unit["hex_key"] = destination
        self.layout_stack(curr)
        self.layout_stack(destination)
        self.move_path.append(destination)
        self.move_steps.append({"spent": str(total_step_cost), "terrain_cost": str(terrain_cost),
                                "estimated": estimated})

        # Draw path trail
        self.move_path_items.append(self.add_move_trace([curr, destination]))

        self.selected_hex_key = destination
        self.select_unit(uid)
        self.stack_changed.emit()

        rem_now = max(Fraction(0), self.move_total_mps - self.move_spent_mps)
        cost_note = " Estimated from reviewed terrain and recorded hexside features." if estimated else ""
        self.report_move_feedback(
            f"Stepped to {self.hex_reference(destination)} (-{format_fraction(total_step_cost)} MP). "
            f"Remaining: {format_fraction(rem_now)} / {format_fraction(self.move_total_mps)} MP.{cost_note} "
            "Click a highlighted destination to continue, or click Done Move (F8) to finish."
        )
        return True
