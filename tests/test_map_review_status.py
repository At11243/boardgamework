"""Map review status persistence and actual overlay colors, using synthetic data."""
import json
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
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
