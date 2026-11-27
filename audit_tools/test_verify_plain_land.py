from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from audit_tools.verify_plain_land import VERSION, apply_plan, uniform_land


class PlainLandTests(unittest.TestCase):
    def test_uniform_crop_requires_all_six_printed_sides(self):
        vertices = [(50, 5), (88, 25), (88, 72), (50, 95), (12, 72), (12, 25)]
        edges = list(zip(vertices, [*vertices[1:], vertices[0]]))
        geometry = {"bbox": (0, 0, 100, 100), "vertices": vertices}
        image = QImage(100, 100, QImage.Format.Format_RGB32)
        image.fill(QColor(219, 205, 148))
        painter = QPainter(image)
        painter.setPen(QPen(QColor(29, 31, 28), 2))
        for a, b in edges[:-1]:
            painter.drawLine(QPointF(*a), QPointF(*b))
        painter.end()
        with patch("audit_tools.verify_plain_land.crop_hex", return_value=(image, None, geometry)):
            self.assertIsNone(uniform_land(image, ("Map 9", "FB-SE", 10, 12)))
            painter = QPainter(image)
            painter.setPen(QPen(QColor(29, 31, 28), 2))
            a, b = edges[-1]
            painter.drawLine(QPointF(*a), QPointF(*b))
            painter.end()
            self.assertEqual(uniform_land(image, ("Map 9", "FB-SE", 10, 12)), "Desert")

    def test_component_save_leaves_other_reviews_and_transport_alone(self):
        with TemporaryDirectory() as folder:
            terrain = Path(folder) / "map_terrain.json"
            transport = terrain.with_name("map_transport.json")
            backup = terrain.with_name("pilot.zip")
            key = ["Map 9", "FB-SE", 10, 12]
            raw = json.dumps({"hexes": [{"key": key, "properties": {
                "review_status": "Unknown", "transport_review_status": "Unknown", "future": {"keep": True}
            }}]}).encode()
            links = b'{"connections":[]}'
            terrain.write_bytes(raw)
            transport.write_bytes(links)
            accepted = [{"key": key, "terrain": "Desert"}]
            plan = {"version": VERSION, "board": "Map 9", "terrain_sha256": sha256(raw).hexdigest(),
                    "transport_sha256": sha256(links).hexdigest(), "accepted": accepted}
            with patch("audit_tools.verify_plain_land.preview", return_value={"accepted": accepted}):
                self.assertEqual(apply_plan(plan, terrain, transport, backup), 1)
            saved = json.loads(terrain.read_bytes())["hexes"][0]["properties"]
            self.assertEqual(saved, {"review_status": "Unknown", "transport_review_status": "Unknown",
                                     "future": {"keep": True}, "surface": "Land", "terrain": ["Desert"],
                                     "terrain_review_status": "Verified",
                                     "terrain_component_verification_source": VERSION})
            self.assertEqual(transport.read_bytes(), links)
            with ZipFile(backup) as archive:
                self.assertEqual(archive.read(terrain.name), raw)
                self.assertEqual(archive.read(transport.name), links)
