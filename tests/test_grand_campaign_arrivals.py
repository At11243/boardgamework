import json
import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox

from game.grand_campaign_arrivals import (ARRIVALS, URITSKIY_STATUS_LABEL, apply_readiness_order,
                                          choose_grand_campaign_arrival, commission_strashny, pending_arrivals,
                                          pending_readiness, pending_strashny, place_arrival)
from game.action_history import append_event, validate_ob_naval_readiness, validate_reinforcement_arrival
from game.naval_routes import NavalRoutes
from game.naval_task_groups import NavalTaskGroups
from maps.campaign_layout import barbarossa_boards
from maps.map_view import MapView
from rules.grand_campaign_arrivals import (
    ARCHANGELSK, LENINGRAD_PORT, LENIN_DESTROYER, LENIN_LINK, LENIN_OPENING, LENIN_SITE, OB_NAVAL_READINESS, POLYARNY,
    READINESS_ORDERS, SEVASTOPOL, SEVASTOPOL_ORDERS, STRASHNY_COMMISSION, STRASHNY_LABEL, STRASHNY_TYPE,
    URITSKIY_ORDER, uritskiy_transfer_status,
)
from rules.turn_sequence import advance_turn_state, phasing_side


class GrandCampaignArrivalsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.window = QMainWindow()
        self.addCleanup(self.window.close)
        self.view = MapView(self.window)
        self.window.setCentralWidget(self.view)
        self.view.counter_project_dir = self.root
        self.load_maps(None)
        self.view.campaign_metadata = {"opening_setup": {"stage": "complete", "fortified_regions": {}}}
        for arrival in ARRIVALS:
            self.view.hexes[arrival.site] = {**self.view.movement_hex_record(arrival.site), "owner_side": "allied"}
            self.view.map_definitions[arrival.site] = {"surface": "Land", "terrain": ["Clear"], "review_status": "Verified",
                                                       "settlement": {"type": "Major City"}, "weather_zone": "CC"}
        definitions = {}
        for arrival in ARRIVALS:
            image = f"{arrival.type_id.rsplit(':', 1)[1]}.png"
            pixmap = QPixmap(24, 24)
            pixmap.fill(Qt.GlobalColor.blue)
            self.assertTrue(pixmap.save(str(self.root / image)))
            definitions[arrival.type_id] = {
                "review_status": "Verified", "nationality": "Soviet Union", "counter_category": "Ground unit",
                "unit_type": "Corps HQ", "unit_size": "Corps", "front_image": image,
                "faces": {"front": {"status": "Other", "printed_size_status": "XXX"}},
            }
            if arrival.linked_withdrawal:
                definitions[arrival.type_id].update(
                    unit_type="Static", unit_size="Battalion",
                    faces={"front": {"status": "Full strength", "printed_size_status": "[II]"}},
                    ground={"front": {"format": "Combined combat strength / movement", "combat_strength": "(1)",
                                      "movement": "4"}},
                )
        ship = QPixmap(24, 24)
        ship.fill(Qt.GlobalColor.green)
        self.assertTrue(ship.save(str(self.root / "lenin-dd.png")))
        definitions[LENIN_DESTROYER] = {
            "review_status": "Verified", "nationality": "Soviet Union", "counter_category": "Naval unit",
            "unit_type": "Destroyer", "unit_size": "Ship", "front_image": "lenin-dd.png",
            "faces": {"front": {"status": "Full strength"}},
            "naval": {"front": {"ship_type": "DD", "protection": "3", "tactical_speed": "8"}},
        }
        for order in READINESS_ORDERS:
            definitions[order.type_id] = definitions[LENIN_DESTROYER]
        definitions[STRASHNY_TYPE] = {**definitions[LENIN_DESTROYER],
                                     "naval": {"front": {"ship_type": "DD", "tactical_speed": "9", "capacity_code": "M"}}}
        self.view.hexes[SEVASTOPOL] = {**self.view.movement_hex_record(SEVASTOPOL), "owner_side": "allied"}
        self.view.map_definitions[SEVASTOPOL] = {
            "port": {"type": "Great Port"}, "port_component_verification_source": "Test port review",
        }
        path = self.root / "assets" / "counters" / "unit_definitions.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"format": "tsww-barbarossa-unit-definitions", "version": 1,
                                    "definitions": definitions}), encoding="utf-8")
        while (phasing_side(self.view.turn_state), self.view.movement_window()[2]) != ("allied", "initial_administration"):
            self.view.turn_state = advance_turn_state(self.view.turn_state)

    def load_maps(self, _):
        self.view.reset_counter_selection()
        self.view.map_scene.clear()
        self.view.board_records = {board: {"origin": (x, y), "size": (w, h)}
                                   for board, _, x, y, w, h in barbarossa_boards}
        self.view.debug_marker = self.view.map_scene.addRect(0, 0, 1, 1)
        self.view.map_item = self.view.debug_marker

    def test_fixed_front_arrival_via_supply_dialog_and_save_reload(self):
        view = self.view
        first, *remaining = ARRIVALS
        self.assertEqual(pending_arrivals(view), ARRIVALS)
        view.selected_hex_key = remaining[0].site

        def confirm_supply(dialog):
            self.assertTrue(any(first.schedule()["reference"] == label.text()
                                for label in dialog.findChildren(QLabel)))
            visible_combos = [item for item in dialog.findChildren(QComboBox) if item.findData("General") >= 0]
            self.assertEqual(len(visible_combos), 1)
            grade = visible_combos[0]
            grade.setCurrentIndex(grade.findData("General"))
            dialog.findChild(QLineEdit).setText("Reviewed fixture General Supply at Orel.")
            return QDialog.DialogCode.Accepted

        with patch.object(QInputDialog, "getItem", return_value=(first.label, True)) as picker:
            with patch.object(QDialog, "exec", confirm_supply):
                choose_grand_campaign_arrival(view, self.window)
        self.assertEqual(picker.call_args.args[3],
                         [row.label for row in (*ARRIVALS, *SEVASTOPOL_ORDERS[:2], URITSKIY_ORDER)] + [STRASHNY_LABEL])
        uid, unit = next(iter(view.units.items()))
        self.assertEqual((unit["type_id"], unit["active_face"], unit["hex_key"]), (first.type_id, "front", first.site))
        row = view.action_history["entries"][0]["payload"]
        self.assertEqual(row["ground_schedule"]["due"], [1941, 6, "II"])
        self.assertEqual(row["ground_schedule"]["reference"], first.schedule()["reference"])
        self.assertEqual(pending_arrivals(view), tuple(remaining))
        with self.assertRaisesRegex(ValueError, "pending Grand Campaign arrival"):
            place_arrival(view, first)
        save = self.root / "grand-campaign-arrival.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.units[uid]["hex_key"], first.site)
        self.assertEqual(pending_arrivals(view), tuple(remaining))
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(pending_arrivals(view), ARRIVALS)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(pending_arrivals(view), tuple(remaining))

    def place_lenin_destroyer(self):
        self.view.selected_hex_key = LENIN_SITE
        return self.view.place_counter(
            {"type_id": LENIN_DESTROYER, "name": "DD Lenin", "image_path": "lenin-dd.png",
             "category": "Naval unit", "active_face": "front"},
            opening_entry_id=LENIN_OPENING, opening_conditions={"naval_readiness": "refit_and_repair"},
        )

    def place_refitting_destroyer(self, order, *, site=None):
        self.view.selected_hex_key = site or order.site
        return self.view.place_counter(
            {"type_id": order.type_id, "name": order.instruction, "image_path": "lenin-dd.png",
             "category": "Naval unit", "active_face": "front"},
            opening_entry_id=order.opening_id, opening_conditions={"naval_readiness": order.readiness},
        )

    def test_sevastopol_orders_via_picker_and_save_reload(self):
        view = self.view
        june_orders = SEVASTOPOL_ORDERS[:2]
        ships = {order: self.place_refitting_destroyer(order) for order in june_orders}
        bodry = ships[SEVASTOPOL_ORDERS[0]]
        # Seed damage and expenditure as part of the fixture's initial placement.
        prior_state = {"naval_hits": 1, "naval_aa_spent": 1}
        view.units[bodry].update(prior_state)
        view.action_history["entries"][0]["after"].update(prior_state)
        before = deepcopy(view.units)
        self.assertEqual(list(NavalTaskGroups(view).candidates(SEVASTOPOL)), [])
        with patch.object(QInputDialog, "getItem", return_value=(SEVASTOPOL_ORDERS[0].label, False)):
            choose_grand_campaign_arrival(view, self.window)
        self.assertEqual(view.units, before)
        for order, uid in ships.items():
            with patch.object(QInputDialog, "getItem", return_value=(order.label, True)):
                choose_grand_campaign_arrival(view, self.window)
            self.assertNotIn("naval_readiness", view.units[uid])
            with self.assertRaisesRegex(ValueError, "pending readiness order"):
                apply_readiness_order(view, order)
        self.assertEqual(pending_readiness(view), (URITSKIY_ORDER,))
        self.assertEqual({uid for uid, *_ in NavalTaskGroups(view).candidates(SEVASTOPOL)}, set(ships.values()))
        after = deepcopy(view.units)
        self.assertEqual(after[bodry]["naval_hits"], 1)
        self.assertEqual(after[bodry]["naval_aa_spent"], 1)
        payload = view.action_history["entries"][-2]["payload"]
        invalid = deepcopy(payload)
        invalid["counter_changes"][0]["after"].pop("naval_hits")
        with self.assertRaisesRegex(ValueError, "changes only"):
            validate_ob_naval_readiness(invalid)
        with self.assertRaisesRegex(ValueError, "only once"):
            append_event(view.action_history, OB_NAVAL_READINESS, payload, "Repeat the same OB order")
        save = self.root / "sevastopol-readiness.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.units, after)
        self.assertEqual(pending_readiness(view), (URITSKIY_ORDER,))
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units, before)
        self.assertEqual(pending_readiness(view), (*june_orders, URITSKIY_ORDER))
        self.assertTrue(view.redo_counter_action())
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units, after)

    def test_october_orders_wait_for_the_printed_turn(self):
        view = self.view
        october_orders = SEVASTOPOL_ORDERS[2:]
        ships = {order: self.place_refitting_destroyer(order) for order in october_orders}
        for order in ships:
            with self.assertRaisesRegex(ValueError, "scheduled Soviet Initial Phase"):
                apply_readiness_order(view, order)
        view.turn_state.update(month=9, half="II", game_turn=7)
        self.assertEqual(pending_readiness(view), ())
        self.assertEqual(list(NavalTaskGroups(view).candidates(SEVASTOPOL)), [])
        view.turn_state.update(month=10, half="I", game_turn=8)
        self.assertEqual(pending_readiness(view), october_orders)
        self.assertEqual(pending_arrivals(view), ())
        for order in ships:
            with patch.object(QInputDialog, "getItem", return_value=(order.label, True)):
                choose_grand_campaign_arrival(view, self.window)
        save = self.root / "october-sevastopol.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual({uid for uid, *_ in NavalTaskGroups(view).candidates(SEVASTOPOL)}, set(ships.values()))
        self.assertEqual(pending_readiness(view), ())

    def test_sevastopol_rejects_missing_misplaced_or_unavailable_ship(self):
        view = self.view
        order = SEVASTOPOL_ORDERS[0]
        with self.assertRaisesRegex(ValueError, "at-start destroyer"):
            apply_readiness_order(view, order)
        uid = self.place_refitting_destroyer(order, site=LENIN_SITE)
        with self.assertRaisesRegex(ValueError, "in Sevastopol"):
            apply_readiness_order(view, order)
        view.units[uid]["hex_key"] = SEVASTOPOL
        view.units[uid]["naval_readiness"] = "work_up"
        with self.assertRaisesRegex(ValueError, "opening readiness state"):
            apply_readiness_order(view, order)
        view.units[uid]["naval_readiness"] = order.readiness
        view.hexes[SEVASTOPOL]["owner_side"] = "axis"
        with self.assertRaisesRegex(ValueError, "Allied port"):
            apply_readiness_order(view, order)
        view.hexes[SEVASTOPOL]["owner_side"] = "allied"
        view.units[uid]["mission"] = {"test": True}
        with self.assertRaisesRegex(ValueError, "active naval assignment"):
            apply_readiness_order(view, order)
        view.turn_state.update(half="I")
        self.assertEqual(pending_readiness(view), ())
        self.assertFalse(any(entry["kind"] == OB_NAVAL_READINESS for entry in view.action_history["entries"]))

    def test_strashny_commission_uses_leningrad_capacity_and_survives_reload(self):
        view = self.view
        view.hexes[LENINGRAD_PORT] = {**view.movement_hex_record(LENINGRAD_PORT), "owner_side": "allied"}
        view.map_definitions[LENINGRAD_PORT] = {"surface": "Mixed land/water", "port": {"type": "Great Port"},
                                                 "port_component_verification_source": "Test port"}
        self.assertTrue(pending_strashny(view))
        with patch("game.grand_campaign_arrivals.review_arrival", return_value=None):
            self.assertIsNone(commission_strashny(view, self.window))
        self.assertEqual(view.units, {})
        supply = {"status": "General", "ruling": "Fixture supply trace to Leningrad"}
        with (patch("game.grand_campaign_arrivals.review_arrival", return_value=supply),
              patch("rules.infrastructure_strike.port_damage_history") as damage):
            damage.return_value.military_capacity.return_value = 0
            with self.assertRaisesRegex(ValueError, "Basing after placement"):
                commission_strashny(view, self.window)
        with (patch.object(QInputDialog, "getItem", return_value=(STRASHNY_LABEL, True)),
              patch("game.grand_campaign_arrivals.review_arrival", return_value=supply)):
            choose_grand_campaign_arrival(view, self.window)
        uid, ship = next(iter(view.units.items()))
        self.assertEqual((ship["type_id"], ship["hex_key"], ship["active_face"]), (STRASHNY_TYPE, LENINGRAD_PORT, "front"))
        self.assertEqual([key for key, *_ in NavalTaskGroups(view).candidates(LENINGRAD_PORT)], [uid])
        row = view.action_history["entries"][-1]["payload"]
        self.assertEqual(row["naval_commission"], STRASHNY_COMMISSION)
        with self.assertRaisesRegex(ValueError, "only be commissioned once"):
            append_event(view.action_history, "reinforcement_arrival", row, "Attempt duplicate")
        save = self.root / "strashny-commissioned.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.units[uid], ship)
        self.assertFalse(pending_strashny(view))
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(pending_strashny(view))
        self.assertTrue(view.redo_counter_action())
        self.assertFalse(pending_strashny(view))

    def test_uritskiy_refit_then_naval_transfer_survives_save_open(self):
        view = self.view
        for site, port_type in ((ARCHANGELSK, "Large Port"), (POLYARNY, "Small Port")):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "allied"}
            view.map_definitions[site] = {"surface": "Mixed land/water", "review_status": "Verified",
                                          "port": {"type": port_type}, "port_component_verification_source": "Test port"}
        water = ("Map 2", "FB-PH", 73, 79)
        view.hexes[water] = view.movement_hex_record(water)
        view.map_definitions[water] = {"surface": "Water", "review_status": "Verified"}
        ship = self.place_refitting_destroyer(URITSKIY_ORDER)
        view.units[ship]["naval_aa_spent"] = 1
        view.action_history["entries"][-1]["after"]["naval_aa_spent"] = 1

        def status():
            history = view.action_history
            return uritskiy_transfer_status(history["entries"][:history["cursor"]])

        def round_trip(name):
            save = self.root / name
            view.save_campaign(save)
            with patch.object(view, "load_campaign", self.load_maps):
                view.load_campaign_save(save, self.root)

        self.assertIsNone(status())
        with (patch.object(QInputDialog, "getItem", return_value=(URITSKIY_ORDER.label, True)),
              patch.object(QMessageBox, "information") as dialog):
            choose_grand_campaign_arrival(view, self.window)
        self.assertIn("Refit complete", dialog.call_args.args[2])
        self.assertEqual(status(), "pending")
        self.assertEqual(view.units[ship]["hex_key"], ARCHANGELSK)
        self.assertNotIn("naval_readiness", view.units[ship])
        round_trip("uritskiy-refitted.json")
        self.assertEqual(status(), "pending")
        self.assertNotIn(URITSKIY_ORDER, pending_readiness(view))
        while view.movement_window()[2] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        sites_and_zones = ((ARCHANGELSK, "FIXTURE EAST"), (water, "FIXTURE CENTRAL"), (POLYARNY, "FIXTURE WEST"))
        for site, zone in sites_and_zones:
            view.selected_hex_key = site
            NavalRoutes(view).record(zone, ruling="Fixture zone anchor")
        routes = NavalRoutes(view)
        routes.record("FIXTURE CENTRAL", adjacent="FIXTURE WEST", allowed=False, ruling="Fixture closed approach")
        routes.record("FIXTURE EAST", adjacent="FIXTURE CENTRAL", ruling="Fixture open connection")
        view.selected_hex_key = ARCHANGELSK
        naval = NavalTaskGroups(view)
        group = naval.form([ship], "Uritskiy transfer", 6, "Fixture remaining SMA")
        self.assertEqual(status(), "pending")
        naval.sail(group, water, ["FIXTURE EAST", "FIXTURE CENTRAL"], arrive=False, ruling="Fixture first leg")
        self.assertEqual(status(), "departed")
        round_trip("uritskiy-at-sea.json")
        self.assertEqual(status(), "departed")
        with self.assertRaisesRegex(ValueError, "Review the printed connection"):
            naval.sail(group, POLYARNY, ["FIXTURE CENTRAL", "FIXTURE WEST"], arrive=True, ruling="Fixture final leg")
        self.assertEqual(status(), "departed")
        view.selected_hex_key = water
        routes.record("FIXTURE CENTRAL", adjacent="FIXTURE WEST", ruling="Fixture reopened approach")
        naval.sail(group, POLYARNY, ["FIXTURE CENTRAL", "FIXTURE WEST"], arrive=True, ruling="Fixture final leg")
        self.assertEqual(status(), "arrived")
        round_trip("uritskiy-polyarny.json")
        self.assertEqual(status(), "arrived")
        self.assertEqual(view.units[ship]["hex_key"], POLYARNY)
        self.assertEqual(view.units[ship]["naval_aa_spent"], 1)
        self.assertEqual(naval.states()[group]["fuel"], 3)
        with (patch.object(QInputDialog, "getItem", return_value=(URITSKIY_STATUS_LABEL, True)),
              patch.object(QMessageBox, "information") as dialog):
            choose_grand_campaign_arrival(view, self.window)
        self.assertIn("Arrival at Polyarny PH:2724 recorded", dialog.call_args.args[2])
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(status(), "departed")
        self.assertEqual(view.units[ship]["hex_key"], water)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(status(), "arrived")

    def test_lenin_link_withdraws_and_arrives_in_one_saved_action(self):
        view = self.view
        arrival = ARRIVALS[-1]
        ship_id = self.place_lenin_destroyer()
        before = deepcopy(view.units[ship_id])
        cursor = view.action_history["cursor"]
        with patch("game.grand_campaign_arrivals.review_arrival", return_value=None):
            self.assertIsNone(place_arrival(view, arrival, self.window))
        self.assertEqual(view.units[ship_id], before)
        self.assertEqual(view.action_history["cursor"], cursor)

        def confirm_supply(dialog):
            grade = next(box for box in dialog.findChildren(QComboBox) if box.findData("General") >= 0)
            grade.setCurrentIndex(grade.findData("General"))
            dialog.findChild(QLineEdit).setText("Reviewed General Supply at Liepaja.")
            return QDialog.DialogCode.Accepted

        with (patch.object(QInputDialog, "getItem", return_value=(arrival.label, True)),
              patch.object(QDialog, "exec", confirm_supply)):
            choose_grand_campaign_arrival(view, self.window)
        self.assertEqual(view.action_history["cursor"], cursor + 1)
        self.assertNotIn(ship_id, view.units)
        uid, unit = next(iter(view.units.items()))
        self.assertEqual((unit["type_id"], unit["active_face"], unit["hex_key"]), (arrival.type_id, "front", LENIN_SITE))
        entry = view.action_history["entries"][-1]
        payload = entry["payload"]
        self.assertEqual(payload["linked_withdrawal"], LENIN_LINK)
        self.assertEqual(payload["counter_changes"][1], {"unit_id": ship_id, "before": before, "after": None})
        self.assertNotIn(arrival, pending_arrivals(view))
        invalid = deepcopy(payload)
        invalid["counter_changes"][1]["before"]["opening_entry_id"] = "other-destroyer"
        with self.assertRaisesRegex(ValueError, "at-start DD Lenin"):
            validate_reinforcement_arrival(invalid)
        save = self.root / "liepaja-lenin.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(set(view.units), {uid})
        self.assertNotIn(arrival, pending_arrivals(view))
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units, {ship_id: before})
        self.assertIn(arrival, pending_arrivals(view))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(set(view.units), {uid})
        self.assertNotIn(arrival, pending_arrivals(view))

    def test_lenin_link_rejects_missing_or_assigned_ship(self):
        arrival = ARRIVALS[-1]
        view = self.view
        with self.assertRaisesRegex(ValueError, "missing or duplicate at-start DD Lenin"):
            place_arrival(view, arrival)
        ship_id = self.place_lenin_destroyer()
        cursor = view.action_history["cursor"]
        definition = view.load_unit_definitions_lookup()[arrival.type_id]
        with self.assertRaisesRegex(ValueError, "link Static Battalion Lenin"):
            view.place_counter({"type_id": arrival.type_id, "name": arrival.name, "image_path": definition["front_image"]},
                               reinforcement={"status": "General", "ruling": "Unlinked exercise arrival.",
                                              "ground_schedule": arrival.schedule()})
        view.units[ship_id]["naval_task_group"] = "exercise-group"
        with self.assertRaisesRegex(ValueError, "live naval operations"):
            place_arrival(view, arrival)
        self.assertEqual(view.action_history["cursor"], cursor)
        self.assertNotIn(arrival.type_id, {unit["type_id"] for unit in view.units.values()})

    def test_eastern_hqs_use_their_published_destinations(self):
        view = self.view
        for arrival in ARRIVALS[2:4]:
            with patch("game.grand_campaign_arrivals.review_arrival",
                       return_value={"status": "General", "ruling": "Reviewed exercise supply.",
                                     "ground_schedule": arrival.schedule()}):
                uid = place_arrival(view, arrival, self.window)
            unit = view.units[uid]
            self.assertEqual((unit["type_id"], unit["hex_key"], unit["active_face"]),
                             (arrival.type_id, arrival.site, "front"))
            self.assertNotIn(arrival, pending_arrivals(view))

    def test_wrong_date_side_scenario_and_destination(self):
        view = self.view
        view.campaign_metadata["scenario_title"] = "Another scenario"
        self.assertEqual(pending_arrivals(view), ())
        del view.campaign_metadata["scenario_title"]
        view.turn_state.update(month=7)
        self.assertEqual(pending_arrivals(view), ())
        view.turn_state.update(month=6, player_turn_index=0)
        self.assertEqual(pending_arrivals(view), ())
        view.turn_state.update(player_turn_index=1)
        site = ARRIVALS[0].site
        view.hexes[site]["owner_side"] = "axis"
        with self.assertRaisesRegex(ValueError, "verified friendly land"):
            place_arrival(view, ARRIVALS[0])
        self.assertFalse(view.units)
        self.assertFalse(view.action_history["entries"])
