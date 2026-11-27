import json 
from copy import deepcopy
from collections import deque
from dataclasses import dataclass
from fractions import Fraction
from math import ceil, floor
from pathlib import Path
from uuid import uuid4

from rules.movement_range import reachable_routes
from rules.movement import evaluate_unit_climate_entry, resolve_terrain_tec_key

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
from maps.mapping_fields import invalidate_terrain_component, terrain_component_verified, validate_extra_fields
from maps.map_layers import (
    BORDER_COLOR, OWNERSHIP_COLORS, TERRAIN_COLORS, TERRAIN_UNREVIEWED, TRANSPORT_COLORS,
    TRANSPORT_UNREVIEWED, WEATHER_COLORS, WEATHER_UNMAPPED, MapLegend, TransportStroke,
    transport_pen,
)
from counters.counter_state import restore_units, stack_ids
from counters.counter_faces import face_pixmap, flipped_instance, identified_face
from game.action_history import (
    COMBAT_TURN_ACTIONS, EVENT_ACTIONS, append_action, append_event, counter_changes, empty_history,
    ownership_changes, restore_history,
)
from game.combat_retreat import CombatRetreatPlan
from rules.combat_odds import (
    ground_combat_losses, printed_ground_strength, supply_adjusted_ground_strength, validate_combat_loss_selection,
)
from rules.combat_modifiers import (
    GroundCombatFactors, CITY_ATTACK_FACTORS, TERRAIN_DRMS, hexside_combat_factors, terrain_combat_factor,
)
from rules.turn_sequence import (
    GROUND_SUPPLY_STATES, apply_initiative_check, declare_ground_attack, initiative_rule,
    pending_ground_attacks, record_ground_combat_complete,
)
from rules.hex_control import REGULAR_COMBAT_TYPES, SIDES, occupation_status
from rules.supply import (
    LOC_LINK_STAGE, SUPPLY_FINDINGS, ContinentalSupplyTrace, assess_supply_marker, collapse_modifiers,
    continental_hq_limit, continental_loc, ground_supply_effects, loc_path, msr_step_cost, pending_collapse, supply_marker_status,
    trace_direct_msr, trace_overland_los,
)
from rules.logistics import logistics_delta, supply_balances
from rules.terminal_supply import RAIL_CAPACITY, RMY_CITIES, TerminalVerification, rmy_exit_count, terminal_rail_path
from rules.scenario_setup import preview_national_region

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

    def __init__(self, parent = None):
        super().__init__(parent)

        self.map_scene = QGraphicsScene(self)
        self.setScene(self.map_scene)

        self.map_item = None
        self.map_path = None
        self.original_size = None
        self.board_records = {}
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
        self.action_history = empty_history()
        self.player_setup = default_setup(initial_roster())
        self.dice_service = DiceService()
        self.counter_project_dir = Path(__file__).resolve().parents[1]
        self.hex_selected.connect(self.refresh_counter_selection)
        self.selected_hex_key = None 
        self.map_definitions = {}
        self.excluded_map_definitions = {}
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

    def place_counter(self, counter):
        if self.moving_unit_id is not None:
            raise ValueError("Finish or cancel the move before placing another counter.")
        if (
            not self.board_records
            or self.selected_hex_key is None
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
    
        key = self.canonical_hex_key(self.selected_hex_key)

        project_dir = Path(__file__).resolve().parents[1]
        image_path = project_dir / counter["image_path"]

        pixmap = QPixmap(str(image_path))

        if pixmap.isNull():
            raise ValueError(
                f"Cannot load counter image:\n{image_path}"
            )

        grid, center_x, center_y = self.hex_key_geometry(key)

        unit_id = uuid4().hex

        #Store ordinary data separately from the graphics item.
        self.units[unit_id] = {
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

        self.render_counter(unit_id, pixmap)
        self.layout_stack(key)
        self.select_unit(unit_id)
        self.record_counter_action("place", None, self.units[unit_id],
                                   f"Placed {counter['name']} at {self.hex_reference(key)}")
        self.window().statusBar().showMessage(
            f"Placed {counter['name']} on "
            f"{self.hexes[self.selected_hex_key]['game_reference']}"
        )
        return unit_id

    def render_counter(self, unit_id, pixmap):
        unit = self.units[unit_id]
        grid, center_x, center_y = self.hex_key_geometry(unit["hex_key"])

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

    def layout_stack(self, key):
        ids = stack_ids(self.units, key)
        _, x, y = self.hex_key_geometry(key)
        for index, uid in enumerate(ids):
            # A small fan exposes the stack without spreading across the hex.
            offset = min(index, 5) * 6
            self.unit_items[uid].setPos(x + offset, y - offset)
            self.unit_items[uid].setZValue(200 + index * 0.001)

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
        if unit_id is not None and unit_id not in self.units:
            return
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
        item.setScale(80 / pixmap.width())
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
        udef = defs.get(unit["type_id"])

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
                if not self.committed_movement(unit) and self.reaction_starts_near_enemy(unit["hex_key"], reacting_side, defs):
                    return "Reaction must start at least three hexes from enemy ground units (R16a 7.C.2.h.ii)."
                if not self.reaction_distances(unit, defs):
                    return "Reaction needs a resolved attack that cleared its defending hex, 3–7 hexes from the start (R16a 7.C.2.h.ii)."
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

    def _ground_supply_assessment(self, unit, status):
        updated = unit.copy()
        updated["ground_supply"] = {**unit.get("ground_supply", {}),
                                    "player_turn": self.movement_window()[:2], "status": status}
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
        props = self.map_definitions.get(key, {})
        settlement = (props.get("settlement") or {}).get("type")
        city = ("none" if props.get("review_status") == "Verified"
                and settlement in ("None", "Small City", "Large Town", "Town", "Point of Interest") else None)
        weather = self.evaluate_hex_weather(key).get("value") or {}
        temperature = weather.get("temperature")
        freezing = temperature == "F" if temperature in ("F", "C", "W", "H") else None
        return (*details, city, freezing)

    def roll_ground_collapse(self, uid, *, city, freezing, manual_faces=None):
        status, prior, _, _ = self.ground_collapse_context(uid)
        threshold, modifiers = collapse_modifiers(status, prior, city, freezing)
        before = self.units[uid]
        definition = self.load_unit_definitions_lookup()[before["type_id"]]
        assignment = before.get("face_assignment") or definition
        face = identified_face(before, assignment, self.counter_project_dir)
        other = "back" if face == "front" else "front"
        faces = definition.get("faces", {})
        other_reduced = faces.get(other, {}).get("status") == "Reduced"
        if other_reduced and faces.get(face, {}).get("status") not in ("Full strength", "Reduced"):
            raise ValueError("Verify the active face before applying collapse.")
        can_reduce = other_reduced and faces.get(face, {}).get("status") == "Full strength"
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
        note = f"{before['name']} {outcome} on {status} collapse ({roll['value']} adjusted to {adjusted}, threshold {threshold})"
        append_event(self.action_history, "supply_collapse", payload, note)
        self.apply_combat_counter_snapshots(changes, "after", {uid: pixmap})
        self.history_changed.emit()
        return note

    def trace_ground_supply_side(self, side, source, *, national_source=False):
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
                by_hex[key] = self.trace_counter_supply(uid, source, national_source=national_source)
            traces[uid] = by_hex[key]
        return traces

    def confirm_traced_general_supply(self, traces):
        if (not self.board_records or self.history_blocked()
                or current_substep(self.turn_state)["substep_id"] != "initial_supply_and_events"):
            raise ValueError("Confirm the supply traces in the Initial Phase.")
        changes = []
        for uid, trace in traces.items():
            before = self.units.get(uid)
            if before is None or not trace.found or self.ground_supply_status(before) == "Offensive":
                continue
            after = self._ground_supply_assessment(before, "General")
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

        self.moving_unit_id = uid
        self.move_feedback = ""
        self.move_origin_hex = unit["hex_key"]
        self.move_path = [unit["hex_key"]]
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

    def cancel_counter_move(self, *_):
        if self.moving_unit_id is None:
            return
        uid = self.moving_unit_id
        unit = self.units[uid]
        origin = self.move_origin_hex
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
        self.record_counter_action("move", before, unit, desc, ownership=changes)
        self.move_origin_hex = None
        self.move_path = []
        self.stack_changed.emit()
        self.window().statusBar().showMessage(f"Finished move: {desc}.")
        return True

    def hex_reference(self, key):
        return self.hexes.get(key, {}).get("game_reference", str(key))

    def record_counter_action(self, kind, before, after, description, *, ownership=None):
        append_action(self.action_history, kind, before, after, description, ownership=ownership)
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

    def ground_attack_targets(self):
        unit = self.units.get(self.selected_unit_id)
        if (unit is None or self.history_blocked() or not self.board_records
                or current_substep(self.turn_state)["substep_id"] != "combat_declare_all_attacks"
                or any(unit["unit_id"] in attack["attacker_ids"] for attack in self.turn_state["declared_attacks"])):
            return []
        definitions = self.load_unit_definitions_lookup()
        definition = definitions.get(unit["type_id"], {})
        side = phasing_side(self.turn_state)
        if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit"
                or self.campaign_unit_side(definition) != side):
            return []
        enemies = self.enemy_ground_hexes(side, definitions)
        return sorted({key for key, _ in self.movement_neighbors(unit["hex_key"], {}) if key in enemies})

    def begin_ground_attack_selection(self):
        targets = self.ground_attack_targets()
        if not targets or self.attack_target_items:
            return False
        pen = QPen(QColor("#f0c984"), 2, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        for key in targets:
            item = self.map_scene.addPath(self.inset_hex_path(key, .94), pen, QBrush(QColor(240, 201, 132, 55)))
            item.setZValue(198)
            item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self.attack_target_items.append(item)
        self.setFocus()
        self.window().statusBar().showMessage("Click a highlighted defending counter or hex. Esc cancels.")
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
        if target is None or self.canonical_hex_key(target) not in self.ground_attack_targets():
            self.window().statusBar().showMessage("Choose a highlighted defending hex or press Esc to cancel.")
            return False
        self.cancel_ground_attack_selection()
        self.declare_selected_ground_attack(target)
        self.window().statusBar().showMessage(f"Attack declared against {self.mapped_hex_reference(self.canonical_hex_key(target))}.")
        return True

    def declare_selected_ground_attack(self, target):
        target = self.canonical_hex_key(target)
        if target not in self.ground_attack_targets():
            raise ValueError("Select an eligible phasing ground counter and an adjacent enemy ground hex.")
        before = self.turn_state
        after = declare_ground_attack(before, target, self.selected_unit_id, uuid4().hex)
        unit = self.units[self.selected_unit_id]
        self.commit_combat_turn_action("combat_declaration", before, after,
                                       f"{unit['name']} declared an attack on {self.hex_reference(target)}")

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

    def ground_combat_factors(self, attack, *, edges=None, assume_full_supply=False):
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
        freezing = weather_state.get("combat_drm")
        if freezing is not None:
            modifiers.append(("freezing", freezing))
        else:
            details.append("Temperature is unresolved. Check the freezing DRM manually.")
        if terrain in TERRAIN_DRMS and weather in ("G", "P", "S"):
            modifiers.append((terrain, TERRAIN_DRMS[terrain]))
        else:
            details.append("Check the target terrain and weather DRM manually.")

        settlement = props.get("settlement", {}).get("type")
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
        attack_adjustments_known = True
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
            attack_adjustments_known &= terrain_factor is not None and crossing is not None
            if supplied is None:
                details.append(f"{name}: printed attack {format_fraction(printed)}. Review supply."
                               if printed is not None else f"{name}: verify printed attack and supply.")
                has_unknown_attack = True
                continue
            subtotal = supplied * (terrain_factor if terrain_factor is not None else 1) * (crossing[0] if crossing else 1) * city_factor
            attack_values.append(subtotal)
            terrain_label = format_fraction(terrain_factor) if terrain_factor is not None else "review"
            crossing_label = format_fraction(crossing[0]) if crossing is not None else "review"
            details.append(f"{name}: {format_fraction(supplied)} after supply × {terrain_label} terrain × "
                           f"{crossing_label} hexside x {format_fraction(city_factor)} settlement = {format_fraction(subtotal)} so far.")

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
        details.append("Review CEV, national contingents, fortifications, special units and optional Going.")
        return GroundCombatFactors(
            attack_total, defence_total, tuple(modifiers), tuple(details),
            sum(printed_attack, Fraction(0)) if printed_attack and None not in printed_attack else None,
            sum(printed_defence, Fraction(0)) if printed_defence and None not in printed_defence else None,
            attack_adjustments_known,
        )

    def complete_manual_ground_combat(self, attack_id, outcome, *, advance_ids=()):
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
            append_event(self.action_history, "combat_advance", payload,
                         f"Manual result at {reference}: {outcome}, {len(advances)} advanced")
            self.turn_state = after
            self.apply_hex_ownership(owners, "after")
            self.apply_combat_counter_snapshots(advances, "after", pixmaps)
            self.turn_changed.emit()
            self.history_changed.emit()
            return
        self.commit_combat_turn_action("combat_completion", before, after,
                                       f"Manual combat result at {reference}: {outcome}")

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
                   "enemy_ground_hexes": self.enemy_ground_hexes(side, definitions) - {target}}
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

    def combat_casualty_options(self, unit_ids, definitions):
        options = []
        for uid in unit_ids:
            unit = self.units[uid]
            definition = definitions.get(unit["type_id"], {})
            assignment = unit.get("face_assignment") or definition
            face = identified_face(unit, assignment, self.counter_project_dir)
            name = unit["name"]
            points = self.combat_stacking_points(definition, face, name)
            if not points:
                continue
            other = "back" if face == "front" else "front"
            faces = definition.get("faces", {})
            reduced = None
            if (assignment.get("back_appearance") == "Printed image"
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
            if entry["kind"] != "combat_retreat" or entry["payload"].get("hold"):
                continue
            payload = entry["payload"]
            turn = payload["before_turn"]
            if [turn["game_turn"], turn["player_turn_index"]] != window:
                continue
            for change in payload["counter_changes"]:
                if change["after"] is not None and tuple(change["after"]["hex_key"]) == target:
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

    def apply_combat_retreat(self, plan, *, advance_ids=()):
        if (plan.view is not self or plan.pending or self.history_blocked()
                or plan.turn != self.turn_state or plan.original != self.units):
            raise ValueError("Finish all retreat choices with the current combat and counter state.")
        after_turn = record_ground_combat_complete(self.turn_state, plan.attack_id)
        if plan.hold and advance_ids:
            raise ValueError("HQ hold does not allow advancement.")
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
        if plan.hold:
            payload["hold"] = True
        if plan.losses is not None:
            payload["attacker_losses"] = plan.losses
            actual = sum(to_fraction(change["sp"]) for change in plan.losses["counter_changes"])
            description += f", attacker lost {format_fraction(actual)} SP"
        combined = counter_changes({"kind": "combat_retreat", "payload": payload})
        for change in combined:
            if change["after"] is not None and change["unit_id"] not in pixmaps:
                pixmaps[change["unit_id"]] = face_pixmap(change["after"], self.counter_project_dir)
        append_event(self.action_history, "combat_retreat", payload, description)
        self.hexes.update(new_hexes)
        self.turn_state = after_turn
        self.apply_hex_ownership(owners, "after")
        self.apply_combat_counter_snapshots(combined, "after", pixmaps)
        self.turn_changed.emit()
        self.history_changed.emit()

    def apply_combat_attacker_losses(self, attack_id, result, retreated_points, selections):
        """Apply AH or AQ casualties and complete the attack as one undoable action."""
        if result not in ("AH", "AQ"):
            raise ValueError("Choose AH or AQ to apply attacker losses.")
        target, after, losses, pixmaps = self.prepare_combat_attacker_losses(attack_id, result, retreated_points, selections)
        changes = losses["counter_changes"]
        actual = sum(to_fraction(change["sp"]) for change in changes)
        description = f"{result} at {self.hex_reference(target)}: attacker lost {format_fraction(actual)} SP"
        payload = {**losses, "attack_id": attack_id, "result": result,
                   "before_turn": self.turn_state, "after_turn": after}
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
            affected.add(change["before"]["hex_key"])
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

    def commit_combat_turn_action(self, kind, before, after, description):
        append_event(self.action_history, kind, {"before_turn": before, "after_turn": after}, description)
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
        self.unit_definitions_cache = (stamp, data["definitions"])
        return data["definitions"]

    def effective_unit_face(self, unit):
        face = unit.get("active_face", "front")
        return "back" if face == "back" else "front"

    def evaluate_unit_stacking(self, unit):
        definitions = self.load_unit_definitions_lookup()
        definition = definitions.get(unit["type_id"])
        return unit_stacking_points(definition, active_face=self.effective_unit_face(unit))

    def evaluate_selected_hex_stacking(self, key=None):
        target = self.canonical_hex_key(key or self.selected_hex_key)
        props = self.map_definitions.get(target)
        definitions = self.load_unit_definitions_lookup()
        ids = stack_ids(self.units, target)
        entries = [
            {
                "definition": definitions.get(self.units[uid]["type_id"]),
                "active_face": self.effective_unit_face(self.units[uid]),
            }
            for uid in ids
        ]
        return evaluate_hex_stacking(props, entries)

    def audit_campaign_stacking(self):
        occupied_keys = sorted({u["hex_key"] for u in self.units.values()})
        overstacked = []
        unknown = []
        for key in occupied_keys:
            res = self.evaluate_selected_hex_stacking(key)
            ref = self.hex_reference(key)
            if res["status"] == "prohibited":
                overstacked.append(ref)
            elif res["status"] == "insufficient_information":
                unknown.append(ref)
        return overstacked, unknown

    def roll_turn_weather(self, *, controller="human", manual_faces=None):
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

    def record_turn_initiative(self, *, required, manual_faces=None):
        if not self.board_records or self.history_blocked():
            raise ValueError("Finish movement or map editing before checking initiative.")
        before = self.turn_state
        if not initiative_rule(before) or not before["weather_determined"] or "initiative_check" in before:
            raise ValueError("An initiative check is available once at an applicable Game Turn start, after weather.")
        roll = None
        if required:
            roll = self.dice_service.roll("percentile", manual_faces=manual_faces, purpose=f"Initiative: {turn_label(before)}")
        after = apply_initiative_check(before, roll["value"] if roll else None)
        first = after["side_order"][0].title()
        note = f"Initiative rolled {roll['value']} — {first} moves first" if roll else f"Initiative roll not required — {first} moves first"
        append_event(self.action_history, "initiative_check", {"roll": roll, "before_turn": before, "after_turn": after}, note)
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

    def trace_counter_supply(self, unit_id, source, *, national_source=False, hq_nation=None, adjacent_only=False):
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
        if self.hexes.get(source, {}).get("owner_side") != side:
            return ContinentalSupplyTrace("The confirmed source hex must be friendly owned.")

        weather_cache, zoi_cache, canonical_cache = {}, {}, {}
        occupants = {}
        for resident in self.units.values():
            occupants.setdefault(resident["hex_key"], []).append(definitions.get(resident["type_id"], {}))
        corridor = {}
        for link in self.transport_segments.values():
            corridor.setdefault(frozenset((link["source_key"], link["target_key"])), []).append(link["type"])

        def admissible(key):
            owner = self.hexes.get(key, {}).get("owner_side")
            if owner is None:
                return "Some hex ownership is unknown."
            if owner != side:
                return "A hex is outside friendly ownership."
            for resident in occupants.get(key, []):
                if resident.get("review_status") != "Verified":
                    return "Some occupying counters are unverified."
                if resident.get("counter_category") == "Ground unit" and self.campaign_unit_side(resident) != side:
                    return "An opposing or unresolved ground counter occupies a hex."
            props = self.map_definitions.get(key, {})
            if not terrain_component_verified(props) or props.get("surface") not in ("Land", "Mixed land/water"):
                return "Verified land-bearing terrain is required."
            return ""

        reason = admissible(source) or admissible(target)
        if reason:
            return ContinentalSupplyTrace(f"Direct Continental MSR needs review. {reason}")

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

        def step(start, end, edge):
            reason = admissible(end)
            if reason:
                return None, reason
            props = self.map_definitions[end]
            conditions = conditions_at(end)
            if end not in zoi_cache:
                zoi_cache[end] = self.get_hex_ezoi_level(end, side) if end != target else "None"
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
            return msr_step_cost(
                props.get("terrain"), conditions.get("weather"), conditions.get("temperature"),
                hexside, links, passing_zoi=zoi_cache[end],
            )

        def neighbors(key):
            if adjacent_only and key != source:
                return ()
            return self.movement_neighbors(key, canonical_cache)
        endpoints, previous = {}, {}
        loc_notes = set()
        if national_source:
            if self.get_hex_ezoi_level(source, side) != "None":
                return ContinentalSupplyTrace(
                    "The marked national source is in a reported enemy ZOI. Confirm any negation manually."
                )

            def usable_links(start):
                for end, edge in neighbors(start):
                    kinds = corridor.get(frozenset((start, end)), ())
                    stages = {LOC_LINK_STAGE[kind] for kind in kinds if kind in LOC_LINK_STAGE}
                    if not stages:
                        if not kinds and not admissible(end):
                            missing_edges.add(tuple(sorted((start, end))))
                        continue
                    reason = admissible(end)
                    if reason:
                        loc_notes.add(reason)
                        continue
                    if any(self.map_definitions[key].get("transport_review_status") != "Verified" for key in (start, end)):
                        loc_notes.add("LOC transport review is incomplete.")
                        continue
                    hexside = self.map_definitions[start].get("hexsides", {}).get(str(edge), {})
                    if (hexside.get("waterway") not in ("None", "Absent")
                            or hexside.get("escarpment") != "Absent"
                            or hexside.get("high_mountain") != "Absent"):
                        loc_notes.add("An LOC crossing requires confirmation of hexside or bridge conditions.")
                        continue
                    if self.get_hex_ezoi_level(end, side) != "None":
                        loc_notes.add("A potential LOC link enters an enemy ZOI.")
                        continue
                    temperature = conditions_at(end).get("temperature")
                    for stage in sorted(stages):
                        if stage and temperature is None:
                            loc_notes.add("Limited LOC link needs known temperature.")
                            continue
                        yield end, stage, temperature == "F"

            endpoints, previous = continental_loc(source, usable_links)
        result = trace_direct_msr(source, target, neighbors, step, origins=endpoints or None, limit=limit)
        limit_label = format_fraction(limit)
        rule = "R16a 15.C.2–3 (printed p115 / PDF p117), 15.G.3 and C16 p14."
        if result["path"] is None:
            notes = [f"No direct Continental MSR found within {limit_label} points. Supply status remains unresolved."]
            if national_source:
                los_zoi = {}

                def los_crossing(start, end, edge):
                    if admissible(end):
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
                        los_zoi[end] = self.get_hex_ezoi_level(end, side)
                    return los_zoi[end] == "None"

                los = trace_overland_los(source, target, neighbors, los_crossing)
                if los is not None:
                    route = " → ".join(self.mapped_hex_reference(key) for key in los)
                    notes.extend([
                        f"Direct overland LOS found (R16a 15.A.30, printed p114 / PDF p116): {route}.",
                        "Confirm that no other supply route applies before recording Overextended.",
                    ])
                else:
                    notes.append("No LOS confirmed by the supported overland trace. Check other LOS routes and exceptions before recording Isolated.")
            notes.extend(sorted(loc_notes | set(result["unresolved"])))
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
            return ContinentalSupplyTrace("\n".join([*notes, rule]))
        route = " → ".join(self.mapped_hex_reference(key) for key in result["path"])
        off_road = any(frozenset((a, b)) not in corridor for a, b in zip(result["path"], result["path"][1:]))
        transport_note = "The route includes off-road steps where there are no saved links.\n" if off_road else ""
        loc = ""
        if endpoints:
            endpoint = endpoints[result["path"][0]]
            points = endpoint[2] + 2 * endpoint[3]
            traced = " → ".join(self.mapped_hex_reference(key) for key in loc_path(endpoint, previous))
            loc = f"Continental LOC ({points}/40 limited-link points): {traced}\n"
        return ContinentalSupplyTrace(
            f"{loc}Direct Continental MSR costs {format_fraction(result['cost'])} of {limit_label}.\n{route}\n{transport_note}"
            f"Confirm national territory, line condition and enemy ZOI before assigning General Supply.\n{rule}",
            found=True,
        )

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

    def verify_continental_terminal(self, nation, terminal_hex, national_source):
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
        gauge = "broad" if nation in ("soviet union", "finland") else "standard"
        rail = {}
        for segment in self.transport_segments.values():
            kind = segment.get("type")
            if kind in RAIL_CAPACITY:
                a, b = segment["source_key"], segment["target_key"]
                stage, track_gauge = RAIL_CAPACITY[kind]
                rail.setdefault(a, []).append((b, stage, track_gauge))
                rail.setdefault(b, []).append((a, stage, track_gauge))
        issues, geometry = set(), {}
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

        def edges(key):
            if key not in geometry:
                geometry[key] = dict(self.movement_neighbors(key, {}))
            return geometry[key]

        def usable_links(key):
            if not can_use(key):
                return
            for end, stage, track_gauge in rail.get(key, ()):
                if track_gauge != gauge:
                    issues.add("Some rail links use a different gauge. Check re-gauging or transfer rules.")
                    continue
                if end not in edges(key) or not can_use(end):
                    continue
                forward = self.map_definitions[key].get("hexsides", {}).get(str(edges(key)[end]), {})
                reverse = self.map_definitions[end].get("hexsides", {}).get(str(edges(end).get(key, -1)), {})
                fields = ("waterway", "escarpment", "high_mountain")
                if (any(info.get(field) not in (None, "Unknown", "None", "Absent")
                        for info in (forward, reverse) for field in fields)
                        or not any(all(info.get(field) in ("None", "Absent") for field in fields)
                                   for info in (forward, reverse))):
                    issues.add("Some rail crossings need bridge or hexside review.")
                    continue
                if stage and end not in temperatures:
                    conditions = self.evaluate_hex_weather(end).get("value") or {}
                    temperatures[end] = conditions.get("temperature")
                if stage and temperatures.get(end) is None:
                    issues.add("Some low-capacity rail hexes need confirmed weather.")
                    continue
                yield end, stage, temperatures.get(end) == "F"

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
        return TerminalVerification(terminal, path, f"OP face and rail-only LOC verified: {route}.\n{site}\n{rule}")

    def trace_continental_hq(self, nation, source, army_id, *, corps_ids=None, national_source=None,
                             require_terminal=False):
        targets = self.supply_logistics_targets(nation)
        terminal = next((uid for uid, role in targets.items()
                         if role == "Supply Terminal" and self.units[uid]["hex_key"] == source), None)
        if terminal is None or not targets.get(army_id, "").endswith("Army HQ"):
            raise ValueError("Choose a verified Supply Terminal and Army HQ of the same nation.")
        verification = None
        if require_terminal or national_source is not None:
            verification = self.verify_continental_terminal(nation, source, national_source)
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
                                terminal_confirmed=False, army_id=None, corps_id=None, national_source=None):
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
                nation, key, unit_id, corps_ids=(), national_source=national_source, require_terminal=True,
            )
            if not route.found:
                raise ValueError(route.report)
            payload.update(army_id=unit_id, terminal_id=terminal, national_source=list(national_source), route=route.report)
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

    def advance_turn_phase(self):
        if not self.board_records or self.history_blocked():
            raise ValueError("Load a campaign and finish movement/mapping before advancing the phase.")
        if current_substep(self.turn_state)["substep_id"] == "initial_supply_and_events":
            window = self.movement_window()[:2]
            unreviewed, pending = [], []
            for unit in self.units.values():
                if self.ground_supply_status(unit) not in ("U2", "U3"):
                    continue
                if unit.get("ground_supply", {}).get("player_turn") != window:
                    unreviewed.append(unit["name"])
                elif pending_collapse(unit, window):
                    pending.append(unit["name"])
            for names, task in ((unreviewed, "Reassess carried U2/U3 supply"), (pending, "Resolve pending collapse checks")):
                if names:
                    extra = f" and {len(names) - 3} more" if len(names) > 3 else ""
                    raise ValueError(f"{task} in Supply Review for {', '.join(names[:3])}{extra}.")
        before = deepcopy(self.turn_state)
        overstacked, _ = self.audit_campaign_stacking()
        legality = check_turn_advance_legality(
            before,
            overstacked_refs=overstacked,
            require_weather=True,
        )
        if legality["status"] == "prohibited":
            raise ValueError(legality["explanation"])
        after = advance_turn_state(before)
        self.turn_state = after
        sub = current_substep(after)
        append_event(
            self.action_history,
            "turn_advance",
            {"before_turn": before, "after_turn": after},
            f"Turn/Phase -> {turn_label(after)} | {phasing_side(after).title()} | {sub['phase']}: {sub['substep_id']}",
        )
        self.turn_changed.emit()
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
        if entry["kind"] in ("combat_losses", "combat_retreat", "combat_advance", "supply_collapse", "supply_batch", "supply_logistics"):
            expected, target = ("before", "after") if redo else ("after", "before")
            payload = entry["payload"]
            losses = counter_changes(entry)
            supply_action = entry["kind"] in ("supply_collapse", "supply_batch", "supply_logistics")
            wrong_turn = (self.movement_window()[:2] != payload["player_turn"]
                          if supply_action else self.turn_state != payload[f"{expected}_turn"])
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
            if not supply_action:
                self.turn_state = validate_turn_state(payload[f"{target}_turn"])
            self.apply_hex_ownership(changes, target_owner)
            self.action_history["cursor"] += 1 if redo else -1
            self.apply_combat_counter_snapshots(losses, target, pixmaps)
            self.turn_changed.emit()
            self.history_changed.emit()
            self.window().statusBar().showMessage(f"{'Redid' if redo else 'Undid'}: {entry['description']}")
            return True
        if entry["kind"] in EVENT_ACTIONS:
            if entry["kind"] in ("turn_advance", "weather_roll", "initiative_check", *COMBAT_TURN_ACTIONS):
                target_turn = entry["payload"]["after_turn" if redo else "before_turn"]
                self.turn_state = validate_turn_state(target_turn)
                self.turn_changed.emit()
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
        affected = {snapshot["hex_key"] for snapshot in (expected, target) if snapshot}
        self.select_unit(None)
        if uid in self.unit_items:
            self.map_scene.removeItem(self.unit_items.pop(uid))
        self.units.pop(uid, None)
        if target is not None:
            self.units[uid] = target
            self.render_counter(uid, pixmap)
        self.apply_hex_ownership(changes, target_owner)
        for key in affected:
            self.layout_stack(key)
        key = (target or expected)["hex_key"]
        self.selected_hex_key = key
        properties = self.map_definitions.get(key, {}).copy()
        properties["_grid_sideways"] = self.hex_key_geometry(key)[0]["sideways"]
        self.hex_selected.emit(self.hex_reference(key), properties)
        _, x, y = self.hex_key_geometry(key)
        if self.debug_marker is not None:
            self.debug_marker.setPos(x, y)
        self.select_unit(uid if target else None)
        self.action_history["cursor"] += 1 if redo else -1
        self.history_changed.emit()
        self.window().statusBar().showMessage(
            f"{'Redid' if redo else 'Undid'}: {entry['description']}"
        )
        return True
    
    def save_campaign(self, path):
        if not self.board_records:
            raise ValueError("Load the campaign before saving.")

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
        if selected_unit is not None and restored_units[selected_unit]["hex_key"] != selected_key:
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
            self.render_counter(uid, pixmap)
        for key in {unit["hex_key"] for unit in self.units.values()}:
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
            self.debug_marker.setPos(center_x, center_y)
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
         
        # Preserve mapping modes and drag-to-pan; only plain clicks pick counters.
        for item in self.map_scene.items(point):
            uid = item.data(0)
            if isinstance(uid, str) and uid in self.units:
                _, x, y = self.hex_key_geometry(self.units[uid]["hex_key"])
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
        temporary = path.with_name(path.name + ".tmp")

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

        try:
            temporary.write_text(
                json.dumps(data, indent = 2, ensure_ascii = False),
                encoding = "utf-8",
            )
            temporary.replace(path)
        finally:
            if temporary.exists():
                temporary.unlink()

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
        if self.moving_unit_id is not None and not event.buttons():
            self.preview_move_at(self.mapToScene(event.position().toPoint()))

    def leaveEvent(self, event):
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
            self.select_hex(event)
            
    def load_map_definitions(self, path):
        path = Path(path)

        if not path.is_file():
            return

        data = json.loads(path.read_text(encoding="utf-8"))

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

                if values.get("waterway") not in (
                    "Unknown", "None", "Major River",
                    "Minor River", "Wadi", "Canal",
                ):
                    raise ValueError("Invalid waterway type.")

                if values.get("navigation") not in(
                    "Unknown", "Not navigable", "Navigable",
                ):
                    raise ValueError("Invalid navigation value.")

                if values.get("border") not in(
                    "Unknown", "None", "Internal Border",
                    "International Border", "Future Border"
                ):
                    raise ValueError("Invalid border type.")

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

        temporary_path = self.transport_path.with_name(
            self.transport_path.name + ".tmp"
        )

        try: 
            temporary_path.write_text(
                json.dumps(data, indent = 2, ensure_ascii = False),
                encoding = "utf-8",
            )
            temporary_path.replace(self.transport_path)
        finally: 
            if temporary_path.exists():
                temporary_path.unlink()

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
        if not self.transport_path.is_file():
            return 

        data = json.loads(
            self.transport_path.read_text(encoding = "utf-8")
        )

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

                if self.debug_marker is not None:
                    self.debug_marker.setPos(campaign_x, campaign_y)
                if center:
                    self.centerOn(campaign_x, campaign_y)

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

    def get_hex_ezoi_level(self, key, moving_side, *, units=None):
        """Calculate highest EZOI level (Full, Reduced, None) exerted into key by enemy units."""
        target = self.canonical_hex_key(key)
        grid, cx, cy = self.hex_key_geometry(target)
        verts = hex_vertices(grid, cx, cy)
        defs = self.load_unit_definitions_lookup()
        units = self.units if units is None else units
        target_props = self.map_definitions.get(target, {})
        is_target_mtn = "Mountain" in (target_props.get("terrain") or [])

        highest = "None"
        for side_idx in range(6):
            v1, v2 = verts[side_idx], verts[(side_idx + 1) % 6]
            nx, ny = v1[0] + v2[0] - cx, v1[1] + v2[1] - cy
            nrec = self.find_hex_at(QPointF(nx, ny))
            if not nrec:
                continue
            nkey = self.canonical_hex_key(nrec["key"])
            n_ids = stack_ids(units, nkey)
            if not n_ids:
                continue

            for uid in n_ids:
                u = units[uid]
                udef = defs.get(u["type_id"])
                if not udef:
                    continue
                if {self.campaign_unit_side(udef), moving_side} != {"axis", "allied"}:
                    continue

                u_info = classify_ground_unit_movement(udef, active_face=self.effective_unit_face(u))
                if u_info["status"] != "allowed":
                    continue
                wz = self.map_definitions.get(nkey, {}).get("weather_zone", "")
                is_arc = wz.startswith("A") or wz.startswith("SA")
                zoi = unit_projected_zoi(u_info["value"], is_mountain_hex=is_target_mtn, is_arctic_zone=is_arc)
                _, supply_cap = ground_supply_effects(self.ground_supply_status(u))
                committed = self.committed_movement(u)
                using_administrative = (
                    (self.moving_unit_id == uid and self.movement_mode == "Administrative")
                    or (committed and committed["mode"] == "Administrative")
                )
                if using_administrative or supply_cap == "None":
                    zoi = "None"
                elif supply_cap == "Reduced" and zoi == "Full":
                    zoi = "Reduced"
                # Check Major River degradation
                hs = target_props.get("hexsides", {}).get(str(side_idx), {})
                zoi = modify_zoi_across_hexside(zoi, hexside_waterway=hs.get("waterway", "None"))

                if zoi == "Full":
                    return "Full"
                if zoi == "Reduced":
                    highest = "Reduced"

        return highest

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
        hs = curr_props.get("hexsides", {}).get(str(step_side), {})

        # Transport along edge
        conns = [s["type"] for s in self.transport_segments.values()
                 if (s["source_key"] == curr and s["target_key"] == destination)
                 or (s["target_key"] == curr and s["source_key"] == destination)]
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
        else:
            return None, False, "Cannot calculate movement cost: destination terrain is unknown."

        # ZOI evaluation
        def ezoi(key):
            if len(self.units) <= 1:
                return "None"
            if key not in context["ezoi"]:
                context["ezoi"][key] = (self.get_hex_ezoi_level(key, u_side) if "zoi_units" not in context
                                         else self.get_hex_ezoi_level(key, u_side, units=context["zoi_units"]))
            return context["ezoi"][key]
        curr_ezoi, dest_ezoi = ("None", "None") if context["mode"] == "Administrative" else (ezoi(curr), ezoi(destination))
        if context["mode"] == "Operational" and dest_ezoi != "None":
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
            zoi_level = dest_ezoi if (curr_ezoi == "Reduced" and dest_ezoi == "Reduced") else curr_ezoi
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

    def reaction_starts_near_enemy(self, origin, side, definitions):
        # R16a 7.C.2.h.ii, printed p38 / PDF p40. Count hexes through
        # the campaign grid, independent of movement cost or passability.
        enemies = self.enemy_ground_hexes(side, definitions)
        if not enemies:
            return False
        return bool(self.hex_distances({origin}, 2).keys() & enemies)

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

    def reaction_distances(self, unit, definitions):
        # Only resolved attacks from this Player Turn can qualify. Ignore units
        # that entered an already cleared hex during this Reaction window.
        resolved = set(self.turn_state["resolved_attack_ids"])
        targets = {self.canonical_hex_key(attack["target_hex"]) for attack in self.turn_state["declared_attacks"]
                   if attack["attack_id"] in resolved}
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
        eligible = {key for key in targets if 3 <= from_start.get(key, 8) <= 7}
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
        if rem_mps < total_step_cost:
            total_step_cost = max(Fraction(0), rem_mps)

        # Apply step
        self.move_spent_mps += total_step_cost
        unit["hex_key"] = destination
        self.layout_stack(curr)
        self.layout_stack(destination)
        self.move_path.append(destination)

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
