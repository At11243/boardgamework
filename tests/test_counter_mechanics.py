"""Counter mechanics tests use temporary saves/images and no original artwork."""
import copy
from fractions import Fraction
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap, QKeyEvent
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QMainWindow
from maps.map_view import MapView
from maps.campaign_layout import barbarossa_boards
from maps.campaign_grid_definitions import barbarossa_grids
from counters.counter_state import restore_units, stack_ids
from counters.stack_inspector import StackInspector
from counters.counter_browser import CounterBrowser
from rules.turn_sequence import advance_turn_state, current_substep
from rules.weather import advance_weather_state
from maps.hex_model import hex_vertices

class CounterMechanicsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.image = self.root / "counter.png"
        pixmap = QPixmap(24, 24)
        pixmap.fill(Qt.GlobalColor.blue)
        pixmap.save(str(self.image))
        self.window = QMainWindow()
        self.view = MapView(self.window)
        self.view.counter_project_dir = self.root
        self.window.setCentralWidget(self.view)
        self.boards = {bid: {"origin": (x, y), "size": (w, h)}
                       for bid, filename, x, y, w, h in barbarossa_boards}
        region = barbarossa_grids["Map 2"]["regions"][0]["name"]
        self.key = self.view.canonical_hex_key(("Map 2", region, 8, 45))
        self.load_maps(None)
        self.view.selected_hex_key = self.key
        self.view.hexes = {self.key: {"units": [], "game_reference": "test"}}
        # Explicit synthetic terrain for movement tests. Unmapped live hexes no
        # longer receive an invented 1-MP cost; tests must supply their inputs.
        self.view.map_definitions = {
            (board, region, column, row): {
                "review_status": "Verified", "terrain": ["Clear"], "weather_zone": "CC"}
            for board, region in (("Map 2", region), ("Map 5", "HP-A"))
            for column in range(-5, 31) for row in range(20, 71)
        }
        self.inspector = StackInspector(self.view)

    def tearDown(self):
        self.inspector.close()
        self.window.close()
        self.temp.cleanup()

    def load_maps(self, unused):
        self.view.reset_counter_selection()
        self.view.map_scene.clear()
        self.view.board_records = copy.deepcopy(self.boards)
        self.view.debug_marker = self.view.map_scene.addRect(0, 0, 1, 1)
        self.view.map_item = self.view.debug_marker

    def place(self):
        return self.view.place_counter({"type_id": "same-type", "name": "Test counter",
                                        "image_path": str(self.image)})

    def prepare_movement_phase(self):
        # Establish the starting phase without adding unrelated history events.
        while current_substep(self.view.turn_state)["substep_id"] != "movement_ground_and_air":
            self.view.turn_state = advance_turn_state(self.view.turn_state)
        self.view.turn_state["weather_state"] = advance_weather_state(
            self.view.turn_state["weather_state"], 6, faces=[5, 1])

    def test_selection_stack_and_round_trip(self):
        first, second = self.place(), self.place()
        self.assertNotEqual(first, second)
        self.assertEqual(stack_ids(self.view.units, self.key), [first, second])
        self.assertEqual(self.inspector.results.count(), 2)
        self.assertEqual(self.inspector.results.item(0).data(Qt.ItemDataRole.UserRole), second)
        self.inspector.results.setCurrentRow(1)
        self.assertEqual(self.view.selected_unit_id, first)
        self.assertIsNotNone(self.view.unit_highlight)
        self.assertLess(self.view.unit_items[first].zValue(), self.view.unit_items[second].zValue())
        self.view.units[first]["future_state"] = {"keep": True}
        # Simulate a newer writer that records an additional instance field.
        self.view.action_history["entries"][0]["after"]["future_state"] = {"keep": True}
        self.view.campaign_metadata = {"future_header": "preserve"}
        path = self.root / "campaign.json"
        self.view.save_campaign(path)
        before = json.loads(path.read_text(encoding="utf-8"))
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.selected_unit_id, first)
        self.assertEqual(stack_ids(self.view.units, self.key), [first, second])
        self.assertEqual(self.view.units[first]["future_state"], {"keep": True})
        self.assertEqual(self.view.unit_items[first].pixmap().size().width(), 24)
        self.view.save_campaign(path)
        after = json.loads(path.read_text(encoding="utf-8"))
        # Hex loading intentionally recalculates derived geometry/reference fields.
        self.assertEqual(after["units"], before["units"])
        self.assertEqual(after["selected_unit_id"], before["selected_unit_id"])
        self.assertEqual(after["future_header"], before["future_header"])
        self.assertFalse(path.with_suffix(".json.tmp").exists())

    def test_old_saves_and_invalid_data(self):
        uid = self.place()
        path = self.root / "campaign.json"
        self.view.save_campaign(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        for mutate in (
            lambda d: d["units"].append(copy.deepcopy(d["units"][0])),
            lambda d: d["units"][0].update(stack_order=-1),
            lambda d: d["units"][0].update(hex_key=["bad", "region", 1, 1]),
            lambda d: d["units"][0].update(image_path=str(self.root / "missing.png")),
            lambda d: d.update(selected_unit_id="missing"),
        ):
            bad = copy.deepcopy(data)
            mutate(bad)
            path.write_text(json.dumps(bad), encoding="utf-8")
            with patch.object(self.view, "load_campaign") as loader:
                with self.assertRaises(ValueError):
                    self.view.load_campaign_save(path, self.root)
                loader.assert_not_called()
            self.assertIn(uid, self.view.units)
        data.pop("units")
        data.pop("selected_unit_id")
        data.pop("action_history")
        path.write_text(json.dumps(data), encoding="utf-8")
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.units, {})
        self.assertIsNone(self.view.selected_unit_id)
        self.assertEqual(self.inspector.results.count(), 0)

    def test_click_and_mapping_modes(self):
        uid = self.place()
        _, x, y = self.view.hex_key_geometry(self.key)
        event = SimpleNamespace(position=lambda: QPointF(QPoint(0, 0)))
        with patch.object(self.view, "mapToScene", return_value=QPointF(x, y)), \
                patch.object(self.view, "select_campaign_point", return_value=True):
            self.view.select_unit(None)
            self.view.select_hex(event)
            self.assertEqual(self.view.selected_unit_id, uid)
            self.view.select_unit(None)
            self.view.transport_draw_mode = True
            with patch.object(self.view, "draw_transport_to") as draw:
                self.view.select_hex(event)
                draw.assert_called_once()
            self.assertIsNone(self.view.selected_unit_id)

    def test_minimal_instance_defaults(self):
        uid = self.place()
        record = self.view.units[uid].copy()
        record.pop("active_face")
        record.pop("stack_order")
        restored = restore_units([record], self.view.canonical_hex_key, self.view.hexes)
        self.assertEqual(restored[uid]["active_face"], "unassigned")
        self.assertEqual(restored[uid]["stack_order"], 0)

    def write_definition(self, appearance="Printed image", status="Verified"):
        back = self.root / "alternate.png"
        image = QPixmap(32, 20)
        image.fill(Qt.GlobalColor.red)
        image.save(str(back))
        definition = {"review_status": status, "front_image": str(self.image),
                      "back_image": str(back), "back_appearance": appearance,
                      "blank_back_color": "#123456"}
        definition.update(counter_category="Ground unit", unit_type="Infantry",
                          ground={"front": {"movement": "6"}, "back": {"movement": "6"}})
        path = self.root / "assets" / "counters" / "unit_definitions.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"format": "tsww-barbarossa-unit-definitions",
                                   "version": 1, "definitions": {"same-type": definition}}),
                        encoding="utf-8")
        return path

    def test_printed_flip_preserves_instance_and_stack(self):
        self.write_definition()
        first, second = self.place(), self.place()
        original = self.view.units[first].copy()
        self.view.select_unit(first)
        self.assertTrue(self.inspector.flip_button.isEnabled())
        self.assertTrue(self.view.flip_selected_counter())
        self.assertEqual(self.view.units[first]["active_face"], "back")
        self.assertEqual(self.view.unit_items[first].pixmap().width(), 32)
        self.assertEqual(self.view.units[second]["active_face"], "unassigned")
        for field in ("unit_id", "type_id", "name", "hex_key", "stack_order"):
            self.assertEqual(self.view.units[first][field], original[field])
        path = self.root / "flipped.json"
        self.view.save_campaign(path)
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.units[first]["active_face"], "back")
        self.assertEqual(self.view.unit_items[first].pixmap().width(), 32)
        self.assertEqual(stack_ids(self.view.units, self.key), [first, second])
        self.assertTrue(self.view.flip_selected_counter())
        self.assertEqual(self.view.units[first]["active_face"], "front")
        self.assertEqual(self.view.units[first]["image_path"], original["image_path"])

    def test_blank_flip_persists_without_definition(self):
        definition_path = self.write_definition("Blank color")
        before = definition_path.read_bytes()
        uid = self.place()
        self.assertTrue(self.view.flip_selected_counter())
        pixmap = self.view.unit_items[uid].pixmap()
        self.assertEqual(pixmap.size().width(), 24)
        self.assertEqual(pixmap.size().height(), 24)
        self.assertEqual(pixmap.toImage().pixelColor(10, 10).name(), "#123456")
        self.assertEqual(definition_path.read_bytes(), before)
        path = self.root / "blank.json"
        self.view.save_campaign(path)
        definition_path.unlink()
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.units[uid]["active_face"], "back")
        self.assertEqual(self.view.unit_items[uid].pixmap().toImage().pixelColor(0, 0).name(), "#123456")
        self.assertTrue(self.view.flip_selected_counter())
        self.assertEqual(self.view.units[uid]["active_face"], "front")

    def test_unresolved_flips_do_not_mutate(self):
        uid = self.place()
        original = copy.deepcopy(self.view.units[uid])
        self.assertFalse(self.view.flip_selected_counter())
        self.assertFalse(self.inspector.flip_button.isEnabled())
        self.write_definition(status="In progress")
        self.assertIn("Verified", self.view.flip_unavailable_reason())
        self.assertFalse(self.view.flip_selected_counter())
        self.write_definition(appearance="Not yet reviewed")
        self.assertIn("not been reviewed", self.view.flip_unavailable_reason())
        self.write_definition()
        (self.root / "alternate.png").unlink()
        self.assertIn("Cannot load", self.view.flip_unavailable_reason())
        self.assertFalse(self.view.flip_selected_counter())
        self.assertEqual(self.view.units[uid], original)

        self.write_definition()
        # A third appearance must not be guessed to be the front or back.
        third = self.root / "third.png"
        image = QPixmap(12, 12)
        image.fill(Qt.GlobalColor.green)
        image.save(str(third))
        self.view.units[uid]["image_path"] = str(third)
        self.assertIn("does not identify", self.view.flip_unavailable_reason())
        self.assertFalse(self.view.flip_selected_counter())

    def test_existing_alternate_and_mode_guard(self):
        self.write_definition()
        uid = self.view.place_counter({"type_id": "same-type", "name": "Alternate",
                                      "image_path": str(self.root / "alternate.png")})
        self.view.set_edge_pick_mode(True)
        self.assertFalse(self.inspector.flip_button.isEnabled())
        self.assertFalse(self.view.flip_selected_counter())
        self.view.set_edge_pick_mode(False)
        self.assertTrue(self.inspector.flip_button.isEnabled())
        self.assertTrue(self.view.flip_selected_counter())
        self.assertEqual(self.view.units[uid]["active_face"], "front")

    def test_browser_review_status_and_reload(self):
        definition = self.write_definition()
        before = definition.read_bytes()
        browser = CounterBrowser(self.root, show_review_controls=True)
        try:
            browser.counter_types = {
                "same-type": {"name": "GE Inf XX 87 @126.FB", "palette": []},
                "unreviewed": {"name": "Other", "palette": []},
            }
            browser.load_review_definitions()
            self.assertIn("Verified", browser.results.item(0).toolTip())
            browser.verified_only.setChecked(True)
            self.assertEqual(browser.results.count(), 1)
            browser.search.setText("87")
            self.assertEqual(browser.results.count(), 1)
            browser.search.setText("Other")
            self.assertEqual(browser.results.count(), 0)
            browser.search.clear()
            self.assertEqual(definition.read_bytes(), before)
            self.write_definition(status="In progress")
            browser.reload_reviews()
            self.assertEqual(browser.results.count(), 0)
            browser.verified_only.setChecked(False)
            self.assertIn("In progress", browser.results.item(0).toolTip())
        finally:
            browser.close()

    def destination(self):
        board, region, col, row = self.key
        key = self.view.canonical_hex_key((board, region, col, row + 1))
        self.view.hexes[key] = {"units": [], "game_reference": "destination"}
        return key

    def test_move_flipped_counter_to_top_and_reload(self):
        self.prepare_movement_phase()
        self.write_definition("Blank color")
        first, second = self.place(), self.place()
        self.view.select_unit(first)
        self.view.flip_selected_counter()
        original = copy.deepcopy(self.view.units[first])
        destination = self.destination()
        self.view.selected_hex_key = destination
        resident = self.place()
        self.view.selected_hex_key = self.key
        self.view.select_unit(first)
        self.assertTrue(self.view.begin_counter_move())
        self.assertFalse(self.inspector.flip_button.isEnabled())
        self.assertTrue(self.view.finish_counter_move(destination))
        self.assertEqual(stack_ids(self.view.units, self.key), [second])
        self.assertEqual(stack_ids(self.view.units, destination), [resident, first])
        for field in original.keys() - {"hex_key", "stack_order"}:
            self.assertEqual(self.view.units[first][field], original[field])
        self.assertEqual(self.view.selected_unit_id, first)
        self.assertIsNone(self.view.moving_unit_id)
        self.assertEqual(self.inspector.results.count(), 2)
        path = self.root / "moved.json"
        self.view.save_campaign(path)
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.units[first]["hex_key"], destination)
        self.assertEqual(self.view.units[first]["active_face"], "back")
        self.assertEqual(stack_ids(self.view.units, destination), [resident, first])
        self.assertEqual(self.view.unit_items[first].pixmap().toImage().pixelColor(0, 0).name(), "#123456")

    def test_cancel_same_hex_and_mapping_guard(self):
        uid = self.place()
        before = copy.deepcopy(self.view.units)
        # In Game Turn Start, movement is not allowed
        self.assertIn("not permitted", self.view.move_unavailable_reason())
        # Step into Movement Phase (6.3.b.ii)
        self.view.roll_turn_weather(manual_faces=[5, 1])
        while current_substep(self.view.turn_state)["substep_id"] != "movement_ground_and_air":
            self.view.advance_turn_phase()
        self.assertTrue(self.view.begin_counter_move())
        self.view.cancel_counter_move()
        self.assertEqual(self.view.units, before)

    def test_destination_click_and_invalid_click(self):
        uid = self.place()
        destination = self.destination()
        self.view.roll_turn_weather(manual_faces=[5, 1])
        while current_substep(self.view.turn_state)["substep_id"] != "movement_ground_and_air":
            self.view.advance_turn_phase()
        self.assertTrue(self.view.begin_counter_move())
        # Destination is adjacent -> step into it
        self.assertTrue(self.view.step_counter_move(destination))
        self.assertEqual(self.view.units[uid]["hex_key"], destination)
        self.assertTrue(self.view.finish_counter_move())
        self.assertEqual(self.view.selected_unit_id, uid)

    def test_verified_movement_allowance_and_inspector(self):
        self.prepare_movement_phase()
        self.write_definition()
        uid = self.place()
        destination = self.destination()
        self.assertTrue(self.view.begin_counter_move())
        self.assertEqual(self.view.move_total_mps, Fraction(6))
        self.assertFalse(self.inspector.flip_button.isEnabled())
        self.assertTrue(self.view.step_counter_move(destination))
        self.assertEqual(self.view.move_spent_mps, Fraction(1))
        self.assertEqual(self.view.units[uid]["hex_key"], destination)
        self.assertTrue(self.view.finish_counter_move())
        self.assertTrue(self.inspector.flip_button.isEnabled())

    def test_map5_destination_clicks_in_all_six_directions_and_done_button(self):
        self.prepare_movement_phase()
        self.write_definition()
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        self.view.selected_hex_key = self.key
        self.view.hexes[self.key] = {"units": [], "game_reference": "Map 5 origin"}
        uid = self.place()
        self.view.turn_state["weather_state"] = advance_weather_state(
            self.view.turn_state["weather_state"], 6, faces=[5, 1])
        grid, x, y = self.view.hex_key_geometry(self.key)
        vertices = hex_vertices(grid, x, y)
        for side in range(6):
            with self.subTest(side=side):
                a, b = vertices[side], vertices[(side + 1) % 6]
                point = QPointF(a[0] + b[0] - x, a[1] + b[1] - y)
                destination = self.view.canonical_hex_key(self.view.find_hex_at(point)["key"])
                self.view.hexes[destination] = {"units": [], "game_reference": f"neighbor {side}"}
                self.view.map_definitions[destination] = {
                    "review_status": "Verified", "terrain": ["Clear"], "weather_zone": "CC"}
                self.inspector.move_button.click()
                self.assertEqual(self.view.moving_unit_id, uid)
                event = SimpleNamespace(position=lambda: QPointF(0, 0))
                with patch.object(self.view, "mapToScene", return_value=point):
                    self.view.select_hex(event)
                self.assertEqual(self.view.units[uid]["hex_key"], destination)
                self.assertTrue(self.inspector.done_move_button.isEnabled())
                self.inspector.done_move_button.click()
                self.assertIsNone(self.view.moving_unit_id)
                self.assertEqual(self.view.action_history["entries"][-1]["kind"], "move")
                self.assertTrue(self.view.undo_counter_action())
                self.assertEqual(self.view.units[uid]["hex_key"], self.key)

    def test_rejected_move_reason_stays_visible_in_stack_panel(self):
        self.prepare_movement_phase()
        uid = self.place()
        destination = self.destination()
        self.view.map_definitions[destination] = {
            "review_status": "Verified", "terrain": ["Clear"], "weather_zone": ""}
        self.assertTrue(self.view.begin_counter_move())
        before = copy.deepcopy(self.view.units)
        self.assertFalse(self.view.step_counter_move(destination))
        self.assertEqual(self.view.units, before)
        self.assertEqual(self.view.moving_unit_id, uid)
        self.assertIn("Climate Zone is unknown", self.inspector.move_reason.text())
        self.inspector.refresh()
        self.assertIn("Climate Zone is unknown", self.inspector.move_reason.text())
        # A successful retry replaces stale rejection feedback.
        self.view.map_definitions[destination] = {
            "review_status": "Verified", "terrain": ["Clear"], "weather_zone": "CC"}
        self.assertTrue(self.view.step_counter_move(destination))
        self.assertIn("Stepped to", self.inspector.move_reason.text())

    def test_f8_finishes_pending_move(self):
        self.prepare_movement_phase()
        self.place()
        self.assertTrue(self.view.begin_counter_move())
        self.assertTrue(self.view.step_counter_move(self.destination()))
        self.view.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F8,
                                         Qt.KeyboardModifier.NoModifier))
        self.assertIsNone(self.view.moving_unit_id)
        self.assertEqual(self.view.action_history["entries"][-1]["kind"], "move")

    def test_multi_hex_route_overlay_cancel_history_and_save(self):
        self.prepare_movement_phase()
        self.write_definition()
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        self.view.selected_hex_key = self.key
        self.view.hexes[self.key] = {"units": [], "game_reference": "route start"}
        uid = self.place()
        goal = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 46))
        beyond = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 47))
        self.assertIn(goal, self.view.movement_routes)
        self.assertNotIn(beyond, self.view.movement_routes)
        self.inspector.mode_combo.setCurrentText("Operational")
        self.assertIn(beyond, self.view.movement_routes)
        self.inspector.mode_combo.setCurrentText("Tactical")
        self.assertNotIn(beyond, self.view.movement_routes)
        self.assertTrue(self.view.movement_range_items)
        self.assertFalse(self.view.movement_routes[goal]["estimated"])
        before = copy.deepcopy(self.view.units)
        history = copy.deepcopy(self.view.action_history)
        self.assertTrue(self.view.begin_counter_move())
        self.assertFalse(self.view.move_counter_to(beyond))
        self.assertEqual(self.view.units, before)
        self.assertEqual(self.view.move_spent_mps, 0)
        event = SimpleNamespace(position=lambda: QPointF(0, 0))
        _, x, y = self.view.hex_key_geometry(goal)
        with patch.object(self.view, "mapToScene", return_value=QPointF(x, y)):
            self.view.select_hex(event)
        self.assertEqual(self.view.units[uid]["hex_key"], goal)
        self.assertEqual(self.view.move_spent_mps, 6)
        self.assertEqual(len(self.view.move_path), 7)
        self.assertEqual(set(self.view.movement_routes), {goal})
        self.assertEqual(self.view.action_history, history)
        self.view.cancel_counter_move()
        self.assertEqual(self.view.units, before)
        self.assertEqual(self.view.action_history, history)
        self.assertTrue(self.view.begin_counter_move())
        self.assertTrue(self.view.move_counter_to(goal))
        self.inspector.done_move_button.click()
        after = copy.deepcopy(self.view.units)
        self.assertEqual(len(self.view.action_history["entries"]), len(history["entries"]) + 1)
        self.assertTrue(self.view.undo_counter_action())
        self.assertEqual(self.view.units, before)
        self.assertTrue(self.view.redo_counter_action())
        self.assertEqual(self.view.units, after)
        path = self.root / "routed-campaign.json"
        self.view.save_campaign(path)
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.units, after)
        self.view.select_unit(None)
        self.assertFalse(self.view.movement_range_items)
        self.assertFalse(self.view.movement_routes)

    def test_range_routes_around_prohibited_terrain_and_hides_for_mapping(self):
        self.prepare_movement_phase()
        self.write_definition()
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        self.view.selected_hex_key = self.key
        self.view.hexes[self.key] = {"units": [], "game_reference": "detour start"}
        uid = self.place()
        blocked = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 41))
        goal = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 42))
        self.view.map_definitions[blocked] = {
            "review_status": "Verified", "terrain": ["Lake/Sea"], "weather_zone": "CC"}
        self.view.turn_state["weather_state"] = advance_weather_state(
            self.view.turn_state["weather_state"], 6, faces=[5, 1])
        self.view.refresh_movement_range()
        self.assertNotIn(blocked, self.view.movement_routes)
        self.assertIn(goal, self.view.movement_routes)
        self.assertNotIn(blocked, self.view.movement_routes[goal]["path"])
        self.assertTrue(self.view.begin_counter_move())
        self.assertTrue(self.view.move_counter_to(goal))
        self.assertNotIn(blocked, self.view.move_path)
        self.assertEqual(self.view.units[uid]["hex_key"], goal)
        self.view.set_edge_pick_mode(True)
        self.assertEqual(self.view.units[uid]["hex_key"], self.key)
        self.assertFalse(self.view.movement_range_items)
        self.view.set_edge_pick_mode(False)
        self.assertTrue(self.view.movement_range_items)

    def test_range_paints_each_reachable_hex_with_distinct_borders(self):
        self.prepare_movement_phase()
        self.write_definition()
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        self.view.selected_hex_key = self.key
        self.view.hexes[self.key] = {"units": [], "game_reference": "overlay origin"}
        self.place()
        for key in self.view.movement_routes:
            if key == self.key:
                continue
            with self.subTest(hex=key):
                grid, x, y = self.view.hex_key_geometry(key)
                a, b = hex_vertices(grid, x, y)[:2]
                gap = QPointF(x + ((a[0] + b[0]) / 2 - x) * .97,
                             y + ((a[1] + b[1]) / 2 - y) * .97)
                self.assertTrue(any(item.path().contains(QPointF(x, y))
                                    for item in self.view.movement_range_items))
                self.assertFalse(any(item.path().contains(gap)
                                     for item in self.view.movement_range_items))
        for item in self.view.movement_range_items:
            self.assertTrue(item.pen().isCosmetic())
            self.assertNotEqual(item.pen().style(), Qt.PenStyle.NoPen)
            self.assertEqual(item.acceptedMouseButtons(), Qt.MouseButton.NoButton)
        # Verify actual painting on an outer-ring hex, away from the counter.
        goal = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 46))
        grid, x, y = self.view.hex_key_geometry(goal)
        image = QImage(200, 200, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.white)
        painter = QPainter(image)
        self.view.map_scene.render(painter, QRectF(0, 0, 200, 200), QRectF(x - 100, y - 100, 200, 200))
        painter.end()
        self.assertNotEqual(image.pixelColor(100, 100).name(), "#ffffff")
        a, b = hex_vertices(grid, x, y)[:2]
        gap_x = round(100 + ((a[0] + b[0]) / 2 - x) * .97)
        gap_y = round(100 + ((a[1] + b[1]) / 2 - y) * .97)
        self.assertEqual(image.pixelColor(gap_x, gap_y).name(), "#ffffff")
        self.assertIn(f"{len(self.view.movement_routes) - 1} reachable hexes", self.inspector.move_reason.text())

    def test_live_range_report_distinguishes_budget_from_expensive_first_steps(self):
        self.prepare_movement_phase()
        self.write_definition()
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        self.view.selected_hex_key = self.key
        self.view.hexes[self.key] = {"units": [], "game_reference": "range diagnosis"}
        self.place()
        units = copy.deepcopy(self.view.units)
        history = copy.deepcopy(self.view.action_history)
        before = self.view.movement_range_report()
        self.assertIn("Allowance: 6 MP", before)
        self.assertIn("longest affordable route: 6 steps", before)
        with patch.object(self.view, "movement_edge_cost", return_value=(Fraction(4), False, "")):
            report = self.view.movement_range_report()
            self.assertIn("Allowance: 6 MP", report)
            self.assertIn("longest affordable route: 1 steps", report)
            self.assertIn("4 MP; terrain=", report)
            previous_clipboard = self.app.clipboard().text()
            try:
                self.inspector.copy_movement_details.click()
                self.assertEqual(self.app.clipboard().text(), report)
            finally:
                self.app.clipboard().setText(previous_clipboard)
        self.assertEqual(self.view.units, units)
        self.assertEqual(self.view.action_history, history)

    def test_nord_cavalry_red_neighbors_and_click_reasons_including_draft_hex(self):
        self.prepare_movement_phase()
        path = self.write_definition()
        data = json.loads(path.read_text(encoding="utf-8"))
        definition = data["definitions"]["same-type"]
        definition.update(unit_type="Cavalry", nationality="Germany")
        definition["ground"]["front"]["movement"] = "9"
        path.write_text(json.dumps(data), encoding="utf-8")
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 2, 48))
        self.view.selected_hex_key = self.key
        self.view.hexes[self.key] = {"units": [], "game_reference": "HP-A:1015"}
        neighbors = list(self.view.movement_neighbors(self.key, {}))
        self.assertEqual(len(neighbors), 6)
        draft = self.view.canonical_hex_key(("Map 5", "HP-A", 2, 47))
        # The reported case: five reviewed SA18 neighbors and one draft.
        for key, _ in neighbors:
            self.view.map_definitions[key] = {
                "review_status": "In progress" if key == draft else "Verified",
                "terrain": ["Mountain", "Steppe", "Lakes"] if key == draft else ["Mountain"],
                "weather_zone": "SA18"}
        self.view.turn_state["weather_state"] = advance_weather_state(
            self.view.turn_state["weather_state"], 6, faces=[5, 1])
        uid = self.place()
        self.assertEqual(set(self.view.movement_routes), {self.key})
        self.assertEqual(set(self.view.movement_blocked_reasons), {key for key, _ in neighbors})
        red_items = [item for item in self.view.movement_range_items if item.data(1) == "blocked"]
        self.assertTrue(red_items)
        for key, _ in neighbors:
            _, x, y = self.view.hex_key_geometry(key)
            self.assertTrue(any(item.path().contains(QPointF(x, y)) for item in red_items))
        self.assertGreater(red_items[0].brush().color().red(), red_items[0].brush().color().green())
        before = copy.deepcopy(self.view.units)
        history = copy.deepcopy(self.view.action_history)
        _, x, y = self.view.hex_key_geometry(draft)
        event = SimpleNamespace(position=lambda: QPointF(0, 0))
        with patch.object(self.view, "mapToScene", return_value=QPointF(x, y)):
            self.view.select_hex(event)  # Preview clicks also explain red hexes.
        self.assertEqual(self.view.selected_unit_id, uid)
        self.assertIn("Horse cavalry", self.inspector.move_reason.text())
        self.assertTrue(self.view.begin_counter_move())
        self.assertFalse(self.view.move_counter_to(draft))
        self.assertIn("Horse cavalry", self.inspector.move_reason.text())
        self.assertEqual(self.view.units, before)
        self.assertEqual(self.view.action_history, history)
        self.assertEqual(self.view.move_spent_mps, 0)
        self.view.cancel_counter_move()
        # A permissible climate neighbor is green; red isn't drawn over it.
        self.view.map_definitions = {**self.view.map_definitions, draft: {
            "review_status": "Verified", "terrain": ["Clear"], "weather_zone": "CC10"}}
        self.view.refresh_movement_range()
        self.assertIn(draft, self.view.movement_routes)
        self.assertNotIn(draft, self.view.movement_blocked_reasons)
        _, x, y = self.view.hex_key_geometry(draft)
        green_items = [item for item in self.view.movement_range_items
                       if item.data(1) in ("reachable", "estimated") and item.path().contains(QPointF(x, y))]
        self.assertTrue(green_items)
        self.assertGreater(green_items[0].brush().color().green(), green_items[0].brush().color().red())
        self.view.select_unit(None)
        self.assertFalse(self.view.movement_blocked_reasons)

    def test_342_infantry_yellow_unknown_does_not_create_a_cheap_six_hex_route(self):
        self.prepare_movement_phase()
        self.write_definition()
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 1, 48))
        self.view.selected_hex_key = self.key
        self.view.hexes[self.key] = {"units": [], "game_reference": "HP-A:1116"}
        self.view.map_definitions[self.key] = {
            "review_status": "Verified", "terrain": ["Mountain"], "weather_zone": "SA18",
            "hexsides": {"2": {"high_mountain": "Present"}}}
        neighbors = list(self.view.movement_neighbors(self.key, {}))
        yellow = ("Map 5", "HP-A", 0, 49)
        red = ("Map 5", "HP-A", 2, 49)
        for key, _ in neighbors:
            self.view.map_definitions[key] = {
                "review_status": "In progress" if key == yellow else "Verified",
                "terrain": ["Mountain", "Lakes"] if key in (yellow, ("Map 5", "HP-A", 1, 47)) else ["Mountain"],
                "weather_zone": "SA18"}
        self.view.turn_state["weather_state"] = advance_weather_state(
            self.view.turn_state["weather_state"], 6, faces=[5, 0])
        uid = self.place()
        self.assertEqual(len(self.view.movement_routes) - 1, 4)
        self.assertEqual(set(self.view.movement_unknown_reasons), {yellow})
        self.assertEqual(set(self.view.movement_blocked_reasons), {red})
        self.assertNotIn(yellow, self.view.movement_routes)
        for key, route in self.view.movement_routes.items():
            if key != self.key:
                self.assertEqual(len(route["path"]), 2)
                self.assertTrue(route["minimum_move"])
                self.assertEqual(route["cost"], 6)
                self.assertGreater(route["terrain_cost"], 6)
        yellow_items = [item for item in self.view.movement_range_items if item.data(1) == "unknown"]
        _, x, y = self.view.hex_key_geometry(yellow)
        self.assertTrue(any(item.path().contains(QPointF(x, y)) for item in yellow_items))
        self.assertGreater(yellow_items[0].brush().color().red(), yellow_items[0].brush().color().blue())
        before = copy.deepcopy(self.view.units)
        history = copy.deepcopy(self.view.action_history)
        event = SimpleNamespace(position=lambda: QPointF(0, 0))
        with patch.object(self.view, "mapToScene", return_value=QPointF(x, y)):
            self.view.select_hex(event)
        self.assertEqual(self.view.selected_unit_id, uid)
        self.assertIn("not yet Verified", self.inspector.move_reason.text())
        self.assertTrue(self.view.begin_counter_move())
        self.assertFalse(self.view.move_counter_to(yellow))
        self.assertEqual(self.view.units, before)
        self.assertEqual(self.view.action_history, history)
        green = next(key for key in self.view.movement_routes if key != self.key)
        self.assertTrue(self.view.move_counter_to(green))
        self.assertEqual(self.view.move_spent_mps, 6)  # All MPs, never an 8/12-MP debt.
        self.assertIn("One-hex minimum move", self.inspector.move_reason.text())
        self.assertEqual(set(self.view.movement_routes), {green})

    def test_absent_terrain_and_unrolled_weather_are_yellow_not_red_or_green(self):
        self.prepare_movement_phase()
        self.write_definition()
        absent = self.destination()
        self.view.map_definitions.pop(absent)
        self.place()
        self.assertIn(absent, self.view.movement_unknown_reasons)
        self.assertNotIn(absent, self.view.movement_routes)
        self.assertNotIn(absent, self.view.movement_blocked_reasons)
        self.view.map_definitions = {**self.view.map_definitions, absent: {
            "review_status": "Verified", "terrain": ["Clear"], "weather_zone": ""}}
        self.view.refresh_movement_range()
        self.assertIn("Climate Zone is unknown", self.view.movement_unknown_reasons[absent])

    def test_history_undo_redo_entire_sequence(self):
        from game.history_panel import HistoryPanel
        self.prepare_movement_phase()
        panel = HistoryPanel(self.view)
        try:
            self.write_definition()
            first, second = self.place(), self.place()
            initial = copy.deepcopy(self.view.units)
            self.view.select_unit(first)
            self.assertTrue(self.view.flip_selected_counter())
            destination = self.destination()
            self.assertTrue(self.view.begin_counter_move())
            self.assertTrue(self.view.finish_counter_move(destination))
            final = copy.deepcopy(self.view.units)
            self.assertEqual([e["kind"] for e in self.view.action_history["entries"]],
                             ["place", "place", "flip", "move"])
            self.assertEqual(panel.results.count(), 4)
            self.assertTrue(self.view.undo_counter_action())
            self.assertEqual(stack_ids(self.view.units, self.key), [first, second])
            self.assertEqual(self.view.units[first]["active_face"], "back")
            self.assertTrue(self.view.undo_counter_action())
            self.assertEqual(self.view.units, initial)
            self.assertTrue(self.view.undo_counter_action())
            self.assertNotIn(second, self.view.unit_items)
            self.assertTrue(self.view.undo_counter_action())
            self.assertEqual(self.view.units, {})
            self.assertFalse(panel.undo_button.isEnabled())
            self.assertTrue(panel.redo_button.isEnabled())
            self.assertFalse(self.view.undo_counter_action())
            for _ in range(4):
                self.assertTrue(self.view.redo_counter_action())
            self.assertEqual(self.view.units, final)
            self.assertEqual(set(self.view.unit_items), set(final))
            self.assertFalse(self.view.redo_counter_action())
            self.assertEqual(panel.results.count(), 4)
        finally:
            panel.close()

    def test_history_persistence_with_redo_and_branch(self):
        self.write_definition("Blank color")
        uid = self.place()
        self.view.flip_selected_counter()
        flipped = copy.deepcopy(self.view.units)
        self.view.undo_counter_action()
        path = self.root / "history.json"
        self.view.save_campaign(path)
        saved = json.loads(path.read_text(encoding="utf-8"))["action_history"]
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.action_history["cursor"], 1)
        self.assertTrue(self.view.redo_counter_action())
        self.assertEqual(self.view.units, flipped)
        self.view.undo_counter_action()
        self.place()
        self.assertFalse(self.view.can_redo_counter_action())
        self.assertEqual(len(self.view.action_history["entries"]), 2)
        self.assertEqual(self.view.action_history["entries"][-1]["kind"], "place")
        self.assertNotEqual(self.view.action_history["entries"][-1]["action_id"], saved["entries"][-1]["action_id"])
        self.assertIn(uid, self.view.units)

    def test_history_excludes_cancel_and_selection_and_guards_modes(self):
        self.prepare_movement_phase()
        uid = self.place()
        self.place()  # Keep the selected counter beneath another counter.
        self.view.select_unit(uid)
        original = copy.deepcopy(self.view.action_history)
        self.view.select_unit(None)
        self.view.select_unit(uid)
        self.assertTrue(self.view.begin_counter_move())
        self.assertFalse(self.view.undo_counter_action())
        self.view.cancel_counter_move()
        self.assertTrue(self.view.begin_counter_move())
        before = copy.deepcopy(self.view.units)
        self.assertTrue(self.view.finish_counter_move(self.key))
        self.assertEqual(self.view.units, before)
        self.assertEqual(self.view.action_history, original)
        self.view.set_edge_pick_mode(True)
        self.assertFalse(self.view.undo_counter_action())
        self.view.set_edge_pick_mode(False)
        self.assertTrue(self.view.undo_counter_action())

    def test_invalid_history_rejected_before_replacing_campaign(self):
        self.place()
        path = self.root / "invalid-history.json"
        self.view.save_campaign(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        before = copy.deepcopy(self.view.units)
        for mutate in (
            lambda h: h.update(cursor=999),
            lambda h: h["entries"][0].update(kind="unknown"),
            lambda h: h["entries"][0]["after"].update(name="inconsistent"),
            lambda h: h["entries"].append(copy.deepcopy(h["entries"][0])),
        ):
            bad = copy.deepcopy(data)
            mutate(bad["action_history"])
            path.write_text(json.dumps(bad), encoding="utf-8")
            with patch.object(self.view, "load_campaign") as loader:
                with self.assertRaises(ValueError):
                    self.view.load_campaign_save(path, self.root)
                loader.assert_not_called()
            self.assertEqual(self.view.units, before)

    def test_failed_redo_leaves_state_and_cursor_unchanged(self):
        self.place()
        self.view.undo_counter_action()
        before = copy.deepcopy(self.view.action_history)
        self.image.unlink()
        self.assertFalse(self.view.redo_counter_action())
        self.assertEqual(self.view.units, {})
        self.assertEqual(self.view.action_history, before)

    def test_legacy_counter_save_starts_new_history(self):
        uid = self.place()
        path = self.root / "legacy-counters.json"
        self.view.save_campaign(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        data.pop("action_history")
        path.write_text(json.dumps(data), encoding="utf-8")
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertFalse(self.view.can_undo_counter_action())
        destination = self.destination()
        self.view.begin_counter_move()
        self.view.finish_counter_move(destination)
        self.view.undo_counter_action()
        self.assertEqual(self.view.units[uid]["hex_key"], self.key)
        self.assertFalse(self.view.can_undo_counter_action())
        self.assertIn(uid, self.view.units)

    def test_dice_attack_events_persist_and_redo_without_reroll(self):
        from rules import attack_result_record
        from game.history_panel import HistoryPanel
        uid = self.place()
        before = copy.deepcopy(self.view.units)
        roll = self.view.record_dice_roll("percentile", manual_faces=[0, 0], purpose="test")
        self.assertEqual(roll["value"], 100)
        result = attack_result_record(attacker_ids=[uid], defender_ids=["defender-instance"],
                                      target_hex=list(self.key), result="DR", rolls=[roll], notes="Manual example")
        self.view.record_attack_result(result)
        self.assertEqual(self.view.units, before)
        panel = HistoryPanel(self.view)
        self.assertEqual(panel.results.count(), 3)
        self.assertIn("Manual example", panel.results.item(2).toolTip())
        panel.close()
        self.view.undo_counter_action()  # attack result
        self.view.undo_counter_action()  # dice record
        path = self.root / "recorded-results.json"
        self.view.save_campaign(path)
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        with patch.object(self.view.dice_service, "roll") as roller:
            self.assertTrue(self.view.redo_counter_action())
            self.assertTrue(self.view.redo_counter_action())
            roller.assert_not_called()
        self.assertEqual(self.view.action_history["entries"][1]["payload"], roll)
        self.assertEqual(self.view.action_history["entries"][2]["payload"], result)
        self.assertEqual(self.view.units, before)
        # Counter replay still works with result-only entries interleaved.
        for _ in range(3):
            self.assertTrue(self.view.undo_counter_action())
        self.assertEqual(self.view.units, {})
        for _ in range(3):
            self.assertTrue(self.view.redo_counter_action())
        self.assertEqual(self.view.units, before)

    def test_dice_dialog_manual_and_ai_modes(self):
        from game.dice_dialog import DiceDialog
        dialog = DiceDialog(self.view)
        try:
            self.assertEqual(len(self.view.action_history["entries"]), 0)
            dialog.roll_type.setCurrentIndex(2)
            dialog.method.setCurrentIndex(1)
            dialog.first.setValue(0)
            dialog.second.setValue(0)
            dialog.record_roll()
            self.assertIn("100", dialog.result.text())
            self.assertEqual(self.view.action_history["entries"][-1]["payload"]["method"], "manual")
        finally:
            dialog.close()
        ai = DiceDialog(self.view, controller="ai")
        try:
            self.assertEqual(ai.method.count(), 1)
            self.assertFalse(ai.method.isEnabled())
            ai.record_roll()
            self.assertEqual(self.view.action_history["entries"][-1]["payload"]["controller"], "ai")
            self.assertEqual(self.view.action_history["entries"][-1]["payload"]["method"], "automatic")
        finally:
            ai.close()

    def test_tampered_dice_save_rejected(self):
        self.view.record_dice_roll("1D10", manual_faces=[0])
        path = self.root / "bad-dice.json"
        self.view.save_campaign(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["action_history"]["entries"][0]["payload"]["value"] = 0
        path.write_text(json.dumps(data), encoding="utf-8")
        before = copy.deepcopy(self.view.action_history)
        with patch.object(self.view, "load_campaign") as loader:
            with self.assertRaises(ValueError):
                self.view.load_campaign_save(path, self.root)
            loader.assert_not_called()
        self.assertEqual(self.view.action_history, before)

    def test_player_setup_persistence_and_invalid_load(self):
        from tests.test_sides import team_setup
        from rules.sides import default_setup
        from game.nation_roster import initial_roster
        self.view.player_setup = team_setup(2, 1)
        self.view.player_setup["future"] = {"keep": True}
        path = self.root / "players.json"
        self.view.save_campaign(path)
        expected = copy.deepcopy(self.view.player_setup)
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.player_setup, expected)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["player_setup"]["assignments"]["axis-0"] = "allied-1"
        path.write_text(json.dumps(data), encoding="utf-8")
        with patch.object(self.view, "load_campaign") as loader:
            with self.assertRaises(ValueError):
                self.view.load_campaign_save(path, self.root)
            loader.assert_not_called()
        self.assertEqual(self.view.player_setup, expected)
        data.pop("player_setup")
        path.write_text(json.dumps(data), encoding="utf-8")
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.player_setup, default_setup(initial_roster()))

    def test_turn_panel_advance_undo_redo_and_save_round_trip(self):
        from game.turn_panel import TurnPanel
        panel = TurnPanel(self.view)
        try:
            self.assertTrue(self.view.turn_state["at_game_turn_start"])
            self.assertFalse(self.view.turn_state["weather_determined"])
            # Cannot leave Game Turn Start until Weather is rolled
            with self.assertRaisesRegex(ValueError, "Weather"):
                self.view.advance_turn_phase()

            self.view.roll_turn_weather(manual_faces=[5, 1])
            self.assertTrue(self.view.turn_state["weather_determined"])
            self.assertIn("CC:", panel.weather_summary.text())

            self.view.advance_turn_phase()
            self.assertFalse(self.view.turn_state["at_game_turn_start"])
            self.assertEqual(self.view.turn_state["substep_index"], 0)

            self.view.advance_turn_phase()
            self.assertEqual(self.view.turn_state["substep_index"], 1)

            # Undo reverses the phase transition
            self.assertTrue(self.view.undo_counter_action())
            self.assertEqual(self.view.turn_state["substep_index"], 0)

            # Undo twice more reverses back before weather roll without rerolling on redo
            self.assertTrue(self.view.undo_counter_action())
            self.assertTrue(self.view.undo_counter_action())
            self.assertFalse(self.view.turn_state["weather_determined"])
            with patch.object(self.view.dice_service, "roll") as roller:
                self.assertTrue(self.view.redo_counter_action())
                self.assertTrue(self.view.redo_counter_action())
                self.assertTrue(self.view.redo_counter_action())
                roller.assert_not_called()
            self.assertTrue(self.view.turn_state["weather_determined"])
            self.assertEqual(self.view.turn_state["substep_index"], 1)

            path = self.root / "turn-save.json"
            self.view.save_campaign(path)
            with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
                self.view.load_campaign_save(path, self.root)
            self.assertEqual(self.view.turn_state["substep_index"], 1)
            self.assertFalse(self.view.turn_state["at_game_turn_start"])
            self.assertTrue(self.view.turn_state["weather_determined"])
            self.assertEqual(self.view.turn_state["weather_state"]["last_roll"]["faces"], [5, 1])
        finally:
            panel.close()

if __name__ == "__main__":
    unittest.main()
