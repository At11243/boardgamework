"""Map review status persistence and actual overlay colors, using synthetic data."""
import json
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMainWindow
from main import MainWindow
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import hex_center
from maps.map_view import MapView
from maps.map_layers import TransportStroke
from maps.terrain_editor import TerrainEditor


class MapReviewStatusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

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
