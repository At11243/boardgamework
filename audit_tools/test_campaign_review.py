import json
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter, QPen

from audit_tools.campaign_review import (
    join_transport_hints, make_review_row, pending_components, record_verified_transport, record_verified_terrain_component,
)
from audit_tools.campaign_transport import completed_sheet
from audit_tools.verify_open_water_terrain import water_core, water_side
from audit_tools.verify_open_water_transport import clean_perimeter
from audit_tools.verify_native_land import BACKGROUND, GRASS, steppe_pixels
from audit_tools.verify_plain_land_transport import clean_edge, clean_vertex
from maps.artwork_symbols import DARK_WATER, OPEN_WATER


class CampaignReviewTests(unittest.TestCase):
    def test_steppe_requires_grass_and_rejects_a_competing_terrain_symbol(self):
        pixels = np.tile(BACKGROUND, (100, 100, 1))
        box = (0, 0, 100, 100)
        vertices = [(0, 0), (100, 0), (100, 100), (0, 100)]
        self.assertFalse(steppe_pixels(pixels, box, vertices))
        for y, x in ((34, 22), (35, 71), (75, 22), (73, 74)):
            pixels[y:y + 2, x:x + 3] = GRASS[0]
        pixels[52, 15:85] = (29, 31, 28)
        self.assertTrue(steppe_pixels(pixels, box, vertices))
        pixels[75, 75] = OPEN_WATER
        self.assertFalse(steppe_pixels(pixels, box, vertices))

    def test_open_water_perimeter_rejects_ink_near_an_edge_or_vertex(self):
        center = np.array([100, 100])
        vertices = np.array([[100, 60], [135, 80], [135, 120], [100, 140], [65, 120], [65, 80]])
        image = QImage(200, 200, QImage.Format.Format_RGB32)
        image.fill(QColor(*OPEN_WATER))
        painter = QPainter(image)
        painter.setPen(QPen(QColor(0, 0, 0), 1))
        for i in range(6):
            painter.drawLine(QPointF(*vertices[i - 1]), QPointF(*vertices[i]))
        painter.end()
        self.assertTrue(clean_perimeter(image, center, vertices))
        for x, y in ((129, 100), (94, 58)):
            marked = image.copy()
            marked.setPixelColor(x, y, QColor(29, 31, 28))
            self.assertFalse(clean_perimeter(marked, center, vertices))

    def test_water_terrain_allows_dark_zone_and_number_but_rejects_land(self):
        pixels = np.tile(OPEN_WATER, (100, 100, 1))
        inset = np.ones((100, 100), dtype=bool)
        pixels[:, 17:24] = DARK_WATER
        pixels[15:19, 40:60] = (17, 99, 136)
        self.assertTrue(water_core(pixels, inset))
        land = (197, 197, 162)
        pixels[15, 45] = land
        self.assertFalse(water_core(pixels, inset))
        pixels[15, 45] = OPEN_WATER
        pixels[45, 45] = land
        self.assertFalse(water_core(pixels, inset))

    def test_water_side_checks_the_current_hex_and_the_printed_grid(self):
        strip = np.tile(OPEN_WATER, (33, 90, 1))
        self.assertFalse(water_side(strip))
        strip[:16] = (197, 197, 162)
        strip[16] = (0, 0, 0)
        self.assertTrue(water_side(strip))
        strip[27, 44] = (197, 197, 162)
        self.assertFalse(water_side(strip))

    def test_water_terrain_plan_leaves_transport_and_details_pending(self):
        key = ('Map 9', 'FB-SE', 22, 64)
        row = {"key": key, "pending": pending_components({}), "review_priority": 2,
               "terrain_suggestion": {"surface": "Water"}, "edges": [{"side": 0, "suggestion": "Deferred"}]}
        queue = {"hexes": [row], "boards": {"Map 9": {"terrain": 1, "transport": 1, "details": 1, "pending": 1}}}
        record_verified_terrain_component(queue, {key})
        self.assertEqual(row['pending'], {'terrain': False, 'details': True, 'transport': True})
        self.assertNotIn('terrain_suggestion', row)
        self.assertEqual(queue['boards']['Map 9'], {'terrain': 0, 'transport': 1, 'details': 1, 'pending': 1})

    def test_resume_only_reuses_a_complete_sheet(self):
        keys = [("Map 9", "FB-SE", 22, 64), ("Map 9", "FB-SE", 22, 65)]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "proposals.json"
            model = b"{}"
            path.with_name("models.json").write_bytes(model)
            fingerprints = [sha256(model).hexdigest(), "crossing-model-hash"]
            report = {"status": "review_required", "crossing_cnn_sha256": fingerprints[1]}
            path.write_text('{"hexes":[', encoding="utf-8")
            self.assertIsNone(completed_sheet(path, keys, fingerprints))
            path.write_text(json.dumps({**report, "hexes": [{"key": keys[0]}]}))
            self.assertIsNone(completed_sheet(path, keys, fingerprints))
            path.write_text(json.dumps({**report, "hexes": [{"key": key} for key in keys]}))
            self.assertIsNotNone(completed_sheet(path, keys, fingerprints))
            self.assertIsNone(completed_sheet(path, keys, [*fingerprints, "missing-rail-model"]))

    def test_review_queue_keeps_details_after_component_verification(self):
        key = ["Map 9", "FB-SE", 22, 64]
        pending = pending_components({"terrain_review_status": "Verified"})
        row = make_review_row(key, pending, {"surface": "Land", "terrain": ["Desert"],
                                            "transport_sides": {"4": "Track"}})
        queue = {"hexes": [row], "boards": {"Map 9": {"transport": 1, "pending": 1, "fully_reviewed": 0}}}
        record_verified_transport(queue, {tuple(key)})
        self.assertEqual(row["pending"], {"terrain": False, "details": True, "transport": False})
        self.assertEqual(queue["hexes"], [row])
        self.assertEqual(row["edges"], [])
        self.assertEqual(queue["boards"]["Map 9"], {"transport": 0, "pending": 1, "fully_reviewed": 0})

    def test_model_disagreement_and_unread_sides_stay_open(self):
        key = ["Map 9", "FB-SE", 22, 64]
        row = make_review_row(key, pending_components({}), {
            "surface": "Land", "terrain": ["Desert"], "transport_sides": {"4": "Track"}})
        model = {"hexes": [{"key": key, "edges": [
            {"side": 4, "suggestion": "No crossing"}, {"side": 1, "suggestion": "Crossing"}
        ]}]}
        join_transport_hints([row], model)
        edges = {edge["side"]: edge for edge in row["edges"]}
        self.assertEqual(edges[4]["review_reason"], "Native scan and transport model disagree")
        self.assertEqual(edges[2]["review_reason"], "Edge artwork unavailable to the model")
        self.assertEqual(edges[1]["suggestion"], "Crossing")
        self.assertEqual(row["transport_model_sides"], [1, 4])
        self.assertTrue(row["pending"]["transport"])

    def test_transport_edge_requires_uniform_approaches_and_a_thin_grid(self):
        paint = np.array([219, 205, 148])
        strip = np.tile(paint, (21, 60, 1))
        strip[9:11] = paint // 4
        self.assertTrue(clean_edge(strip, paint))
        strip[2:19, 20] = paint // 4
        self.assertFalse(clean_edge(strip, paint))
        strip[:, 20] = paint
        strip[7:14, 20] = paint // 4
        self.assertFalse(clean_edge(strip, paint))

    def test_transport_vertex_rejects_a_mark_between_grid_lines(self):
        paint = np.array([219, 205, 148])
        image = QImage(40, 40, QImage.Format.Format_RGB32)
        image.fill(QColor(*map(int, paint)))
        center = np.array([20, 20])
        corners = np.array([[20, 20], [32, 20], [20, 8]])
        painter = QPainter(image)
        painter.setPen(QPen(QColor(29, 31, 28), 1))
        painter.drawLine(QPointF(20, 20), QPointF(32, 20))
        painter.drawLine(QPointF(20, 20), QPointF(20, 8))
        painter.end()
        self.assertTrue(clean_vertex(image, center, [corners], paint))
        image.setPixelColor(23, 24, QColor(29, 31, 28))
        self.assertFalse(clean_vertex(image, center, [corners], paint))
