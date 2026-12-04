import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from game.action_history import empty_history
from game.opening_campaign import OpeningCampaign, starting_rail_placement
from rules.coastal_defence import coastal_rounds
from rules.dice import DiceService
from rules.opening_setup import opening_counter, opening_destinations, opening_port_basing, opening_step
from rules.turn_sequence import default_turn_state


class GrandCampaignOpeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        path = root / "audits" / "opening_setup" / "june_ii_1941.json"
        cls.opening = json.loads(path.read_text(encoding="utf-8"))
        cls.rows = {row["id"]: row for row in cls.opening["placements"]}
        catalog = root / "assets" / "counters" / "unit_definitions.json"
        cls.definitions = json.loads(catalog.read_text(encoding="utf-8-sig"))["definitions"]

    def test_kerch_and_odessa_coastal_defences_use_the_campaign_ports(self):
        cases = [
            ("kerch", "QEx:1224", "QE:1224", ["Map 8", "FB-QE", 53, 93], 241690, 4, 10),
            ("odessa", "PEx:2303", "PF:2303", ["Map 8", "FB-PF", 47, 74], 241699, 8, 20),
        ]
        for port, printed, campaign, site, stock_id, long, short in cases:
            with self.subTest(port=port):
                row = self.rows[f"soviet-{port}-cd"]
                self.assertEqual(opening_step(row), 2)
                self.assertNotIn("unresolved", row)
                self.assertEqual(len(opening_destinations(row)), 1)
                destination = opening_destinations(row)[0]
                self.assertEqual((destination["reference"], destination["map_reference"], destination["hex"]),
                                 (printed, campaign, site))
                counter, issue = opening_counter(row, self.definitions)
                self.assertEqual(issue, "")
                self.assertEqual((counter["type_id"], counter["active_face"]), (f"vassal:133:{stock_id}", "front"))
                ratings = self.definitions[counter["type_id"]]["ground"]["front"]
                self.assertEqual(coastal_rounds(int(ratings["cd_level"]), int(ratings["cd_long"]), "G"),
                                 [("Long", long), ("Short", short)])

    def test_chuguyev_starts_entrained_on_the_reduced_face(self):
        row = self.rows["soviet-entrained-55t-chuguyev"]
        self.assertEqual(opening_step(row), 3)
        self.assertNotIn("unresolved", row)
        destination, = opening_destinations(row)
        self.assertEqual((destination["reference"], destination["map_reference"], destination["hex"]),
                         ("QF:132", "QF:1320", ["Map 8", "FB-QF", 31, 94]))
        counter, issue = opening_counter(row, self.definitions)
        self.assertEqual(issue, "")
        self.assertEqual((counter["type_id"], counter["active_face"]), ("vassal:133:239833", "back"))
        self.assertEqual(row["starting_conditions"], {"entrained": True})

    def test_border_detachments_and_125_rifle_match_printed_opening_faces(self):
        cases = [
            ("soviet-murmansk-security", ["Map 2", "FB-PH", 74, 78], 241595, "Security"),
            ("soviet-viipuri-finnish-security", ["Map 5", "FB-PG", 43, 69], 241592, "Security"),
            ("soviet-taurage-125-rifle", ["Map 5", "FB-OG", 69, 51], 240845, "Infantry"),
        ]
        for entry_id, site, stock_id, unit_type in cases:
            with self.subTest(entry=entry_id):
                row = self.rows[entry_id]
                self.assertEqual(opening_step(row), 3)
                destination, = opening_destinations(row)
                self.assertEqual(destination["hex"], site)
                counter, issue = opening_counter(row, self.definitions)
                self.assertEqual(issue, "")
                self.assertEqual((counter["type_id"], counter["active_face"]), (f"vassal:133:{stock_id}", "front"))
                self.assertEqual(self.definitions[counter["type_id"]]["unit_type"], unit_type)
        taurage, = opening_destinations(self.rows["soviet-taurage-125-rifle"])
        self.assertEqual((taurage["reference"], taurage["map_reference"]), ("OG:1602/PG:0002", "OG:1602"))

    def test_eastern_rifle_divisions_use_the_full_strength_opening_variants(self):
        cases = [
            ("soviet-fixed-qf-1032-89-240690", ["Map 8", "FB-QF", 19, 91], 240690, "9"),
            ("soviet-fixed-rg-1108-107-altaisk-240722", ["Map 6", "FB-RG", 63, 23], 240722, "10"),
            ("soviet-fixed-re-0834-103m-240309", ["Map 12", "FB-RE", 12, 20], 240309, "6"),
        ]
        for entry_id, site, stock_id, strength in cases:
            with self.subTest(entry=entry_id):
                row = self.rows[entry_id]
                self.assertEqual(opening_step(row), 3)
                self.assertEqual(row["fixed_hex"], site)
                counter, issue = opening_counter(row, self.definitions)
                self.assertEqual(issue, "")
                self.assertEqual((counter["type_id"], counter["active_face"]), (f"vassal:133:{stock_id}", "front"))
                self.assertEqual(row["strength"], strength)
                self.assertNotIn("starting_conditions", row)

    def test_western_front_attachments_and_216m_use_the_printed_faces(self):
        cases = [
            ("soviet-minsk-108-rifle", ["Map 8", "FB-PF", 7, 65], 240723, "Infantry"),
            ("soviet-minsk-i-8-antitank", ["Map 8", "FB-PF", 7, 65], 239564, "Anti Tank"),
            ("soviet-minsk-24-mortar", ["Map 8", "FB-PF", 7, 65], 239439, "Mortar"),
            ("soviet-minsk-33-engineer", ["Map 8", "FB-PF", 7, 65], 241062, "Combat Engineer"),
            ("soviet-uman-216m-rifle", ["Map 8", "FB-PF", 35, 73], 240313, "Infantry"),
        ]
        for entry_id, site, stock_id, unit_type in cases:
            with self.subTest(entry=entry_id):
                row = self.rows[entry_id]
                self.assertEqual(opening_step(row), 3)
                self.assertEqual(row["fixed_hex"], site)
                counter, issue = opening_counter(row, self.definitions)
                self.assertEqual(issue, "")
                self.assertEqual((counter["type_id"], counter["active_face"]), (f"vassal:133:{stock_id}", "front"))
                self.assertEqual(self.definitions[counter["type_id"]]["unit_type"], unit_type)

    def test_polyarny_nine_ship_counters_match_the_terrain_verified_small_port(self):
        stock = {
            "kuibishev": (241849, "front"), "gremyashchy": (241841, "front"), "gromkiy": (241842, "front"),
            "stremitelnyy": (241902, "front"), "uragan-class-2": (241927, "back"), "pg-2": (241931, "front"),
            "pc-1": (241943, "front"), "shch-class-1": (241995, "back"), "m-class-1": (241986, "back"),
        }
        self.assertNotIn("soviet-polyarny-northern-fleet-port", self.rows)
        entries = []
        for name, (stock_id, active_face) in stock.items():
            with self.subTest(ship=name):
                row = self.rows[f"soviet-polyarny-{name}"]
                self.assertEqual(opening_step(row), 7)
                self.assertNotIn("unresolved", row)
                destination, = opening_destinations(row)
                self.assertEqual((destination["reference"], destination["map_reference"], destination["hex"]),
                                 ("PH:2774", "PH:2724", ["Map 2", "FB-PH", 73, 78]))
                counter, issue = opening_counter(row, self.definitions)
                self.assertEqual(issue, "")
                self.assertEqual((counter["type_id"], counter["active_face"]), (f"vassal:133:{stock_id}", active_face))
                entries.append({"definition": self.definitions[counter["type_id"]], "active_face": active_face})
        port = {"port": {"type": "Small Port", "anchorage": "Absent"}, "port_component_verification_source": "test"}
        status, reason = opening_port_basing(port, entries)
        self.assertEqual(status, "Ready")
        self.assertIn("31/6 of 6 SP", reason)

    def test_kilpyavr_rifles_and_salmi_airfield_keep_printed_and_campaign_refs(self):
        cases = [
            ("soviet-14-rifle", "PF:2524", "PH:2524", ["Map 2", "FB-PH", 73, 76], "vassal:133:240781"),
            ("soviet-salmi-airfield", "PG:2652", "PG:2632", ["Map 5", "FB-PG", 40, 77], "vassal:93413"),
        ]
        for entry_id, printed, campaign, site, stock_id in cases:
            with self.subTest(entry=entry_id):
                row = self.rows[entry_id]
                self.assertEqual(opening_step(row), 3)
                self.assertNotIn("unresolved", row)
                destination, = opening_destinations(row)
                self.assertEqual((destination["reference"], destination["map_reference"], destination["hex"]),
                                 (printed, campaign, site))
                counter, issue = opening_counter(row, self.definitions)
                self.assertEqual(issue, "")
                self.assertEqual((counter["type_id"], counter["active_face"]), (stock_id, "front"))
        self.assertEqual(self.rows["soviet-salmi-airfield"]["airfield_capacity"], 3)

    def test_opening_ur_faces_and_group_modifiers_are_resolved_once(self):
        site_results = {
            "11-26": ("A", ["Map 5", "FB-PG", 35, 74], 241273, 4, "stronger"),
            "11-22": ("A", ["Map 5", "FB-PG", 41, 79], 241270, 5, "stronger"),
            "12-58": ("B", ["Map 5", "FB-PG", 65, 68], 241278, 5, "removed"),
            "12-61": ("B", ["Map 5", "FB-PG", 70, 69], 241279, 6, "weaker"),
            "15-66": ("B", ["Map 8", "FB-PF", 8, 52], 241283, 6, "weaker"),
            "15-63": ("B", ["Map 8", "FB-PF", 8, 64], 241281, 9, "stronger"),
            "15-67": ("B", ["Map 8", "FB-PF", 11, 65], 241284, 5, "removed"),
            "15-62": ("B", ["Map 8", "FB-PF", 13, 52], 241280, 9, "stronger"),
            "17-14": ("C", ["Map 8", "FB-PF", 27, 61], 241265, 5, "weaker"),
            "17-1": ("C", ["Map 8", "FB-PF", 27, 72], 241253, 6, "stronger"),
            "18-10": ("C", ["Map 8", "FB-PF", 35, 61], 241262, 2, "removed"),
            "18-12": ("C", ["Map 8", "FB-PF", 35, 65], 241264, 5, "weaker"),
            "18-84": ("A", ["Map 8", "FB-PF", 45, 66], 241289, 3, "weaker"),
            "18-81": ("A", ["Map 8", "FB-PE", 52, 69], 241286, 4, "stronger"),
            "18-86": ("A", ["Map 8", "FB-PF", 50, 66], 241290, 6, "stronger"),
        }
        kagul, = opening_destinations(self.rows["soviet-pending-ur-18-86"])
        self.assertEqual((kagul["reference"], kagul["map_reference"]), ("PE:1526", "PF:1500"))
        duplicate = self.rows["soviet-pending-ur-17-8"]
        self.assertTrue(duplicate["unresolved"])
        self.assertFalse(duplicate["fortified_region"]["faces"])
        for suffix, (group, site, stock_id, digit, expected) in site_results.items():
            with self.subTest(region=suffix):
                row = self.rows[f"soviet-pending-ur-{suffix}"]
                self.assertEqual(row["fixed_hex"], site)
                self.assertEqual(opening_step(row), "ur")
                self.assertEqual(row["fortified_region"]["group"], group)
                for face in row["fortified_region"]["faces"].values():
                    self.assertEqual(opening_counter({**row, **face}, self.definitions)[1], "")
                dice = DiceService()
                placed = []
                view = SimpleNamespace(
                    campaign_metadata={"opening_setup": {"stage": "ur", "fortified_regions": {}}},
                    action_history=empty_history(),
                    opening_placement_status=lambda variant: (
                        ("Placed",) if placed else ("Ready",)),
                    place_opening_entry=lambda variant, **_kwargs: placed.append(variant),
                    dice_service=SimpleNamespace(roll=lambda notation, **_kwargs: dice.roll(
                        notation, manual_faces=[digit])),
                )
                campaign = OpeningCampaign(self.opening, view)
                self.assertEqual(campaign.resolve_fortified_region(row)["outcome"], expected)
                self.assertIsNone(campaign.resolve_fortified_region(row))
                self.assertEqual(len(view.action_history["entries"]), 1)
                if expected == "removed":
                    self.assertEqual(placed, [])
                else:
                    self.assertEqual(len(placed), 1)
                    self.assertEqual(placed[0]["counter_type_id"], f"vassal:133:{stock_id}")
                    self.assertEqual(placed[0]["starting_face"], "front" if expected == "weaker" else "back")

    def test_kalino_choice_requires_a_reviewed_broad_gauge_link_only_when_entrained(self):
        row = self.rows["soviet-153-kalino-rail-choice"]
        self.assertEqual(opening_step(row), 3)
        self.assertEqual(row["counter_type_id"], "vassal:133:240808")
        self.assertEqual(opening_counter(row, self.definitions)[1], "")
        self.assertEqual(opening_destinations(row)[0]["reference"], "RG:2927")
        site = tuple(row["fixed_hex"])
        neighbor = ("Map 6", "FB-RG", 45, 41)
        rail = {"source_key": site, "target_key": neighbor, "type": "Broad Gauge High Cap RR"}
        view = SimpleNamespace(
            action_history=empty_history(), turn_state=default_turn_state(),
            transport_segments={"rail": rail}, movement_neighbors=lambda _key, _records: [(neighbor, 1)],
            map_definitions={key: {"transport_review_status": "Verified"} for key in (site, neighbor)},
        )
        with self.assertRaisesRegex(ValueError, "Choose whether"):
            starting_rail_placement(view, row, site, None)
        self.assertIs(starting_rail_placement(view, row, site, True)["starting_conditions"]["entrained"], True)
        self.assertNotIn("starting_conditions", row)
        view.map_definitions[neighbor]["transport_review_status"] = "Suggested"
        with self.assertRaisesRegex(ValueError, "verified broad-gauge connection"):
            starting_rail_placement(view, row, site, True)
        self.assertIs(starting_rail_placement(view, row, site, False)["starting_conditions"]["entrained"], False)


if __name__ == "__main__":
    unittest.main()
