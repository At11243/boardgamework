from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from audit_tools.verify_water_transport import VERSION, apply_plan


class VerifyWaterTransportTests(unittest.TestCase):
    def test_apply_preserves_terrain_and_transport_links_and_backs_up(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            terrain = root / "map_terrain.json"
            links = root / "map_transport.json"
            backup = root / "backup.zip"
            key = ("Map 2", "FB-PH", 55, 51)
            original = {"key": key, "properties": {"terrain": ["Lake/Sea"], "surface": "Water",
                                                  "review_status": "Verified", "weather_zone": "SA"}}
            untouched = {"key": ["Map 2", "FB-PH", 55, 52], "properties": {"future_field": "preserved"}}
            terrain.write_text(json.dumps({"hexes": [original, untouched]}))
            links.write_text('{"connections":[]}')
            raw, transport = terrain.read_bytes(), links.read_bytes()
            plan = {"version": VERSION, "terrain_sha256": sha256(raw).hexdigest(),
                    "transport_sha256": sha256(transport).hexdigest(), "accepted": [key]}
            with patch("audit_tools.verify_water_transport.preview", return_value={"accepted": [key]}):
                self.assertEqual(apply_plan(plan, terrain, links, backup), 1)
            saved = json.loads(terrain.read_bytes())["hexes"]
            self.assertEqual(saved[1], untouched)
            self.assertEqual(saved[0]["properties"], {**original["properties"],
                             "transport_review_status": "Verified", "transport_verification_source": VERSION})
            self.assertEqual(links.read_bytes(), transport)
            with ZipFile(backup) as zipped:
                self.assertEqual(zipped.read(terrain.name), raw)
                self.assertEqual(zipped.read(links.name), transport)
            with self.assertRaisesRegex(ValueError, "changed since preview"):
                apply_plan(plan, terrain, links, root / "unused.zip")
