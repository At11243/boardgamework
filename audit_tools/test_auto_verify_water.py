import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from audit_tools.auto_verify_water import VERSION, WATER, apply_plan, plain_water, sha256


class AutoVerifyWaterTests(unittest.TestCase):
    def test_open_water_rejects_artwork_other_than_digit_band(self):
        pixels = np.tile(WATER, (150, 130, 1))
        mask = np.ones((150, 130), dtype=bool)
        pixels[24:36, 50:54] = 0
        self.assertTrue(plain_water(pixels, mask))
        pixels[80, 40] = [202, 194, 140]
        self.assertFalse(plain_water(pixels, mask))
        pixels[80, 40] = WATER
        pixels[24, 51] = [20, 80, 140]
        self.assertFalse(plain_water(pixels, mask))

    def test_open_water_defers_superhex_strokes_and_map_lettering(self):
        pixels = np.tile(WATER, (150, 130, 1))
        mask = np.ones((150, 130), dtype=bool)
        pixels[72:75, 10:120] = 0
        self.assertFalse(plain_water(pixels, mask))
        pixels[72:75, 10:120] = WATER
        pixels[16:32, 15:20] = 0
        pixels[16:21, 15:29] = 0
        self.assertFalse(plain_water(pixels, mask))

    def test_plan_preserves_existing_records_and_transport(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            terrain, transport = root / "map_terrain.json", root / "map_transport.json"
            key = ["Map 9", "FB-SF", 35, 64]
            preserved = {"key": ["Map 9", "FB-SF", 34, 64], "properties": {"review_status": "In progress"}}
            raw = json.dumps({"hexes": [{"key": key, "properties": {"weather_zone": "SA"}}, preserved]}).encode()
            link_bytes = b'{"connections":[]}'
            terrain.write_bytes(raw)
            transport.write_bytes(link_bytes)
            plan = {"version": VERSION, "terrain_sha256": sha256(raw).hexdigest(),
                    "transport_sha256": sha256(link_bytes).hexdigest(), "accepted": [key]}
            self.assertEqual(apply_plan(plan, terrain, transport, root / "backup.zip"), 1)
            records = json.loads(terrain.read_bytes())["hexes"]
            self.assertEqual(records[0]["properties"]["weather_zone"], "SA")
            self.assertNotIn("transport_review_status", records[0]["properties"])
            self.assertEqual(records[1], preserved)
            self.assertEqual(transport.read_bytes(), link_bytes)
            with self.assertRaisesRegex(ValueError, "changed since preview"):
                apply_plan(plan, terrain, transport, root / "another.zip")
