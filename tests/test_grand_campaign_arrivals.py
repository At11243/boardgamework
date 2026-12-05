import json
import os
import tempfile
import unittest
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox

from game.grand_campaign_arrivals import (APRIL_I_ARRIVALS, APRIL_II_ARRIVALS, ARRIVALS, AUGUST_I_ARRIVALS,
                                          AUGUST_I_CITY_ARRIVALS, AUGUST_II_ARRIVALS,
                                          JULY_I_ARRIVALS, JULY_II_ARRIVALS, JULY_II_CITY_ARRIVALS,
                                          SEPTEMBER_I_ARRIVALS, SEPTEMBER_I_LIGHT_ARMOUR_CHOICES,
                                          SEPTEMBER_II_ARRIVALS, SEPTEMBER_II_LIGHT_ARMOUR_CHOICES,
                                          OCTOBER_I_ARRIVALS, OCTOBER_II_ARRIVALS, NOVEMBER_I_ARRIVALS, NOVEMBER_II_ARRIVALS,
                                          DECEMBER_I_ARRIVALS, DECEMBER_II_ARRIVALS, JANUARY_I_ARRIVALS, JANUARY_II_ARRIVALS,
                                          FEBRUARY_I_ARRIVALS, FEBRUARY_II_ARRIVALS, MARCH_I_ARRIVALS, MARCH_II_ARRIVALS,
                                          MAY_I_ARRIVALS, MAY_II_ARRIVALS, eligible_arrival_sites,
                                          RIGA, RIGA_NKVD_FALLBACK,
                                          URITSKIY_STATUS_LABEL, apply_november_withdrawal, apply_readiness_order,
                                          choose_grand_campaign_arrival, commission_naval_arrival, convert_engineer, convert_mech,
                                          disband_cavalry, pending_arrivals, pending_engineer_conversions,
                                          pending_absent_cavalry, pending_cavalry_disbands, retire_absent_cavalry,
                                          pending_naval_commission, pending_november_withdrawals, pending_readiness, place_arrival)
from game.action_history import append_event, replacement_history, validate_ob_naval_readiness, validate_reinforcement_arrival
from game.airborne import Airborne, crash_cargo_eligible, reviewed_parachute_unit
from game.naval_routes import NavalRoutes
from game.naval_task_groups import NavalTaskGroups
from maps.campaign_layout import barbarossa_boards
from maps.map_view import MapView
from rules.grand_campaign_arrivals import (
    ARCHANGELSK, BODRY_LAA_ORDERS, GROMKIY_ORDERS, GROMKIY_WINTER_ORDERS, JULY_II_CAVALRY_DISBAND,
    JULY_II_MECH_SOURCES, JULY_II_MECH_TARGETS,
    LENINGRAD_PORT, LENIN_DESTROYER, LENIN_LINK, LENIN_OPENING, LENIN_SITE,
    MOLOTOVSK, MOLOTOVSK_ORDERS, NORTHERN_WINTER_REFITS, OB_NAVAL_READINESS, POLYARNY,
    NOVEMBER_I_ENGINEERS, NOVEMBER_I_POLICE, NOVEMBER_I_SOR, NOVEMBER_I_WITHDRAWALS, REVERSIBLE_ENGINEERS,
    november_withdrawal_source,
    READINESS_ORDERS, SEPARATE_PARA_RIFLE_BRIGADES, SEVASTOPOL, SEVASTOPOL_ORDERS, STATNY_COMMISSION, STATNY_TYPE,
    STRASHNY_COMMISSION, STRASHNY_LABEL, STRASHNY_TYPE,
    URITSKIY_ORDER, uritskiy_transfer_status,
)
from rules.turn_sequence import PLAYER_TURN_SUBSTEPS, advance_turn_state, phasing_side
from rules.soviet_special_units import DOVATOR_COUNTER_ID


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
        arrivals = (*ARRIVALS, *JULY_I_ARRIVALS, *JULY_II_ARRIVALS, *JULY_II_CITY_ARRIVALS,
                    *AUGUST_I_ARRIVALS, *AUGUST_I_CITY_ARRIVALS, *AUGUST_II_ARRIVALS,
                    *SEPTEMBER_I_ARRIVALS, *SEPTEMBER_II_ARRIVALS, *OCTOBER_I_ARRIVALS, *OCTOBER_II_ARRIVALS,
                    *NOVEMBER_I_ARRIVALS, *NOVEMBER_II_ARRIVALS, *DECEMBER_I_ARRIVALS, *DECEMBER_II_ARRIVALS,
                    *JANUARY_I_ARRIVALS, *JANUARY_II_ARRIVALS, *FEBRUARY_I_ARRIVALS, *FEBRUARY_II_ARRIVALS,
                    *MARCH_I_ARRIVALS, *MARCH_II_ARRIVALS, *APRIL_I_ARRIVALS, *APRIL_II_ARRIVALS,
                    *MAY_I_ARRIVALS, *MAY_II_ARRIVALS)
        for arrival in arrivals:
            if arrival.city_scope:
                continue
            for site in arrival.city_sites or (arrival.site,):
                self.view.hexes[site] = {**self.view.movement_hex_record(site), "owner_side": "allied"}
                self.view.map_definitions[site] = {"surface": "Land", "terrain": ["Clear"], "review_status": "Verified",
                                                   "settlement": {"type": "Major City"}, "weather_zone": "CC"}
        definitions = {}
        for arrival in arrivals:
            image = f"{arrival.type_id.rsplit(':', 1)[1]}.png"
            pixmap = QPixmap(24, 24)
            pixmap.fill(Qt.GlobalColor.blue)
            self.assertTrue(pixmap.save(str(self.root / image)))
            definitions[arrival.type_id] = {
                "review_status": "Verified", "nationality": "Soviet Union", "counter_category": "Ground unit",
                "unit_type": "Corps HQ", "unit_size": "Corps", "front_image": image,
                "faces": {"front": {"status": "Other", "printed_size_status": "XXX"}},
            }
            if arrival.unit_kind.endswith(" HQ"):
                definitions[arrival.type_id].update(unit_type=arrival.unit_kind, unit_size=arrival.unit_size)
            if arrival.linked_withdrawal:
                definitions[arrival.type_id].update(
                    unit_type="Static", unit_size="Battalion",
                    faces={"front": {"status": "Full strength", "printed_size_status": "[II]"}},
                    ground={"front": {"format": "Combined combat strength / movement", "combat_strength": "(1)",
                                      "movement": "4"}},
                )
            elif arrival.rifle_ratings or arrival.combined_ratings:
                back = f"reduced-{image}"
                pixmap.fill(Qt.GlobalColor.red)
                self.assertTrue(pixmap.save(str(self.root / back)))
                fields = ("attack", "defense", "movement") if arrival.rifle_ratings else ("combat_strength", "movement")
                ratings = dict(zip(fields, arrival.rifle_ratings or arrival.combined_ratings, strict=True))
                if arrival.aa_rating is not None:
                    ratings["antiaircraft"] = arrival.aa_rating
                faces = {"front": {"status": "Full strength"}, "back": {"status": "Reduced"}}
                if arrival.unit_kind == "Port Engineer":
                    faces["front"]["status"] = "Other"
                faces[arrival.face]["descriptors"] = list(arrival.face_descriptors)
                definitions[arrival.type_id].update(
                    unit_type=arrival.unit_kind, unit_size=arrival.unit_size, back_image=back, back_appearance="Printed image",
                    faces=faces, ground={arrival.face: ratings},
                )
            if arrival.type_id == DOVATOR_COUNTER_ID:
                definitions[arrival.type_id]["designation"] = "Cavalry Division Dovator"
        for type_id in JULY_II_CAVALRY_DISBAND:
            image = f"{type_id.rsplit(':', 1)[1]}.png"
            self.assertTrue(pixmap.save(str(self.root / image)))
            definitions[type_id] = {
                "review_status": "Verified", "nationality": "Soviet Union", "counter_category": "Ground unit",
                "unit_type": "Cavalry", "unit_size": "Brigade", "front_image": image,
                "faces": {"front": {"status": "Full strength", "printed_size_status": "[X]"}},
            }
        for type_id in (*NOVEMBER_I_WITHDRAWALS, "vassal:133:241597"):
            service, _ = november_withdrawal_source(type_id) if type_id in NOVEMBER_I_WITHDRAWALS else ("nkvd", None)
            if type_id in definitions:
                definitions[type_id].setdefault("service", service)
                continue
            image = f"{type_id.rsplit(':', 1)[1]}.png"
            self.assertTrue(pixmap.save(str(self.root / image)))
            definitions[type_id] = {
                "review_status": "Verified", "nationality": "Soviet Union", "counter_category": "Ground unit",
                "unit_type": "Construction Engineer" if type_id == NOVEMBER_I_SOR else "Security",
                "unit_size": "Regiment", "service": service, "front_image": image,
                "faces": {"front": {"status": "Full strength", "printed_size_status": "[III]"}},
            }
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
        definitions[STATNY_TYPE] = {**definitions[STRASHNY_TYPE], "designation": "Statny"}
        for site, port_type in ((SEVASTOPOL, "Great Port"), (MOLOTOVSK, "General Port"), (POLYARNY, "Small Port")):
            self.view.hexes[site] = {**self.view.movement_hex_record(site), "owner_side": "allied"}
            self.view.map_definitions.setdefault(site, {}).update(
                port={"type": port_type}, port_component_verification_source="Test port review",
            )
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

    def test_molotovsk_refits_apply_on_each_ships_own_date(self):
        view = self.view
        view.selected_hex_key = MOLOTOVSK
        ships = {}
        for order in MOLOTOVSK_ORDERS:
            ships[order] = view.place_counter(
                {"type_id": order.type_id, "name": order.instruction, "image_path": "lenin-dd.png", "active_face": "front",
                 "category": "Naval unit"},
                opening_entry_id=order.opening_id, opening_conditions={"naval_readiness": "refit"},
            )
        self.assertTrue(all(order not in pending_readiness(view) for order in MOLOTOVSK_ORDERS))
        early, later = MOLOTOVSK_ORDERS
        view.turn_state.update(month=7, half="I")
        self.assertEqual(pending_readiness(view), (early,))
        with self.assertRaisesRegex(ValueError, "scheduled Soviet Initial Phase"):
            apply_readiness_order(view, later)
        apply_readiness_order(view, early)
        self.assertNotIn("naval_readiness", view.units[ships[early]])
        self.assertEqual(view.units[ships[later]]["naval_readiness"], "refit")
        view.turn_state.update(half="II")
        self.assertEqual(pending_readiness(view), (later, BODRY_LAA_ORDERS[0]))
        apply_readiness_order(view, later)
        self.assertTrue(view.undo_counter_action())
        save = self.root / "molotovsk-readiness.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(pending_readiness(view), (later, BODRY_LAA_ORDERS[0]))
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn("naval_readiness", view.units[ships[later]])
        self.assertEqual(pending_readiness(view), (BODRY_LAA_ORDERS[0],))

    def test_bodry_later_refit_is_a_separate_history_cycle(self):
        view = self.view
        opening = SEVASTOPOL_ORDERS[0]
        start, finish = BODRY_LAA_ORDERS
        uid = self.place_refitting_destroyer(opening)
        apply_readiness_order(view, opening)
        ready = deepcopy(view.units[uid])

        view.turn_state.update(month=7, half="II", game_turn=3)
        with self.assertRaisesRegex(ValueError, "scheduled Soviet Initial Phase"):
            apply_readiness_order(view, finish)
        with patch.object(QInputDialog, "getItem", return_value=(start.label, True)):
            choose_grand_campaign_arrival(view, self.window)
        self.assertEqual(view.units[uid], {**ready, "naval_readiness": "refit"})
        self.assertNotIn(uid, {ship for ship, *_ in NavalTaskGroups(view).candidates(SEVASTOPOL)})
        self.assertNotIn(start, pending_readiness(view))
        with self.assertRaisesRegex(ValueError, "only once"):
            append_event(view.action_history, OB_NAVAL_READINESS,
                         view.action_history["entries"][-1]["payload"], "Repeat Bodry refit")

        view.turn_state.update(month=8, half="I", game_turn=4)
        save = self.root / "bodry-second-refit.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertIn(finish, pending_readiness(view))
        apply_readiness_order(view, finish)
        self.assertEqual(view.units[uid], ready)
        self.assertIn(uid, {ship for ship, *_ in NavalTaskGroups(view).candidates(SEVASTOPOL)})
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[uid]["naval_readiness"], "refit")
        self.assertIn(finish, pending_readiness(view))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[uid], ready)
        self.assertNotIn(finish, pending_readiness(view))

    def test_gromkiy_refit_uses_polyarny_and_printed_november_turns(self):
        view = self.view
        start, finish = GROMKIY_ORDERS
        view.selected_hex_key = POLYARNY
        uid = view.place_counter({"type_id": start.type_id, "name": "DD Gromkiy", "image_path": "lenin-dd.png",
                                  "category": "Naval unit", "active_face": "front"}, opening_entry_id=start.opening_id)
        view.units[uid].update(naval_hits=1, naval_aa_spent=1)
        view.action_history["entries"][-1]["after"].update(naval_hits=1, naval_aa_spent=1)
        ready = deepcopy(view.units[uid])
        view.turn_state.update(month=11, half="I", game_turn=10)
        with self.assertRaisesRegex(ValueError, "scheduled Soviet Initial Phase"):
            apply_readiness_order(view, finish)
        with patch.object(QInputDialog, "getItem", return_value=(start.label, True)):
            choose_grand_campaign_arrival(view, self.window)
        self.assertEqual(view.units[uid]["naval_readiness"], "refit")
        self.assertNotIn(uid, {ship for ship, *_ in NavalTaskGroups(view).candidates(POLYARNY)})
        view.turn_state.update(half="II", game_turn=11)
        apply_readiness_order(view, finish)
        self.assertEqual(view.units[uid], ready)
        self.assertNotIn(finish, pending_readiness(view))
        self.assertTrue(view.undo_counter_action())
        path = self.root / "gromkiy-refit.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertEqual(view.units[uid]["naval_readiness"], "refit")
        self.assertIn(finish, pending_readiness(view))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[uid], ready)
        self.assertIn(uid, {ship for ship, *_ in NavalTaskGroups(view).candidates(POLYARNY)})
        winter_start, winter_finish = GROMKIY_WINTER_ORDERS
        view.turn_state.update(year=1942, month=1, half="I", game_turn=14)
        apply_readiness_order(view, winter_start)
        self.assertEqual(view.units[uid]["naval_readiness"], "refit")
        view.turn_state.update(half="II", game_turn=15)
        with self.assertRaisesRegex(ValueError, "scheduled Soviet Initial Phase"):
            apply_readiness_order(view, winter_finish)
        view.turn_state.update(month=2, half="I", game_turn=16)
        apply_readiness_order(view, winter_finish)
        self.assertEqual(view.units[uid], ready)
        self.assertTrue(view.undo_counter_action())
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertEqual(view.units[uid]["naval_readiness"], "refit")
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[uid], ready)

    def test_northern_winter_refits_use_each_ships_printed_dates_and_restore_the_last_order(self):
        view = self.view
        ids = {}
        for order in NORTHERN_WINTER_REFITS[::2]:
            view.selected_hex_key = POLYARNY
            ids[order.opening_id] = view.place_counter({"type_id": order.type_id, "name": order.instruction,
                                                        "image_path": "lenin-dd.png", "category": "Naval unit", "active_face": "front"},
                                                       opening_entry_id=order.opening_id)
        days = {(1, "II"): 15, (2, "I"): 16, (2, "II"): 17, (3, "I"): 18}
        for order in NORTHERN_WINTER_REFITS:
            year, month, half = order.due
            view.turn_state.update(year=year, month=month, half=half, game_turn=days[month, half])
            apply_readiness_order(view, order)
            self.assertEqual(view.units[ids[order.opening_id]].get("naval_readiness"), order.resulting_readiness)
            self.assertNotIn(order, pending_readiness(view))
        self.assertTrue(view.undo_counter_action())
        path = self.root / "northern-winter-refits.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertIn(NORTHERN_WINTER_REFITS[-1], pending_readiness(view))
        self.assertTrue(view.redo_counter_action())
        self.assertIsNone(view.units[ids[NORTHERN_WINTER_REFITS[-1].opening_id]].get("naval_readiness"))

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
        self.assertEqual(pending_arrivals(view), OCTOBER_I_ARRIVALS)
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

    def test_leningrad_commissions_use_individual_dates_capacity_and_history(self):
        view = self.view
        view.hexes[LENINGRAD_PORT] = {**view.movement_hex_record(LENINGRAD_PORT), "owner_side": "allied"}
        view.map_definitions[LENINGRAD_PORT] = {"surface": "Mixed land/water", "port": {"type": "Great Port"},
                                                 "port_component_verification_source": "Test port"}
        self.assertTrue(pending_naval_commission(view, STRASHNY_TYPE))
        self.assertFalse(pending_naval_commission(view, STATNY_TYPE))
        with self.assertRaisesRegex(ValueError, "published Soviet Initial Phase"):
            commission_naval_arrival(view, STATNY_TYPE, self.window)
        with patch("game.grand_campaign_arrivals.review_arrival", return_value=None):
            self.assertIsNone(commission_naval_arrival(view, STRASHNY_TYPE, self.window))
        self.assertEqual(view.units, {})
        supply = {"status": "General", "ruling": "Fixture supply trace to Leningrad"}
        with (patch("game.grand_campaign_arrivals.review_arrival", return_value=supply),
              patch("rules.infrastructure_strike.port_damage_history") as damage):
            damage.return_value.military_capacity.return_value = 0
            with self.assertRaisesRegex(ValueError, "Basing after placement"):
                commission_naval_arrival(view, STRASHNY_TYPE, self.window)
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
        self.assertFalse(pending_naval_commission(view, STRASHNY_TYPE))
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(pending_naval_commission(view, STRASHNY_TYPE))
        self.assertTrue(view.redo_counter_action())
        self.assertFalse(pending_naval_commission(view, STRASHNY_TYPE))

        view.turn_state.update(month=7, half="I", game_turn=2)
        self.assertTrue(pending_naval_commission(view, STATNY_TYPE))
        with (patch.object(QInputDialog, "getItem", return_value=("Commission DD Statny · Leningrad", True)),
              patch("game.grand_campaign_arrivals.review_arrival", return_value=supply)):
            choose_grand_campaign_arrival(view, self.window)
        statny = next(unit for unit in view.units.values() if unit["type_id"] == STATNY_TYPE)
        self.assertNotEqual(statny["unit_id"], uid)
        self.assertEqual(view.action_history["entries"][-1]["payload"]["naval_commission"], STATNY_COMMISSION)
        self.assertFalse(pending_naval_commission(view, STATNY_TYPE))
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(pending_naval_commission(view, STATNY_TYPE))
        view.save_campaign(save)
        with patch.object(view, "load_campaign", self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[statny["unit_id"]], statny)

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

    def test_july_i_fixed_arrivals_use_their_dates_destinations_and_faces(self):
        view = self.view
        self.assertTrue(all(arrival not in pending_arrivals(view) for arrival in JULY_I_ARRIVALS))
        view.turn_state.update(month=7, half="I")
        self.assertEqual(pending_arrivals(view), JULY_I_ARRIVALS)
        rybinsk = next(arrival for arrival in JULY_I_ARRIVALS if arrival.destination.startswith("Rybinsk"))
        with patch.dict(view.map_definitions[rybinsk.site], review_status="Suggested"):
            with self.assertRaisesRegex(ValueError, "verified friendly land"):
                place_arrival(view, rybinsk, self.window)
        view.map_definitions[rybinsk.site].update(review_status="Suggested", arrival_land_verification_source="Board fixture")
        with patch.dict(view.map_definitions[rybinsk.site], surface="Water"):
            with self.assertRaisesRegex(ValueError, "verified friendly land"):
                place_arrival(view, rybinsk, self.window)
        for arrival in JULY_I_ARRIVALS:
            self.assertEqual(view.mapped_hex_reference(arrival.site), "FB-" + arrival.destination.rsplit(" ", 1)[1])
            with patch("game.grand_campaign_arrivals.review_arrival",
                       return_value={"status": "General", "ruling": "Reviewed fixture supply.",
                                     "ground_schedule": arrival.schedule()}):
                uid = place_arrival(view, arrival, self.window)
            self.assertEqual(view.units[uid]["hex_key"], arrival.site)
            self.assertEqual(view.units[uid]["active_face"], arrival.face)
            row = view.action_history["entries"][-1]["payload"]
            self.assertEqual(row["ground_schedule"]["due"], [1941, 7, "I"])
            self.assertIn("printed p. 25 / PDF p. 26", row["ground_schedule"]["reference"])
        self.assertFalse(pending_arrivals(view))
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(pending_arrivals(view), JULY_I_ARRIVALS[-1:])
        save = self.root / "july-i-grand-campaign.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(pending_arrivals(view), JULY_I_ARRIVALS[-1:])
        self.assertTrue(view.redo_counter_action())
        self.assertFalse(pending_arrivals(view))

    def test_july_ii_fixed_arrivals_use_published_faces_and_individual_source_pages(self):
        view = self.view
        view.turn_state.update(month=7, half="II")
        self.assertEqual(pending_arrivals(view), (*JULY_II_ARRIVALS, *JULY_II_CITY_ARRIVALS))
        for arrival in JULY_II_ARRIVALS:
            self.assertEqual(view.mapped_hex_reference(arrival.site), "FB-" + arrival.destination.rsplit(" ", 1)[1])
            status = "Offensive" if arrival.type_id == DOVATOR_COUNTER_ID else "General"
            with patch("game.grand_campaign_arrivals.review_arrival",
                       return_value={"status": status, "ruling": "Reviewed fixture supply.",
                                     "ground_schedule": arrival.schedule()}):
                uid = place_arrival(view, arrival)
            self.assertEqual(view.units[uid]["active_face"], arrival.face)
            row = view.action_history["entries"][-1]["payload"]["ground_schedule"]
            self.assertEqual(row["due"], [1941, 7, "II"])
            pdf_page = 28 if arrival.name.startswith(("31A Rifle", "110t ", "279 ", "41K ", "29K ", "27K ", "Gorodovikov")) else 29
            self.assertIn(f"PDF p. {pdf_page}", row["reference"])
        self.assertEqual(pending_arrivals(view), JULY_II_CITY_ARRIVALS)
        self.assertTrue(view.undo_counter_action())
        save = self.root / "july-ii-grand-campaign.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(pending_arrivals(view), (*JULY_II_ARRIVALS[-1:], *JULY_II_CITY_ARRIVALS))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(pending_arrivals(view), JULY_II_CITY_ARRIVALS)

    def test_dovator_arrives_in_offensive_supply_and_preserves_it_on_reload(self):
        from game.arrival_supply import local_arrival_supply

        view = self.view
        view.turn_state.update(month=7, half="II")
        arrival = next(row for row in JULY_II_ARRIVALS if row.type_id == DOVATOR_COUNTER_ID)

        def confirm(dialog):
            grade = next(widget for widget in dialog.findChildren(QComboBox) if widget.findData("Offensive") >= 0)
            self.assertEqual(grade.currentData(), "Offensive")
            self.assertFalse(grade.isEnabled())
            self.assertIn("17.C.10.l.vi.3.d", dialog.findChild(QLineEdit).text())
            return QDialog.DialogCode.Accepted

        with patch.object(QDialog, "exec", confirm):
            uid = place_arrival(view, arrival, self.window)
        self.assertEqual(view.ground_supply_status(view.units[uid]), "Offensive")
        row = view.action_history["entries"][-1]["payload"]["arrival_supply"]
        self.assertEqual(row["grade"], "Offensive")
        self.assertNotIn("supply_marker", row["prepared"])
        self.assertNotIn("collapse", row)
        self.assertIsNone(local_arrival_supply(view, arrival.site, "allied", "Ground unit"))
        self.assertTrue(view.undo_counter_action())
        save = self.root / "dovator-arrival.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertIn(arrival, pending_arrivals(view))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.ground_supply_status(view.units[uid]), "Offensive")

    def test_city_arrival_picker_excludes_unverified_and_enemy_hexes(self):
        view = self.view
        view.turn_state.update(month=7, half="II")
        arrival = next(row for row in JULY_II_CITY_ARRIVALS if row.name == "1 Gd Lgd Reserve Division")
        enemy, destination, unverified = arrival.city_sites
        view.hexes[enemy]["owner_side"] = "axis"
        view.map_definitions[unverified]["review_status"] = "Suggested"
        for site in (enemy, unverified, ARRIVALS[0].site):
            with self.assertRaisesRegex(ValueError, "verified friendly land"):
                place_arrival(view, arrival, site=site)
        reference = view.mapped_hex_reference(destination)
        with (patch.object(QInputDialog, "getItem", side_effect=[(arrival.label, True), (reference, True)]) as picker,
              patch("game.grand_campaign_arrivals.review_arrival",
                    return_value={"status": "General", "ruling": "Reviewed fixture supply.",
                                  "ground_schedule": arrival.schedule()})):
            choose_grand_campaign_arrival(view, self.window)
        self.assertEqual(picker.call_args.args[3], [reference])
        self.assertEqual(next(iter(view.units.values()))["hex_key"], destination)
        self.assertNotIn(arrival, pending_arrivals(view))
        self.assertTrue(view.undo_counter_action())
        save = self.root / "july-ii-city-arrival.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertIn(arrival, pending_arrivals(view))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(next(iter(view.units.values()))["hex_key"], destination)

    def test_disbanding_removes_only_in_play_units_and_credits_theatre_once(self):
        view = self.view
        type_id = next(iter(JULY_II_CAVALRY_DISBAND))
        view.selected_hex_key = ARRIVALS[0].site
        uid = view.place_counter({"type_id": type_id, "image_path": f"{type_id.rsplit(':', 1)[1]}.png", "name": "6K Chongar"})
        self.assertFalse(pending_cavalry_disbands(view))
        view.turn_state.update(month=7, half="II")
        label, = pending_cavalry_disbands(view).values()
        with patch.object(QInputDialog, "getItem", return_value=(label, True)), patch.object(
                QInputDialog, "getText", return_value=("South", True)):
            choose_grand_campaign_arrival(view, self.window)
        scope = ("allied", "soviet union", "red army", "south")

        def pool():
            history = view.action_history
            balances, _, _ = replacement_history(history["entries"][:history["cursor"]])
            return balances.get(scope, {})

        self.assertNotIn(uid, view.units)
        self.assertEqual((pool()["infantry"], pool()["armour"]), (Fraction(3, 2), Fraction(1, 2)))
        self.assertFalse(pending_cavalry_disbands(view))
        with self.assertRaisesRegex(ValueError, "in-play"):
            disband_cavalry(view, uid, "South")
        with self.assertRaisesRegex(ValueError, "permanently disbanded"):
            view.place_counter({"type_id": type_id, "name": "6K Chongar", "image_path": f"{type_id.rsplit(':', 1)[1]}.png"})
        self.assertTrue(view.undo_counter_action())
        self.assertIn(uid, view.units)
        self.assertFalse(pool())
        saved = self.root / "july-ii-disbanded-cavalry.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn(uid, view.units)
        self.assertEqual((pool()["infantry"], pool()["armour"]), (Fraction(3, 2), Fraction(1, 2)))

    def test_november_withdrawals_pay_only_in_play_police_and_exclude_georgia(self):
        view = self.view
        police, absent, *_ = NOVEMBER_I_POLICE
        georgia = "vassal:133:241597"
        view.selected_hex_key = ARRIVALS[0].site

        def counter(type_id):
            return {"type_id": type_id, "name": NOVEMBER_I_WITHDRAWALS.get(type_id, "Georgia"),
                    "image_path": f"{type_id.rsplit(':', 1)[1]}.png"}

        police_uid, sor_uid, georgia_uid = (view.place_counter(counter(i)) for i in (police, NOVEMBER_I_SOR, georgia))
        self.assertFalse(pending_november_withdrawals(view))
        view.turn_state.update(month=11, half="I")
        choices = pending_november_withdrawals(view)
        self.assertNotIn((georgia, georgia_uid), choices.values())
        with self.assertRaisesRegex(ValueError, "theatre pool"):
            apply_november_withdrawal(view, police, police_uid, "National Pool")
        self.assertIn(police_uid, view.units)
        apply_november_withdrawal(view, NOVEMBER_I_SOR, sor_uid)
        apply_november_withdrawal(view, absent, None)
        label = next(label for label, choice in choices.items() if choice == (police, police_uid))
        with patch.object(QInputDialog, "getItem", return_value=(label, True)), patch.object(
                QInputDialog, "getText", return_value=("North", True)):
            choose_grand_campaign_arrival(view, self.window)
        self.assertEqual(set(view.units), {georgia_uid})
        scope = ("allied", "soviet union", "nkvd", "north")

        def balances():
            history = view.action_history
            return replacement_history(history["entries"][:history["cursor"]])[0]

        self.assertEqual(set(balances()), {scope})
        self.assertEqual(balances()[scope], {"infantry": Fraction(3, 2), "armour": 0, "artillery": 0, "heavy_armour": 0})
        for type_id in (police, absent, NOVEMBER_I_SOR):
            with self.assertRaisesRegex(ValueError, "permanently disbanded"):
                view.place_counter(counter(type_id))
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(set(view.units), {police_uid, georgia_uid})
        self.assertFalse(balances())
        save = self.root / "november-withdrawals.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(set(view.units), {georgia_uid})
        self.assertEqual(balances()[scope]["infantry"], Fraction(3, 2))

    def test_absent_cavalry_retirement_closes_dead_pile_without_srp_credit(self):
        from game.ground_replacements import GroundReplacements

        view = self.view
        type_id = next(iter(JULY_II_CAVALRY_DISBAND))
        view.turn_state.update(month=7, half="II")
        view.selected_hex_key = ARRIVALS[0].site
        counter = {"type_id": type_id, "image_path": f"{type_id.rsplit(':', 1)[1]}.png", "name": "6K Chongar"}
        uid = view.place_counter(counter)
        with self.assertRaisesRegex(ValueError, "absent"):
            retire_absent_cavalry(view, type_id)
        self.assertTrue(view.undo_counter_action())

        change = {"before": {"type_id": type_id}, "after": None}
        loss = ("fixture-combat", uid)
        posts = {loss: ({"replaceable": True}, change)}
        losses = {loss: change}
        replacements = GroundReplacements(view)
        self.assertIn(loss, replacements.ready_to_rebuild(losses, posts, {}))
        label = next(label for label, candidate in pending_absent_cavalry(view).items() if candidate == type_id)
        with patch.object(QInputDialog, "getItem", return_value=(label, True)):
            choose_grand_campaign_arrival(view, self.window)
        self.assertFalse(replacements.ledger()[0])
        self.assertFalse(replacements.ready_to_rebuild(losses, posts, {}))
        with self.assertRaisesRegex(ValueError, "permanently disbanded"):
            view.place_counter(counter)

        self.assertTrue(view.undo_counter_action())
        self.assertIn(loss, replacements.ready_to_rebuild(losses, posts, {}))
        saved = self.root / "july-ii-absent-cavalry.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn(type_id, pending_absent_cavalry(view).values())
        self.assertFalse(replacements.ledger()[0])
        self.assertFalse(replacements.ready_to_rebuild(losses, posts, {}))

    def test_mech_conversion_preserves_instance_and_defers_armour_credit(self):
        view = self.view
        source, target = next(iter(JULY_II_MECH_SOURCES)), next(iter(JULY_II_MECH_TARGETS))
        catalog_path = self.root / "assets" / "counters" / "unit_definitions.json"
        catalog = json.loads(catalog_path.read_text())
        base = {"review_status": "Verified", "nationality": "Soviet Union", "counter_category": "Ground unit",
                "front_image": "lenin-dd.png", "back_appearance": "Printed image", "back_image": "mech-back.png"}
        image = QPixmap(24, 24)
        image.fill(Qt.GlobalColor.blue)
        self.assertTrue(image.save(str(self.root / "mech-back.png")))
        catalog["definitions"].update({
            source: {**base, "unit_type": "Mechanised", "unit_size": "Division",
                     "faces": {"back": {"status": "Reduced", "descriptors": ["Semi Motorized"]}},
                     "ground": {"back": {"combat_strength": "6", "movement": "12"}}},
            target: {**base, "unit_type": "Infantry", "unit_size": "Regiment",
                     "faces": {"front": {"status": "Full strength", "descriptors": ["Semi Motorized"]}},
                     "ground": {"front": {"attack": "2", "defense": "3", "movement": "12"}}},
            "test-infantry": {**base, "unit_type": "Infantry", "unit_size": "Division",
                              "faces": {"front": {"status": "Full strength"}, "back": {"status": "Reduced"}},
                              "ground": {"front": {"attack": "7", "defense": "8", "movement": "6"}}},
        })
        catalog_path.write_text(json.dumps(catalog))
        site = ARRIVALS[0].site
        view.selected_hex_key = site
        counter = {"type_id": source, "image_path": "mech-back.png", "name": "204m"}
        uid = view.place_counter(counter)
        proof = "Reviewed overland supply line to the Red Army replacement source."
        with self.assertRaisesRegex(ValueError, "eligible Soviet conversion"):
            convert_mech(view, uid, target, "South", proof)
        view.turn_state.update(month=7, half="II")
        admin = view.turn_state.copy()
        view.turn_state["substep_index"] -= 1
        view.review_ground_supply(uid, "General")
        view.turn_state = admin
        with patch.object(view, "get_hex_ezoi_level", return_value="Full"):
            with self.assertRaisesRegex(ValueError, "enemy ZOI"):
                convert_mech(view, uid, target, "South", proof)
        guard = view.place_counter({"type_id": "test-infantry", "name": "Infantry at the site", "image_path": "mech-back.png"})
        with patch.object(view, "get_hex_ezoi_level", return_value="Unknown"):
            with self.assertRaisesRegex(ValueError, "Review the hex"):
                convert_mech(view, uid, target, "South", proof)
        with patch.object(view, "get_hex_ezoi_level", return_value="Full"):
            convert_mech(view, uid, target, "South", proof)
        self.assertEqual((view.units[uid]["type_id"], view.units[uid]["hex_key"]), (target, site))
        self.assertEqual(view.ground_supply_status(view.units[uid]), "General")
        self.assertEqual(view.action_history["entries"][-1]["payload"]["zoi"],
                         {"level": "Full", "other_units": [{"unit_id": guard, "srp": "2"}]})
        self.assertFalse(replacement_history(view.action_history["entries"])[0])
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[uid]["type_id"], source)
        save = self.root / "mech-conversion.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[uid]["type_id"], target)
        with self.assertRaisesRegex(ValueError, "permanently disbanded or converted"):
            view.place_counter(counter)
        scope = ("allied", "soviet union", "red army", "south")
        next_turn = {**view.turn_state, "game_turn": view.turn_state["game_turn"] + 1}
        axis = {**next_turn, "player_turn_index": 0}
        entries = view.action_history["entries"]
        advance = lambda state: {"kind": "turn_advance", "payload": {"after_turn": state}}
        self.assertFalse(replacement_history([*entries, advance(axis)])[0])
        allocations, _, _ = replacement_history([*entries, advance(axis), advance(next_turn), advance(next_turn)])
        self.assertEqual(allocations[scope]["armour"], Fraction(1, 2))

    def test_engineer_conversion_charges_theatre_once_and_loads_both_catalogue_forms(self):
        from game.ground_replacements import GroundReplacements
        from rules.replacements import NATIONAL_SRP_POOL

        view = self.view
        source, (number, target) = next(iter(NOVEMBER_I_ENGINEERS.items()))
        reversible, _ = next(iter(REVERSIBLE_ENGINEERS.items()))
        base = {"review_status": "Verified", "nationality": "Soviet Union", "service": "Red Army",
                "counter_category": "Ground unit", "unit_type": "Combat Engineer",
                "front_image": "lenin-dd.png", "back_appearance": "Printed image", "back_image": "engineer-back.png"}
        image = QPixmap(24, 24)
        image.fill(Qt.GlobalColor.blue)
        self.assertTrue(image.save(str(self.root / "engineer-back.png")))
        path = self.root / "assets" / "counters" / "unit_definitions.json"
        catalog = json.loads(path.read_text())
        battalion = {"combat_strength": "(1)", "movement": "6"}
        regiment = {"combat_strength": "1", "movement": "6"}
        catalog["definitions"].update({
            source: {**base, "unit_size": "Battalion", "faces": {"front": {"printed_size_status": "[II]"}},
                     "ground": {"front": battalion}},
            target: {**base, "unit_size": "Regiment", "faces": {"front": {"printed_size_status": "III"}},
                     "ground": {"front": regiment}},
            reversible: {**base, "unit_size": "Regiment",
                         "faces": {"front": {"printed_size_status": "III"}, "back": {"printed_size_status": "[II]"}},
                         "ground": {"front": regiment, "back": battalion}},
        })
        path.write_text(json.dumps(catalog))
        site = ARRIVALS[0].site
        view.selected_hex_key = site
        first = {"type_id": source, "name": f"{number} Battalion", "image_path": "lenin-dd.png"}
        second = {"type_id": reversible, "name": "20 Battalion", "image_path": "engineer-back.png"}
        uid, other = view.place_counter(first), view.place_counter(second)
        proof = "Reviewed friendly replacement line."
        self.assertFalse(pending_engineer_conversions(view))
        view.turn_state.update(month=11, half="I")
        admin = view.turn_state.copy()
        view.turn_state["substep_index"] -= 1
        for unit_id in (uid, other):
            view.review_ground_supply(unit_id, "General")
        view.turn_state = admin
        with patch.object(view, "get_hex_ezoi_level", return_value="Full"):
            with self.assertRaisesRegex(ValueError, "enemy ZOI"):
                convert_engineer(view, uid, "South", proof)
        with self.assertRaisesRegex(ValueError, "Infantry SRP"):
            convert_engineer(view, uid, "South", proof)
        ledger = GroundReplacements(view)
        scope = ("allied", "soviet union", "red army", "south")
        basis = {"infantry": "1", "armour": "0", "artillery": "0", "heavy_armour": "0"}
        ledger.receive_production("soviet union", "Red Army", reference="Fixture receipt", due=(1941, 11, "I"),
                                  basis=basis, ruling=proof)
        ledger.ship_production((*scope[:3], NATIONAL_SRP_POOL), theatre="South", mode="rail", overseas=False,
                               manifest="Fixture shipment", basis=basis, ruling=proof)
        label = next(label for label, selected in pending_engineer_conversions(view).items() if selected == uid)
        with patch.object(QInputDialog, "getItem", return_value=(label, True)), patch.object(
                QInputDialog, "getText", side_effect=[("South", True), (proof, True)]):
            choose_grand_campaign_arrival(view, self.window)
        self.assertEqual((view.units[uid]["type_id"], view.units[uid]["hex_key"]), (target, site))
        self.assertEqual(ledger.ledger()[0][scope]["infantry"], Fraction(1, 2))
        convert_engineer(view, other, "South", proof)
        self.assertEqual((view.units[other]["type_id"], view.units[other]["active_face"]), (reversible, "front"))
        view.select_unit(other)
        self.assertIn("Grand Campaign Arrivals", view.flip_unavailable_reason())
        self.assertFalse(pending_engineer_conversions(view))
        self.assertEqual(ledger.ledger()[0][scope]["infantry"], 0)
        for counter in (first, second):
            with self.assertRaisesRegex(ValueError, "permanently disbanded or converted"):
                view.place_counter(counter)
        self.assertTrue(view.undo_counter_action())
        save = self.root / "november-engineers.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(ledger.ledger()[0][scope]["infantry"], Fraction(1, 2))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(ledger.ledger()[0][scope]["infantry"], 0)
        self.assertEqual(view.units[other]["active_face"], "front")

    def test_august_i_fixed_arrivals_record_their_published_faces(self):
        view = self.view
        self.assertFalse(set(AUGUST_I_ARRIVALS).intersection(pending_arrivals(view)))
        view.turn_state.update(month=8, half="I")
        self.assertEqual(pending_arrivals(view), (*AUGUST_I_ARRIVALS, *AUGUST_I_CITY_ARRIVALS))
        for arrival in AUGUST_I_ARRIVALS:
            self.assertEqual(view.mapped_hex_reference(arrival.site), "FB-" + arrival.destination.rsplit(" ", 1)[1])
            with patch("game.grand_campaign_arrivals.review_arrival",
                       return_value={"status": "General", "ruling": "Reviewed fixture supply.",
                                     "ground_schedule": arrival.schedule()}):
                uid = place_arrival(view, arrival)
            self.assertEqual((view.units[uid]["active_face"], view.units[uid]["hex_key"]), (arrival.face, arrival.site))
            row = view.action_history["entries"][-1]["payload"]["ground_schedule"]
            self.assertEqual(row["due"], [1941, 8, "I"])
            self.assertIn("printed p. 30 / PDF p. 31", row["reference"])
        self.assertEqual(pending_arrivals(view), AUGUST_I_CITY_ARRIVALS)
        self.assertTrue(view.undo_counter_action())
        path = self.root / "august-i-arrivals.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertEqual(pending_arrivals(view), (*AUGUST_I_ARRIVALS[-1:], *AUGUST_I_CITY_ARRIVALS))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(pending_arrivals(view), AUGUST_I_CITY_ARRIVALS)

    def test_august_i_city_choices_use_only_the_selected_city_and_right_source_page(self):
        view = self.view
        view.turn_state.update(month=8, half="I")
        moscow, leningrad = AUGUST_I_CITY_ARRIVALS[-1], AUGUST_I_CITY_ARRIVALS[0]
        for arrival, wrong_city, page in ((moscow, leningrad, 31), (leningrad, moscow, 30)):
            with self.assertRaisesRegex(ValueError, "verified friendly land"):
                place_arrival(view, arrival, site=wrong_city.city_sites[0])
            city = arrival.city_sites[-1]
            reference = view.mapped_hex_reference(city)
            with (patch.object(QInputDialog, "getItem", side_effect=[(arrival.label, True), (reference, True)]) as picker,
                  patch("game.grand_campaign_arrivals.review_arrival",
                        return_value={"status": "General", "ruling": "Reviewed city supply.",
                                      "ground_schedule": arrival.schedule()})):
                choose_grand_campaign_arrival(view, self.window)
            self.assertEqual(picker.call_args.args[3], [view.mapped_hex_reference(site) for site in arrival.city_sites])
            row = view.action_history["entries"][-1]["payload"]
            self.assertEqual(tuple(row["counter_changes"][0]["after"]["hex_key"]), city)
            self.assertIn(f"PDF p. {page}", row["ground_schedule"]["reference"])
            self.assertNotIn(arrival, pending_arrivals(view))

    def test_august_ii_arrivals_apply_only_in_their_window_and_record_the_selected_hex(self):
        view = self.view
        view.turn_state.update(month=8, half="I")
        self.assertFalse(set(AUGUST_II_ARRIVALS).intersection(pending_arrivals(view)))
        view.turn_state["half"] = "II"
        self.assertEqual(pending_arrivals(view), AUGUST_II_ARRIVALS)
        for arrival in AUGUST_II_ARRIVALS:
            site = arrival.city_sites[-1] if arrival.city_sites else arrival.site
            if not arrival.city_sites:
                self.assertEqual(view.mapped_hex_reference(site), "FB-" + arrival.destination.rsplit(" ", 1)[1])
            with patch("game.grand_campaign_arrivals.review_arrival",
                       return_value={"status": "General", "ruling": "Reviewed fixture supply.",
                                     "ground_schedule": arrival.schedule()}):
                uid = place_arrival(view, arrival, site=site)
            self.assertEqual((view.units[uid]["active_face"], view.units[uid]["hex_key"]), (arrival.face, site))
            row = view.action_history["entries"][-1]["payload"]["ground_schedule"]
            self.assertEqual(row["due"], [1941, 8, "II"])
            self.assertIn(f"printed p. {arrival.printed_page} / PDF p. {arrival.printed_page + 1}", row["reference"])
        self.assertEqual(pending_arrivals(view), ())

    def test_september_i_rated_support_and_ground_arrivals_match_their_printed_hexes(self):
        view = self.view
        view.turn_state.update(month=9, half="I")
        for index, arrival in enumerate(SEPTEMBER_I_ARRIVALS):
            site = arrival.site
            if site is None:
                site = arrival.city_sites[index % len(arrival.city_sites)]
            else:
                self.assertEqual(view.mapped_hex_reference(site), "FB-" + arrival.destination.rsplit(" ", 1)[1])
            with patch("game.grand_campaign_arrivals.review_arrival",
                       return_value={"status": "General", "ruling": "Reviewed fixture supply.",
                                     "ground_schedule": arrival.schedule()}):
                uid = place_arrival(view, arrival, site=site)
            self.assertEqual((view.units[uid]["active_face"], view.units[uid]["hex_key"]), ("front", site))
        self.assertEqual(pending_arrivals(view), ())

    def test_september_light_armour_can_defer_to_a_reviewed_soviet_major_city_once(self):
        view = self.view
        first, second = SEPTEMBER_I_LIGHT_ARMOUR_CHOICES
        view.turn_state.update(month=9, half="I", game_turn=6)
        self.assertEqual(pending_arrivals(view), SEPTEMBER_I_ARRIVALS)

        def supply_review(arrival):
            return patch("game.grand_campaign_arrivals.review_arrival",
                         return_value={"status": "General", "ruling": "Reviewed fixture supply.",
                                       "ground_schedule": arrival.schedule()})

        with supply_review(first):
            first_uid = place_arrival(view, first, site=first.city_sites[0])
        self.assertEqual(view.units[first_uid]["hex_key"], first.city_sites[0])
        view.turn_state.update(half="II", game_turn=7)
        deferred = SEPTEMBER_II_LIGHT_ARMOUR_CHOICES[1]
        self.assertEqual(pending_arrivals(view), (*SEPTEMBER_II_ARRIVALS, deferred))
        gorky = next(a.site for a in SEPTEMBER_I_ARRIVALS if a.destination == "Gorky QG:2708")
        alternate, *other_sites = second.city_sites
        view.map_definitions[gorky]["starting_nation"] = "Soviet Union"
        view.map_definitions[alternate].update(starting_nation="Soviet Union", settlement={"type": "Small City"})
        view.map_definitions[other_sites[0]]["starting_nation"] = "Poland"
        for bad_site in (alternate, other_sites[0]):
            with self.assertRaisesRegex(ValueError, "verified friendly land"):
                place_arrival(view, deferred, site=bad_site)
        view.hexes[gorky]["owner_side"] = "axis"
        with self.assertRaisesRegex(ValueError, "verified friendly land"):
            place_arrival(view, deferred, site=gorky)
        view.hexes[gorky]["owner_side"] = "allied"
        with (supply_review(deferred),
              patch.object(QInputDialog, "getItem",
                           side_effect=[(deferred.label, True), ("FB-QG:2708", True)]) as picker):
            choose_grand_campaign_arrival(view, self.window)
        self.assertEqual(picker.call_args.args[3], ["FB-QG:2708"])
        row = view.action_history["entries"][-1]["payload"]
        self.assertEqual(tuple(row["counter_changes"][0]["after"]["hex_key"]), gorky)
        self.assertEqual(row["ground_schedule"]["due"], [1941, 9, "II"])
        self.assertEqual(pending_arrivals(view), SEPTEMBER_II_ARRIVALS)

    def test_september_ii_fixed_arrivals_and_city_hq_use_the_printed_faces(self):
        view = self.view
        view.turn_state.update(month=9, half="II")
        self.assertEqual(pending_arrivals(view), (*SEPTEMBER_II_ARRIVALS, *SEPTEMBER_II_LIGHT_ARMOUR_CHOICES))
        for arrival in SEPTEMBER_II_ARRIVALS:
            site = arrival.city_sites[0] if arrival.city_sites else arrival.site
            if arrival.site:
                self.assertEqual(view.mapped_hex_reference(site), "FB-" + arrival.destination.rsplit(" ", 1)[1])
            with patch("game.grand_campaign_arrivals.review_arrival",
                       return_value={"status": "General", "ruling": "Reviewed fixture supply.",
                                     "ground_schedule": arrival.schedule()}):
                uid = place_arrival(view, arrival, site=site)
            self.assertEqual((view.units[uid]["active_face"], view.units[uid]["hex_key"]), (arrival.face, site))
            if arrival.type_id in SEPARATE_PARA_RIFLE_BRIGADES:
                unit = view.units[uid]
                definition = view.load_unit_definitions_lookup()[arrival.type_id]
                with self.assertRaisesRegex(ValueError, "optional Soviet OB conversion"):
                    reviewed_parachute_unit(view, uid)
                with self.assertRaisesRegex(ValueError, "optional Soviet OB conversion"):
                    Airborne(view).plan_reinforcement(arrival.type_id, "front", arrival.label, RIGA,
                                                      ruling="Test planned airborne reinforcement")
                self.assertFalse(crash_cargo_eligible(view, unit, definition))
        self.assertEqual(pending_arrivals(view), SEPTEMBER_II_LIGHT_ARMOUR_CHOICES)

    def test_fixed_ground_arrival_loss_keeps_conditional_fallback_and_replays(self):
        from rules.initial_phase import INITIAL_AIR, INITIAL_TASKS

        view = self.view
        view.turn_state.update(month=9, half="I", game_turn=6, weather_determined=True)
        while view.movement_window()[2] != INITIAL_AIR:
            view.turn_state = advance_turn_state(view.turn_state)
        blocked = next(arrival for arrival in SEPTEMBER_I_ARRIVALS if arrival.site and arrival.site != RIGA)
        unknown = next(arrival for arrival in SEPTEMBER_I_ARRIVALS
                       if arrival.site and arrival.site not in (blocked.site, RIGA))
        view.hexes[blocked.site]["owner_side"] = "axis"
        view.hexes[RIGA]["owner_side"] = "axis"
        view.hexes[unknown.site].pop("owner_side", None)
        review = [{"task": key, "finding": "completed", "evidence": "Reviewed deterministic fixture."}
                  for key, _ in INITIAL_TASKS[INITIAL_AIR]]
        view.advance_turn_phase(initial_review=review)
        row = view.action_history["entries"][view.action_history["cursor"] - 1]["payload"]
        self.assertIn(blocked.type_id, {loss["type_id"] for loss in row["lost_reinforcements"]})
        self.assertNotIn(unknown.type_id, {loss["type_id"] for loss in row["lost_reinforcements"]})
        self.assertNotIn(RIGA_NKVD_FALLBACK.type_id, {loss["type_id"] for loss in row["lost_reinforcements"]})
        self.assertEqual(replacement_history(view.action_history["entries"])[0], {})
        self.assertTrue(view.undo_counter_action())
        self.assertIn(blocked, pending_arrivals(view))
        path = self.root / "blocked-reinforcement.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertTrue(view.redo_counter_action())
        transition = view.action_history["entries"][view.action_history["cursor"] - 1]["payload"]
        self.assertEqual(transition["lost_reinforcements"], row["lost_reinforcements"])
        view.turn_state.update(half="II", game_turn=7, substep_index=1)
        self.assertIn(RIGA_NKVD_FALLBACK, pending_arrivals(view))

    def test_riga_fallback_uses_prior_soviet_initial_phase_control_and_pg_city(self):
        view = self.view
        view.turn_state.update(month=9, half="II", game_turn=7)
        view.hexes[RIGA]["owner_side"] = "axis"
        self.assertNotIn(RIGA_NKVD_FALLBACK, pending_arrivals(view))

        initial_end = next(index for index, substep in enumerate(PLAYER_TURN_SUBSTEPS)
                           if substep["substep_id"] == "initial_air_and_naval_coop")
        before = {**view.turn_state, "half": "I", "game_turn": 6, "substep_index": initial_end}
        append_event(view.action_history, "turn_advance", {
            "before_turn": before, "after_turn": advance_turn_state(before),
        }, "End the September I Soviet Initial Phase")
        self.assertIn(RIGA_NKVD_FALLBACK, pending_arrivals(view))

        # The Soviet recapture after the cutoff does not cancel the fallback.
        recapture = [{"key": list(RIGA), "before": "axis", "after": "allied"}]
        append_event(view.action_history, "hex_ownership", recapture, "Riga recaptured after the Initial Phase")
        view.apply_hex_ownership(recapture, "after")
        self.assertIn(RIGA_NKVD_FALLBACK, pending_arrivals(view))

        moscow = next(arrival for arrival in SEPTEMBER_I_ARRIVALS if arrival.name.startswith("235TB")).city_sites[0]
        with self.assertRaisesRegex(ValueError, "verified friendly land"):
            place_arrival(view, RIGA_NKVD_FALLBACK, site=moscow)
        tallinn = next(arrival.site for arrival in SEPTEMBER_I_ARRIVALS if arrival.name.startswith("21 NKVD"))
        view.map_definitions[tallinn]["settlement"] = {"type": "Small City"}
        with patch("game.grand_campaign_arrivals.review_arrival",
                   return_value={"status": "General", "ruling": "Reviewed Baltic supply.",
                                 "ground_schedule": RIGA_NKVD_FALLBACK.schedule()}):
            uid = place_arrival(view, RIGA_NKVD_FALLBACK, site=tallinn)
        self.assertEqual(view.units[uid]["hex_key"], tallinn)
        self.assertNotIn(RIGA_NKVD_FALLBACK, pending_arrivals(view))

    def test_riga_fallback_is_unavailable_if_axis_captured_the_city_after_cutoff(self):
        view = self.view
        initial_end = next(index for index, substep in enumerate(PLAYER_TURN_SUBSTEPS)
                           if substep["substep_id"] == "initial_air_and_naval_coop")
        before = {**view.turn_state, "month": 9, "half": "I", "game_turn": 6, "substep_index": initial_end}
        append_event(view.action_history, "turn_advance", {
            "before_turn": before, "after_turn": advance_turn_state(before),
        }, "End the September I Soviet Initial Phase")
        capture = [{"key": list(RIGA), "before": "allied", "after": "axis"}]
        append_event(view.action_history, "hex_ownership", capture, "Riga lost after the Initial Phase")
        view.apply_hex_ownership(capture, "after")
        view.turn_state.update(month=9, half="II", game_turn=7)
        self.assertNotIn(RIGA_NKVD_FALLBACK, pending_arrivals(view))

    def test_riga_fallback_recovers_a_departed_axis_temporary_controller(self):
        view = self.view
        catalog_path = self.root / "assets" / "counters" / "unit_definitions.json"
        catalog = json.loads(catalog_path.read_bytes())
        catalog["definitions"]["axis-occupation-fixture"] = {
            "nationality": "Germany", "review_status": "Verified", "counter_category": "Ground unit",
            "unit_type": "Infantry", "unit_size": "Battalion", "front_image": "lenin-dd.png",
            "faces": {"front": {"status": "Full strength", "printed_size_status": "II"}},
        }
        catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
        view.selected_hex_key = RIGA
        uid = view.place_counter({"type_id": "axis-occupation-fixture", "name": "Occupation fixture",
                                  "category": "Ground unit", "image_path": "lenin-dd.png"})
        self.assertEqual(view.assess_hex_occupation(RIGA), ("axis", None))
        initial_end = next(index for index, substep in enumerate(PLAYER_TURN_SUBSTEPS)
                           if substep["substep_id"] == "initial_air_and_naval_coop")
        before = {**view.turn_state, "month": 9, "half": "I", "game_turn": 6, "substep_index": initial_end}
        append_event(view.action_history, "turn_advance", {
            "before_turn": before, "after_turn": advance_turn_state(before),
        }, "End the September I Soviet Initial Phase")
        unit = view.units[uid]
        after = {**unit, "hex_key": LENIN_SITE}
        view.record_counter_action("move", unit, after, "Temporary controller leaves Riga")
        view.units[uid] = after
        self.assertEqual(view.assess_hex_occupation(RIGA), (None, None))
        view.turn_state.update(month=9, half="II", game_turn=7)
        self.assertIn(RIGA_NKVD_FALLBACK, pending_arrivals(view))

    def test_october_i_arrivals_include_city_choice_guards_hq_and_named_reduced_faces(self):
        view = self.view
        view.turn_state.update(month=10, half="I", game_turn=8)
        self.assertEqual(pending_arrivals(view), OCTOBER_I_ARRIVALS)
        gorky = next(a.site for a in OCTOBER_I_ARRIVALS if a.destination == "Gorky QG:2708")
        for arrival in OCTOBER_I_ARRIVALS:
            site = arrival.city_sites[0] if arrival.city_sites else gorky if arrival.city_scope else arrival.site
            if arrival.site:
                self.assertEqual(view.mapped_hex_reference(site), "FB-" + arrival.destination.rsplit(" ", 1)[1])
            with patch("game.grand_campaign_arrivals.review_arrival",
                       return_value={"status": "General", "ruling": "Reviewed fixture supply.",
                                     "ground_schedule": arrival.schedule()}):
                uid = place_arrival(view, arrival, site=site)
            self.assertEqual((view.units[uid]["active_face"], view.units[uid]["hex_key"]), (arrival.face, site))
        self.assertEqual(pending_arrivals(view), ())

    def test_october_ii_arrivals_record_city_and_fixed_destinations_after_due_date(self):
        view = self.view
        view.turn_state.update(month=10, half="I", game_turn=8)
        self.assertFalse(set(OCTOBER_II_ARRIVALS).intersection(pending_arrivals(view)))
        view.turn_state.update(half="II", game_turn=9)
        self.assertEqual(pending_arrivals(view), OCTOBER_II_ARRIVALS)
        gorky = next(a.site for a in OCTOBER_II_ARRIVALS if a.destination == "Gorky QG:2708")
        for arrival in OCTOBER_II_ARRIVALS:
            site = arrival.site or gorky
            if arrival.site:
                self.assertEqual(view.mapped_hex_reference(site), "FB-" + arrival.destination.rsplit(" ", 1)[1])
            with patch("game.grand_campaign_arrivals.review_arrival",
                       return_value={"status": "General", "ruling": "Reviewed fixture supply.",
                                     "ground_schedule": arrival.schedule()}):
                uid = place_arrival(view, arrival, site=site)
            self.assertEqual((view.units[uid]["active_face"], view.units[uid]["hex_key"]), (arrival.face, site))
            row = view.action_history["entries"][-1]["payload"]["ground_schedule"]
            self.assertEqual(row["due"], [1941, 10, "II"])
            self.assertIn(f"printed p. {arrival.printed_page} / PDF p. {arrival.printed_page + 1}", row["reference"])
        self.assertEqual(pending_arrivals(view), ())

    def test_november_i_arrivals_use_published_faces_and_both_vmf_71_designations(self):
        view = self.view
        view.turn_state.update(month=11, half="I", game_turn=10)
        self.assertEqual(pending_arrivals(view), NOVEMBER_I_ARRIVALS)
        saratov = next(a.site for a in NOVEMBER_I_ARRIVALS if a.destination == "Saratov RF:0734")
        for arrival in NOVEMBER_I_ARRIVALS:
            site = arrival.city_sites[0] if arrival.city_sites else saratov if arrival.city_scope else arrival.site
            if arrival.site:
                self.assertEqual(view.mapped_hex_reference(site), "FB-" + arrival.destination.rsplit(" ", 1)[1])
            with patch("game.grand_campaign_arrivals.review_arrival",
                       return_value={"status": "General", "ruling": "Reviewed fixture supply.",
                                     "ground_schedule": arrival.schedule()}):
                uid = place_arrival(view, arrival, site=site)
            self.assertEqual((view.units[uid]["active_face"], view.units[uid]["hex_key"]), (arrival.face, site))
            row = view.action_history["entries"][-1]["payload"]["ground_schedule"]
            self.assertEqual(row["due"], [1941, 11, "I"])
            self.assertIn(f"printed p. {arrival.printed_page} / PDF p. {arrival.printed_page + 1}", row["reference"])
        self.assertEqual(pending_arrivals(view), ())
        deployed = {unit["type_id"]: view.mapped_hex_reference(unit["hex_key"]) for unit in view.units.values()}
        self.assertEqual(deployed["vassal:133:241741"], "FB-PG:2125")
        self.assertEqual(deployed["vassal:133:241740"], "FB-SG:3030")

    def test_november_ii_arrivals_use_reviewed_destinations_and_replay(self):
        self.assertEqual(len(NOVEMBER_II_ARRIVALS), 21)
        self.exercise_dated_arrivals(NOVEMBER_II_ARRIVALS, (1941, 11, "I"), 11)

    def test_december_i_arrivals_use_reviewed_destinations_and_replay(self):
        self.assertEqual(len(DECEMBER_I_ARRIVALS), 14)
        self.exercise_dated_arrivals(DECEMBER_I_ARRIVALS, (1941, 11, "II"), 12)

    def test_december_ii_arrivals_use_reviewed_destinations_and_replay(self):
        self.assertEqual(len(DECEMBER_II_ARRIVALS), 12)
        self.exercise_dated_arrivals(DECEMBER_II_ARRIVALS, (1941, 12, "I"), 13)

    def test_january_i_arrivals_use_1942_date_and_reviewed_destinations(self):
        self.assertEqual(len(JANUARY_I_ARRIVALS), 19)
        self.exercise_dated_arrivals(JANUARY_I_ARRIVALS, (1941, 12, "II"), 14)

    def test_january_ii_arrivals_use_reviewed_destinations_and_replay(self):
        self.assertEqual(len(JANUARY_II_ARRIVALS), 3)
        self.exercise_dated_arrivals(JANUARY_II_ARRIVALS, (1942, 1, "I"), 15)

    def test_february_i_mortar_arrivals_reserve_named_city_across_hexes_and_history(self):
        view = self.view
        view.turn_state.update(year=1942, month=2, half="I", game_turn=16)
        self.assertEqual(len(pending_arrivals(view)), 23)
        adjacent = ("Map 5", "FB-PG", 47, 74)
        gorky = FEBRUARY_I_ARRIVALS[0].site
        voronezh = FEBRUARY_I_ARRIVALS[1].site
        for site, name in ((LENINGRAD_PORT, "Leningrad"), (adjacent, "Leningrad East"),
                           (gorky, "Gorky"), (voronezh, "Voronezh")):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "allied"}
            view.map_definitions[site] = {"surface": "Land", "review_status": "Verified", "terrain": ["Clear"],
                                          "settlement": {"type": "Major City", "name": name}}
        limited = [order for order in FEBRUARY_I_ARRIVALS if order.distinct_city]
        regional = next(order for order in FEBRUARY_I_ARRIVALS if order.city_scope == "pg_ph")
        self.assertNotIn(gorky, eligible_arrival_sites(view, regional))
        self.assertIn(LENINGRAD_PORT, eligible_arrival_sites(view, regional))
        for order, site in zip(limited[:2], (LENINGRAD_PORT, gorky)):
            with patch("game.grand_campaign_arrivals.review_arrival", return_value={
                    "status": "General", "ruling": "Reviewed mortar arrival supply.", "ground_schedule": order.schedule()}):
                place_arrival(view, order, site=site)
        with self.assertRaisesRegex(ValueError, "verified friendly land"):
            place_arrival(view, limited[-1], site=adjacent)
        fixture_cities = {LENINGRAD_PORT, adjacent, gorky, voronezh}
        self.assertEqual(fixture_cities.intersection(eligible_arrival_sites(view, limited[-1])), {voronezh})
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(fixture_cities.intersection(eligible_arrival_sites(view, limited[-1])), {gorky, voronezh})
        path = self.root / "mortar-city-arrivals.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(fixture_cities.intersection(eligible_arrival_sites(view, limited[-1])), {voronezh})
        for arrivals, count, half, month, turn in ((FEBRUARY_II_ARRIVALS, 15, "II", 2, 17),
                                                   (MARCH_I_ARRIVALS, 16, "I", 3, 18),
                                                   (MARCH_II_ARRIVALS, 23, "II", 3, 19),
                                                   (APRIL_I_ARRIVALS, 27, "I", 4, 20),
                                                   (APRIL_II_ARRIVALS, 20, "II", 4, 21)):
            view.turn_state.update(half=half, month=month, game_turn=turn)
            self.assertEqual(pending_arrivals(view), arrivals)
            self.assertEqual(len(arrivals), count)
            next_mortar = next(order for order in arrivals if order.distinct_city)
            self.assertEqual(fixture_cities.intersection(eligible_arrival_sites(view, next_mortar)), fixture_cities)
            for order in arrivals:
                site = order.site or eligible_arrival_sites(view, order)[0]
                with patch("game.grand_campaign_arrivals.review_arrival", return_value={
                        "status": "General", "ruling": "Reviewed arrival supply.", "ground_schedule": order.schedule()}):
                    uid = place_arrival(view, order, site=site)
                self.assertEqual(view.units[uid]["hex_key"], site)
            self.assertEqual(pending_arrivals(view), ())
        self.assertTrue(view.undo_counter_action())
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertEqual(pending_arrivals(view), (APRIL_II_ARRIVALS[-1],))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(pending_arrivals(view), ())

    def test_may_i_arrivals_use_reviewed_destinations_and_replay(self):
        self.assertEqual(len(MAY_I_ARRIVALS), 23)
        self.exercise_dated_arrivals(MAY_I_ARRIVALS, (1942, 4, "II"), 22)

    def test_may_ii_arrivals_use_reviewed_destinations_and_replay(self):
        self.assertEqual(len(MAY_II_ARRIVALS), 11)
        self.exercise_dated_arrivals(MAY_II_ARRIVALS, (1942, 5, "I"), 23)

    def exercise_dated_arrivals(self, arrivals, previous_date, game_turn):
        view = self.view
        year, month, half = previous_date
        view.turn_state.update(year=year, month=month, half=half, game_turn=game_turn - 1)
        self.assertFalse(set(arrivals).intersection(pending_arrivals(view)))
        year, month, half = arrivals[0].due
        view.turn_state.update(year=year, month=month, half=half, game_turn=game_turn)
        self.assertEqual(pending_arrivals(view), arrivals)
        verification_city = next(arrival.site for arrival in arrivals if arrival.site)
        path = self.root / "scheduled-arrivals.json"
        for arrival in arrivals:
            site = arrival.site or verification_city
            if arrival.site:
                self.assertEqual(view.mapped_hex_reference(site), "FB-" + arrival.destination.rsplit(" ", 1)[1])
            with patch("game.grand_campaign_arrivals.review_arrival",
                       return_value={"status": "General", "ruling": "Reviewed fixture supply.",
                                     "ground_schedule": arrival.schedule()}):
                uid = place_arrival(view, arrival, site=site)
            self.assertEqual((view.units[uid]["active_face"], view.units[uid]["hex_key"]), (arrival.face, site))
            row = view.action_history["entries"][-1]["payload"]["ground_schedule"]
            self.assertEqual(row["due"], list(arrival.due))
            self.assertIn(f"printed p. {arrival.printed_page} / PDF p. {arrival.printed_page + 1}", row["reference"])
        self.assertEqual(pending_arrivals(view), ())
        self.assertTrue(view.undo_counter_action())
        self.assertNotIn(uid, view.units)
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertEqual(pending_arrivals(view), (arrivals[-1],))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[uid]["hex_key"], site)
        self.assertEqual(pending_arrivals(view), ())

    def test_wrong_date_side_scenario_and_destination(self):
        view = self.view
        view.campaign_metadata["scenario_title"] = "Another scenario"
        self.assertEqual(pending_arrivals(view), ())
        del view.campaign_metadata["scenario_title"]
        view.turn_state.update(month=5)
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
