import unittest

from rules.opening_setup import review_opening
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import printed_hex_number


class OpeningSetupTests(unittest.TestCase):
    def test_name_and_reference_must_agree_and_player_choice_remains_pending(self):
        region = next(row for row in barbarossa_grids["Map 5"]["regions"] if row["name"] == "HP-A")
        key = ["Map 5", "HP-A", 10, 40]
        ref = f"A:{printed_hex_number(region, 10, 40)}"
        records = [{"key": key, "properties": {"review_status": "Verified", "settlement": {"name": "Test Town"}}}]
        matching = {"id": "exact", "place": "Test Town", "printed_hex": ref}
        opening = {"placements": [
            matching,
            {**matching, "id": "conflict", "place": "Different Town"},
            {**matching, "id": "choice", "placement_choice": "Also allowed off-map"},
        ]}
        output = review_opening(opening, records)
        self.assertEqual(output[0]["matched_hex"], key)
        self.assertEqual([row["location_status"] for row in output], ["matched", "review", "review"])
        self.assertEqual(output[1]["reference_candidates"], [key])
