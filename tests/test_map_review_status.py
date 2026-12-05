"""Map review status persistence and actual overlay colors, using synthetic data."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QMainWindow, QMessageBox
from main import MainWindow
from maps.campaign_grid_definitions import barbarossa_grids
from maps.campaign_layout import barbarossa_boards
from maps.hex_model import hex_center, is_playable_hex
from maps.map_view import MapView
from maps.map_layers import TransportStroke
from maps.terrain_editor import TerrainEditor


class MapReviewStatusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_border_panel_tools_overlays_and_fill_confirmation(self):
        window = MainWindow()
        self.addCleanup(window.close)
        view, panel = window.map_view, window.border_editor
        window.show()
        window.border_dock.toggleViewAction().trigger()
        self.assertTrue(window.border_dock.isVisible())
        for name in ("Albania", "Croatia", "Denmark", "Iran", "Iraq", "Netherlands", "Serbia", "Sweden", "Syria", "Turkey", "Yugoslavia"):
            self.assertGreaterEqual(panel.nation.findData(name), 0, name)
        key = ("Map 8", "FB-OF", 4, 49)
        view.board_records = {"Map 8": {"origin": (0, 0)}}
        window.terrain_storage_ready = True
        view.terrain_brush_path = Path("unused")
        terrain = {"weather_zone": "A", "custom": True, "review_status": "Verified", "surface": "Mixed land/water"}
        view.map_definitions = {key: terrain}
        panel.tool_buttons["mark"].click()
        self.assertEqual(view.border_tool, "mark")
        panel.kind.setCurrentText("Future Border")
        self.assertEqual(view.border_kind, "Future Border")
        view.stop_border_tool()
        self.assertFalse(panel.tool_buttons["mark"].isChecked())
        window.borders_overlay_action.setChecked(True)
        self.assertTrue(view.border_overlay_enabled)
        window.nationality_overlay_action.setChecked(True)
        self.assertTrue(view.starting_nation_overlay_enabled)
        nation = "Turkey"
        panel.nation.setCurrentIndex(panel.nation.findData(nation))
        panel.tool_buttons["fill"].click()
        with (patch.object(view, "find_hex_at", return_value={"key": key}),
              patch.object(view, "starting_region", return_value=([key], "")),
              patch.object(view, "write_terrain_records") as save,
              patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No) as confirm):
            view.click_border_tool(QPointF())
            save.assert_not_called()
            confirm.return_value = QMessageBox.StandardButton.Yes
            view.click_border_tool(QPointF())
            save.assert_called_once()
            self.assertEqual(view.map_definitions[key], {**terrain, "starting_nation": nation})
            self.assertIn(nation, view.starting_nation_colors())
            view.undo_terrain_brush()
            self.assertNotIn("starting_nation", view.map_definitions[key])
            panel.tool_buttons["single"].click()
            view.click_border_tool(QPointF())
            self.assertEqual(view.map_definitions[key]["starting_nation"], nation)
            view.map_definitions = {}
            view.click_border_tool(QPointF())
            self.assertEqual(view.map_definitions[key], {"starting_nation": nation})
        window.border_dock.hide()
        self.assertIsNone(view.border_tool)

    def test_border_review_flag_survives_reload_without_changing_verified_terrain(self):
        window = MainWindow()
        self.addCleanup(window.close)
        view, panel = window.map_view, window.border_editor
        key = ("Map 8", "FB-OF", 4, 49)
        view.board_records = {"Map 8": {"origin": (0, 0)}}
        terrain = {"review_status": "Verified", "surface": "Water", "terrain": ["Lake/Sea"], "unknown_field": 5}
        view.map_definitions = {key: terrain}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "review-flags.json"
            view.load_map_review_flags(path)
            panel.flag_button.click()
            with (patch.object(view, "find_hex_at", return_value={"key": key}),
                  patch.object(QInputDialog, "getMultiLineText", return_value=("Possible island on source artwork.", True)),
                  patch.object(view, "write_terrain_records") as terrain_save):
                view.click_border_tool(QPointF())
                terrain_save.assert_not_called()
            self.assertEqual(view.map_definitions[key], terrain)
            self.assertTrue(path.exists())
            self.assertEqual(len(view.overlay_paths("flag")[1]), 1)
            view.load_map_review_flags(path)
            self.assertEqual(panel.flags.currentData(), key)
            self.assertIn("Possible island", panel.flag_note.text())
            panel.resolve_flag.click()
            self.assertEqual(json.loads(path.read_text())["flags"], [])
            self.assertEqual(view.map_definitions[key]["review_status"], "Verified")

    def test_enclave_partial_fill_confirms_before_saving_verified_land_only(self):
        window = MainWindow()
        self.addCleanup(window.close)
        view, panel = window.map_view, window.border_editor
        land = ("Map 8", "FB-OF", 4, 49)
        skipped = ("Map 8", "FB-OF", 4, 50)
        view.board_records = {"Map 8": {"origin": (0, 0)}}
        view.map_definitions = {
            land: {"review_status": "Verified", "surface": "Land"},
            skipped: {"review_status": "Suggested", "surface": "Mixed land/water"},
        }
        panel.nation.setCurrentIndex(1)
        nation = panel.nation.currentData()
        panel.tool_buttons["enclave"].click()

        def preview(key, *, locate_issue, through_water, report_unverified):
            self.assertTrue(locate_issue and through_water)
            report_unverified((skipped,))
            view.border_issue = (land, 0, skipped)
            return {land}, ""

        with (patch.object(view, "find_hex_at", return_value={"key": land}),
              patch.object(view, "starting_region", side_effect=preview),
              patch.object(view, "write_terrain_records") as save,
              patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No) as confirm):
            view.click_border_tool(QPointF())
            save.assert_not_called()
            self.assertIn(view.mapped_hex_reference(skipped), panel.feedback.text())
            confirm.return_value = QMessageBox.StandardButton.Yes
            view.click_border_tool(QPointF())
            save.assert_called_once()
        self.assertEqual(view.map_definitions[land]["starting_nation"], nation)
        self.assertNotIn("starting_nation", view.map_definitions[skipped])
        self.assertIn("still need terrain review", panel.feedback.text())

    def test_nationality_brush_paints_independently_of_terrain_and_saves_on_release(self):
        window = MainWindow()
        self.addCleanup(window.close)
        view, panel = window.map_view, window.border_editor
        land = ("Map 8", "FB-OF", 4, 49)
        sea = ("Map 8", "FB-OF", 4, 50)
        view.board_records = {"Map 8": {"origin": (0, 0)}}
        view.map_definitions = {
            land: {"review_status": "Suggested", "surface": "Mixed land/water", "weather_zone": "CC16"},
            sea: {"review_status": "Verified", "surface": "Water"},
        }
        panel.nation.setCurrentIndex(panel.nation.findData("Sweden"))
        panel.tool_buttons["paint"].click()
        self.assertEqual(view.border_tool, "paint")
        with tempfile.TemporaryDirectory() as directory:
            view.terrain_brush_path = Path(directory) / "terrain.json"
            with (patch.object(view, "find_hex_at", side_effect=[{"key": land}, {"key": sea}]),
                  patch.object(view, "write_terrain_records", wraps=view.write_terrain_records) as save):
                QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton)
                save.assert_not_called()
                QTest.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton)
                save.assert_called_once()
            view.load_map_definitions(view.terrain_brush_path)
            self.assertEqual(view.map_definitions[land], {
                "review_status": "Suggested", "surface": "Mixed land/water", "weather_zone": "CC16", "starting_nation": "Sweden",
            })
            self.assertEqual(view.map_definitions[sea], {"review_status": "Verified", "surface": "Water", "starting_nation": "Sweden"})
            view.undo_terrain_brush()
            self.assertNotIn("starting_nation", view.map_definitions[land])
            self.assertNotIn("starting_nation", view.map_definitions[sea])

    def test_blank_territory_fill_saves_unreviewed_hexes_inside_painted_ring(self):
        window = MainWindow()
        self.addCleanup(window.close)
        view, panel = window.map_view, window.border_editor
        view.board_records = {"Map 5": {"origin": (12894, 8473), "size": (12895, 8000)}}
        start = ("Map 5", "HP-A", 10, 43)
        neighbors = {key for key, _ in view.movement_neighbors(start, {})}
        self.assertEqual(len(neighbors), 6)
        wet = min(neighbors)
        ring = (neighbors | {key for key, _ in view.movement_neighbors(wet, {})}) - {start, wet}
        view.map_definitions = {key: {"starting_nation": "Finland"} for key in ring}
        view.map_definitions[wet] = {"review_status": "Verified", "surface": "Water", "terrain": ["Lake/Sea"]}
        view.map_definitions[min(ring)]["starting_nation"] = "Soviet Union"
        panel.nation.setCurrentIndex(panel.nation.findData("Finland"))
        panel.tool_buttons["paintfill"].click()
        _, x, y = view.hex_key_geometry(start)
        with tempfile.TemporaryDirectory() as directory:
            view.terrain_brush_path = Path(directory) / "terrain.json"
            with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No) as confirm:
                view.click_border_tool(QPointF(x, y))
                self.assertIn("2 hexes", confirm.call_args.args[2])
                self.assertIn("even water", confirm.call_args.args[2])
                self.assertFalse(view.terrain_brush_path.exists())
                confirm.return_value = QMessageBox.StandardButton.Yes
                view.click_border_tool(QPointF(x, y))
            view.load_map_definitions(view.terrain_brush_path)
            self.assertEqual(view.map_definitions[start], {"starting_nation": "Finland"})
            self.assertEqual(view.map_definitions[wet], {
                "starting_nation": "Finland", "review_status": "Verified", "surface": "Water", "terrain": ["Lake/Sea"],
            })
            self.assertEqual(view.map_definitions[min(ring)], {"starting_nation": "Soviet Union"})
            view.undo_terrain_brush()
            self.assertNotIn(start, view.map_definitions)
            self.assertNotIn("starting_nation", view.map_definitions[wet])

    def test_konigsberg_display_fits_the_visible_part_of_its_original_hex(self):
        view = MapView()
        self.addCleanup(view.close)
        key = ('Map 8', 'FB-OF', 0, 47)
        _, x, y = view.hex_key_geometry(key)
        display = view.campaign_hex_display_area(key)
        self.assertEqual(view.canonical_hex_key(key), key)
        self.assertGreater(display.top(), y + 55)
        self.assertLess(abs(display.center().x() - x), 2)
        self.assertGreater(display.width(), 2)
        self.assertLess(display.width(), 20)
        self.assertEqual(view.campaign_hex_display_area(('Map 8', 'FB-OF', 4, 49)).width(), 80)

    def test_map_6_9_join_selects_the_same_printed_hex_on_both_boards(self):
        window = QMainWindow()
        self.addCleanup(window.close)
        view = MapView(window)
        window.setCentralWidget(view)
        view.board_records = {board: {"origin": (x, y), "size": (w, h)}
                              for board, _, x, y, w, h in barbarossa_boards}
        view.map_item = view.debug_marker = view.map_scene.addRect(0, 0, 1, 1)
        for north, south, reference in (
            (("Map 6", "FB-QG", 72, 2), ("Map 9", "FB-QG", 0, 2), "FB-QG:2000"),
            (("Map 6", "FB-RG", 71, 16), ("Map 9", "FB-RG", 0, 16), "FB-RG:0400"),
            (("Map 6", "FB-SG", 71, 49), ("Map 9", "FB-SG", 0, 49), "FB-SG:0700"),
        ):
            self.assertEqual(view.canonical_hex_key(north), south)
            self.assertEqual(view.canonical_hex_key(south), south)
            for fragment in (north, south):
                self.assertTrue(view.select_campaign_point(view.campaign_hex_display_area(fragment).center()))
                self.assertEqual(view.selected_hex_key, south)
                self.assertEqual(view.hex_reference(south), reference)
        for ghost in (("Map 6", "FB-QF", 72, 2), ("Map 6", "FB-RF", 71, 16), ("Map 6", "FB-SF", 71, 72)):
            self.assertFalse(is_playable_hex(*ghost))

    def test_corner_hex_shares_map_8_key_across_all_four_boards(self):
        view = MapView()
        self.addCleanup(view.close)
        target = ("Map 8", "FB-QG", 0, 100)
        for key in (("Map 5", "FB-QG", 72, 99), ("Map 6", "FB-QG", 72, 0), target, ("Map 9", "FB-QG", 0, 0)):
            self.assertEqual(view.mapped_hex_reference(key), "FB-QG:1800")
            self.assertEqual(view.canonical_hex_key(key), target)

    def test_map_3_printed_rh_boundary_and_legacy_keys(self):
        window = QMainWindow()
        self.addCleanup(window.close)
        view = MapView(window)
        window.setCentralWidget(view)
        view.board_records = {board: {"origin": (x, y), "size": (w, h)}
                              for board, _, x, y, w, h in barbarossa_boards}
        for legacy, target, number in (
            (("Map 3", "FB-QH", 56, 12), ("Map 3", "FB-RH", 56, 13), "FB-RH:0041"),
            (("Map 3", "FB-QH", 57, 11), ("Map 3", "FB-RH", 57, 12), "FB-RH:0040"),
            (("Map 3", "FB-QH", 57, 12), ("Map 3", "FB-RH", 57, 13), "FB-RH:0140"),
            (("Map 3", "FB-QH", 76, 12), ("Map 6", "FB-RH", 0, 13), "FB-RH:0021"),
            (("Map 3", "FB-RH", 56, 12), ("Map 3", "FB-QH", 56, 11), "FB-QH:2941"),
        ):
            with self.subTest(number=number):
                self.assertEqual(view.canonical_hex_key(legacy), target)
                self.assertEqual(view.canonical_hex_key(target), target)
                _, x, y = view.hex_key_geometry(legacy)
                if number == "FB-RH:0021":
                    # Select the visible fragment on each side of the board join.
                    self.assertEqual(view.canonical_hex_key(("Map 3", "FB-RH", 76, 13)), target)
                    y = 8465
                for point in (QPointF(x, y), view.campaign_hex_display_area(target).center()):
                    self.assertTrue(view.select_campaign_point(point, center=False))
                    self.assertEqual(view.selected_hex_key, target)
                    self.assertEqual(view.hex_reference(target), number)

    def test_northern_joins_share_keys_even_when_the_local_row_is_shifted(self):
        window = QMainWindow()
        self.addCleanup(window.close)
        view = MapView(window)
        window.setCentralWidget(view)
        view.board_records = {board: {"origin": (x, y), "size": (w, h)}
                              for board, _, x, y, w, h in barbarossa_boards}
        view.map_item = view.debug_marker = view.map_scene.addRect(0, 0, 1, 1)
        for north, south, reference in (
            (("Map 2", "FB-PH", 76, 66), ("Map 5", "FB-PH", 1, 65), "FB-PH:1421"),
            (("Map 2", "BK-TJ", 76, 17), ("Map 5", "BK-TJ", 0, 17), "BK-TJ:1007"),
            (("Map 3", "FB-QH", 76, 6), ("Map 6", "FB-QH", 1, 6), "FB-QH:2421"),
            (("Map 5", "FB-PG", 72, 70), ("Map 8", "FB-PG", 0, 71), "FB-PG:1900"),
            (("Map 5", "FB-PG", 72, 51), ("Map 8", "FB-PG", 0, 52), "FB-PG:0000"),
            (("Map 2", "FB-QH", 62, 100), ("Map 3", "FB-QH", 62, 0), "FB-QH:1835"),
            (("Map 5", "FB-QG", 23, 99), ("Map 6", "FB-QG", 23, 0), "FB-QG:1849"),
            (("Map 8", "FB-QF", 26, 100), ("Map 9", "FB-QF", 26, 1), "FB-QF:1825"),
            (("Map 11", "MN-QD", 47, 99), ("Map 12", "MN-QD", 47, 0), "MN-QD:1849"),
            (("Map 5", "FB-QH", 22, 100), ("Map 6", "FB-QH", 23, 0), "FB-QH:18-1"),
            (("Map 8", "FB-QF", 52, 100), ("Map 9", "FB-QF", 52, 1), "FB-QF:18-1"),
        ):
            with self.subTest(reference=reference):
                self.assertEqual(view.mapped_hex_reference(north), reference)
                for fragment in (north, south):
                    self.assertEqual(view.canonical_hex_key(fragment), south)
                    self.assertTrue(view.select_campaign_point(view.campaign_hex_display_area(fragment).center()))
                    self.assertEqual(view.selected_hex_key, south)
                    self.assertEqual(view.hex_reference(south), reference)
        for overlay in (("Map 5", "FB-OG", 71, 51), ("Map 8", "FB-OG", 0, 52)):
            self.assertEqual(view.canonical_hex_key(overlay), ("Map 8", "FB-PG", 0, 52))

    def test_legacy_save_keeps_counters_from_both_halves_of_a_join(self):
        window = QMainWindow()
        self.addCleanup(window.close)
        view = MapView(window)
        window.setCentralWidget(view)
        view.board_records = {board: {"origin": (x, y), "size": (w, h)}
                              for board, _, x, y, w, h in barbarossa_boards}
        view.map_item = view.debug_marker = view.map_scene.addRect(0, 0, 1, 1)
        north = ("Map 3", "FB-QH", 76, 6)
        south = ("Map 6", "FB-QH", 1, 6)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pixmap = QPixmap(24, 24)
            pixmap.fill(Qt.GlobalColor.blue)
            self.assertTrue(pixmap.save(str(root / "counter.png")))
            view.counter_project_dir = root
            save = root / "legacy-join.json"
            with patch.object(view, "canonical_hex_key", side_effect=tuple):
                ids = []
                for key in (north, south):
                    view.hexes[key] = view.movement_hex_record(key)
                    view.selected_hex_key = key
                    ids.append(view.place_counter({"type_id": "fixture", "name": "Fixture", "image_path": "counter.png"}))
                view.save_campaign(save)
            with patch.object(view, "load_campaign"):
                view.load_campaign_save(save, root)
            self.assertNotIn(north, view.hexes)
            self.assertEqual({uid: view.units[uid]["hex_key"] for uid in ids}, dict.fromkeys(ids, south))
            self.assertTrue(view.undo_counter_action())
            self.assertEqual(view.units[ids[0]]["hex_key"], south)
            self.assertNotIn(ids[1], view.units)
            self.assertTrue(view.redo_counter_action())
            self.assertEqual(view.units[ids[1]]["hex_key"], south)

    def test_konigsberg_stack_uses_normal_counter_width_and_spacing(self):
        view = MapView()
        self.addCleanup(view.close)
        key = ('Map 8', 'FB-OF', 0, 47)
        for i, size in enumerate((24, 48)):
            unit_id = str(i)
            view.units[unit_id] = {'hex_key': key, 'stack_order': i}
            pixmap = QPixmap(size, size)
            pixmap.fill(Qt.GlobalColor.blue)
            view.unit_items[unit_id] = view.map_scene.addPixmap(pixmap)

        view.layout_stack(key)

        bottom, top = view.unit_items.values()
        self.assertEqual(bottom.pos(), view.campaign_hex_display_area(key).center())
        self.assertEqual(top.pos() - bottom.pos(), QPointF(6, -6))
        self.assertEqual(bottom.sceneBoundingRect().width(), 80)
        self.assertEqual(top.sceneBoundingRect().width(), 80)
        self.assertGreater(top.zValue(), bottom.zValue())

    def test_opening_choice_distinguishes_unknown_and_prohibited_borders(self):
        view = MapView()
        self.addCleanup(view.close)
        key = ('Map 8', 'FB-OF', 4, 49)
        view.board_records = {'Map 8': {}}
        terrain = {'surface': 'Land', 'terrain': ['Clear'], 'terrain_review_status': 'Verified',
                   'hexsides': {'0': {'border': 'International Border'}}}
        view.map_definitions[key] = terrain
        option = {'hex': key, 'reference': 'OF:1446',
                  'required_border': {'edge': 0, 'type': 'International Border'}}
        counter = {'counter_category': 'Ground unit', 'unit_type': 'Infantry', 'unit_size': 'Regiment',
                   'review_status': 'Verified', 'faces': {'front': {'status': 'Full strength'}}}
        status, reason = view.opening_destination_status(option, counter, {}, 'front', 'axis')
        self.assertEqual(status, 'Review')
        self.assertIn('border on hexside 0 needs verification', reason)
        terrain['review_status'] = 'Verified'
        self.assertEqual(view.opening_destination_status(option, counter, {}, 'front', 'axis')[0], 'Ready')
        terrain['hexsides']['0']['border'] = 'None'
        self.assertEqual(view.opening_destination_status(option, counter, {}, 'front', 'axis')[0], 'Prohibited')

    def test_sparse_review_hexsides_load_and_round_trip_without_inventing_fields(self):
        key = ('Map 2', 'HP-ZF', 27, 63)
        sides = {'2': {'border': 'International Border'},
                 '4': {'waterway': 'Wadi', 'source_note': {'manual': True}},
                 '5': {'waterway': 'None', 'navigation': 'Not navigable'}}
        view = MapView()
        self.addCleanup(view.close)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'terrain.json'
            data = {'format': 'tsww-barbarossa-map-terrain', 'version': 1,
                    'hexes': [{'key': key, 'properties': {
                        'hexsides': sides, 'terrain_review_status': 'Verified',
                    }}]}
            path.write_text(json.dumps(data), encoding='utf-8')
            before = path.read_bytes()
            view.load_map_definitions(path)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(view.map_definitions[key]['hexsides'], sides)
            view.terrain_brush_path = path
            view.write_terrain_records(view.map_definitions)
            self.assertEqual(json.loads(path.read_bytes())['hexes'][0]['properties']['hexsides'], sides)

            sides['2']['waterway'] = None
            path.write_text(json.dumps(data), encoding='utf-8')
            invalid = path.read_bytes()
            with self.assertRaisesRegex(ValueError, r"Invalid waterway .* side 2: None"):
                view.load_map_definitions(path)
            with self.assertRaisesRegex(ValueError, "Reload Map Data"):
                view.write_terrain_records(view.map_definitions)
            self.assertEqual(path.read_bytes(), invalid)

    def test_stale_terrain_and_transport_writes_preserve_newer_files(self):
        view = MapView()
        self.addCleanup(view.close)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            view.terrain_brush_path = root / 'terrain.json'
            view.transport_path = root / 'transport.json'
            documents = (
                (view.terrain_brush_path, 'map-terrain', 'hexes', view.load_map_definitions,
                 lambda: view.write_terrain_records(view.map_definitions)),
                (view.transport_path, 'transport', 'connections',
                 lambda path: view.load_transport_connections(), view.save_transport_connections),
            )
            for path, kind, field, load, save in documents:
                with self.subTest(kind=kind):
                    data = {'format': f'tsww-barbarossa-{kind}', 'version': 1, field: []}
                    path.write_text(json.dumps(data), encoding='utf-8')
                    load(path)
                    newer = json.dumps(data, indent=4).encode('utf-8')
                    path.write_bytes(newer)
                    with self.assertRaisesRegex(ValueError, "Reload Map Data"):
                        save()
                    self.assertEqual(path.read_bytes(), newer)
                    load(path)
                    save()
                    self.assertEqual(json.loads(path.read_bytes()), data)

    def test_atomic_map_write_retries_temporary_lock_and_still_checks_for_newer_data(self):
        view = MapView()
        self.addCleanup(view.close)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "terrain.json"
            path.write_text('{"format":"tsww-barbarossa-map-terrain","version":1,"hexes":[]}', encoding="utf-8")
            view.load_map_definitions(path)
            original_replace = Path.replace
            lock = PermissionError("File is in use")
            lock.winerror = 32
            attempts = []

            def replace_once_locked(source, target):
                attempts.append(source)
                if len(attempts) == 1:
                    raise lock
                return original_replace(source, target)

            with patch.object(Path, "replace", replace_once_locked):
                view._terrain_snapshot = view._write_mapping_file(path, {"new": True}, view._terrain_snapshot)
            self.assertEqual(len(attempts), 2)
            self.assertEqual(json.loads(path.read_bytes()), {"new": True})

            def replace_after_external_edit(source, target):
                target.write_text('{"external": true}', encoding="utf-8")
                raise lock

            with patch.object(Path, "replace", replace_after_external_edit):
                with self.assertRaisesRegex(ValueError, "Reload Map Data"):
                    view._write_mapping_file(path, {"new": False}, view._terrain_snapshot)
            self.assertEqual(json.loads(path.read_bytes()), {"external": True})
            self.assertEqual(list(path.parent.glob("*.tmp")), [])

    def test_draft_and_legacy_statuses_survive_editor_and_temp_save(self):
        key = ('Map 2', 'HP-ZF', 27, 63)
        view = MapView()
        editor = TerrainEditor()
        try:
            for status in ('In progress', 'Suggested', 'Verified', 'Unknown'):
                props = {'review_status': status, 'terrain': ['Glacier'],
                         'future_field': {'keep': True}}
                data = {'format': 'tsww-barbarossa-map-terrain', 'version': 1,
                        'hexes': [{'key': list(key), 'properties': props}]}
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / 'terrain.json'
                    path.write_text(json.dumps(data), encoding='utf-8')
                    before = path.read_bytes()
                    view.load_map_definitions(path)
                    self.assertEqual(path.read_bytes(), before)
                    editor.show_hex('HP-ZF:2628', view.map_definitions[key])
                    self.assertEqual(editor.review_status.currentText(), status)
                    view.terrain_brush_path = path
                    view.write_terrain_records(view.map_definitions)
                    saved = json.loads(path.read_text())['hexes'][0]['properties']
                    self.assertEqual(saved, props)
        finally:
            editor.close()
            view.close()

    def test_terrain_and_transport_drafts_render_amber_verified_green(self):
        view = MapView()
        key = ('Map 2', 'HP-ZF', 27, 63)
        region = next(r for r in barbarossa_grids['Map 2']['regions'] if r['name']=='HP-ZF')
        x, y = hex_center(region['grid'], key[2], key[3])
        view.board_records = {'Map 2': {'origin': (0, 0)}}
        try:
            for transport in (False, True):
                for status in ('In progress', 'Suggested', 'Verified', 'Terrain component verified'):
                    if transport and status in ('Suggested', 'Terrain component verified'):
                        continue
                    view.review_overlay_enabled = not transport
                    view.transport_review_overlay_enabled = transport
                    view.map_definitions = {key: {'review_status': status,
                                                 'transport_review_status': status}}
                    if status == 'Terrain component verified':
                        view.map_definitions[key] = {'review_status': 'Suggested',
                                                     'terrain_review_status': 'Verified'}
                    canvas = QImage(300, 300, QImage.Format.Format_RGB32)
                    canvas.fill(QColor('white'))
                    painter = QPainter(canvas)
                    painter.translate(150-x, 150-y)
                    view.drawForeground(painter, QRectF(x-150, y-150, 300, 300))
                    painter.end()
                    color = canvas.pixelColor(150, 150)
                    if status in ('Verified', 'Terrain component verified'):
                        self.assertGreater(color.green(), color.red())
                        self.assertGreater(color.green(), color.blue())
                    else:
                        self.assertGreater(color.red(), color.green())
                        self.assertGreater(color.green(), color.blue())
        finally:
            view.close()

    def test_reload_updates_reviews_and_replaces_transport_items(self):
        window = QMainWindow()
        view = MapView(window)
        window.map_view = view
        source = ('Map 8', 'FB-QE', 54, 92)
        target = ('Map 8', 'FB-QE', 54, 93)
        view.board_records = {'Map 8': {}}
        with tempfile.TemporaryDirectory() as folder:
            window.terrain_path = Path(folder) / 'terrain.json'
            view.transport_path = Path(folder) / 'transport.json'
            window.terrain_path.write_text(json.dumps({
                'format': 'tsww-barbarossa-map-terrain', 'version': 1,
                'hexes': [{'key': source, 'properties': {'terrain_review_status': 'Verified'}}],
            }), encoding='utf-8')
            transport = {
                'format': 'tsww-barbarossa-transport', 'version': 1,
                'connections': [{'source_key': source, 'target_key': target,
                                 'source_side': 1, 'target_side': 4, 'type': 'Broad Gauge High Cap RR'}],
            }
            view.transport_path.write_text(json.dumps(transport), encoding='utf-8')
            MainWindow.reload_map_data(window)
            self.assertEqual(view.map_definitions[source]['terrain_review_status'], 'Verified')
            self.assertEqual(len(view.transport_segments), 1)
            item = next(iter(view.transport_segments.values()))['item']
            self.assertIsInstance(item, TransportStroke)
            self.assertTrue(item.pen().isCosmetic())
            self.assertEqual(item.acceptedMouseButtons(), Qt.MouseButton.NoButton)
            self.assertTrue(item.isVisible())
            view.set_transport_lines_visible(False)
            self.assertFalse(item.isVisible())
            view.set_transport_lines_visible(True)
            self.assertTrue(item.isVisible())
            view.save_transport_connections()
            saved_connections = json.loads(view.transport_path.read_bytes())["connections"]
            self.assertEqual(len(saved_connections), 1)
            self.assertEqual(saved_connections[0]["type"], "Broad Gauge High Cap RR")

            transport['connections'] = []
            view.transport_path.write_text(json.dumps(transport), encoding='utf-8')
            MainWindow.reload_map_data(window)
            self.assertEqual(view.transport_segments, {})
            self.assertIsNone(item.scene())
        window.close()

    def test_legend_tracks_visible_layers_and_stays_fixed_during_pan(self):
        view = MapView()
        view.resize(760, 550)
        view.board_records = {'Map 2': {'origin': (0, 0)}}
        view.setSceneRect(0, 0, 1600, 1400)
        view.set_transport_review_overlay(True)
        view.show()
        try:
            self.app.processEvents()
            self.assertTrue(view.map_legend.isVisible())
            self.assertIn('Verified · no saved routes', view.map_legend.accessibleDescription())
            before = view.map_legend.pos()
            view.horizontalScrollBar().setValue(200)
            self.app.processEvents()
            self.assertEqual(view.map_legend.pos(), before)
            view.set_transport_review_overlay(False)
            self.app.processEvents()
            self.assertTrue(view.map_legend.isHidden())
        finally:
            view.close()

    def test_ownership_overlay_reads_campaign_records_and_updates_after_change(self):
        view = MapView()
        key = ('Map 2', 'HP-ZF', 27, 63)
        view.board_records = {'Map 2': {'origin': (0, 0)}}
        view.hexes = {key: {'owner_side': 'axis'}}
        view.map_definitions = {key: {'starting_nation': 'Soviet Union'}}
        self.addCleanup(view.close)

        def sides():
            return [style for style, _, _ in view.overlay_paths('ownership')[1]]

        self.assertEqual(sides(), ['axis'])
        change = {'key': key, 'before': 'axis', 'after': 'allied'}
        view.apply_hex_ownership([change], 'after')
        self.assertEqual(sides(), ['allied'])
        view.apply_hex_ownership([change], 'before')
        self.assertEqual(sides(), ['axis'])
