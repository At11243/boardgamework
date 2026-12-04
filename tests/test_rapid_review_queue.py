from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygon
from PySide6.QtWidgets import QApplication
from maps.artwork_symbols import DARK_WATER, OPEN_WATER, hexside_river_candidate, port_symbol
from maps.label_reader import nearby_names
from maps.mapping_fields import invalidate_terrain_component
from rapid_map_reviewer import RapidMapReviewer, UNFINISHED_REVIEW, analyze_hex_complete, native_land_texture


class RapidReviewQueueTests(unittest.TestCase):
    def test_priority_file_sorts_groups_and_keeps_both_banks_of_one_finding(self):
        from rapid_map_reviewer import priority_findings
        a = ["Map 6", "FB-QG", 57, 11]
        b = ["Map 6", "FB-RG", 55, 12]
        file = {"status": "review_required", "groups": [
            {"priority": 4, "category": "rail_leaf_metadata", "items": [{"key": a, "missing": ["terrain"]}]},
            {"priority": 1, "category": "crossing_consistency", "items": [{"keys": [a, b]}]},
        ]}
        stops = priority_findings(file)
        self.assertEqual([s["priority"] for s in stops], [1, 4])
        self.assertEqual([end["ref"] for end in stops[0]["ends"]], ["FB-QG:2915", "FB-RG:0016"])
        self.assertIn("Missing terrain", stops[1]["note"])

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_native_land_texture_requires_positive_evidence(self):
        rows, cols = np.indices((40, 40)).reshape(2, -1)
        pixels = np.tile((197, 197, 162), (rows.size, 1))
        self.assertEqual(native_land_texture(pixels, rows, cols), "Clear")
        pixels[100] = (0, 111, 152)
        self.assertIsNone(native_land_texture(pixels, rows, cols))
        pixels[:] = (219, 205, 148)
        self.assertEqual(native_land_texture(pixels, rows, cols), "Desert")
        pixels[:] = (206, 204, 164)
        pixels[cols == 20] = (29, 31, 28)
        self.assertIsNone(native_land_texture(pixels, rows, cols))
        pixels[[3, 4, 43, 44, 1203, 1204, 1243, 1244]] = (128, 140, 105)
        self.assertEqual(native_land_texture(pixels, rows, cols), "Steppe")

    def test_native_terrain_keeps_woods_hills_and_lake_dots_together(self):
        image = QImage(240, 240, QImage.Format.Format_RGB32)
        image.fill(QColor(153, 157, 111))
        painter = QPainter(image)
        painter.fillRect(85, 105, 25, 34, QColor(27, 79, 22))
        painter.fillRect(130, 102, 8, 8, QColor(*OPEN_WATER))
        painter.fillRect(141, 130, 8, 8, QColor(*OPEN_WATER))
        painter.end()
        grid = {"x0": 120, "y0": 120, "dx": 120, "dy": 120, "sideways": True}
        result = analyze_hex_complete(image, grid, 0, 0)
        self.assertEqual(result["surface"], "Land")
        self.assertEqual(result["terrain"], ["Hills", "Woods", "Lakes"])

    def test_dark_sea_zone_stripe_does_not_turn_ocean_into_land(self):
        image = QImage(240, 240, QImage.Format.Format_RGB32)
        image.fill(QColor(*OPEN_WATER))
        painter = QPainter(image)
        painter.fillRect(105, 0, 21, 240, QColor(*DARK_WATER))
        painter.end()
        grid = {"x0": 120, "y0": 120, "dx": 120, "dy": 120, "sideways": True}
        result = analyze_hex_complete(image, grid, 0, 0)
        self.assertEqual(result["surface"], "Water")
        self.assertEqual(result["terrain"], ["Lake/Sea"])
        painter = QPainter(image)
        painter.fillRect(107, 181, 26, 14, QColor(197, 197, 162))
        painter.end()
        self.assertEqual(analyze_hex_complete(image, grid, 0, 0)["surface"], "Mixed land/water")

    def test_coastal_terrain_uses_land_paint_and_ignores_thin_sea_lettering(self):
        grid = {"x0": 120, "y0": 120, "dx": 120, "dy": 120, "sideways": True}
        image = QImage(240, 240, QImage.Format.Format_RGB32)
        image.fill(QColor(*OPEN_WATER))
        painter = QPainter(image)
        painter.fillRect(100, 90, 3, 44, QColor(197, 197, 162))
        painter.end()
        self.assertEqual(analyze_hex_complete(image, grid, 0, 0)["surface"], "Water")

        painter = QPainter(image)
        painter.fillRect(139, 102, 5, 38, QColor(0, 3, 0))
        painter.fillRect(140, 103, 3, 36, QColor(197, 197, 162))
        painter.end()
        self.assertEqual(analyze_hex_complete(image, grid, 0, 0)["surface"], "Mixed land/water")

        painter = QPainter(image)
        painter.fillRect(115, 155, 19, 24, QColor(183, 173, 129))
        painter.end()
        result = analyze_hex_complete(image, grid, 0, 0)
        self.assertEqual(result["surface"], "Mixed land/water")
        self.assertEqual(result["terrain"], ["Desert Hills"])

    def test_settlement_hints_use_marker_shape(self):
        grid = {"x0": 120, "y0": 120, "dx": 120, "dy": 120, "sideways": True}
        image = QImage(240, 240, QImage.Format.Format_RGB32)
        ground, ink = QColor(197, 197, 162), QColor(29, 31, 28)
        image.fill(ground)
        painter = QPainter(image)
        painter.fillRect(80, 115, 45, 7, ink)
        painter.end()
        self.assertIsNone(analyze_hex_complete(image, grid, 0, 0)["settlement_candidate"])

        image.fill(ground)
        painter = QPainter(image)
        painter.setPen(QPen(ink, 2))
        painter.drawPolygon(QPolygon([QPoint(100, 101), QPoint(112, 113),
                                      QPoint(100, 125), QPoint(88, 113)]))
        painter.end()
        self.assertEqual(analyze_hex_complete(image, grid, 0, 0)["settlement_candidate"], "Point of Interest")

        image.fill(ground)
        painter = QPainter(image)
        painter.setPen(ink)
        painter.setBrush(ink)
        painter.drawEllipse(90, 106, 20, 20)
        painter.end()
        self.assertEqual(analyze_hex_complete(image, grid, 0, 0)["settlement_candidate"], "Town")

        for marked, label in ((False, "Large Town"), (True, "Small City")):
            image.fill(ground)
            painter = QPainter(image)
            painter.setPen(QPen(ink, 2))
            painter.drawEllipse(QPoint(110, 115), 16, 16)
            if marked:
                painter.setBrush(ink)
                painter.drawEllipse(QPoint(110, 115), 8, 8)
            painter.end()
            self.assertEqual(analyze_hex_complete(image, grid, 0, 0)["settlement_candidate"], label)

        image.fill(ground)
        painter = QPainter(image)
        for y in range(97, 145, 4):
            for x in range(94, 146, 4):
                painter.fillRect(x, y, 2, 2, ink)
        painter.end()
        self.assertEqual(analyze_hex_complete(image, grid, 0, 0)["settlement_candidate"], "Major City")

    def test_port_classes_distinguish_anchor_frames(self):
        ink, ground = QColor(29, 31, 28), QColor(*OPEN_WATER)
        for label in ("Small Port", "General Port", "Large Port", "Great Port"):
            with self.subTest(label=label):
                image = QImage(100, 100, QImage.Format.Format_RGB888)
                image.fill(ground)
                painter = QPainter(image)
                if label == "Great Port":
                    painter.fillRect(33, 29, 35, 42, ink)
                elif label in ("General Port", "Large Port"):
                    painter.setPen(QPen(ink, 1, Qt.PenStyle.DashLine if label == "General Port" else Qt.PenStyle.SolidLine))
                    painter.drawRect(33, 29, 34, 41)
                anchor = ground if label == "Great Port" else ink
                painter.setPen(QPen(anchor, 2))
                painter.drawEllipse(QPoint(50, 35), 3, 3)
                painter.drawLine(44, 40, 56, 40)
                painter.drawLine(50, 39, 50, 65)
                painter.drawPolyline(QPolygon([QPoint(37, 53), QPoint(40, 56), QPoint(43, 60), QPoint(46, 62),
                                               QPoint(50, 64), QPoint(54, 62), QPoint(57, 60), QPoint(60, 56),
                                               QPoint(63, 53)]))
                painter.end()
                raw = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(100, image.bytesPerLine())
                array = raw[:, :300].reshape(100, 100, 3)
                self.assertEqual(port_symbol(array, np.ones((100, 100), dtype=bool))[0], label)

    def test_ocr_names_are_ranked_without_merging_hex_numbers(self):
        words = [
            {"line": 0, "text": "2040", "x": 0, "y": 30, "w": 45, "h": 18},
            {"line": 1, "text": "Novi", "x": 100, "y": 59, "w": 36, "h": 30},
            {"line": 1, "text": "Sad)", "x": 145, "y": 59, "w": 28, "h": 30},
            {"line": 2, "text": "Sremski", "x": 220, "y": 230, "w": 65, "h": 30},
        ]
        self.assertEqual(nearby_names(words, (35, 25), scale=3), ["Novi Sad", "Sremski"])

    def test_choosing_a_printed_port_name_only_edits_the_port_field(self):
        with patch.object(RapidMapReviewer, "load_saved_terrain"), patch.object(RapidMapReviewer, "load_saved_transport"):
            view = RapidMapReviewer()
        self.addCleanup(view.close)
        view.current_board_image = QImage(300, 300, QImage.Format.Format_RGB32)
        view.queue = [{"center": (150, 150), "pred": {"port_location": (120, 140)}}]
        view.settlement_name.setText("Existing settlement")
        with (patch("rapid_map_reviewer.read_map_names", return_value=["Printed harbor"]),
              patch("rapid_map_reviewer.QInputDialog.getItem", return_value=("Printed harbor", True)),
              patch.object(view, "write_all_records") as save):
            view.read_current_name("port")
        self.assertEqual(view.port_name.text(), "Printed harbor")
        self.assertEqual(view.settlement_name.text(), "Existing settlement")
        save.assert_not_called()

    def test_port_details_keep_separate_names_and_existing_metadata(self):
        with patch.object(RapidMapReviewer, "load_saved_terrain"), patch.object(RapidMapReviewer, "load_saved_transport"):
            view = RapidMapReviewer()
        self.addCleanup(view.close)
        key = ("Map 5", "HP-A", 10, 41)
        view.saved_records = {key: {"port": {"source": "user"}, "settlement": {"future": True}}}
        view.port_name.setText("Printed harbor")
        view.port_facilities.setCurrentText("Present")
        view.port_anchorage.setCurrentText("Unknown")
        view.port_naval_base_type.setText("2")
        view.port_shipbuilding_capacity.setText("C")
        item = {"key": key, "pred": {"terrain": ["Clear"], "surface": "Land"}}
        with patch.object(view, "mirror_hexside_to_neighbor"):
            props = view.build_props_from_pred(item, "Town", "Printed town", "Large Port", use_ui_sides=True)
        self.assertEqual(props["settlement"], {"type": "Town", "name": "Printed town", "future": True})
        self.assertEqual(props["port"], {"source": "user", "type": "Large Port", "name": "Printed harbor",
                                         "facilities": "Present", "anchorage": "Unknown",
                                         "naval_base_type": "2", "shipbuilding_capacity": "C"})

    def test_river_candidate_requires_continuity_and_two_land_banks(self):
        strip = np.full((41, 35, 3), (197, 197, 162), dtype=np.uint8)
        strip[17:24] = OPEN_WATER
        strip[20] = (29, 31, 28)
        self.assertEqual(hexside_river_candidate(strip, center=20), 6)
        coast = strip.copy()
        coast[:18] = OPEN_WATER
        self.assertEqual(hexside_river_candidate(coast, center=20), 0)
        stripe = strip.copy()
        stripe[17:24, :12] = (197, 197, 162)
        self.assertEqual(hexside_river_candidate(stripe, center=20), 0)

    def test_unresolved_terrain_requires_manual_selection(self):
        with patch.object(RapidMapReviewer, "load_saved_terrain"), patch.object(RapidMapReviewer, "load_saved_transport"):
            view = RapidMapReviewer()
        self.addCleanup(view.close)
        key = ("Map 5", "HP-A", 10, 41)
        view.saved_records = {}
        view.queue = [{"key": key, "pred": {"terrain": [], "surface": "Land"}}]
        with (patch("rapid_map_reviewer.QMessageBox.warning") as warning,
              patch.object(view, "update_saved_transport_for_hex") as transport,
              patch.object(view, "write_all_records") as write):
            view.accept_current_hex()
        warning.assert_called_once()
        transport.assert_not_called()
        write.assert_not_called()
        self.assertNotIn(key, view.saved_records)

    def test_board_suggestions_preserve_existing_data_and_skip_unresolved(self):
        with patch.object(RapidMapReviewer, "load_saved_terrain"), patch.object(RapidMapReviewer, "load_saved_transport"):
            view = RapidMapReviewer()
        self.addCleanup(view.close)
        unknown, draft, desert = [("Map 5", "HP-A", 10, i) for i in range(3)]
        view.current_board_id = "Map 5"
        view.all_board_predictions = [
            {"key": key, "pred": {"terrain": terrain, "surface": "Land"}}
            for key, terrain in [(unknown, []), (draft, ["Clear"]), (desert, ["Desert"])]
        ]
        prior = {"review_status": "In progress", "terrain": ["Woods"], "manual_field": 5}
        view.saved_records = {draft: prior.copy(), desert: {"transport_review_status": "Verified"}}
        with (patch("rapid_map_reviewer.QMessageBox.information"),
              patch.object(view, "rebuild_queue_from_cache"), patch.object(view, "write_all_records") as write):
            view.bulk_save_board()
        write.assert_called_once()
        self.assertNotIn(unknown, view.saved_records)
        self.assertEqual(view.saved_records[draft], prior)
        self.assertEqual(view.saved_records[desert], {"transport_review_status": "Verified",
                         "review_status": "Suggested", "surface": "Land", "terrain": ["Desert"]})

    def test_grid_terrain_review_keeps_details_and_transport_pending(self):
        with patch.object(RapidMapReviewer, "load_saved_terrain"), patch.object(RapidMapReviewer, "load_saved_transport"):
            view = RapidMapReviewer()
        self.addCleanup(view.close)
        key = ("Map 5", "HP-A", 10, 41)
        prior = {"review_status": "Unknown", "transport_review_status": "Verified",
                 "hexsides": {"2": {"waterway": "Unknown"}}, "port": {"type": "Unknown"}}
        item = {"key": key, "pred": {"terrain": ["Clear"], "surface": "Land", "transport_sides": {}}}
        view.saved_records = {key: prior.copy()}
        view.queue = [item]
        view.all_board_predictions = [item]
        with (patch.object(view, "move_queue"), patch.object(view, "write_all_records"),
              patch.object(view, "mirror_hexside_to_neighbor") as mirror, patch.object(view, "refresh_view")):
            view.accept_grid_page()
            view.rebuild_queue_from_cache()
        mirror.assert_not_called()
        self.assertEqual(view.saved_records[key], {**prior, "surface": "Land", "terrain": ["Clear"],
                                                   "terrain_review_status": "Verified"})
        self.assertEqual([row["key"] for row in view.queue], [key])
        amended = {**view.saved_records[key], "terrain": ["Steppe"]}
        invalidate_terrain_component(view.saved_records[key], amended)
        self.assertNotIn("terrain_review_status", amended)

    def test_campaign_priority_and_manual_component_reviews(self):
        with patch.object(RapidMapReviewer, "load_saved_terrain"), patch.object(RapidMapReviewer, "load_saved_transport"):
            view = RapidMapReviewer()
        self.addCleanup(view.close)
        plain, priority = ("Map 5", "HP-A", 9, 41), ("Map 5", "HP-A", 10, 41)
        prediction = {"terrain": ["Clear"], "surface": "Land", "transport_sides": {}}
        view.all_board_predictions = [{"key": key, "pred": prediction} for key in (plain, priority)]
        view.campaign_review_loaded = True
        view.model_proposals = {priority: {"review_priority": 2}}
        view.saved_records = {priority: {"port": {"type": "Small Port"}, "review_status": "In progress"}}
        view.terrain_checks["Clear"].setChecked(True)
        view.accept_terrain_btn.setEnabled(True)
        view.accept_transport_btn.setEnabled(True)
        with (patch.object(view, "write_all_records"), patch.object(view, "refresh_view"),
              patch.object(view, "update_saved_transport_for_hex") as save_links):
            view.rebuild_queue_from_cache()
            self.assertEqual([row["key"] for row in view.queue], [priority, plain])
            view.accept_terrain_component()
            save_links.assert_not_called()
            self.assertEqual(view.saved_records[priority]["terrain_review_status"], "Verified")
            self.assertNotIn("transport_review_status", view.saved_records[priority])
            view.accept_transport_component()
            save_links.assert_called_once()
        saved = view.saved_records[priority]
        self.assertEqual(saved["port"], {"type": "Small Port"})
        self.assertEqual(saved["review_status"], "In progress")
        self.assertEqual(saved["transport_review_status"], "Verified")
        self.assertEqual(view.queue[0]["key"], priority)

    def test_dino_proposals_require_current_snapshots_and_keep_edges_pending(self):
        from audit_tools.preview_dino_crossings import review_rows
        from audit_tools.review_training import edge_id

        quiet = ("Map 5", "HP-A", 10, 41)
        partial = ("Map 5", "HP-A", 10, 45)
        crossing = ("Map 5", "HP-A", 10, 49)
        edge_scores = {edge_id(key, side): -2.0 for key, count in ((quiet, 6), (partial, 5))
                       for side in range(count)}
        edge_scores[edge_id(crossing, 0)] = 2.5
        rows = review_rows([partial, crossing, quiet], edge_scores, 1.0, "quiet")
        self.assertEqual(rows[0]["key"], quiet)
        self.assertFalse(next(row for row in rows if row["key"] == partial)["model_quiet_candidate"])
        self.assertTrue(all(edge["suggestion"] == "Deferred" for row in rows for edge in row["edges"]))
        self.assertEqual(review_rows([quiet, crossing], edge_scores, 1.0, "crossings")[0]["key"], crossing)

        with patch.object(RapidMapReviewer, "load_saved_terrain"), patch.object(RapidMapReviewer, "load_saved_transport"):
            view = RapidMapReviewer()
        self.addCleanup(view.close)
        view.blind_review = False
        with TemporaryDirectory() as folder:
            root = Path(folder)
            view.terrain_path, view.transport_path = root / "terrain.json", root / "transport.json"
            for path in (view.terrain_path, view.transport_path):
                path.write_bytes(b"original")
            proposal = root / "dino.json"
            proposal.write_text(json.dumps({
                "status": "review_required", "campaign_review": 1, "dino_crossing_review": 1,
                "terrain_sha256": sha256(b"original").hexdigest(), "transport_sha256": sha256(b"original").hexdigest(),
                "hexes": rows,
            }), encoding="utf-8")
            with (patch("rapid_map_reviewer.QFileDialog.getOpenFileName", return_value=(str(proposal), "")),
                  patch("rapid_map_reviewer.QMessageBox.warning") as warning,
                  patch.object(view, "rebuild_queue_from_cache"), patch.object(view, "write_all_records") as save):
                view.load_model_proposals()
                self.assertTrue(view.model_proposals[quiet]["model_quiet_candidate"])
                warning.assert_not_called()
                view.transport_path.write_bytes(b"newer")
                view.model_proposals = {}
                view.load_model_proposals()
                self.assertFalse(view.model_proposals)
                self.assertIn("older map save", warning.call_args.args[2])
                save.assert_not_called()

    def test_unfinished_queue_includes_water_and_independent_statuses(self):
        with patch.object(RapidMapReviewer, "load_saved_terrain"), patch.object(RapidMapReviewer, "load_saved_transport"):
            view = RapidMapReviewer()
        self.addCleanup(view.close)
        keys = [("Map 5", "HP-A", 10, i) for i in range(4)]
        view.saved_records = {
            keys[0]: {"review_status": "Verified", "transport_review_status": "Verified"},
            keys[1]: {"review_status": "In progress"},
            keys[2]: {"review_status": "Verified", "terrain": ["Lake/Sea"], "manual_field": "keep"},
        }
        view.all_board_predictions = [{"key": key, "pred": {"surface": "Water", "terrain": ["Lake/Sea"]}}
                                      for key in keys]
        with patch.object(view, "refresh_view"):
            view.rebuild_queue_from_cache()
            self.assertEqual(view.filter_combo.currentIndex(), UNFINISHED_REVIEW)
            self.assertEqual([row["key"] for row in view.queue], keys[1:])
            view.index = 1
            prior = deepcopy(view.saved_records[keys[2]])
            with patch.object(view, "update_saved_transport_for_hex") as review, patch.object(view, "write_all_records"):
                view.accept_current_hex()
            review.assert_called_once()
            self.assertEqual(view.saved_records[keys[2]], {**prior, "transport_review_status": "Verified"})
            self.assertEqual([row["key"] for row in view.queue], [keys[1], keys[3]])

    def test_round_trip_preserves_unrelated_mapping_data(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            terrain_path = root / "map_terrain.json"
            transport_path = root / "map_transport.json"
            terrain = {"format": "tsww-barbarossa-map-terrain", "version": 1, "future": 5, "hexes": [
                {"key": ["Map 5", "HP-A", 10, 41], "future_row": "keep",
                 "properties": {"hexsides": {"0": {"waterway": "None"}}}},
            ]}
            transport = {"format": "tsww-barbarossa-transport", "version": 1, "future": [1], "connections": []}
            terrain_path.write_text(json.dumps(terrain), encoding="utf-8")
            transport_path.write_text(json.dumps(transport), encoding="utf-8")
            with patch("rapid_map_reviewer.project_dir", root):
                view = RapidMapReviewer()
                self.addCleanup(view.close)
                view.write_all_records()
            self.assertEqual(json.loads(terrain_path.read_text()), terrain)
            self.assertEqual(json.loads(transport_path.read_text()), transport)
            self.assertEqual(len(list((root / "mapping_backups").glob("*.zip"))), 1)
