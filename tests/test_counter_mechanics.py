"""Counter mechanics tests use temporary saves/images and no original artwork."""
import copy
from fractions import Fraction
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap, QKeyEvent, QMouseEvent
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox
from maps.map_view import MapView
from maps.campaign_layout import barbarossa_boards
from maps.campaign_grid_definitions import barbarossa_grids
from counters.counter_state import restore_units, stack_ids
from counters.stack_inspector import StackInspector
from counters.counter_browser import CounterBrowser
from game.turn_panel import (DecisiveCasualtyDialog, GroundCombatLossDialog, GroundCombatOddsDialog, GroundCombatRetreatDialog,
                             InitiativeReviewDialog, StackingReviewDialog, TurnPanel)
from game.combat_retreat import CombatRetreatPlan
from game.overrun_dialog import GroundOverrunDialog
from game.rail_dialog import RailOperationsDialog
from game.rail_work import RailNetwork, RailWork
from game.field_fortifications import FieldWorks
from game.field_fortification_dialog import FieldFortificationDialog
from game.overrun import GroundOverrun
from game.water_dialog import WaterTransportDialog
from game.water_transport import WaterRoutes, WaterTransport
from rules.rail_capacity import CapacityLedger
from game.supply_review import CollapseDialog, SupplyReviewDialog
from game.logistics_dialog import LogisticsDialog
from game.ground_replacements import GroundReplacements
from game.replacements_dialog import (DonateGroundSRPsDialog, GroundReplacementsDialog, RebuildGroundUnitDialog,
                                      ReviewGroundLossDialog)
from game.history_panel import HistoryPanel
from rules.turn_sequence import (advance_turn_state, current_substep, declare_ground_attack,
                                 default_turn_state, pending_ground_attacks, phasing_side)
from rules.supply import ContinentalSupplyTrace
from rules.weather import advance_weather_state
from maps.hex_model import hex_vertices

class CounterMechanicsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.image = self.root / "counter.png"
        pixmap = QPixmap(24, 24)
        pixmap.fill(Qt.GlobalColor.blue)
        pixmap.save(str(self.image))
        self.window = QMainWindow()
        self.view = MapView(self.window)
        self.view.counter_project_dir = self.root
        self.window.setCentralWidget(self.view)
        self.boards = {bid: {"origin": (x, y), "size": (w, h)}
                       for bid, filename, x, y, w, h in barbarossa_boards}
        region = barbarossa_grids["Map 2"]["regions"][0]["name"]
        self.key = self.view.canonical_hex_key(("Map 2", region, 8, 45))
        self.load_maps(None)
        self.view.selected_hex_key = self.key
        self.view.hexes = {self.key: {"units": [], "game_reference": "test"}}
        # Explicit synthetic terrain for movement tests. Unmapped live hexes no
        # longer receive an invented 1-MP cost; tests must supply their inputs.
        self.view.map_definitions = {
            (board, region, column, row): {
                "review_status": "Verified", "terrain": ["Clear"], "weather_zone": "CC"}
            for board, region in (("Map 2", region), ("Map 5", "HP-A"))
            for column in range(-5, 31) for row in range(20, 71)
        }
        self.inspector = StackInspector(self.view)

    def tearDown(self):
        self.inspector.close()
        self.window.close()
        self.temp.cleanup()

    def load_maps(self, unused):
        self.view.reset_counter_selection()
        self.view.map_scene.clear()
        self.view.board_records = copy.deepcopy(self.boards)
        self.view.debug_marker = self.view.map_scene.addRect(0, 0, 1, 1)
        self.view.map_item = self.view.debug_marker

    def place(self):
        return self.view.place_counter({"type_id": "same-type", "name": "Test counter",
                                        "image_path": str(self.image)})

    def prepare_movement_phase(self):
        # Establish the starting phase without adding unrelated history events.
        while current_substep(self.view.turn_state)["substep_id"] != "movement_ground_and_air":
            self.view.turn_state = advance_turn_state(self.view.turn_state)
        self.view.turn_state["weather_state"] = advance_weather_state(
            self.view.turn_state["weather_state"], 6, faces=[5, 1])

    def review_attack_fixture(self, target, *origins):
        view = self.view
        for key in (target, *origins):
            props = view.map_definitions.setdefault(key, {})
            for field, value in (("review_status", "Verified"), ("terrain", ["Clear"]),
                                 ("surface", "Land"), ("weather_zone", "CC")):
                props.setdefault(field, value)
        sides = view.map_definitions[target].setdefault("hexsides", {})
        for key, side in view.movement_neighbors(target, {}):
            if key in origins:
                edge = sides.setdefault(str(side), {})
                for field in ("high_mountain", "relief", "waterway", "escarpment", "coastal_cliff"):
                    edge.setdefault(field, "None")
        view.turn_state["weather_state"] = advance_weather_state(view.turn_state["weather_state"], 6, faces=[5, 1])

    def test_selection_stack_and_round_trip(self):
        first, second = self.place(), self.place()
        self.assertNotEqual(first, second)
        self.assertEqual(stack_ids(self.view.units, self.key), [first, second])
        self.assertEqual(self.inspector.results.count(), 2)
        self.assertEqual(self.inspector.results.item(0).data(Qt.ItemDataRole.UserRole), second)
        self.inspector.results.setCurrentRow(1)
        self.assertEqual(self.view.selected_unit_id, first)
        self.assertIsNotNone(self.view.unit_highlight)
        self.assertLess(self.view.unit_items[first].zValue(), self.view.unit_items[second].zValue())
        self.view.units[first]["future_state"] = {"keep": True}
        # Simulate a newer writer that records an additional instance field.
        self.view.action_history["entries"][0]["after"]["future_state"] = {"keep": True}
        self.view.campaign_metadata = {"future_header": "preserve"}
        path = self.root / "campaign.json"
        self.view.save_campaign(path)
        before = json.loads(path.read_text(encoding="utf-8"))
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.selected_unit_id, first)
        self.assertEqual(stack_ids(self.view.units, self.key), [first, second])
        self.assertEqual(self.view.units[first]["future_state"], {"keep": True})
        self.assertEqual(self.view.unit_items[first].pixmap().size().width(), 24)
        self.view.save_campaign(path)
        after = json.loads(path.read_text(encoding="utf-8"))
        # Hex loading intentionally recalculates derived geometry/reference fields.
        self.assertEqual(after["units"], before["units"])
        self.assertEqual(after["selected_unit_id"], before["selected_unit_id"])
        self.assertEqual(after["future_header"], before["future_header"])
        self.assertFalse(path.with_suffix(".json.tmp").exists())

    def test_ah_losses_apply_to_counters_and_survive_save_undo_redo(self):
        target = self.view.canonical_hex_key(("Map 8", "FB-QE", 53, 93))
        origin, _ = next(iter(self.view.movement_neighbors(target, {})))
        self.view.hexes = {key: {"game_reference": name, "units": []} for key, name in
                           ((origin, "Attacker hex"), (target, "Defender hex"))}
        back = self.root / "reduced.png"
        pixmap = QPixmap(24, 24)
        pixmap.fill(Qt.GlobalColor.red)
        self.assertTrue(pixmap.save(str(back)))
        definitions = {}

        def place_ground(key, name, nation, size, *, reduce=False):
            self.view.selected_hex_key = key
            definition = {
                "type_id": name, "name": name, "counter_category": "Ground unit",
                "review_status": "Verified", "nation": nation, "nationality": nation,
                "unit_type": "Infantry", "unit_size": size,
                "front_image": str(self.image),
                "back_image": str(back) if reduce else None,
                "back_appearance": "Printed image" if reduce else "Blank color",
                "blank_back_color": "#ffffff",
                "ground": {"front": {"movement": "6"}},
                "faces": {
                    "front": {"status": "Full strength"},
                    "back": {"status": "Reduced", "printed_size_status": "Reduced"} if reduce
                            else {"status": "Not applicable"},
                },
            }
            definitions[name] = definition
            return self.view.place_counter({"type_id": name, "name": name, "image_path": str(self.image)})

        division = place_ground(origin, "Axis division", "Germany", "Division", reduce=True)
        regiment = place_ground(origin, "Axis regiment", "Germany", "Regiment")
        place_ground(target, "Defending division", "Soviet Union", "Division")
        place_ground(target, "Defending brigade", "Soviet Union", "Brigade")

        catalog = self.root / "assets" / "counters" / "unit_definitions.json"
        catalog.parent.mkdir(parents=True)
        catalog.write_text(json.dumps({
            "format": "tsww-barbarossa-unit-definitions", "version": 1, "definitions": definitions,
        }), encoding="utf-8")
        while current_substep(self.view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            self.view.turn_state = advance_turn_state(self.view.turn_state)
        self.review_attack_fixture(target, origin)
        for uid in (division, regiment):
            self.view.select_unit(uid)
            self.view.declare_selected_ground_attack(target)
        while current_substep(self.view.turn_state)["substep_id"] != "combat_resolution":
            self.view.turn_state = advance_turn_state(self.view.turn_state)
        attack = pending_ground_attacks(self.view.turn_state)[0]
        attack_id = attack["attack_id"]
        original = copy.deepcopy(self.view.units)
        cursor = self.view.action_history["cursor"]

        _, _, defending, options = self.view.combat_attacker_loss_context(attack_id)
        self.assertEqual(defending, 6)
        self.assertEqual([(o.full_loss, o.reduction_loss) for o in options], [(4, 2), (1, None)])
        with self.assertRaisesRegex(ValueError, "fall short"):
            self.view.apply_combat_attacker_losses(attack_id, "AH", 0, {division: "reduce"})
        with self.assertRaisesRegex(ValueError, "exact loss"):
            self.view.apply_combat_attacker_losses(attack_id, "AH", 0, {division: "eliminate"})
        with patch("maps.map_view.face_pixmap", side_effect=ValueError("Missing casualty artwork")):
            with self.assertRaisesRegex(ValueError, "Missing casualty artwork"):
                self.view.apply_combat_attacker_losses(attack_id, "AH", 0, {division: "reduce", regiment: "eliminate"})
        self.assertEqual(self.view.units, original)
        self.assertEqual(self.view.action_history["cursor"], cursor)
        self.assertEqual(pending_ground_attacks(self.view.turn_state), [attack])

        def choose_losses(dialog):
            self.assertFalse(dialog.apply_button.isEnabled())
            for uid, loss in ((division, "reduce"), (regiment, "eliminate")):
                combo = dialog.choices[uid]
                combo.setCurrentIndex(combo.findData(loss))
            self.assertFalse(dialog.apply_button.isEnabled())
            dialog.confirmed.setChecked(True)
            self.assertTrue(dialog.apply_button.isEnabled())
            dialog.apply_button.click()
            return dialog.result()

        panel = TurnPanel(self.view, self.window)
        self.assertTrue(panel.apply_ah_button.isEnabled())

        def choose_chart(dialog):
            dialog.defence.setText("5")
            dialog.die_face.setText("3")
            dialog.round_down.setChecked(False)
            dialog.attack.setText("0")
            self.assertEqual(dialog.manual_column.count(), 13)
            self.assertFalse(dialog.apply_result.isEnabled())
            dialog.manual_column.setCurrentIndex(dialog.manual_column.findData("1:4"))
            self.assertIsNotNone(dialog.calculated_result)
            dialog.attack.setText("2")
            self.assertEqual(dialog.manual_column.count(), 3)
            self.assertFalse(dialog.apply_result.isEnabled())
            dialog.manual_column.setCurrentIndex(dialog.manual_column.findData("1:3"))
            dialog.modifier.setText(str(3 - dialog.crt_row))
            self.assertEqual(dialog.calculated_result, "AH")
            self.assertTrue(dialog.apply_result.isEnabled())
            dialog.apply_result.click()
            return dialog.DialogCode.Accepted

        with (patch.object(GroundCombatOddsDialog, "exec", choose_chart),
              patch.object(GroundCombatLossDialog, "exec", choose_losses)):
            panel.combat_odds_button.click()
        self.assertFalse(panel.apply_ah_button.isEnabled())
        self.assertEqual(self.view.action_history["cursor"], cursor + 1)
        payload = self.view.action_history["entries"][cursor]["payload"]
        self.assertEqual(payload["chart"], {"column": "1:3", "die_face": 3, "modifier": 0,
                                            "row": 3, "result": "AH", "manual_column": True})
        self.assertEqual((payload["defending_sp"], payload["retreated_sp"], payload["required_sp"]), ("6", "0", "3"))
        self.assertEqual(self.view.units[division]["active_face"], "back")
        self.assertNotIn(regiment, self.view.units)
        self.assertNotIn(regiment, self.view.unit_items)
        self.assertEqual(pending_ground_attacks(self.view.turn_state), [])

        applied = copy.deepcopy(self.view.units)

        path = self.root / "ah-combat.json"
        self.view.save_campaign(path)
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.units, applied)
        with patch("maps.map_view.face_pixmap", side_effect=ValueError("Missing casualty artwork")):
            self.assertFalse(self.view.undo_counter_action())
        self.assertEqual(self.view.units, applied)
        self.assertEqual(self.view.action_history["cursor"], cursor + 1)
        self.assertTrue(self.view.undo_counter_action())
        self.assertEqual(self.view.units, original)
        self.assertIn(regiment, self.view.unit_items)
        self.assertEqual(pending_ground_attacks(self.view.turn_state), [attack])
        self.view.save_campaign(path)
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertTrue(self.view.redo_counter_action())
        self.assertEqual(self.view.units, applied)
        self.assertEqual(self.view.action_history["entries"][cursor]["payload"]["chart"], payload["chart"])
        history = HistoryPanel(self.view)
        self.addCleanup(history.close)
        self.assertIn("row 3 → AH · player-selected column", history.details.toPlainText())
        self.assertNotIn(regiment, self.view.unit_items)
        self.assertEqual(pending_ground_attacks(self.view.turn_state), [])

        self.assertTrue(self.view.undo_counter_action())

        def choose_zero_strength_chart(dialog):
            dialog.attack.setText("0")
            dialog.defence.setText("5")
            dialog.die_face.setText("1")
            dialog.manual_column.setCurrentIndex(dialog.manual_column.findData("1:4"))
            self.assertEqual(dialog.calculated_result, "AE")
            self.assertEqual(dialog.apply_result.text(), "Resolve Result")
            dialog.apply_result.click()
            return dialog.DialogCode.Accepted

        with (patch.object(GroundCombatOddsDialog, "exec", choose_zero_strength_chart),
              patch.object(panel, "resolve_decisive_result") as resolve):
            panel.combat_odds_button.click()
        self.assertEqual(resolve.call_args.args, ("AE",))
        self.assertEqual(resolve.call_args.kwargs["chart"]["column"], "1:4")
        self.assertEqual(self.view.units, original)

        def choose_quarter_losses(dialog):
            self.assertEqual(dialog.result_code, "AQ")
            self.assertIn("Required 1.5 SP", dialog.summary.text())
            combo = dialog.choices[division]
            combo.setCurrentIndex(combo.findData("reduce"))
            dialog.confirmed.setChecked(True)
            self.assertTrue(dialog.apply_button.isEnabled())
            dialog.apply_button.click()
            return dialog.result()
        with patch.object(GroundCombatLossDialog, "exec", choose_quarter_losses):
            panel.apply_aq_button.click()
        self.assertEqual(self.view.action_history["entries"][cursor]["payload"]["result"], "AQ")
        self.assertEqual(self.view.units[division]["active_face"], "back")
        self.assertIn(regiment, self.view.units)

    def test_ground_replacements_post_and_rebuild_through_turn_panel(self):
        view = self.view
        target = view.canonical_hex_key(("Map 8", "FB-QE", 53, 93))
        neighbors = [key for key, _ in view.movement_neighbors(target, {})]
        origin, other = neighbors[:2]
        for key, side in ((target, "allied"), (origin, "axis"), (other, "allied")):
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": side}
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        definition = catalog["definitions"]["same-type"]
        definition.update(unit_size="Division",
                          faces={"front": {"status": "Full strength"}, "back": {"status": "Reduced"}})
        catalog["definitions"] = {
            "axis": {**definition, "nationality": "Germany", "service": "German Army"},
            "soviet": {**definition, "nationality": "Soviet Union", "service": "Red Army"},
            "penal": {**definition, "nationality": "Soviet Union", "service": "Red Army", "unit_type": "Penal"},
            "reserve": {**definition, "nationality": "Germany", "service": "German Army"},
        }
        path.write_text(json.dumps(catalog))

        def place(key, type_id, label):
            view.selected_hex_key = key
            return view.place_counter({"type_id": type_id, "name": label, "image_path": str(self.image)})

        dead = [place(origin, "axis", f"Lost division {index}") for index in range(6)]
        reduced = place(origin, "axis", "Reduced division")
        survivor = place(origin, "reserve", "Reserve")
        for index in range(13):
            place(target, "soviet", f"Defender {index}")
        annihilated = place(other, "soviet", "Annihilated defender")
        penal = place(other, "penal", "Penal division")

        def reach(substep, side="axis"):
            while current_substep(view.turn_state)["substep_id"] != substep or phasing_side(view.turn_state) != side:
                view.turn_state = advance_turn_state(view.turn_state)

        reach("combat_declare_all_attacks")
        self.review_attack_fixture(target, origin)
        self.review_attack_fixture(other, origin)
        view.selected_hex_key = origin
        for uid in [*dead, reduced]:
            view.select_unit(uid)
            view.declare_selected_ground_attack(target)
        view.select_unit(survivor)
        view.declare_selected_ground_attack(other)
        reach("combat_resolution")
        panel = TurnPanel(view, self.window)
        self.addCleanup(panel.close)
        actions = GroundReplacements(view)
        self.assertFalse(panel.replacements_button.isEnabled())
        first, second = pending_ground_attacks(view.turn_state)
        view.apply_combat_attacker_losses(first["attack_id"], "AH", 0,
                                          {**dict.fromkeys(dead, "eliminate"), reduced: "reduce"})
        plan = view.plan_decisive_combat(second["attack_id"], "DA")
        required = view.stage_decisive_eliminations(plan, {annihilated: "eliminate", penal: "eliminate"})
        view.finish_decisive_plan(plan, required, {})
        view.apply_combat_retreat(plan)

        def open_review(dialog):
            self.assertEqual(dialog.pending.count(), 2)
            for _ in range(2):
                dialog.pending.setCurrentRow(0)
                dialog.review_button.click()
            self.assertEqual(dialog.pending.count(), 0)
            self.assertIn("Inf 0", dialog.pools.item(0).text())
            self.assertEqual(dialog.candidates.count(), 1)
            self.assertIn("Penal return", dialog.candidates.item(0).text())
            return dialog.result()

        def exclude_da(dialog):
            self.assertEqual(dialog.disposition, "annihilated")
            dialog.theatre.setText("Barbarossa")
            dialog.replaceable.setCurrentIndex(dialog.replaceable.findData(dialog.penal.isChecked()))
            dialog.ruling.setText("DA. OB allows the Penal return and permanently removes the ordinary defender.")
            dialog.confirm.click()
            return dialog.result()

        reach("initial_administration", "allied")
        panel.refresh()
        with (patch.object(GroundReplacementsDialog, "exec", open_review),
              patch.object(ReviewGroundLossDialog, "exec", exclude_da)):
            panel.replacements_button.click()

        reach("initial_administration")
        view.selected_hex_key = origin
        panel.refresh()
        self.assertTrue(panel.replacements_button.isEnabled())
        scope = ("axis", "germany", "german army", "barbarossa")

        def post_standard(dialog):
            dialog.theatre.setText("Barbarossa")
            dialog.mode.setCurrentIndex(dialog.mode.findData("standard"))
            dialog.replaceable.setCurrentIndex(dialog.replaceable.findData(True))
            cursor = view.action_history["cursor"]
            dialog.confirm.click()
            self.assertEqual(view.action_history["cursor"], cursor)
            self.assertIn("ruling", dialog.error.text())
            dialog.ruling.setText("Regular. Combat start unisolated. OB permits rebuild.")
            dialog.confirm.click()
            return dialog.result()

        def choose_rebuild(dialog, target_status):
            dialog.target.setCurrentText(target_status)
            dialog.ruling.setText("OB and continental placement checked. Reduced unit has start-of-phase LOS and no EZOI.")
            dialog.confirm.click()
            return dialog.result()

        def play_cycle(dialog):
            self.assertEqual(dialog.pending.count(), 7)
            dialog.pending.setCurrentRow(0)
            with patch.object(ReviewGroundLossDialog, "exec", return_value=0):
                dialog.review_button.click()
            self.assertEqual(dialog.pending.count(), 7)
            self.assertNotIn(scope, actions.ledger()[0])
            for _ in range(7):
                dialog.pending.setCurrentRow(0)
                with patch.object(ReviewGroundLossDialog, "exec", post_standard):
                    dialog.review_button.click()
            self.assertEqual(actions.ledger()[0][scope]["infantry"], Fraction(13, 2))
            self.assertEqual(actions.ledger()[0][scope]["artillery"], Fraction(13, 6))
            self.assertEqual(dialog.candidates.count(), 7)
            # Rebuild a reduced survivor, a dead counter to reduced strength and another to full.
            for label, target_status in (("Reduced division", "Full strength"),
                                         ("Lost division 0", "Reduced"), ("Lost division 1", "Full strength")):
                row = next(row for row in range(dialog.candidates.count())
                           if dialog.candidates.item(row).text().startswith(label + " ·"))
                dialog.candidates.setCurrentRow(row)
                with patch.object(RebuildGroundUnitDialog, "exec", lambda form: choose_rebuild(form, target_status)):
                    dialog.rebuild_button.click()
            self.assertEqual(actions.ledger()[0][scope]["infantry"], Fraction(1, 2))
            self.assertEqual(actions.ledger()[0][scope]["artillery"], Fraction(1, 6))
            dialog.candidates.setCurrentRow(0)

            def denied(form):
                result = choose_rebuild(form, "Full strength")
                self.assertIn("insufficient SRPs", form.error.text())
                return result

            with patch.object(RebuildGroundUnitDialog, "exec", denied):
                dialog.rebuild_button.click()
            return dialog.result()

        with patch.object(GroundReplacementsDialog, "exec", play_cycle):
            panel.replacements_button.click()
        self.assertEqual(view.units[reduced]["active_face"], "front")
        self.assertEqual(view.units[dead[0]]["active_face"], "back")
        self.assertEqual(view.units[dead[1]]["active_face"], "front")
        self.assertTrue(view.undo_counter_action())
        self.assertNotIn(dead[1], view.units)
        self.assertEqual(actions.ledger()[0][scope]["infantry"], Fraction(7, 2))
        saved = self.root / "ground-replacement-cycle.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[dead[1]]["active_face"], "front")
        self.assertEqual(actions.ledger()[0][scope]["infantry"], Fraction(1, 2))
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertEqual(view.units[dead[0]]["active_face"], "back")
        history = HistoryPanel(view)
        self.addCleanup(history.close)
        self.assertIn("Spent · Infantry 3", history.details.toPlainText())

        def confirm_donation(form):
            form.recipient.setCurrentIndex(form.recipient.findData("finland"))
            form.service.setText("Finnish Army")
            form.artillery.setText("1/2")
            form.ruling.setText("Germany donates Artillery SRPs in the Barbarossa theatre under 16.A.2.e.")
            form.confirm.click()
            self.assertIn("Insufficient SRPs", form.error.text())
            form.artillery.setText("1/12")
            form.confirm.click()
            return form.result()

        def open_donation(dialog):
            dialog.pools.setCurrentRow(0)
            dialog.donate_button.click()
            self.assertEqual(dialog.pools.count(), 2)
            return dialog.result()

        with (patch.object(GroundReplacementsDialog, "exec", open_donation),
              patch.object(DonateGroundSRPsDialog, "exec", confirm_donation)):
            panel.replacements_button.click()
        recipient = ("axis", "finland", "finnish army", "barbarossa")
        self.assertEqual(actions.ledger()[0][scope]["artillery"], Fraction(1, 12))
        self.assertEqual(actions.ledger()[0][recipient]["artillery"], Fraction(1, 12))
        self.assertTrue(view.undo_counter_action())
        self.assertNotIn(recipient, actions.ledger()[0])
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(actions.ledger()[0][recipient]["artillery"], Fraction(1, 12))

        reach("initial_administration", "allied")
        panel.refresh()
        view.selected_hex_key = other

        def check_penal_return(dialog):
            self.assertEqual(dialog.candidates.count(), 1)
            dialog.candidates.setCurrentRow(0)

            def choose_penal(form):
                result = choose_rebuild(form, "Full strength")
                if view.turn_state["game_turn"] < 3:
                    self.assertIn("one month", form.error.text())
                return result

            with patch.object(RebuildGroundUnitDialog, "exec", choose_penal):
                dialog.rebuild_button.click()
            return dialog.result()

        with patch.object(GroundReplacementsDialog, "exec", check_penal_return):
            panel.replacements_button.click()
            self.assertNotIn(penal, view.units)
            view.turn_state = advance_turn_state(view.turn_state)
            reach("initial_administration", "allied")
            panel.refresh()
            panel.replacements_button.click()
        self.assertIn(penal, view.units)
        self.assertNotIn(annihilated, view.units)
        self.assertIn("Scheduled Penal return under 10.E.4", history.details.toPlainText())
        self.assertTrue(view.undo_counter_action())
        self.assertNotIn(penal, view.units)

    def test_decisive_combat_results_stage_losses_retreat_and_advance(self):
        view = self.view
        target = view.canonical_hex_key(("Map 8", "FB-QE", 53, 93))
        origin = dict((side, key) for key, side in view.movement_neighbors(target, {}))[0]
        battlefield = {origin, target}
        battlefield.update(key for start in (origin, target) for key, _ in view.movement_neighbors(start, {}))
        for key in battlefield:
            view.hexes[key] = view.movement_hex_record(key)
            view.map_definitions[key] = {"review_status": "Verified", "surface": "Land",
                                         "terrain": ["Clear"], "weather_zone": "CC"}
        view.hexes[target]["owner_side"] = "allied"
        catalog_path = self.write_definition()
        catalog = json.loads(catalog_path.read_text())
        base = catalog["definitions"]["same-type"]
        base["faces"] = {"front": {"status": "Full strength"}, "back": {"status": "Reduced"}}
        catalog["definitions"] = {
            "axis": {**base, "nationality": "Germany", "unit_size": "Division"},
            "regiment": {**base, "nationality": "Germany", "unit_size": "Regiment",
                         "faces": {"front": {"status": "Full strength"}, "back": {"status": "Not applicable"}}},
            "defender": {**base, "nationality": "Soviet Union", "unit_size": "Division"},
        }
        catalog_path.write_text(json.dumps(catalog))

        def place_at(key, type_id):
            view.selected_hex_key = key
            return view.place_counter({"type_id": type_id, "name": type_id, "image_path": str(self.image)})

        division, regiment = place_at(origin, "axis"), place_at(origin, "regiment")
        defender = place_at(target, "defender")
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        self.review_attack_fixture(target, origin)
        view.selected_hex_key = origin
        for uid in (division, regiment):
            view.select_unit(uid)
            view.declare_selected_ground_attack(target)
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        panel = TurnPanel(view, self.window)
        self.addCleanup(panel.close)
        before = copy.deepcopy(view.units)
        cursor = view.action_history["cursor"]
        with (patch("game.turn_panel.QInputDialog.getItem", return_value=("EX", True)),
              patch.object(DecisiveCasualtyDialog, "exec", return_value=0)):
            panel.decisive_result_button.click()
        self.assertEqual(view.units, before)
        self.assertEqual(view.action_history["cursor"], cursor)

        for code, reciprocal in (("DE", None), ("EX", "2"), ("HX", "1"), ("AE", None), ("DA", None)):
            with self.subTest(code=code):
                def choose_losses(dialog):
                    if dialog.required is None:
                        for choice in dialog.choices.values():
                            reduce = choice.findData("reduce")
                            if reduce >= 0:
                                choice.setCurrentIndex(reduce)
                    else:
                        self.assertEqual(str(dialog.required), reciprocal)
                        uid, loss = (division, "reduce") if code == "EX" else (regiment, "eliminate")
                        choice = dialog.choices[uid]
                        choice.setCurrentIndex(choice.findData(loss))
                    self.assertTrue(dialog.confirm.isEnabled(), dialog.summary.text())
                    self.assertEqual(view.units, before)
                    dialog.confirm.click()
                    return dialog.result()

                def finish_result(dialog):
                    self.assertEqual(view.units, before)
                    dialog.confirmed.setChecked(True)
                    while dialog.plan.pending:
                        self.assertGreater(dialog.destination.count(), 0, dialog.summary.text())
                        dialog.stage.click()
                    if code == "DA":
                        item = dialog.advance.choices.item(0)
                        item.setCheckState(Qt.CheckState.Checked)
                    self.assertTrue(dialog.apply_button.isEnabled(), dialog.summary.text())
                    dialog.apply_button.click()
                    return dialog.result()

                with (patch("game.turn_panel.QInputDialog.getItem", return_value=(code, True)),
                      patch.object(DecisiveCasualtyDialog, "exec", choose_losses),
                      patch.object(GroundCombatRetreatDialog, "exec", finish_result)):
                    panel.decisive_result_button.click()
                entry = view.action_history["entries"][-1]
                self.assertEqual(entry["kind"], "combat_decisive")
                self.assertEqual(entry["payload"]["result"], code)
                if code == "AE":
                    self.assertEqual(view.units[defender]["hex_key"], target)
                    self.assertNotEqual(view.units[division]["hex_key"], origin)
                elif code == "DA":
                    self.assertNotIn(defender, view.units)
                    self.assertEqual(view.hexes[target]["owner_side"], "axis")
                    self.assertEqual(entry["payload"]["replacement_losses"][0]["disposition"], "annihilated")
                    save = self.root / "annihilation.json"
                    view.save_campaign(save)
                    with patch.object(view, "load_campaign", side_effect=self.load_maps):
                        view.load_campaign_save(save, self.root)
                    self.assertTrue(view.undo_counter_action())
                    self.assertEqual(view.units, before)
                    self.assertEqual(view.hexes[target]["owner_side"], "allied")
                    self.assertTrue(view.redo_counter_action())
                    self.assertNotIn(defender, view.units)
                else:
                    self.assertEqual(view.units[defender]["active_face"], "back")
                    self.assertNotEqual(view.units[defender]["hex_key"], target)
                self.assertTrue(view.undo_counter_action())
                self.assertEqual(view.units, before)

        # Undo the regiment's declaration so the two participating divisions tie.
        self.assertTrue(view.undo_counter_action())
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        attack = pending_ground_attacks(view.turn_state)[0]
        equal_ex = view.plan_decisive_combat(attack["attack_id"], "EX")
        self.assertEqual(equal_ex.decisive["loss_side"], "both")
        reciprocal = view.stage_decisive_eliminations(equal_ex, {division: "reduce", defender: "reduce"})
        view.finish_decisive_plan(equal_ex, reciprocal, {})
        self.assertEqual(equal_ex.pending, [])
        self.assertFalse(equal_ex.advance_allowed)
        view.apply_combat_retreat(equal_ex)
        self.assertEqual(view.units[defender]["hex_key"], target)
        self.assertTrue(view.undo_counter_action())

        # Make the regiment the only attacker and exercise the defender's HX election.
        self.assertTrue(view.undo_counter_action())
        view.selected_hex_key = origin
        view.select_unit(regiment)
        view.declare_selected_ground_attack(target)
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        panel.refresh()

        def hx_losses(dialog):
            if dialog.required is not None:
                self.assertEqual(dialog.required, Fraction(1, 2))
                choice = dialog.choices[defender]
                choice.setCurrentIndex(choice.findData("reduce"))
            dialog.confirm.click()
            return dialog.result()

        def hx_retreat(dialog):
            self.assertEqual(dialog.plan.pending, [defender])
            self.assertFalse(dialog.plan.advance_allowed)
            dialog.confirmed.setChecked(True)
            dialog.stage.click()
            dialog.apply_button.click()
            return dialog.result()

        with (patch("game.turn_panel.QInputDialog.getItem", side_effect=[("HX", True), ("Retreat", True)]),
              patch.object(DecisiveCasualtyDialog, "exec", hx_losses),
              patch.object(GroundCombatRetreatDialog, "exec", hx_retreat)):
            panel.decisive_result_button.click()
        self.assertNotIn(regiment, view.units)
        self.assertNotEqual(view.units[defender]["hex_key"], target)
        self.assertTrue(view.action_history["entries"][-1]["payload"]["decisive"]["defender_retires"])

    def test_dr_moves_defender_and_restores_attack_across_save_undo_redo(self):
        view = self.view
        target = view.canonical_hex_key(("Map 8", "FB-QE", 53, 93))
        neighbors = dict((side, key) for key, side in view.movement_neighbors(target, {}))
        origin, destination = neighbors[0], neighbors[3]
        view.hexes = {key: view.movement_hex_record(key) for key in (origin, target)}
        view.hexes[target]["owner_side"] = "allied"
        view.map_definitions.update({
            key: {"review_status": "Verified", "terrain": ["Clear"], "surface": "Land", "weather_zone": "CC"}
            for key in (target, *neighbors.values())
        })
        definitions = {}
        reduced_image = self.root / "reduced-advance.png"
        reduced_pixmap = QPixmap(22, 22)
        reduced_pixmap.fill(Qt.GlobalColor.red)
        self.assertTrue(reduced_pixmap.save(str(reduced_image)))
        for name, key, nationality in (("Axis division", origin, "Germany"), ("Soviet division", target, "Soviet Union")):
            view.selected_hex_key = key
            definitions[name] = {
                "counter_category": "Ground unit", "review_status": "Verified", "nationality": nationality,
                "unit_type": "Infantry", "unit_size": "Division", "front_image": str(self.image),
                "ground": {"front": {"movement": "5", "format": "Separate attack / defense / movement"}},
                "faces": {"front": {"status": "Full strength", "printed_size_status": "XX"}},
            }
            uid = view.place_counter({"type_id": name, "name": name, "image_path": str(self.image)})
            if key == origin:
                attacker = uid
                definitions[name].update(back_image=str(reduced_image), back_appearance="Printed image")
                definitions[name]["faces"]["back"] = {"status": "Reduced"}
                definitions[name]["ground"]["back"] = {"movement": "5", "format": "Separate attack / defense / movement"}
                view.units[uid]["face_assignment"] = {
                    "front_image": str(self.image), "back_image": str(reduced_image), "back_appearance": "Printed image",
                }
                view.action_history["entries"][-1]["after"]["face_assignment"] = view.units[uid]["face_assignment"].copy()
            else:
                defender = uid
        original = copy.deepcopy(view.units)
        view.load_unit_definitions_lookup = lambda: definitions
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        self.review_attack_fixture(target, origin)
        view.select_unit(attacker)
        view.declare_selected_ground_attack(target)
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        attack_id = pending_ground_attacks(view.turn_state)[0]["attack_id"]

        def choose_route(dialog):
            self.assertFalse(dialog.apply_button.isEnabled())
            dialog.confirmed.setChecked(True)
            index = next(i for i in range(dialog.destination.count())
                         if dialog.destination.itemData(i).destination == destination)
            dialog.destination.setCurrentIndex(index)
            dialog.stage.click()
            self.assertEqual(view.units, original)
            self.assertTrue(dialog.apply_button.isEnabled())
            self.assertEqual(dialog.advance.selected_ids(), [])
            candidate = dialog.advance.choices.item(0)
            self.assertEqual(candidate.data(Qt.ItemDataRole.UserRole), attacker)
            candidate.setCheckState(Qt.CheckState.Checked)
            self.assertTrue(dialog.apply_button.isEnabled(), dialog.advance.note.text())
            dialog.apply_button.click()
            return dialog.result()

        panel = TurnPanel(view, self.window)
        with patch.object(GroundCombatRetreatDialog, "exec", choose_route):
            panel.apply_dr_button.click()
        self.assertEqual(view.units[defender]["hex_key"], destination)
        self.assertEqual(view.units[attacker]["hex_key"], target)
        self.assertEqual(view.hexes[target]["owner_side"], "axis")
        self.assertEqual(view.recorded_retreat_sp(destination), 4)
        self.assertEqual(pending_ground_attacks(view.turn_state), [])
        path = self.root / "dr-combat.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertEqual(view.units[defender]["hex_key"], destination)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units, original)
        self.assertEqual(view.hexes[target]["owner_side"], "allied")
        self.assertEqual(pending_ground_attacks(view.turn_state)[0]["attack_id"], attack_id)
        self.assertEqual(view.recorded_retreat_sp(destination), 0)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[defender]["hex_key"], destination)
        self.assertEqual(view.units[attacker]["hex_key"], target)
        self.assertEqual(view.hexes[target]["owner_side"], "axis")

        self.assertTrue(view.undo_counter_action())
        with self.assertRaisesRegex(ValueError, "not clear"):
            view.prepare_combat_advance(attack_id, [attacker])
        plan = view.plan_combat_retreat(attack_id)
        choice = next(option for option in plan.choices(defender) if option.destination == destination)
        plan.choose(defender, choice)
        # A full division needs 4 SP of space. For this fixture, an extra
        # friendly regiment in a Limited Land Mass hex takes it over the cap.
        view.map_definitions[target]["limited_land_mass"] = True
        definitions["Friendly regiment"] = {**definitions["Axis division"], "unit_size": "Regiment"}
        plan.units["extra"] = {**plan.units[attacker], "unit_id": "extra", "type_id": "Friendly regiment",
                               "hex_key": target}
        with self.assertRaisesRegex(ValueError, "stacking"):
            view.prepare_combat_advance(attack_id, [attacker], units=plan.units)
        del plan.units["extra"]
        self.assertEqual(view.prepare_combat_advance(attack_id, [], units=plan.units), ([], []))
        view.apply_combat_retreat(plan)
        self.assertEqual(view.units[attacker]["hex_key"], origin)
        self.assertEqual(view.hexes[target]["owner_side"], "allied")

        for result, button, required in (("QR", panel.apply_qr_button, 1), ("HR", panel.apply_hr_button, 2)):
            with self.subTest(result=result):
                self.assertTrue(view.undo_counter_action())
                cursor = view.action_history["cursor"]

                def choose_losses(dialog):
                    self.assertEqual(dialog.result_code, result)
                    self.assertIn(f"Required {required} SP", dialog.summary.text())
                    self.assertFalse(dialog.apply_button.isEnabled())
                    combo = dialog.choices[attacker]
                    combo.setCurrentIndex(combo.findData("reduce"))
                    dialog.confirmed.setChecked(True)
                    self.assertTrue(dialog.apply_button.isEnabled(), dialog.summary.text())
                    dialog.apply_button.click()
                    return dialog.result()

                def choose_retreat_after_losses(dialog):
                    self.assertEqual(dialog.plan.units[attacker]["active_face"], "back")
                    self.assertEqual(view.units, original)
                    return choose_route(dialog)

                with patch.object(GroundCombatLossDialog, "exec", choose_losses):
                    with patch.object(GroundCombatRetreatDialog, "exec", return_value=0):
                        button.click()
                    self.assertEqual(view.units, original)
                    self.assertEqual(view.action_history["cursor"], cursor)
                    with patch.object(GroundCombatRetreatDialog, "exec", choose_retreat_after_losses):
                        button.click()
                self.assertEqual(view.action_history["cursor"], cursor + 1)
                self.assertEqual(view.units[attacker]["hex_key"], target)
                self.assertEqual(view.units[attacker]["active_face"], "back")
                self.assertEqual(view.units[defender]["hex_key"], destination)
                self.assertEqual(view.hexes[target]["owner_side"], "axis")
                payload = view.action_history["entries"][cursor]["payload"]
                self.assertEqual(payload["attacker_losses"]["required_sp"], str(required))
                self.assertEqual(payload["attacker_losses"]["counter_changes"][0]["sp"], "2")
                view.save_campaign(path)
                with patch.object(view, "load_campaign", side_effect=self.load_maps):
                    view.load_campaign_save(path, self.root)
                self.assertTrue(view.undo_counter_action())
                self.assertEqual(view.units, original)
                self.assertEqual(view.hexes[target]["owner_side"], "allied")
                self.assertTrue(view.redo_counter_action())
                self.assertEqual(view.units[attacker]["active_face"], "back")
                self.assertEqual(view.units[attacker]["hex_key"], target)

    def test_dr_destination_priority_and_forced_second_ezoi_loss(self):
        unit = {"unit_id": "d", "type_id": "div", "name": "Defender", "hex_key": "origin",
                "active_face": "front", "image_path": "front.png", "stack_order": 0}
        resident = {"unit_id": "b", "type_id": "bde", "name": "Friendly brigade", "hex_key": "crowded",
                    "active_face": "front", "image_path": "front.png", "stack_order": 0}
        definition = {"review_status": "Verified", "counter_category": "Ground unit", "unit_type": "Infantry",
                      "unit_size": "Division", "back_appearance": "Printed image",
                      "faces": {"front": {"status": "Full strength"}, "back": {"status": "Reduced"}}}
        definitions = {"div": definition, "bde": {**definition, "unit_size": "Brigade"}}
        edges = {"origin": ("clear", "crowded", "danger"), "crowded": ("origin", "second"),
                 "danger": ("origin",), "clear": ("origin",)}
        status = {"clear": "None", "crowded": "None", "danger": "Reduced", "second": "Full"}
        view = SimpleNamespace(
            turn_state=self.view.turn_state, units={"d": unit, "b": resident},
            counter_project_dir=self.root,
            movement_neighbors=lambda key, cache: enumerate_edges(edges.get(key, ())),
            movement_edge_cost=lambda *args: (1, False, ""),
            get_hex_ezoi_level=lambda key, side: status[key],
            campaign_unit_side=lambda definition: "allied",
            map_definitions={key: {"review_status": "Verified", "terrain": ["Clear"],
                                   "limited_land_mass": key == "crowded"} for key in status},
        )

        def enumerate_edges(keys):
            return [(key, i) for i, key in enumerate(keys)]

        plan = CombatRetreatPlan(view, "test", "origin", "allied", definitions, ["d"])
        self.assertEqual([choice.destination for choice in plan.choices("d", allow_ezoi=True)], ["clear"])
        edges["origin"] = ("crowded", "danger")
        choices = plan.choices("d", allow_ezoi=True)
        self.assertEqual([(c.destination, c.effect, c.continues) for c in choices],
                         [("crowded", "retreat", True), ("crowded", "stacking reduction", False)])

        status["crowded"] = "Reduced"
        resident["type_id"] = "div"  # Reduction still leaves the destination overstacked.
        edges["origin"] = ("crowded",)
        plan = CombatRetreatPlan(view, "test", "origin", "allied", definitions, ["d"])
        self.assertEqual(plan.choices("d")[0].effect, "no legal retreat")
        step = plan.choices("d", allow_ezoi=True)[0]
        self.assertEqual((step.effect, step.continues), ("enemy ZOI reduction", True))
        with patch("game.combat_retreat.flipped_instance",
                   side_effect=lambda u, root: ({**u, "active_face": "back"}, None)):
            plan.choose("d", step, allow_ezoi=True)
        step = plan.choices("d", allow_ezoi=True)[0]
        self.assertEqual((step.destination, step.effect), ("second", "enemy ZOI elimination"))
        plan.choose("d", step, allow_ezoi=True)
        self.assertFalse(plan.pending)
        self.assertIn("d", view.units)
        self.assertNotIn("d", plan.units)

    def test_manual_cleared_result_can_record_advance_without_spending_movement(self):
        view = self.view
        origin = self.key
        target, edge = next(iter(view.movement_neighbors(origin, {})))
        view.hexes[target] = {**view.movement_hex_record(target), "owner_side": "allied"}
        view.map_definitions[target] = {"review_status": "Verified", "surface": "Land",
                                        "terrain": ["Clear"], "weather_zone": "CC"}
        catalog = self.write_definition()
        data = json.loads(catalog.read_text())
        data["definitions"]["same-type"].update(nationality="Germany", unit_size="Division")
        catalog.write_text(json.dumps(data))
        attacker, reserve = self.place(), self.place()
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        view.turn_state["weather_state"] = advance_weather_state(view.turn_state["weather_state"], 6, faces=[5, 1])
        view.turn_state = declare_ground_attack(view.turn_state, target, attacker, "cleared")
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        with self.assertRaisesRegex(ValueError, "declared attackers"):
            view.complete_manual_ground_combat("cleared", "Defender eliminated", advance_ids=[reserve])
        view.map_definitions[origin].setdefault("hexsides", {})[str(edge)] = {"high_mountain": "Present"}
        with self.assertRaisesRegex(ValueError, "High Mountain"):
            view.complete_manual_ground_combat("cleared", "Defender eliminated", advance_ids=[attacker])
        del view.map_definitions[origin]["hexsides"][str(edge)]
        view.complete_manual_ground_combat("cleared", "Defender eliminated", advance_ids=[attacker])
        self.assertEqual(view.units[attacker]["hex_key"], target)
        self.assertNotIn("ground_movement", view.units[attacker])
        self.assertEqual(view.units[reserve]["hex_key"], origin)
        self.assertEqual(view.hexes[target]["owner_side"], "axis")
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[attacker]["hex_key"], origin)
        self.assertEqual(view.hexes[target]["owner_side"], "allied")

    def test_attack_selection_distinguishes_pending_blocked_road_and_artillery_support(self):
        view = self.view
        target = view.canonical_hex_key(("Map 8", "FB-QE", 53, 93))
        neighbors = dict((side, key) for key, side in view.movement_neighbors(target, {}))
        origin, artillery_origin = neighbors[0], neighbors[1]
        catalog_path = self.write_definition()
        catalog = json.loads(catalog_path.read_text())
        base = catalog["definitions"]["same-type"]
        catalog["definitions"].update(
            {"same-type": {**base, "nationality": "Germany", "unit_type": "Armour"},
             "artillery": {**base, "nationality": "Germany", "unit_type": "Artillery"},
             "allied": {**base, "nationality": "Soviet Union"}},
        )
        catalog_path.write_text(json.dumps(catalog))
        units = []
        for key, type_id in ((origin, "same-type"), (artillery_origin, "artillery"), (target, "allied")):
            view.hexes[key] = view.movement_hex_record(key)
            view.selected_hex_key = key
            units.append(view.place_counter({"type_id": type_id, "name": type_id, "image_path": str(self.image)}))
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        self.review_attack_fixture(target, origin, artillery_origin)
        props = view.map_definitions[target]
        props["terrain"] = ["Mountain"]
        edge = props["hexsides"]["0"]
        panel = TurnPanel(view, self.window)
        self.addCleanup(panel.close)
        _, x, y = view.hex_key_geometry(target)
        point = QPointF(x, y)
        cursor = view.action_history["cursor"]
        weather = view.evaluate_hex_weather(target)
        weather["value"]["weather"] = "S"
        with patch.object(view, "evaluate_hex_weather", return_value=weather):
            props["hexsides"]["1"]["high_mountain"] = "Present"
            view.selected_hex_key = artillery_origin
            view.select_unit(units[1])
            panel.declare_button.click()
            self.assertFalse(view.declare_attack_at(point))
            self.assertIn("Declare an eligible lead attack", self.window.statusBar().currentMessage())
            panel.declare_button.click()
            view.selected_hex_key = origin
            view.select_unit(units[0])
            panel.declare_button.click()
            edge["high_mountain"] = "Unknown"
            self.assertFalse(view.declare_attack_at(point))
            self.assertIn("Pending: Verify high mountain", self.window.statusBar().currentMessage())
            edge["high_mountain"] = "Present"
            self.assertFalse(view.declare_attack_at(point))
            self.assertIn("Blocked: High Mountain", self.window.statusBar().currentMessage())
            edge["high_mountain"] = "None"
            self.assertFalse(view.declare_attack_at(point))
            self.assertIn("Pending: Verify transport", self.window.statusBar().currentMessage())
            for key in (origin, target):
                view.map_definitions[key]["transport_review_status"] = "Verified"
            link = {"source_key": origin, "target_key": target, "type": "Track"}
            view.transport_segments["fixture"] = link
            self.assertFalse(view.declare_attack_at(point))
            self.assertIn("requires a road", self.window.statusBar().currentMessage())
            self.assertEqual(view.action_history["cursor"], cursor)
            link["type"] = "Tarmac Road"
            self.assertTrue(view.declare_attack_at(point))
            view.selected_hex_key = artillery_origin
            view.select_unit(units[1])
            panel.declare_button.click()
            self.assertTrue(view.declare_attack_at(point))
            self.assertIn("Artillery support", view.action_history["entries"][-1]["description"])
        attack = view.turn_state["declared_attacks"][0]
        self.assertEqual(attack["attacker_ids"], units[:2])
        path = self.root / "attack-eligibility.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.turn_state["declared_attacks"][0]["attacker_ids"], units[:1])
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.turn_state["declared_attacks"][0], attack)

    def test_combat_preview_applies_factors_to_both_sides_and_uses_strongest_hexside(self):
        view = self.view
        target = view.canonical_hex_key(("Map 8", "FB-QE", 53, 93))
        neighbors = {side: key for key, side in view.movement_neighbors(target, {})}
        catalog_path = self.write_definition()
        catalog = json.loads(catalog_path.read_text())
        base = catalog["definitions"]["same-type"]
        base["unit_size"] = "Division"
        base["ground"]["front"].update(format="Separate attack / defense / movement", attack="8", defense="6")
        catalog["definitions"]["same-type"] = {**base, "nationality": "Germany"}
        catalog["definitions"]["allied"] = {**base, "nationality": "Soviet Union"}
        catalog_path.write_text(json.dumps(catalog))
        participants = []
        for i, key in enumerate((neighbors[0], neighbors[1], target)):
            view.hexes[key] = view.movement_hex_record(key)
            view.selected_hex_key = key
            participants.append(view.place_counter({
                "type_id": "same-type" if i < 2 else "allied", "name": f"Unit {i}", "image_path": str(self.image),
            }))
        edge = {key: "Absent" for key in ("escarpment", "coastal_cliff", "fortification", "high_mountain")}
        view.map_definitions[target] = {
            "review_status": "Verified", "terrain": ["Woods"], "weather_zone": "CC", "surface": "Land",
            "hexsides": {"0": {**edge, "waterway": "Major River"}, "1": {**edge, "waterway": "Minor River"}},
        }
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        self.review_attack_fixture(target, neighbors[0], neighbors[1])
        for uid, status in zip(participants, ("Offensive", "E1", "U1")):
            view.set_ground_supply(uid, status)
        controller = TurnPanel(view, self.window)
        _, x, y = view.hex_key_geometry(target)
        target_point = QPointF(x, y)
        view.select_unit(participants[0])
        controller.declare_button.click()
        self.assertEqual(len(view.attack_target_items), 1)
        self.assertFalse(view.declare_attack_at(QPointF(-1000, -1000)))
        self.assertEqual(view.turn_state["declared_attacks"], [])
        view.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
        self.assertFalse(view.attack_target_items)
        for uid in participants[:2]:
            view.select_unit(uid)
            controller.declare_button.click()
            self.assertTrue(view.declare_attack_at(target_point))
            self.assertFalse(view.attack_target_items)
        self.assertEqual(view.turn_state["declared_attacks"][0]["attacker_ids"], participants[:2])
        confirmed_weather = {"value": {"weather": "G", "temperature": "C", "frozen_tier": 0, "combat_drm": 0}}

        def check_preview(dialog):
            estimate = dialog.target_choice.currentData().factors
            self.assertEqual((estimate.attack, estimate.defence), (8, 3))
            self.assertIn(("strongest hexside", -2), estimate.modifiers)
            self.assertEqual((dialog.attack.text(), dialog.defence.text()), ("8", "3"))
            self.assertTrue(dialog.defending_points.text())
            dialog.die_face.setText("5")
            self.assertIn("CRT row 2", dialog.row_result.text())
            return 0

        with patch.object(view, "evaluate_hex_weather", return_value=confirmed_weather):
            with patch.object(GroundCombatOddsDialog, "exec", check_preview):
                controller.open_combat_preview()
            def check_unrecorded(dialog):
                factors = dialog.target_choice.currentData().factors
                self.assertIsNotNone(factors.printed_attack)
                self.assertIsNotNone(factors.printed_defence)
                self.assertIn("Printed strengths", dialog.target_note.text())
                self.assertEqual((dialog.attack.text(), dialog.defence.text()), ("", ""))
                self.assertTrue(dialog.defending_points.text())
                return 0

            with patch.object(view, "ground_supply_status", return_value=None):
                with patch.object(GroundCombatOddsDialog, "exec", check_unrecorded):
                    controller.open_combat_preview()
            del view.map_definitions[target]["hexsides"]["1"]
            attack = pending_ground_attacks(view.turn_state)[0]
            partial = view.ground_combat_factors(attack, edges=view.ground_attacker_edges(attack))
            self.assertNotIn("strongest hexside", dict(partial.modifiers))
            self.assertTrue(any("unresolved hexsides" in note for note in partial.details))

    def test_old_saves_and_invalid_data(self):
        uid = self.place()
        path = self.root / "campaign.json"
        self.view.save_campaign(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        for mutate in (
            lambda d: d["units"].append(copy.deepcopy(d["units"][0])),
            lambda d: d["units"][0].update(stack_order=-1),
            lambda d: d["units"][0].update(hex_key=["bad", "region", 1, 1]),
            lambda d: d["units"][0].update(image_path=str(self.root / "missing.png")),
            lambda d: d.update(selected_unit_id="missing"),
        ):
            bad = copy.deepcopy(data)
            mutate(bad)
            path.write_text(json.dumps(bad), encoding="utf-8")
            with patch.object(self.view, "load_campaign") as loader:
                with self.assertRaises(ValueError):
                    self.view.load_campaign_save(path, self.root)
                loader.assert_not_called()
            self.assertIn(uid, self.view.units)
        data.pop("units")
        data.pop("selected_unit_id")
        data.pop("action_history")
        path.write_text(json.dumps(data), encoding="utf-8")
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.units, {})
        self.assertIsNone(self.view.selected_unit_id)
        self.assertEqual(self.inspector.results.count(), 0)

    def test_click_and_mapping_modes(self):
        uid = self.place()
        _, x, y = self.view.hex_key_geometry(self.key)
        event = SimpleNamespace(position=lambda: QPointF(QPoint(0, 0)))
        with patch.object(self.view, "mapToScene", return_value=QPointF(x, y)), \
                patch.object(self.view, "select_campaign_point", return_value=True):
            self.view.select_unit(None)
            self.view.select_hex(event)
            self.assertEqual(self.view.selected_unit_id, uid)
            self.view.select_unit(None)
            self.view.transport_draw_mode = True
            with patch.object(self.view, "draw_transport_to") as draw:
                self.view.select_hex(event)
                draw.assert_called_once()
            self.assertIsNone(self.view.selected_unit_id)

    def test_minimal_instance_defaults(self):
        uid = self.place()
        record = self.view.units[uid].copy()
        record.pop("active_face")
        record.pop("stack_order")
        restored = restore_units([record], self.view.canonical_hex_key, self.view.hexes)
        self.assertEqual(restored[uid]["active_face"], "unassigned")
        self.assertEqual(restored[uid]["stack_order"], 0)

    def write_definition(self, appearance="Printed image", status="Verified"):
        back = self.root / "alternate.png"
        image = QPixmap(32, 20)
        image.fill(Qt.GlobalColor.red)
        image.save(str(back))
        definition = {"review_status": status, "front_image": str(self.image),
                      "back_image": str(back), "back_appearance": appearance,
                      "blank_back_color": "#123456"}
        definition.update(counter_category="Ground unit", unit_type="Infantry",
                          ground={"front": {"movement": "6"}, "back": {"movement": "6"}})
        path = self.root / "assets" / "counters" / "unit_definitions.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"format": "tsww-barbarossa-unit-definitions",
                                   "version": 1, "definitions": {"same-type": definition}}),
                        encoding="utf-8")
        return path

    def test_printed_flip_preserves_instance_and_stack(self):
        self.write_definition()
        first, second = self.place(), self.place()
        original = self.view.units[first].copy()
        self.view.select_unit(first)
        self.assertTrue(self.inspector.flip_button.isEnabled())
        self.assertTrue(self.view.flip_selected_counter())
        self.assertEqual(self.view.units[first]["active_face"], "back")
        self.assertEqual(self.view.unit_items[first].pixmap().width(), 32)
        self.assertEqual(self.view.units[second]["active_face"], "unassigned")
        for field in ("unit_id", "type_id", "name", "hex_key", "stack_order"):
            self.assertEqual(self.view.units[first][field], original[field])
        path = self.root / "flipped.json"
        self.view.save_campaign(path)
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.units[first]["active_face"], "back")
        self.assertEqual(self.view.unit_items[first].pixmap().width(), 32)
        self.assertEqual(stack_ids(self.view.units, self.key), [first, second])
        self.assertTrue(self.view.flip_selected_counter())
        self.assertEqual(self.view.units[first]["active_face"], "front")
        self.assertEqual(self.view.units[first]["image_path"], original["image_path"])

    def test_blank_flip_persists_without_definition(self):
        definition_path = self.write_definition("Blank color")
        before = definition_path.read_bytes()
        uid = self.place()
        self.assertTrue(self.view.flip_selected_counter())
        pixmap = self.view.unit_items[uid].pixmap()
        self.assertEqual(pixmap.size().width(), 24)
        self.assertEqual(pixmap.size().height(), 24)
        self.assertEqual(pixmap.toImage().pixelColor(10, 10).name(), "#123456")
        self.assertEqual(definition_path.read_bytes(), before)
        path = self.root / "blank.json"
        self.view.save_campaign(path)
        definition_path.unlink()
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.units[uid]["active_face"], "back")
        self.assertEqual(self.view.unit_items[uid].pixmap().toImage().pixelColor(0, 0).name(), "#123456")
        self.assertTrue(self.view.flip_selected_counter())
        self.assertEqual(self.view.units[uid]["active_face"], "front")

    def test_unresolved_flips_do_not_mutate(self):
        uid = self.place()
        original = copy.deepcopy(self.view.units[uid])
        self.assertFalse(self.view.flip_selected_counter())
        self.assertFalse(self.inspector.flip_button.isEnabled())
        self.write_definition(status="In progress")
        self.assertIn("Verified", self.view.flip_unavailable_reason())
        self.assertFalse(self.view.flip_selected_counter())
        self.write_definition(appearance="Not yet reviewed")
        self.assertIn("not been reviewed", self.view.flip_unavailable_reason())
        self.write_definition()
        (self.root / "alternate.png").unlink()
        self.assertIn("Cannot load", self.view.flip_unavailable_reason())
        self.assertFalse(self.view.flip_selected_counter())
        self.assertEqual(self.view.units[uid], original)

        self.write_definition()
        # A third appearance must not be guessed to be the front or back.
        third = self.root / "third.png"
        image = QPixmap(12, 12)
        image.fill(Qt.GlobalColor.green)
        image.save(str(third))
        self.view.units[uid]["image_path"] = str(third)
        self.assertIn("does not identify", self.view.flip_unavailable_reason())
        self.assertFalse(self.view.flip_selected_counter())

    def test_existing_alternate_and_mode_guard(self):
        self.write_definition()
        uid = self.view.place_counter({"type_id": "same-type", "name": "Alternate",
                                      "image_path": str(self.root / "alternate.png")})
        self.view.set_edge_pick_mode(True)
        self.assertFalse(self.inspector.flip_button.isEnabled())
        self.assertFalse(self.view.flip_selected_counter())
        self.view.set_edge_pick_mode(False)
        self.assertTrue(self.inspector.flip_button.isEnabled())
        self.assertTrue(self.view.flip_selected_counter())
        self.assertEqual(self.view.units[uid]["active_face"], "front")

    def test_browser_review_status_and_reload(self):
        definition = self.write_definition()
        before = definition.read_bytes()
        browser = CounterBrowser(self.root, show_review_controls=True)
        try:
            browser.counter_types = {
                "same-type": {"name": "GE Inf XX 87 @126.FB", "palette": []},
                "unreviewed": {"name": "Other", "palette": []},
            }
            browser.load_review_definitions()
            self.assertIn("Verified", browser.results.item(0).toolTip())
            browser.verified_only.setChecked(True)
            self.assertEqual(browser.results.count(), 1)
            browser.search.setText("87")
            self.assertEqual(browser.results.count(), 1)
            browser.search.setText("Other")
            self.assertEqual(browser.results.count(), 0)
            browser.search.clear()
            self.assertEqual(definition.read_bytes(), before)
            self.write_definition(status="In progress")
            browser.reload_reviews()
            self.assertEqual(browser.results.count(), 0)
            browser.verified_only.setChecked(False)
            self.assertIn("In progress", browser.results.item(0).toolTip())
        finally:
            browser.close()

    def destination(self):
        board, region, col, row = self.key
        key = self.view.canonical_hex_key((board, region, col, row + 1))
        self.view.hexes[key] = {"units": [], "game_reference": "destination"}
        return key

    def test_move_flipped_counter_to_top_and_reload(self):
        self.prepare_movement_phase()
        self.write_definition("Blank color")
        first, second = self.place(), self.place()
        self.view.select_unit(first)
        self.view.flip_selected_counter()
        original = copy.deepcopy(self.view.units[first])
        destination = self.destination()
        self.view.selected_hex_key = destination
        resident = self.place()
        self.view.selected_hex_key = self.key
        self.view.select_unit(first)
        self.assertTrue(self.view.begin_counter_move())
        self.assertFalse(self.inspector.flip_button.isEnabled())
        self.assertTrue(self.view.finish_counter_move(destination))
        self.assertEqual(stack_ids(self.view.units, self.key), [second])
        self.assertEqual(stack_ids(self.view.units, destination), [resident, first])
        for field in original.keys() - {"hex_key", "stack_order"}:
            self.assertEqual(self.view.units[first][field], original[field])
        self.assertEqual(self.view.selected_unit_id, first)
        self.assertIsNone(self.view.moving_unit_id)
        self.assertEqual(self.inspector.results.count(), 2)
        path = self.root / "moved.json"
        self.view.save_campaign(path)
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.units[first]["hex_key"], destination)
        self.assertEqual(self.view.units[first]["active_face"], "back")
        self.assertEqual(stack_ids(self.view.units, destination), [resident, first])
        self.assertEqual(self.view.unit_items[first].pixmap().toImage().pixelColor(0, 0).name(), "#123456")

    def test_cancel_same_hex_and_mapping_guard(self):
        uid = self.place()
        before = copy.deepcopy(self.view.units)
        # In Game Turn Start, movement is not allowed
        self.assertIn("not permitted", self.view.move_unavailable_reason())
        # Step into Movement Phase (6.3.b.ii)
        self.view.roll_turn_weather(manual_faces=[5, 1])
        while current_substep(self.view.turn_state)["substep_id"] != "movement_ground_and_air":
            self.view.advance_turn_phase()
        self.assertTrue(self.view.begin_counter_move())
        self.view.cancel_counter_move()
        self.assertEqual(self.view.units, before)

    def test_destination_click_and_invalid_click(self):
        uid = self.place()
        destination = self.destination()
        self.view.roll_turn_weather(manual_faces=[5, 1])
        while current_substep(self.view.turn_state)["substep_id"] != "movement_ground_and_air":
            self.view.advance_turn_phase()
        self.assertTrue(self.view.begin_counter_move())
        # Destination is adjacent -> step into it
        self.assertTrue(self.view.step_counter_move(destination))
        self.assertEqual(self.view.units[uid]["hex_key"], destination)
        self.assertTrue(self.view.finish_counter_move())
        self.assertEqual(self.view.selected_unit_id, uid)

    def test_verified_movement_allowance_and_inspector(self):
        self.prepare_movement_phase()
        self.write_definition()
        uid = self.place()
        destination = self.destination()
        self.assertTrue(self.view.begin_counter_move())
        self.assertEqual(self.view.move_total_mps, Fraction(6))
        self.assertFalse(self.inspector.flip_button.isEnabled())
        self.assertTrue(self.view.step_counter_move(destination))
        self.assertEqual(self.view.move_spent_mps, Fraction(1))
        self.assertEqual(self.view.units[uid]["hex_key"], destination)
        self.assertTrue(self.view.finish_counter_move())
        self.assertTrue(self.inspector.flip_button.isEnabled())

    def test_reaction_needs_a_cleared_target_and_can_only_approach_it(self):
        view = self.view
        self.prepare_movement_phase()
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"].update(nationality="Soviet Union")
        catalog["definitions"]["same-type"]["ground"]["front"]["movement"] = "9"
        path.write_text(json.dumps(catalog))

        def key(row):
            return view.canonical_hex_key(("Map 5", "HP-A", 10, row))

        self.key = view.selected_hex_key = key(40)
        for row in (37, 40, 44):
            view.hexes[key(row)] = view.movement_hex_record(key(row))
        uid = self.place()
        while current_substep(view.turn_state)["substep_id"] != "reaction_movement":
            view.turn_state = advance_turn_state(view.turn_state)
        view.set_ground_supply(uid, "General")
        self.assertIn("needs a resolved attack", view.move_unavailable_reason())
        view.turn_state["declared_attacks"] = [
            {"attack_id": "attack", "target_hex": list(key(48)), "attacker_ids": ["axis"]},
        ]
        view.turn_state["resolved_attack_ids"] = ["attack"]
        self.assertIn("3–7 hexes", view.move_unavailable_reason())
        view.turn_state["declared_attacks"][0]["target_hex"] = list(key(44))
        view.selected_hex_key = key(44)
        self.place()
        view.select_unit(uid)
        self.assertIn("needs a resolved attack", view.move_unavailable_reason())
        self.assertTrue(view.undo_counter_action())
        view.turn_state["declared_attacks"].append(
            {"attack_id": "closer", "target_hex": list(key(37)), "attacker_ids": ["second-axis"]},
        )
        view.turn_state["resolved_attack_ids"].append("closer")
        view.selected_hex_key = key(40)
        view.select_unit(uid)

        def choose_target(_parent, _title, _prompt, choices, **_kwargs):
            self.assertEqual(len(choices), 2)
            return next(choice for choice in choices if "4 hexes" in choice), True

        with (patch("maps.map_view.QInputDialog.getItem", side_effect=choose_target),
              patch("maps.map_view.QMessageBox.question", return_value=QMessageBox.StandardButton.Cancel)):
            self.assertFalse(view.begin_counter_move())
        with (patch("maps.map_view.QInputDialog.getItem", side_effect=choose_target),
              patch("maps.map_view.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes)):
            self.assertTrue(view.begin_counter_move())
        self.assertEqual(view.move_total_mps, 4)
        self.assertFalse(view.move_counter_to(key(39)))
        self.assertTrue(view.move_counter_to(key(42)))
        self.assertTrue(view.finish_counter_move())
        self.assertEqual(view.units[uid]["ground_movement"]["reaction_origin"], list(key(40)))
        self.assertEqual(view.units[uid]["ground_movement"]["reaction_target"], list(key(44)))
        save = self.root / "reaction-target.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        with patch("maps.map_view.QInputDialog.getItem") as prompt:
            self.assertTrue(view.begin_counter_move())
            prompt.assert_not_called()
        self.assertTrue(view.move_counter_to(key(44)))
        self.assertTrue(view.finish_counter_move())
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[uid]["hex_key"], key(42))

    def prepare_ground_overrun(self, window, *, retreat_capable=False):
        view = self.view
        self.prepare_movement_phase()
        source = view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        target, _ = next(iter(view.movement_neighbors(source, {})))
        self.review_attack_fixture(target, source)
        open_edge = dict.fromkeys(("high_mountain", "relief", "waterway", "escarpment",
                                   "coastal_cliff", "fortification"), "None")
        for key, owner in ((source, "axis"), (target, "allied")):
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": owner}
            view.map_definitions[key].update(transport_review_status="Verified", surface="Land",
                                             settlement={"type": "None", "name": ""},
                                             hexsides={str(i): open_edge.copy() for i in range(6)})
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        for type_id, nationality, kind, attack, defence, ma in (
            ("same-type", "Germany", "Armour", "20", "4", "12"),
            ("defender", "Soviet Union", "Army HQ" if retreat_capable else "Infantry",
             "0" if retreat_capable else "2", "0" if retreat_capable else "1", "6"),
        ):
            catalog["definitions"][type_id] = {
                **base, "nationality": nationality, "unit_type": kind, "unit_size": "Division",
                "faces": {"front": {"status": "Full strength"}, "back": {"status": "Reduced"}},
                "ground": {
                    "front": {"format": "Separate attack / defense / movement", "movement": ma,
                              "attack": attack, "defense": defence},
                    "back": {"format": "Separate attack / defense / movement", "movement": ma,
                             "attack": "1", "defense": "1"},
                },
            }
        path.write_text(json.dumps(catalog))
        view.selected_hex_key = source
        attacker = self.place()
        view.selected_hex_key = target
        defender = view.place_counter({"type_id": "defender", "name": "Defender", "image_path": str(self.image)})
        view.set_ground_supply(attacker, "Offensive")
        view.set_ground_supply(defender, "General")
        view.selected_hex_key = source
        view.select_unit(attacker)
        if window == "combat_resolution":
            while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
                view.turn_state = advance_turn_state(view.turn_state)
            view.declare_selected_ground_attack(target)
        while current_substep(view.turn_state)["substep_id"] != window:
            view.turn_state = advance_turn_state(view.turn_state)
        if window == "combat_resolution":
            attack = view.turn_state["declared_attacks"][0]
            view.complete_manual_ground_combat(attack["attack_id"], "Defender holds after adjudicated HQ")
        return source, target, attacker, defender

    def resolve_overrun_in_app(self, *, attack=None, roll="", applied=True, retreat=None, fort=0,
                               road=False, whole_stack=False, river=False):
        panel = TurnPanel(self.view, self.window)
        self.addCleanup(panel.close)

        def review(dialog):
            dialog.reviewed.setChecked(True)
            self.assertIsNone(dialog.plan)
            dialog.preview.click()
            self.assertIn("Confirm the fortification", dialog.finding.text())
            if attack is not None:
                next(iter(dialog.attackers.values()))[1].setText(attack)
            dialog.fort.setCurrentIndex(dialog.fort.findData(fort))
            if whole_stack:
                for choice, _ in dialog.attackers.values():
                    choice.setChecked(True)
            dialog.road.setChecked(road)
            dialog.line_usable.setChecked(road)
            dialog.retreat_first.setChecked(retreat is not None)
            dialog.faces.setText(roll)
            if river:
                dialog.preview.click()
                self.assertIsNone(dialog.plan)
                self.assertIn("Major River", dialog.finding.text())
                recorded = self.view.dice_service.roll("1D10", manual_faces=[7], purpose="Major River overrun Success Table")
                with patch.object(self.view.dice_service, "roll", return_value=recorded):
                    dialog.river_roll.click()
                self.assertIn("S (crossing allowed)", dialog.finding.text())
            dialog.stage.click()
            self.assertIsNotNone(dialog.plan, dialog.finding.text())
            return dialog.result()

        def choose_losses(dialog):
            choice = next(iter(dialog.choices.values()))
            choice.setCurrentIndex(choice.findData("reduce"))
            self.assertTrue(dialog.confirm.isEnabled(), dialog.summary.text())
            dialog.confirm.click()
            return dialog.result()

        def retreat_choice(dialog):
            dialog.confirmed.setChecked(True)
            index = next(i for i in range(dialog.destination.count())
                         if dialog.destination.itemData(i).destination == retreat)
            dialog.destination.setCurrentIndex(index)
            dialog.stage.click()
            self.assertTrue(dialog.apply_button.isEnabled(), dialog.summary.text())
            dialog.apply_button.click()
            return dialog.result()

        final = QMessageBox.StandardButton.Yes if applied else QMessageBox.StandardButton.Cancel
        with (patch.object(GroundOverrunDialog, "exec", review),
              patch.object(DecisiveCasualtyDialog, "exec", choose_losses),
              patch.object(GroundCombatRetreatDialog, "exec", retreat_choice),
              patch("game.turn_panel.QMessageBox.question", return_value=final),
              patch("game.turn_panel.QMessageBox.warning") as warning):
            self.assertTrue(panel.resolve_overrun_button.isEnabled())
            panel.resolve_overrun_button.click()
            warning.assert_not_called()

    def test_movement_overrun_blocks_bad_terrain_and_records_reaction_target(self):
        source, target, attacker, defender = self.prepare_ground_overrun("movement_ground_and_air")
        view = self.view
        from game.overrun import GroundOverrun
        reactor_start = next(key for key, distance in view.hex_distances({target}, 4).items() if distance == 4)
        view.hexes[reactor_start] = view.movement_hex_record(reactor_start)
        view.selected_hex_key = reactor_start
        reactor = view.place_counter({"type_id": "defender", "name": "Reactor", "image_path": str(self.image)})
        view.set_ground_supply(reactor, "General")
        view.selected_hex_key = source
        view.select_unit(attacker)
        landscape = view.map_definitions[target]
        landscape["terrain"] = ["Mountain"]
        with self.assertRaisesRegex(ValueError, "prohibits overruns"):
            GroundOverrun(view, target, [attacker], attack_values={attacker: 20}, defence=1,
                          fort=0, exceptions_reviewed=True)
        landscape["terrain"] = ["Clear"]
        cursor = view.action_history["cursor"]
        self.resolve_overrun_in_app(applied=False)
        self.assertEqual(view.action_history["cursor"], cursor)
        self.assertIn(defender, view.units)
        self.resolve_overrun_in_app()
        self.assertNotIn(defender, view.units)
        self.assertEqual(view.units[attacker]["hex_key"], target)
        self.assertEqual(view.movement_points_spent(view.units[attacker]), 3)
        self.assertEqual(view.turn_state["cleared_overruns"], [list(target)])
        self.assertEqual(view.hexes[target]["owner_side"], "axis")
        path = self.root / "movement-overrun.json"
        view.save_campaign(path)
        invalid = self.root / "invalid-overrun-cost.json"
        saved = json.loads(path.read_text(encoding="utf-8"))
        saved["action_history"]["entries"][-1]["payload"]["costs"][attacker]["total"] = "0"
        invalid.write_text(json.dumps(saved), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Invalid overrun costs"):
            view.load_campaign_save(invalid, self.root)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[attacker]["hex_key"], source)
        self.assertEqual(view.hexes[target]["owner_side"], "allied")
        self.assertIn(defender, view.units)
        with patch.object(view.dice_service, "roll") as roller:
            self.assertTrue(view.redo_counter_action())
            roller.assert_not_called()
        self.assertNotIn(defender, view.units)
        while current_substep(view.turn_state)["substep_id"] != "reaction_movement":
            view.turn_state = advance_turn_state(view.turn_state)
        self.assertEqual(view.reaction_targets(view.units[reactor], view.load_unit_definitions_lookup()), {target: 4})
        view.selected_hex_key = reactor_start
        view.select_unit(reactor)
        with (patch("maps.map_view.QInputDialog.getItem", side_effect=lambda *args, **_: (args[3][0], True)),
              patch("maps.map_view.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes)):
            self.assertTrue(view.begin_counter_move())
        toward = next(key for key in view.calculate_movement_routes(view.units[reactor]) if key != reactor_start)
        self.assertTrue(view.move_counter_to(toward))
        self.assertTrue(view.finish_counter_move())
        self.assertEqual(view.units[reactor]["ground_movement"]["reaction_target"], list(target))

    def test_stack_overrun_road_cost_and_fortification_stop(self):
        source, target, attacker, defender = self.prepare_ground_overrun("movement_ground_and_air")
        view = self.view
        second = self.place()
        view.set_ground_supply(second, "Offensive")
        view.transport_segments["test-road"] = {"source_key": source, "target_key": target, "type": "Tarmac Road"}
        self.resolve_overrun_in_app(road=True, fort=1, whole_stack=True)
        self.assertNotIn(defender, view.units)
        for uid in (attacker, second):
            self.assertEqual(view.units[uid]["hex_key"], target)
            self.assertEqual(view.movement_points_spent(view.units[uid]), 4)
            self.assertTrue(view.overrun_movement_ended(view.units[uid]))
        view.selected_hex_key = target
        view.select_unit(attacker)
        self.assertIn("must stop", view.move_unavailable_reason())

    def test_pursuit_overrun_roll_and_required_casualties(self):
        source, target, attacker, defender = self.prepare_ground_overrun("pursuit_movement")
        self.resolve_overrun_in_app(attack="10", roll="87")
        view = self.view
        self.assertEqual(view.units[attacker]["active_face"], "back")
        self.assertEqual(view.units[attacker]["hex_key"], target)
        self.assertEqual(view.movement_points_spent(view.units[attacker]), 7)
        payload = view.action_history["entries"][-1]["payload"]
        self.assertEqual(payload["roll"]["faces"], [8, 7])
        self.assertEqual(payload["required_sp"], "1")
        self.assertEqual(payload["casualties"][0]["sp"], "2")
        self.assertNotIn(defender, view.units)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[attacker]["hex_key"], source)

    def test_combat_advance_overrun_halves_pursuit(self):
        _, target, attacker, defender = self.prepare_ground_overrun("combat_resolution")
        self.resolve_overrun_in_app()
        view = self.view
        self.assertEqual(view.units[attacker]["hex_key"], target)
        self.assertNotIn(defender, view.units)
        self.assertTrue(view.units[attacker]["overrun_effects"]["pursuit_half"])
        path = self.root / "advance-overrun.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        while current_substep(view.turn_state)["substep_id"] != "pursuit_movement":
            view.turn_state = advance_turn_state(view.turn_state)
        self.assertEqual(view.counter_movement_allowance(view.units[attacker])[0], 6)

    def test_overrun_records_success_table_major_river_roll(self):
        source, target, attacker, defender = self.prepare_ground_overrun("movement_ground_and_air")
        view = self.view
        path = self.root / "assets" / "counters" / "unit_definitions.json"
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"]["unit_type"] = "Commando/Special Forces"
        path.write_text(json.dumps(catalog))
        for start, end in ((source, target), (target, source)):
            side = next(side for key, side in view.movement_neighbors(start, {}) if key == end)
            view.map_definitions[start]["hexsides"][str(side)]["waterway"] = "Major River"
        self.resolve_overrun_in_app(river=True)
        self.assertNotIn(defender, view.units)
        payload = view.action_history["entries"][-1]["payload"]
        self.assertEqual(payload["review"]["river_check"]["roll"]["faces"], [7])
        self.assertIsNone(payload["roll"])
        self.assertEqual(view.units[attacker]["hex_key"], target)

    def test_ground_overrun_retreat_before_combat_costs_one_plus_entry(self):
        source, target, attacker, defender = self.prepare_ground_overrun(
            "movement_ground_and_air", retreat_capable=True,
        )
        view = self.view
        adjacent_to_attacker = {key for key, _ in view.movement_neighbors(source, {})}
        retreat = next(key for key, _ in view.movement_neighbors(target, {})
                       if key != source and key not in adjacent_to_attacker)
        view.hexes[retreat] = view.movement_hex_record(retreat)
        self.resolve_overrun_in_app(retreat=retreat)
        self.assertEqual(view.units[defender]["hex_key"], retreat)
        self.assertEqual(view.units[attacker]["hex_key"], target)
        self.assertEqual(view.movement_points_spent(view.units[attacker]), 2)
        payload = view.action_history["entries"][-1]["payload"]
        self.assertTrue(payload["retreat_first"])
        self.assertIsNone(payload["roll"])
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[defender]["hex_key"], target)

    def test_recorded_overrun_becomes_a_reaction_target_and_replays(self):
        view = self.view
        self.prepare_movement_phase()
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"]["nationality"] = "Soviet Union"
        path.write_text(json.dumps(catalog))
        start, target = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 44)]
        for key in (start, target):
            view.hexes[key] = view.movement_hex_record(key)
        view.selected_hex_key = start
        uid = self.place()
        view.selected_hex_key = target
        view.select_unit(None)
        panel = TurnPanel(view, self.window)
        self.addCleanup(panel.close)
        with patch("game.turn_panel.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            panel.overrun_button.click()
        self.assertEqual(view.turn_state["cleared_overruns"], [list(target)])
        save = self.root / "cleared-overrun.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertNotIn("cleared_overruns", view.turn_state)
        self.assertTrue(view.redo_counter_action())
        while current_substep(view.turn_state)["substep_id"] != "reaction_movement":
            view.turn_state = advance_turn_state(view.turn_state)
        targets = view.reaction_targets(view.units[uid], view.load_unit_definitions_lookup())
        self.assertEqual(targets, {target: 4})

    def test_bicycle_road_pursuit_requires_verified_road_and_good_weather(self):
        view = self.view
        self.prepare_movement_phase()
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"].update(nationality="Germany", unit_type="Bicycle Infantry")
        path.write_text(json.dumps(catalog))
        keys = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (39, 40, 41)]
        self.key = view.selected_hex_key = keys[1]
        view.hexes[self.key] = view.movement_hex_record(self.key)
        uid = self.place()
        for key in keys:
            view.map_definitions[key]["transport_review_status"] = "Verified"
        link = {"source_key": keys[1], "target_key": keys[2], "type": "Track"}
        view.transport_segments["pursuit-road"] = link
        while current_substep(view.turn_state)["substep_id"] != "pursuit_movement":
            view.turn_state = advance_turn_state(view.turn_state)
        view.set_ground_supply(uid, "General")
        self.assertEqual(view.counter_movement_allowance(view.units[uid]), (1, "Pursuit"))
        self.inspector.refresh()
        self.inspector.mode_combo.setCurrentText("Road Pursuit")
        self.assertTrue(view.begin_counter_move())
        self.assertEqual(view.move_total_mps, 3)
        self.assertFalse(view.move_counter_to(keys[2]))
        link["type"] = "Tarmac Road"
        view.map_definitions[keys[2]]["transport_review_status"] = "In progress"
        self.assertFalse(view.move_counter_to(keys[2]))
        view.map_definitions[keys[2]]["transport_review_status"] = "Verified"
        with patch("maps.map_view.hex_weather_status", return_value={"value": {"weather": "S"}}):
            self.assertFalse(view.move_counter_to(keys[2]))
        self.assertFalse(view.move_counter_to(keys[0]))
        self.assertTrue(view.move_counter_to(keys[2]))
        self.assertTrue(view.finish_counter_move())
        self.assertEqual(view.units[uid]["ground_movement"]["mode"], "Road Pursuit")
        self.assertFalse(self.inspector.mode_combo.isEnabled())
        save = self.root / "pursuit.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.counter_movement_allowance(view.units[uid]), (3, "Road Pursuit"))
        self.assertEqual(view.movement_points_spent(view.units[uid]), 1)

    def test_map5_destination_clicks_in_all_six_directions_and_done_button(self):
        self.prepare_movement_phase()
        self.write_definition()
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        self.view.selected_hex_key = self.key
        self.view.hexes[self.key] = {"units": [], "game_reference": "Map 5 origin"}
        uid = self.place()
        self.view.turn_state["weather_state"] = advance_weather_state(
            self.view.turn_state["weather_state"], 6, faces=[5, 1])
        grid, x, y = self.view.hex_key_geometry(self.key)
        vertices = hex_vertices(grid, x, y)
        for side in range(6):
            with self.subTest(side=side):
                a, b = vertices[side], vertices[(side + 1) % 6]
                point = QPointF(a[0] + b[0] - x, a[1] + b[1] - y)
                destination = self.view.canonical_hex_key(self.view.find_hex_at(point)["key"])
                self.view.hexes[destination] = {"units": [], "game_reference": f"neighbor {side}"}
                self.view.map_definitions[destination] = {
                    "review_status": "Verified", "terrain": ["Clear"], "weather_zone": "CC"}
                self.inspector.move_button.click()
                self.assertEqual(self.view.moving_unit_id, uid)
                event = SimpleNamespace(position=lambda: QPointF(0, 0))
                with patch.object(self.view, "mapToScene", return_value=point):
                    self.view.select_hex(event)
                self.assertEqual(self.view.units[uid]["hex_key"], destination)
                self.assertTrue(self.inspector.done_move_button.isEnabled())
                self.inspector.done_move_button.click()
                self.assertIsNone(self.view.moving_unit_id)
                self.assertEqual(self.view.action_history["entries"][-1]["kind"], "move")
                self.assertTrue(self.view.undo_counter_action())
                self.assertEqual(self.view.units[uid]["hex_key"], self.key)

    def test_rejected_move_reason_stays_visible_in_stack_panel(self):
        self.prepare_movement_phase()
        uid = self.place()
        destination = self.destination()
        self.view.map_definitions[destination] = {
            "review_status": "Verified", "terrain": ["Clear"], "weather_zone": ""}
        self.assertTrue(self.view.begin_counter_move())
        before = copy.deepcopy(self.view.units)
        self.assertFalse(self.view.step_counter_move(destination))
        self.assertEqual(self.view.units, before)
        self.assertEqual(self.view.moving_unit_id, uid)
        self.assertIn("Climate Zone is unknown", self.inspector.move_reason.text())
        self.inspector.refresh()
        self.assertIn("Climate Zone is unknown", self.inspector.move_reason.text())
        # A successful retry replaces stale rejection feedback.
        self.view.map_definitions[destination] = {
            "review_status": "Verified", "terrain": ["Clear"], "weather_zone": "CC"}
        self.assertTrue(self.view.step_counter_move(destination))
        self.assertIn("Stepped to", self.inspector.move_reason.text())

    def test_f8_finishes_pending_move(self):
        self.prepare_movement_phase()
        self.place()
        self.assertTrue(self.view.begin_counter_move())
        self.assertTrue(self.view.step_counter_move(self.destination()))
        self.view.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F8,
                                         Qt.KeyboardModifier.NoModifier))
        self.assertIsNone(self.view.moving_unit_id)
        self.assertEqual(self.view.action_history["entries"][-1]["kind"], "move")

    def test_phase_end_stacking_allows_passage_and_reviews_unresolved_stacks(self):
        view = self.view
        self.prepare_movement_phase()
        catalog_path = self.write_definition()
        catalog = json.loads(catalog_path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Germany", unit_size="Division")
        catalog["definitions"]["draft-size"] = {**base, "unit_size": "Unknown"}
        catalog_path.write_text(json.dumps(catalog))
        start, narrow, goal = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in range(40, 43)]
        for key in (start, narrow, goal):
            view.hexes[key] = view.movement_hex_record(key)
        view.map_definitions[narrow]["limited_land_mass"] = True
        view.selected_hex_key = narrow
        self.place()
        view.selected_hex_key = start
        mover = self.place()
        self.assertTrue(view.begin_counter_move())
        self.assertTrue(view.move_counter_to(narrow))
        self.assertEqual(view.evaluate_selected_hex_stacking(narrow)["status"], "prohibited")
        self.assertTrue(view.finish_counter_move())
        panel = TurnPanel(view, self.window)
        self.addCleanup(panel.close)
        with patch("game.turn_panel.QMessageBox.warning") as warning:
            panel.advance_button.click()
        self.assertIn("exceed", warning.call_args.args[-1])
        self.assertTrue(view.undo_counter_action())
        view.select_unit(mover)
        self.assertTrue(view.begin_counter_move())
        self.assertTrue(view.move_counter_to(narrow))
        self.assertTrue(view.move_counter_to(goal))
        self.assertTrue(view.finish_counter_move())
        self.assertEqual(view.evaluate_selected_hex_stacking(narrow)["status"], "allowed")
        view.selected_hex_key = goal
        view.place_counter({"type_id": "draft-size", "name": "Uncertain regiment", "image_path": str(self.image)})
        before = copy.deepcopy(view.turn_state)
        cursor = view.action_history["cursor"]
        with patch.object(StackingReviewDialog, "exec", return_value=0):
            panel.advance_button.click()
        self.assertEqual(view.turn_state, before)
        self.assertEqual(view.action_history["cursor"], cursor)

        def confirm_stack(dialog):
            self.assertFalse(dialog.confirm.isEnabled())
            self.assertEqual(dialog.stacks.count(), 1)
            item = dialog.stacks.item(0)
            self.assertIn("Uncertain regiment", item.text())
            self.assertIn("Cannot determine Stacking Points", item.text())
            item.setCheckState(Qt.CheckState.Checked)
            dialog.confirm.click()
            return dialog.result()

        with patch.object(StackingReviewDialog, "exec", confirm_stack):
            panel.advance_button.click()
        finding = view.action_history["entries"][-1]["payload"]["stacking_review"][0]
        self.assertEqual(finding["hex"], list(goal))
        self.assertEqual(view.action_history["cursor"], cursor + 1)
        path = self.root / "phase-end-stacking.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.turn_state, before)
        self.assertTrue(view.redo_counter_action())
        history = HistoryPanel(view, self.window)
        self.addCleanup(history.close)
        self.assertIn("Player confirmed stacking", history.details.toPlainText())

    def test_multi_hex_route_overlay_cancel_history_and_save(self):
        self.prepare_movement_phase()
        self.write_definition()
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        self.view.selected_hex_key = self.key
        self.view.hexes[self.key] = {"units": [], "game_reference": "route start"}
        uid = self.place()
        goal = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 46))
        beyond = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 47))
        self.assertIn(goal, self.view.movement_routes)
        self.assertNotIn(beyond, self.view.movement_routes)
        self.inspector.mode_combo.setCurrentText("Operational")
        self.assertIn(beyond, self.view.movement_routes)
        self.inspector.mode_combo.setCurrentText("Tactical")
        self.assertNotIn(beyond, self.view.movement_routes)
        self.assertTrue(self.view.movement_range_items)
        self.assertFalse(self.view.movement_routes[goal]["estimated"])
        before = copy.deepcopy(self.view.units)
        history = copy.deepcopy(self.view.action_history)
        self.assertTrue(self.view.begin_counter_move())
        self.assertFalse(self.view.move_counter_to(beyond))
        self.assertEqual(self.view.units, before)
        self.assertEqual(self.view.move_spent_mps, 0)
        event = SimpleNamespace(position=lambda: QPointF(0, 0))
        _, x, y = self.view.hex_key_geometry(goal)
        with patch.object(self.view, "mapToScene", return_value=QPointF(x, y)):
            self.view.select_hex(event)
        self.assertEqual(self.view.units[uid]["hex_key"], goal)
        self.assertEqual(self.view.move_spent_mps, 6)
        self.assertEqual(len(self.view.move_path), 7)
        self.assertEqual(set(self.view.movement_routes), {goal})
        self.assertEqual(self.view.action_history, history)
        uncommitted = self.root / "uncommitted-move.json"
        with self.assertRaisesRegex(ValueError, "Done Move or Cancel Move"):
            self.view.save_campaign(uncommitted)
        self.assertFalse(uncommitted.exists())
        self.view.cancel_counter_move()
        self.assertEqual(self.view.units, before)
        self.assertEqual(self.view.action_history, history)
        self.assertTrue(self.view.begin_counter_move())
        self.assertTrue(self.view.move_counter_to(goal))
        self.inspector.done_move_button.click()
        after = copy.deepcopy(self.view.units)
        self.assertEqual(len(self.view.action_history["entries"]), len(history["entries"]) + 1)
        self.assertTrue(self.view.undo_counter_action())
        self.assertEqual(self.view.units, before)
        self.assertTrue(self.view.redo_counter_action())
        self.assertEqual(self.view.units, after)
        path = self.root / "routed-campaign.json"
        self.view.save_campaign(path)
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.units, after)
        self.view.select_unit(None)
        self.assertFalse(self.view.movement_range_items)
        self.assertFalse(self.view.movement_routes)

    def test_committed_movement_spending_survives_reopen_and_reload(self):
        self.prepare_movement_phase()
        self.write_definition()
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        self.view.selected_hex_key = self.key
        self.view.hexes[self.key] = {"units": [], "game_reference": "route start"}
        uid = self.place()
        halfway = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 43))
        goal = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 46))
        beyond = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 47))
        self.assertTrue(self.view.begin_counter_move())
        self.assertTrue(self.view.move_counter_to(halfway))
        self.assertTrue(self.view.finish_counter_move())
        unit = self.view.units[uid]
        self.assertEqual(self.view.movement_points_spent(unit), 3)
        self.view.movement_mode = "Administrative"
        self.assertEqual(self.view.counter_movement_allowance(unit), (6, "Tactical"))
        self.assertNotIn(beyond, self.view.calculate_movement_routes(unit))
        self.assertTrue(self.view.begin_counter_move())
        self.assertEqual(self.view.move_spent_mps, 3)
        self.assertTrue(self.view.move_counter_to(goal))
        self.assertTrue(self.view.finish_counter_move())
        self.assertFalse(self.view.begin_counter_move())
        self.assertTrue(self.view.undo_counter_action())
        self.assertEqual(self.view.movement_points_spent(self.view.units[uid]), 3)
        self.assertTrue(self.view.redo_counter_action())

        path = self.root / "movement-spending.json"
        self.view.save_campaign(path)
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.movement_points_spent(self.view.units[uid]), 6)
        self.assertFalse(self.view.begin_counter_move())
        self.view.turn_state["game_turn"] += 1
        self.assertEqual(self.view.movement_points_spent(self.view.units[uid]), 0)
        self.assertTrue(self.view.begin_counter_move())

    def test_hex_ownership_from_movement_and_manual_assignment_round_trip(self):
        history = HistoryPanel(self.view, self.window)
        self.addCleanup(history.close)
        self.assertIn("No actions", history.summary.text())
        self.prepare_movement_phase()
        definition_path = self.write_definition()
        definitions = json.loads(definition_path.read_text())
        definitions["definitions"]["same-type"].update(nationality="Germany", unit_size="Regiment")
        definition_path.write_text(json.dumps(definitions))
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        target = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 41))
        goal = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 42))
        for key in (self.key, target, goal):
            self.view.hexes[key] = {"units": [], "game_reference": str(key)}
            self.view.map_definitions[key]["surface"] = "Land"
        self.view.map_definitions[target]["settlement"] = {"type": "Major City", "name": "Test City"}
        self.view.selected_hex_key = target
        self.assertTrue(self.view.set_selected_hex_owner("allied"))
        self.view.selected_hex_key = self.key
        uid = self.place()
        self.assertTrue(self.view.begin_counter_move())
        self.assertTrue(self.view.move_counter_to(goal))
        self.assertEqual(self.view.hexes[target]["owner_side"], "allied")
        self.view.cancel_counter_move()
        self.assertEqual(self.view.hexes[target]["owner_side"], "allied")
        self.assertTrue(self.view.begin_counter_move())
        costs = {(self.key, target): Fraction(1, 2), (target, goal): Fraction(3, 2)}

        def cost_for_test(_unit, start, end, _side, _context):
            cost = costs.get((start, end))
            return (cost, False, "") if cost is not None else (None, False, "Cannot enter hex: closed in fixture.")

        with patch.object(self.view, "movement_edge_cost", side_effect=cost_for_test):
            self.assertTrue(self.view.move_counter_to(goal))
        self.assertTrue(self.view.finish_counter_move())
        self.assertEqual(self.view.hexes[target]["owner_side"], "axis")
        self.assertEqual(self.view.collapse_city_evidence(target, "axis")[0], "captured")
        self.assertIn("Captured by Axis", self.view.collapse_city_evidence(target, "axis")[1])
        self.assertNotIn("owner_side", self.view.hexes[goal])
        self.assertEqual(history.detail_title.text(), "Movement · Applied")
        self.assertIn("Allied → Axis", history.details.toPlainText())
        self.assertIn("MP spent", history.details.toPlainText())
        self.assertIn("1/2 MP", history.details.toPlainText())
        self.assertIn("3/2 MP", history.details.toPlainText())
        route = self.view.action_history["entries"][-1]["movement_route"]
        self.assertEqual(route["path"], [list(key) for key in (self.key, target, goal)])
        self.assertTrue(history.details.isReadOnly())

        history.undo_button.click()
        self.assertEqual(self.view.hexes[target]["owner_side"], "allied")
        self.assertIsNone(self.view.collapse_city_evidence(target, "allied")[0])
        self.assertEqual(self.view.units[uid]["hex_key"], self.key)
        self.assertTrue(history.redo_button.isEnabled())
        history.results.setCurrentRow(2)
        self.assertEqual(history.detail_title.text(), "Movement · Undone")
        path = self.root / "hex-ownership.json"
        self.view.save_campaign(path)
        invalid = self.root / "invalid-hex-ownership.json"
        tampered = json.loads(path.read_text(encoding="utf-8"))
        next(row for row in tampered["hexes"] if row["key"] == list(target))["properties"]["owner_side"] = "neutral"
        invalid.write_text(json.dumps(tampered), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "History does not match saved hex ownership"):
            self.view.load_campaign_save(invalid, self.root)
        tampered = json.loads(path.read_text(encoding="utf-8"))
        tampered["action_history"]["entries"][-1]["movement_route"]["steps"][1]["spent"] = "1"
        invalid.write_text(json.dumps(tampered), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "step costs do not match"):
            self.view.load_campaign_save(invalid, self.root)
        self.assertEqual(self.view.hexes[target]["owner_side"], "allied")
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        history.redo_button.click()
        self.assertEqual(self.view.hexes[target]["owner_side"], "axis")
        self.assertEqual(self.view.units[uid]["hex_key"], goal)
        self.assertEqual(self.view.action_history["entries"][-1]["movement_route"], route)
        self.assertEqual(self.view.movement_points_spent(self.view.units[uid]), 2)
        self.assertTrue(self.view.undo_counter_action())
        self.assertTrue(self.view.undo_counter_action())
        self.assertTrue(self.view.undo_counter_action())
        self.assertNotIn("owner_side", self.view.hexes[target])

    def test_battalion_control_ends_when_it_leaves(self):
        self.prepare_movement_phase()
        definition_path = self.write_definition()
        definitions = json.loads(definition_path.read_text())
        definitions["definitions"]["same-type"].update(nationality="Germany", unit_size="Battalion")
        definition_path.write_text(json.dumps(definitions))
        uid = self.place()
        key = self.view.units[uid]["hex_key"]
        self.view.map_definitions[key]["surface"] = "Land"
        self.assertTrue(self.view.set_selected_hex_owner("allied"))
        self.assertEqual(self.view.assess_hex_occupation(key), ("axis", None))
        self.assertTrue(self.view.begin_counter_move())
        destination = next(key for key in self.view.calculate_movement_routes(self.view.units[uid])
                           if key != self.key)
        self.assertTrue(self.view.move_counter_to(destination))
        self.assertTrue(self.view.finish_counter_move())
        self.assertEqual(self.view.assess_hex_occupation(key), (None, None))
        self.assertEqual(self.view.hexes[key]["owner_side"], "allied")

    def test_administrative_range_requires_friendly_ownership(self):
        self.prepare_movement_phase()
        definition_path = self.write_definition()
        definitions = json.loads(definition_path.read_text())
        definitions["definitions"]["same-type"]["nationality"] = "Germany"
        definition_path.write_text(json.dumps(definitions))
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        self.view.selected_hex_key = self.key
        target = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 41))
        self.view.hexes[self.key] = {"units": [], "game_reference": "start", "owner_side": "axis"}
        self.view.hexes[target] = {"units": [], "game_reference": "target"}
        uid = self.place()
        self.inspector.mode_combo.setCurrentText("Administrative")
        self.assertIn(target, self.view.movement_unknown_reasons)
        self.view.selected_hex_key = target
        self.assertTrue(self.view.set_selected_hex_owner("allied"))
        self.view.selected_hex_key = self.key
        self.view.select_unit(uid)
        self.assertIn(target, self.view.movement_blocked_reasons)
        self.view.selected_hex_key = target
        self.assertTrue(self.view.set_selected_hex_owner("axis"))
        self.view.selected_hex_key = self.key
        self.view.select_unit(uid)
        self.assertIn(target, self.view.movement_routes)

    def test_contested_zoi_and_sp_negation_change_supply_review(self):
        view = self.view
        source, middle, target = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in range(40, 43)]
        near_source = {key for key, _ in view.movement_neighbors(source, {})}
        enemy_hex = next(key for key, _ in view.movement_neighbors(middle, {})
                         if key not in near_source and key not in (source, target))
        corridor = (source, middle, target)
        for key in set(corridor) | {end for start in corridor for end, _ in view.movement_neighbors(start, {})}:
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": "axis" if key in corridor else "allied"}
            edge = {"waterway": "None", "escarpment": "Absent", "high_mountain": "Absent"}
            view.map_definitions[key].update(surface="Land", transport_review_status="Verified",
                                             hexsides={str(i): edge for i in range(6)})
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        catalog["definitions"].update({
            "same-type": {**base, "nationality": "Germany", "unit_size": "Regiment"},
            "allied": {**base, "nationality": "Soviet Union", "unit_size": "Brigade"},
            "axis-division": {**base, "nationality": "Germany", "unit_size": "Division"},
        })
        path.write_text(json.dumps(catalog))
        view.roll_turn_weather(manual_faces=[5, 1])
        view.advance_turn_phase()

        def place_at(key, type_id):
            view.selected_hex_key = key
            uid = view.place_counter({"type_id": type_id, "name": type_id, "image_path": str(self.image)})
            view.review_ground_supply(uid, "General")
            return uid

        recipient = place_at(target, "same-type")
        place_at(enemy_hex, "allied")
        self.assertEqual(view.hex_zoi_contest(middle, "axis"), ("Reduced", False))
        place_at(enemy_hex, "allied")
        self.assertEqual(view.hex_zoi_contest(middle, "axis"), ("Full", False))
        self.assertFalse(view.trace_counter_supply(recipient, source).found)
        self.assertIn("Full enemy ZOI blocks supply", view.trace_counter_supply(recipient, source).report)
        friends = [place_at(middle, "same-type") for _ in range(4)]
        self.assertIn("costs 3 of 6", view.trace_counter_supply(recipient, source).report)

        place_at(middle, "axis-division")
        self.assertEqual(view.hex_zoi_contest(middle, "axis"), ("Reduced", True))
        view.selected_hex_key = target
        view.select_unit(recipient)
        review = SupplyReviewDialog(view, self.window)
        self.addCleanup(review.close)
        review.source.setCurrentIndex(review.source.findData(source))
        review.trace.click()
        self.assertIn("costs 2.5 of 6", review.report.toPlainText())
        self.assertIn("Contested Reduced enemy ZOI (×1.5)", review.report.toPlainText())
        review.route_confirmed.setChecked(True)
        review.record.click()
        save = self.root / "zoi-supply-review.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertIn("costs 2.5 of 6", view.units[recipient]["ground_supply"]["continental_trace"])
        for key, edge in view.movement_neighbors(target, {}):
            if key == enemy_hex:
                crossing = view.map_definitions[target]["hexsides"]
                crossing[str(edge)] = {**crossing[str(edge)], "high_mountain": "Present"}
        while current_substep(view.turn_state)["substep_id"] != "movement_ground_and_air":
            view.turn_state = advance_turn_state(view.turn_state)
        view.selected_hex_key = middle
        view.select_unit(friends[0])
        self.assertTrue(view.begin_counter_move())
        self.assertTrue(view.move_counter_to(target))
        self.assertEqual(view.move_spent_mps, 4)
        self.assertTrue(view.finish_counter_move())

    def test_direct_supply_report_uses_confirmed_loc_and_reviewed_hexes(self):
        self.prepare_movement_phase()
        path = self.write_definition()
        definitions = json.loads(path.read_text())
        definitions["definitions"]["same-type"]["nationality"] = "Germany"
        path.write_text(json.dumps(definitions))
        origin = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        unit_hex = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 41))
        open_edge = {"waterway": "None", "escarpment": "Absent", "high_mountain": "Absent"}
        for key in (origin, unit_hex):
            self.view.hexes[key] = {"units": [], "game_reference": str(key), "owner_side": "axis"}
            self.view.map_definitions[key].update(
                surface="Land", transport_review_status="Verified",
                hexsides={str(i): open_edge for i in range(6)},
            )
        self.view.selected_hex_key = origin
        self.assertTrue(self.view.set_msr_origin())
        self.view.selected_hex_key = unit_hex
        self.place()
        history = copy.deepcopy(self.view.action_history)
        self.assertIn("Direct Continental MSR costs", self.view.selected_msr_report())
        self.view.selected_hex_key = origin
        self.assertTrue(self.view.set_national_supply_origin())
        self.assertIn("combined 0/40", self.view.selected_msr_report())
        self.view.transport_segments["test-link"] = {
            "source_key": origin, "target_key": unit_hex, "type": "High Capacity Railway",
        }
        report = self.view.selected_msr_report()
        self.assertIn("MSR costs 0 of 6", report)
        self.assertIn(f"{origin} → {unit_hex}", report)
        self.assertEqual(self.view.action_history, history)
        self.view.hexes[unit_hex].pop("owner_side")
        self.assertIn("ownership is unknown", self.view.selected_msr_report())

    def test_supply_review_carries_marker_and_recovers_with_history(self):
        view = self.view
        catalog = self.write_definition()
        data = json.loads(catalog.read_text())
        data["definitions"]["same-type"]["nationality"] = "Soviet Union"
        catalog.write_text(json.dumps(data))
        uid = self.place()
        view.turn_state = advance_turn_state(view.turn_state)
        dialog = SupplyReviewDialog(view)
        dialog.status.setCurrentIndex(dialog.status.findData("Overextended"))
        self.assertIn("Proposed marker: E1, red", dialog.marker_note.text())
        dialog.record.click()
        dialog.close()
        unit = view.units[uid]
        # The phase marks even the non-phasing side, and remains the age anchor.
        self.assertEqual(unit["supply_marker"]["phase_side"], "axis")
        self.assertEqual(view.ground_supply_status(unit), "E1")
        while view.turn_state["player_turn_index"] == 0:
            view.turn_state = advance_turn_state(view.turn_state)
        self.assertEqual(view.ground_supply_status(view.units[uid]), "E1")
        with self.assertRaisesRegex(ValueError, "Reassess carried E/U"):
            view.advance_turn_phase()
        view.review_ground_supply(uid, "Isolated")
        self.assertEqual(view.ground_supply_status(view.units[uid]), "U1")
        while current_substep(view.turn_state)["substep_id"] != "game_turn_start_weather_and_initiative":
            view.turn_state = advance_turn_state(view.turn_state)
        view.turn_state = advance_turn_state(view.turn_state)
        view.review_ground_supply(uid, "Isolated")
        self.assertEqual(view.ground_supply_status(view.units[uid]), "U2")
        path = self.root / "supply-marker.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertEqual(view.ground_supply_status(view.units[uid]), "U2")
        view.review_ground_supply(uid, None)
        self.assertEqual(view.ground_supply_status(view.units[uid]), "U2")
        view.review_ground_supply(uid, "General")
        self.assertNotIn("supply_marker", view.units[uid])
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.ground_supply_status(view.units[uid]), "U2")
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.ground_supply_status(view.units[uid]), "General")

    def test_collapse_reduces_then_eliminates_once_per_player_turn(self):
        view = self.view
        catalog = self.write_definition()
        data = json.loads(catalog.read_text())
        data["definitions"]["same-type"].update(
            nationality="Germany", unit_size="Division",
            faces={"front": {"status": "Full strength"}, "back": {"status": "Reduced"}},
        )
        catalog.write_text(json.dumps(data))
        uid = self.place()
        view.turn_state = advance_turn_state(view.turn_state)
        view.set_ground_supply(uid, "U3")
        view.review_ground_supply(uid, "Isolated")
        self.assertEqual(view.ground_supply_status(view.units[uid]), "U3")
        with self.assertRaisesRegex(ValueError, "pending collapse"):
            view.advance_turn_phase()
        definitions = view.load_unit_definitions_lookup()
        unreviewed = copy.deepcopy(definitions)
        unreviewed["same-type"]["faces"]["back"]["status"] = "Unknown"
        with (patch.object(view, "load_unit_definitions_lookup", return_value=unreviewed),
              patch.object(view.dice_service, "roll") as roller):
            with self.assertRaisesRegex(ValueError, "Review the other printed face"):
                view.roll_ground_collapse(uid, city="none", freezing=False)
            roller.assert_not_called()
        view.map_definitions[self.key].update(
            details_review_status="Verified", settlement={"type": "Great City", "name": "Test City"},
        )
        view.hexes[self.key]["owner_side"] = "axis"
        with patch.object(view, "evaluate_hex_weather", return_value={"value": {"temperature": "F"}}):
            context = view.ground_collapse_context(uid)
            self.assertIsNone(context.city)
            self.assertIn("continuous ownership since September I 1939", context.city_evidence)
            dialog = CollapseDialog(context)
            self.addCleanup(dialog.close)
            self.assertFalse(dialog.apply.isEnabled())
            dialog.city.setCurrentIndex(dialog.city.findData("since_sep_1939"))
            self.assertTrue(dialog.apply.isEnabled())
            self.assertIn("freezing +0", dialog.summary.text())
            dialog.die.setValue(6)
            self.assertIn("survived", view.roll_ground_collapse(uid, **dialog.roll_inputs()))
            payload = view.action_history["entries"][-1]["payload"]
            self.assertEqual((payload["modifiers"]["city"], payload["modifiers"]["freezing"]), (-4, 0))
            self.assertIn("Player confirmed city condition", payload["city_evidence"])
            self.assertTrue(view.undo_counter_action())
        view.map_definitions[self.key].pop("settlement")
        self.assertIn("survived", view.roll_ground_collapse(uid, city="none", freezing=False, manual_faces=[1]))
        self.assertEqual(view.units[uid]["active_face"], "unassigned")
        self.assertTrue(view.undo_counter_action())
        review = SupplyReviewDialog(view)
        self.assertTrue(review.collapse.isEnabled())

        def choose_die(dialog):
            dialog.city.setCurrentIndex(dialog.city.findData("none"))
            dialog.freezing.setCurrentIndex(dialog.freezing.findData("other"))
            dialog.die.setValue(3)
            self.assertTrue(dialog.apply.isEnabled())
            dialog.apply.click()
            return dialog.result()

        with patch.object(CollapseDialog, "exec", choose_die):
            review.collapse.click()
        self.assertIn("reduced", review.feedback.text())
        review.close()
        self.assertEqual(view.units[uid]["active_face"], "back")
        self.assertEqual(view.units[uid]["collapse_check"]["u3_rolls"], 1)
        with self.assertRaisesRegex(ValueError, "once"):
            view.roll_ground_collapse(uid, city="none", freezing=False, manual_faces=[3])
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[uid]["active_face"], "unassigned")
        self.assertTrue(view.redo_counter_action())
        while view.turn_state["player_turn_index"] == 0:
            view.turn_state = advance_turn_state(view.turn_state)
        with self.assertRaisesRegex(ValueError, "Reassess carried"):
            view.advance_turn_phase()
        view.review_ground_supply(uid, "Isolated")
        self.assertIn("eliminated", view.roll_ground_collapse(uid, city="none", freezing=False, manual_faces=[2]))
        self.assertNotIn(uid, view.units)
        path = self.root / "collapse.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[uid]["active_face"], "back")
        self.assertEqual(view.ground_supply_status(view.units[uid]), "U3")
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn(uid, view.units)

    def test_confirm_traced_side_supply_preserves_unresolved_and_offensive(self):
        view = self.view
        catalog = self.write_definition()
        data = json.loads(catalog.read_text())
        data["definitions"]["same-type"]["nationality"] = "Germany"
        catalog.write_text(json.dumps(data))
        first, second, offensive, unknown = (self.place() for _ in range(4))
        view.turn_state = advance_turn_state(view.turn_state)
        view.set_ground_supply(offensive, "Offensive")
        view.review_ground_supply(first, "Isolated")
        # One trace per stack, even with several counters.
        traced = ContinentalSupplyTrace("Verified direct route", found=True)
        with patch.object(view, "trace_counter_supply", return_value=traced) as route:
            traces = view.trace_ground_supply_side("axis", self.key)
        self.assertEqual(route.call_count, 1)
        traces[unknown] = ContinentalSupplyTrace("Unresolved")
        cursor = view.action_history["cursor"]
        self.assertEqual(view.confirm_traced_general_supply(traces), 2)
        self.assertEqual(view.action_history["cursor"], cursor + 1)
        self.assertEqual(view.ground_supply_status(view.units[first]), "General")
        self.assertEqual(view.ground_supply_status(view.units[second]), "General")
        self.assertEqual(view.ground_supply_status(view.units[offensive]), "Offensive")
        self.assertIsNone(view.ground_supply_status(view.units[unknown]))
        path = self.root / "supply-batch.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.ground_supply_status(view.units[first]), "U1")
        self.assertIsNone(view.ground_supply_status(view.units[second]))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.ground_supply_status(view.units[second]), "General")

    def setup_rail_corridor(self, *, broad=False):
        view = self.view
        path = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in range(39, 60)]
        edge = {"waterway": "None", "escarpment": "Absent", "high_mountain": "Absent"}
        for key in path:
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": "axis"}
            view.map_definitions[key] = {"review_status": "Verified", "terrain": ["Clear"], "weather_zone": "CC",
                                         "surface": "Land", "transport_review_status": "Verified",
                                         "starting_nation": "Germany",
                                         "hexsides": {str(side): dict(edge) for side in range(6)}}
        for index, (a, b) in enumerate(zip(path, path[1:])):
            view.transport_segments[index] = {
                "source_key": a, "target_key": b,
                "type": ("Broad Gauge High Cap RR" if broad and index == 2 else
                         "Low Capacity Railway" if index == 0 else "High Capacity Railway"),
            }
        # The first link charges four rail points; the rest charge one.
        catalog_path = self.write_definition()
        catalog = json.loads(catalog_path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Germany", unit_size="Regiment", faces={"front": {"status": "Full strength"}})
        catalog["definitions"].update({
            "engineer": {**base, "unit_type": "Railway Engineer", "ground": {"front": {"movement": "R"}}},
            "terminal": {**base, "unit_type": "Supply Terminal", "ground": {"front": {"printed_rating": "OP"}}},
        })
        catalog_path.write_text(json.dumps(catalog))
        ids = {}
        for label, type_id, key in (("mover", "same-type", path[0]), ("breaker", "same-type", path[2]),
                                    ("engineer", "engineer", path[2]), ("recipient", "same-type", path[-1]),
                                    ("terminal", "terminal", path[-1])):
            view.selected_hex_key = key
            ids[label] = view.place_counter({"type_id": type_id, "name": label, "image_path": str(self.image)})
        view.turn_state = advance_turn_state(view.turn_state)
        view.turn_state["weather_state"] = advance_weather_state(view.turn_state["weather_state"], 6, faces=[5, 1])
        view.review_ground_supply(ids["engineer"], "General")
        while current_substep(view.turn_state)["substep_id"] != "movement_ground_and_air":
            view.advance_turn_phase()
        return path, ids

    def rail_next_initial(self):
        view = self.view
        while not view.turn_state["at_game_turn_start"]:
            view.turn_state = advance_turn_state(view.turn_state)
        view.roll_turn_weather(manual_faces=[5, 1])
        view.advance_turn_phase()
        self.assertEqual(current_substep(view.turn_state)["substep_id"], "initial_supply_and_events")

    def test_rail_break_repair_controls_travel_and_both_continental_traces(self):
        view = self.view
        path, ids = self.setup_rail_corridor()
        origin, supply_origin, gap, target = path[0], path[1], path[2], path[-1]

        def terminal():
            return view.verify_continental_terminal("germany", target, supply_origin)

        def supply():
            return view.trace_counter_supply(ids["recipient"], supply_origin, national_source=True)

        def select(uid):
            view.selected_hex_key = view.units[uid]["hex_key"]
            view.select_unit(uid)
            self.inspector.refresh()

        def work(operation):
            def use_dialog(dialog):
                dialog.operation.setCurrentIndex(dialog.operation.findData(operation))
                dialog.work_note.setText("Fixture: verified railway and owning ground or railway engineer work.")
                dialog.work_button.click()
                self.assertEqual(dialog.result(), dialog.DialogCode.Accepted, dialog.work_status.text())
                return dialog.result()
            with patch.object(RailOperationsDialog, "exec", use_dialog):
                self.inspector.rail_button.click()

        # Direct LOC cannot return to high-capacity rail after a low-capacity
        # stage. Start this trace one hex beyond the low-capacity first link.
        self.assertTrue(terminal().operational, terminal().report)
        self.assertTrue(supply().found, supply().report)
        select(ids["breaker"])
        work("break")
        self.assertEqual(view.movement_points_spent(view.units[ids["breaker"]]), 1)
        self.assertFalse(terminal().operational)
        self.assertIn("Rail break", terminal().report)
        self.assertFalse(supply().found)
        self.assertIn("Rail break", supply().report)
        short_road = view.trace_counter_supply(ids["engineer"], supply_origin, national_source=True)
        self.assertTrue(short_road.found, short_road.report)
        select(ids["mover"])
        model = RailWork(view)
        self.assertNotIn(gap, model.preview("standard", confirm_start=True)[0])
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(supply().found)
        self.assertTrue(view.redo_counter_action())
        self.assertFalse(supply().found)

        select(ids["engineer"])
        work("repair")
        self.assertEqual(view.movement_points_spent(view.units[ids["engineer"]]), Fraction(1, 2))
        self.assertIn("next owning Player Turn", terminal().report)
        saved = self.root / "rail-break-repair.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertFalse(supply().found)
        self.assertTrue(view.undo_counter_action())
        self.assertIn("Rail break", terminal().report)
        self.assertTrue(view.redo_counter_action())
        self.assertFalse(terminal().operational)

        self.rail_next_initial()
        self.assertTrue(terminal().operational, terminal().report)
        select(ids["recipient"])
        panel = TurnPanel(view, self.window)
        self.addCleanup(panel.close)
        reviewed = []

        def review(dialog):
            dialog.units.setCurrentItem(dialog.rows[ids["recipient"]])
            dialog.source_kind.setCurrentIndex(dialog.source_kind.findData(True))
            source_index = next(i for i in range(1, dialog.source.count())
                                if tuple(dialog.source.itemData(i)) == supply_origin)
            dialog.source.setCurrentIndex(source_index)
            dialog.trace.click()
            reviewed.append((dialog.finding, dialog.report.toPlainText()))
            return dialog.result()

        with patch.object(SupplyReviewDialog, "exec", review):
            panel.supply_review_button.click()
        self.assertEqual(len(reviewed), 1)
        finding, report = reviewed[0]
        self.assertIsNotNone(finding, report)
        self.assertTrue(finding.found, report)
        self.assertIn("standard", report)
        while current_substep(view.turn_state)["substep_id"] != "movement_ground_and_air":
            view.advance_turn_phase()
        select(ids["mover"])

        def travel(dialog):
            dialog.preview_button.click()
            self.assertIn(target, dialog.routes, dialog.route_review.toPlainText())
            dialog.destination.setCurrentIndex(dialog.destination.findData(target))
            dialog.move_note.setText("Fixture: start-of-turn ownership and available German standard network capacity confirmed.")
            dialog.move_button.click()
            self.assertEqual(dialog.result(), dialog.DialogCode.Accepted, dialog.route_review.toPlainText())
            return dialog.result()

        with patch.object(RailOperationsDialog, "exec", travel):
            self.inspector.rail_button.click()
        self.assertEqual(view.units[ids["mover"]]["hex_key"], target)
        self.assertEqual(view.movement_points_spent(view.units[ids["mover"]]), 1)
        self.assertEqual(view.units[ids["mover"]]["rail_travel"]["bank"], 44)
        self.assertIn("detraining", view.move_unavailable_reason())
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[ids["mover"]]["hex_key"], origin)
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[ids["mover"]]["hex_key"], target)
        select(ids["mover"])
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.inspector.detrain_button.click()
        self.assertNotIn("rail_travel", view.units[ids["mover"]])
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[ids["mover"]]["rail_travel"]["bank"], 44)

    def test_regauging_changes_only_selected_line_after_next_owner_turn(self):
        view = self.view
        path, ids = self.setup_rail_corridor(broad=True)
        start, end = path[2:4]
        source = path[1]
        target = path[-1]
        gauge_line = "Broad Gauge High Cap RR"
        view.selected_hex_key = start
        view.select_unit(ids["engineer"])
        self.inspector.refresh()
        self.assertIn("different gauge", view.verify_continental_terminal("germany", target, source).report)

        def regauge(dialog):
            dialog.operation.setCurrentIndex(dialog.operation.findData("regauge"))
            row = next(i for i in range(1, dialog.segment.count()) if dialog.segment.itemData(i)[2] == gauge_line)
            dialog.segment.setCurrentIndex(row)
            dialog.work_note.setText("Fixture: German general supply, standard railhead, P&E and yearly limit confirmed.")
            dialog.work_button.click()
            self.assertEqual(dialog.result(), dialog.DialogCode.Accepted, dialog.work_status.text())
            return dialog.result()

        with patch.object(RailOperationsDialog, "exec", regauge):
            self.inspector.rail_button.click()
        self.assertEqual(view.movement_points_spent(view.units[ids["engineer"]]), Fraction(1, 4))
        use = RailNetwork(view).use(start, end, gauge_line)
        self.assertIn("next owning Player Turn", use.movement)
        self.assertIn("next owning Player Turn", use.supply)
        self.assertFalse(view.trace_counter_supply(ids["recipient"], source, national_source=True).found)
        saved = self.root / "regauging.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(RailNetwork(view).use(start, end, gauge_line).gauge, "broad")
        self.assertTrue(view.redo_counter_action())
        while view.turn_state["player_turn_index"] == 0:
            view.turn_state = advance_turn_state(view.turn_state)
        self.assertIn("next owning", RailNetwork(view).use(start, end, gauge_line).movement)
        self.rail_next_initial()
        self.assertTrue(view.verify_continental_terminal("germany", target, source).operational)
        self.assertTrue(view.trace_counter_supply(ids["recipient"], source, national_source=True).found)
        self.assertEqual(RailNetwork(view).use(start, end, gauge_line).gauge, "standard")
        self.assertEqual(view.transport_segments[2]["type"], gauge_line)
        for a, b in ((start, end), (end, start)):
            side = RailNetwork(view).neighbors(a)[b]
            view.map_definitions[a]["hexsides"][str(side)]["waterway"] = "Major River"
        pending = RailNetwork(view).use(start, end, gauge_line)
        self.assertTrue(pending.pending)
        self.assertFalse(view.verify_continental_terminal("germany", target, source).operational)

        def bridge_ruling(condition):
            def apply_ruling(dialog):
                dialog.operation.setCurrentIndex(dialog.operation.findData("bridge"))
                row = next(i for i in range(1, dialog.segment.count()) if dialog.segment.itemData(i)[2] == gauge_line)
                dialog.segment.setCurrentIndex(row)
                dialog.bridge.setCurrentIndex(dialog.bridge.findData(condition))
                dialog.work_note.setText("Fixture: resolved bridge destruction and reviewed location under 7.F.5.")
                dialog.work_button.click()
                return dialog.result()
            view.selected_hex_key = start
            view.select_unit(ids["engineer"])
            self.inspector.refresh()
            with patch.object(RailOperationsDialog, "exec", apply_ruling):
                self.inspector.rail_button.click()

        bridge_ruling("partial")
        self.assertEqual(RailNetwork(view).use(start, end, gauge_line).movement_cost, 4)
        self.assertTrue(view.undo_counter_action())
        bridge_ruling("destroyed")
        use = RailNetwork(view).use(start, end, gauge_line)
        self.assertIn("Bridge destroyed", use.movement)
        self.assertTrue(view.verify_continental_terminal("germany", target, source).operational)
        bridge_ruling("soviet_major")
        self.assertIn("Soviet major bridge", view.verify_continental_terminal("germany", target, source).report)
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(view.verify_continental_terminal("germany", target, source).operational)
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(RailNetwork(view).use(start, end, gauge_line).pending)
        bridge_ruling("intact")
        while current_substep(view.turn_state)["substep_id"] != "movement_ground_and_air":
            view.advance_turn_phase()
        view.selected_hex_key = path[0]
        view.select_unit(ids["mover"])
        self.assertIn(target, RailWork(view).preview("standard")[0])

    def test_railway_operations_books_network_capacity_and_reviews_captured_lines(self):
        view = self.view
        path, ids = self.setup_rail_corridor()
        for key in path[3:5]:
            view.map_definitions[key]["starting_nation"] = "Romania"
        view.map_definitions[path[5]]["starting_nation"] = "Bulgaria"
        for key in path[6:]:
            view.map_definitions[key]["starting_nation"] = "Soviet Union"
        view.selected_hex_key = path[0]
        second = self.place()
        view.selected_hex_key = path[6]
        captured_mover = self.place()
        model = RailWork(view)
        turn = view.turn_state["game_turn"]

        def select(uid):
            view.selected_hex_key = view.units[uid]["hex_key"]
            view.select_unit(uid)
            self.inspector.refresh()

        def railway(action):
            results = []

            def open_dialog(dialog):
                results.append(action(dialog))
                return dialog.result()

            with patch.object(RailOperationsDialog, "exec", open_dialog):
                self.inspector.rail_button.click()
            self.assertEqual(len(results), 1, "Railway Operations must open and finish its checks.")
            return results[0]

        def preview(dialog, target):
            dialog.confirm_start.setChecked(True)
            dialog.preview_button.click()
            index = dialog.destination.findData(target)
            if index < 1:
                return dialog.route_review.toPlainText()
            dialog.destination.setCurrentIndex(index)
            return dialog.route_review.toPlainText()

        def move(target, issue=None):
            def interact(dialog):
                report = preview(dialog, target)
                enabled = dialog.move_button.isEnabled()
                if issue is None:
                    dialog.move_note.setText("Temporary campaign. Route and start ownership reviewed.")
                    dialog.move_button.click()
                return report, enabled, dialog.result()

            old_cursor = view.action_history["cursor"]
            report, enabled, result = railway(interact)
            if issue is not None:
                self.assertFalse(enabled, report)
                self.assertIn(issue, report)
                self.assertEqual(view.action_history["cursor"], old_cursor)
            else:
                self.assertTrue(enabled, report)
                self.assertEqual(result, RailOperationsDialog.DialogCode.Accepted, report)
                self.assertEqual(view.action_history["cursor"], old_cursor + 1)
            return report

        def rule(network, *, amount="", access=False, sites=(), route=None, name=""):
            def interact(dialog):
                if route:
                    preview(dialog, route)
                dialog.network_selection.setCurrentIndex(dialog.network_selection.findData(network))
                dialog.network_name.setText(name)
                dialog.network_limit.setText(amount)
                dialog.network_access.setChecked(access)
                for index in range(dialog.network_sites.count()):
                    item = dialog.network_sites.item(index)
                    item.setSelected(tuple(item.data(Qt.ItemDataRole.UserRole)) in sites)
                dialog.network_note.setText("Reviewed network authority and military capacity for this test Game Turn.")
                dialog.network_button.click()
                return dialog.network_status.text()

            old_cursor = view.action_history["cursor"]
            status = railway(interact)
            self.assertEqual(view.action_history["cursor"], old_cursor + 1, status)

        def balances():
            return CapacityLedger(RailNetwork(view).entries)

        select(ids["mover"])
        rule("germany", amount="1")
        self.assertIn("Germany · 1 of 1 SP left · 1 SP for this move", move(path[1]))
        self.assertEqual(balances().spent(turn, "germany"), 1)
        self.assertIn("Germany · 0 of 1 SP left · 0 SP for this move", move(path[2]))
        self.assertEqual(balances().spent(turn, "germany"), 1)
        select(second)
        move(path[1], issue="Germany has 0 SP left and needs 1 SP")
        select(ids["engineer"])
        move(path[1])
        self.assertEqual(balances().spent(turn, "germany"), 1)

        select(ids["mover"])
        move(path[5], issue="Romania needs a network access ruling")
        rule("romania", access=True)
        rule("bulgaria", access=True)
        report = move(path[5])
        self.assertIn("Germany → Romania → Bulgaria", report)
        self.assertIn("Romania · 15 of 15 SP left · 1 SP for this move", report)
        self.assertIn("Bulgaria · 6 of 6 SP left · 0 SP for this move", report)
        self.assertEqual(balances().spent(turn, "romania"), 1)
        self.assertEqual(balances().spent(turn, "bulgaria"), 0)

        move(path[7], issue="Network review needed")
        captured = "reviewed:eastern railhead"
        rule("new", amount="1", access=True, sites=path[6:8], route=path[7], name="Eastern Railhead")
        self.assertEqual(balances().assignments[(path[7], "standard")], (captured, "axis"))
        move(path[7])
        self.assertEqual(balances().spent(turn, "bulgaria"), 1)
        self.assertEqual(balances().spent(turn, captured), 0)
        select(captured_mover)
        move(path[7])
        self.assertEqual(balances().spent(turn, captured), 1)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(balances().spent(turn, captured), 0)
        saved = self.root / "network-capacity.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[captured_mover]["hex_key"], path[7])
        self.assertEqual(balances().spent(turn, captured), 1)
        before = dict(balances().used)
        view.trace_counter_supply(captured_mover, path[1], national_source=True)
        view.verify_continental_terminal("germany", path[-1], path[1])
        self.assertEqual(dict(balances().used), before)

        self.rail_next_initial()
        next_turn = view.turn_state["game_turn"]
        self.assertEqual(balances().spent(next_turn, "germany"), 0)
        self.assertEqual(balances().limit(next_turn, "germany"), 100)
        self.assertIsNone(balances().limit(next_turn, captured))

    def test_legacy_train_resumes_after_a_prior_capacity_ruling(self):
        view = self.view
        path, ids = self.setup_rail_corridor()
        model = RailWork(view)
        view.selected_hex_key = path[0]
        view.select_unit(ids["mover"])
        model.move(path[1], "standard", "Reviewed home network.", confirm_start=True)
        saved = self.root / "legacy-rail-journey.json"
        view.save_campaign(saved)
        legacy = json.loads(saved.read_text(encoding="utf-8"))
        row = legacy["action_history"]["entries"][-1]["payload"]
        for field in ("capacity_nation", "capacity_charges", "capacity_networks"):
            row.pop(field)
        after = row["counter_change"]["after"]
        counter = next(counter for counter in legacy["units"] if counter["unit_id"] == ids["mover"])
        for travel in (after["rail_travel"], counter["rail_travel"]):
            travel.pop("networks")
            travel.pop("load_sp")
        saved.write_text(json.dumps(legacy), encoding="utf-8")
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        view.selected_hex_key = path[1]
        view.select_unit(ids["mover"])
        with self.assertRaisesRegex(ValueError, "earlier train's charge"):
            model.move(path[2], "standard", "Reviewed home network.", confirm_start=True)
        model.rule_network("germany", "standard", [], limit="1", carry_in="1",
                           ruling="One earlier SP exhausted this turn's reviewed capacity.")
        model.move(path[2], "standard", "Reviewed continuation.", confirm_start=True)
        row = view.action_history["entries"][-1]["payload"]
        self.assertEqual(row["legacy_networks"], ["germany"])
        self.assertEqual(row["capacity_charges"], [])
        ledger = CapacityLedger(RailNetwork(view).entries)
        self.assertEqual(ledger.spent(view.turn_state["game_turn"], "germany"), 1)
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertEqual(view.units[ids["mover"]]["hex_key"], path[2])
        view.selected_hex_key = path[2]
        view.select_unit(ids["mover"])
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.assertTrue(view.detrain_selected_counter())
        with self.assertRaisesRegex(ValueError, "Germany has 0 SP left"):
            model.move(path[3], "standard", "Request another train.", confirm_start=True)

    def setup_ferry_ports(self, *, river=False, rail=False):
        view = self.view
        a = view.canonical_hex_key(("Map 5", "HP-A", 10, 42))
        middle = dict((side, key) for key, side in view.movement_neighbors(a, {}))[0]
        if river and rail:
            path = (a, middle)
        elif river:
            neighbors = dict((side, key) for key, side in view.movement_neighbors(middle, {}))
            back = next(side for side, key in neighbors.items() if key == a)
            path = (a, middle, neighbors[(back + 1) % 6])
        else:
            path = tuple(view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (42, 43, 44))
        ends = path[0], path[-1]
        default_side = {"waterway": "None", "navigation": "Unknown",
                        "escarpment": "Absent", "high_mountain": "Absent"}

        def site(key, port=False, water=False):
            if not water:
                view.hexes[key] = {**view.movement_hex_record(key), "owner_side": "axis"}
            view.map_definitions[key] = {
                "surface": "Water" if water else "Land", "terrain": ["Clear"], "weather_zone": "CC",
                "review_status": "Verified", "transport_review_status": "Verified", "starting_nation": "Germany",
                "hexsides": {str(side): dict(default_side) for side in range(6)},
            }
            if port:
                view.map_definitions[key]["port"] = {"type": "General Port"}

        for key in path:
            site(key, port=key in ends, water=not river and key not in ends)
        for i, (origin, end) in enumerate(zip(path, path[1:])):
            if river:
                for a, b in ((origin, end), (end, origin)):
                    side = dict(view.movement_neighbors(a, {}))[b]
                    view.map_definitions[a]["hexsides"][str(side)]["waterway"] = "Major River"
            else:
                view.transport_segments[f"ferry{i}"] = {"source_key": origin, "target_key": end, "type": "Ferry"}
        if rail:
            used = set(path)
            for i, port in enumerate(ends):
                neighbor = next(key for key, _ in view.movement_neighbors(port, {}) if key not in used)
                used.add(neighbor)
                site(neighbor)
                view.transport_segments[f"approach{i}"] = {
                    "source_key": port, "target_key": neighbor, "type": "High Capacity Railway",
                }
        catalog = self.write_definition()
        definitions = json.loads(catalog.read_text())
        base = definitions["definitions"]["same-type"]
        base.update(nationality="Germany", unit_size="Division" if river and not rail else "Regiment",
                    faces={"front": {"status": "Full strength"}})
        catalog.write_text(json.dumps(definitions))
        def place(key, name, entrained=False):
            view.selected_hex_key = key
            return view.place_counter({"type_id": "same-type", "name": name, "image_path": str(self.image)},
                                      opening_conditions={"entrained": entrained})
        mover = place(ends[0], "Ferry passenger", rail)
        spare = place(ends[0], "Waiting counter", rail)
        receiver = place(ends[1], "Port garrison")
        view.turn_state = advance_turn_state(view.turn_state)
        view.turn_state["weather_state"] = advance_weather_state(view.turn_state["weather_state"], 6, faces=[5, 1])
        return path, mover, spare, receiver

    def use_water_dialog(self, key, uid, action):
        view = self.view
        view.selected_hex_key = key
        view.select_unit(uid)
        self.inspector.refresh()
        results = []
        def use(dialog):
            results.append(action(dialog))
            return dialog.result()
        with patch.object(WaterTransportDialog, "exec", use):
            self.inspector.water_button.click()
        self.assertEqual(len(results), 1, "The normal ferry dialog must open and finish its checks.")
        return results[0]

    def select_ferry_service(self, path, mover, kind, *, review=False, continental=False):
        def action(dialog):
            dialog.service_kind.setCurrentIndex(dialog.service_kind.findData(kind))
            index = next(i for i in range(1, dialog.destination.count())
                         if tuple(dialog.destination.itemData(i)) == path[-1])
            dialog.destination.setCurrentIndex(index)
            dialog.theatre.setText("Barbarossa")
            dialog.group.setText("Reviewed test route")
            dialog.gauge.setCurrentIndex(dialog.gauge.findData("standard"))
            dialog.continental.setChecked(continental)
            dialog.service_note.setText("Fixture: ports, route and theatre reviewed.")
            dialog.navigation.setChecked(review)
            dialog.route_preview.click()
            if dialog.service_commit.isEnabled():
                dialog.service_commit.click()
            return dialog.service_report.toPlainText()
        return self.use_water_dialog(path[0], mover, action)

    def test_open_ferry_capacity_cargo_supply_and_damage_replay(self):
        view = self.view
        path, mover, spare, receiver = self.setup_ferry_ports()
        origin, target = path[0], path[-1]
        self.assertIn("Service recorded", self.select_ferry_service(path, mover, "open_general", continental=True))
        service = next(iter(WaterRoutes(view).ledger.services))
        view.record_supply_logistics("germany", origin, "receipt", lp_thirds=3, gsp=Fraction(16))
        while current_substep(view.turn_state)["substep_id"] != "movement_naval_segments":
            view.advance_turn_phase()
        def move(dialog):
            dialog.service.setCurrentIndex(dialog.service.findData(service))
            dialog.heavy.setCurrentIndex(dialog.heavy.findData(False))
            dialog.trip_note.setText("Safe passage reviewed.")
            dialog.trip_preview.click()
            report = dialog.trip_report.toPlainText()
            dialog.trip_commit.click()
            return report
        self.assertIn("1 SP · 5 SP available", self.use_water_dialog(origin, mover, move))
        self.assertEqual(view.units[mover]["hex_key"], target)
        self.assertEqual(view.units[mover]["ground_movement"]["spent"], "2")

        def transfer_goods(dialog):
            dialog.service.setCurrentIndex(dialog.service.findData(service))
            dialog.cargo_type.setCurrentIndex(dialog.cargo_type.findData(True))
            dialog.lp.setText("0")
            dialog.gsp.setText("20")
            dialog.trip_note.setText("Stockpile ready before the naval segment.")
            dialog.trip_preview.click()
            rejected = dialog.trip_report.toPlainText()
            dialog.gsp.setText("16")
            dialog.trip_preview.click()
            report = dialog.trip_report.toPlainText()
            dialog.trip_commit.click()
            return rejected, report
        rejected, preview = self.use_water_dialog(origin, spare, transfer_goods)
        self.assertIn("lacks stock", rejected)
        self.assertIn("4 SP · 4 SP available", preview)
        self.assertEqual(view.supply_stock("germany", target), (0, Fraction(16)))
        self.assertIn("0 SP left", self.use_water_dialog(origin, spare, move))
        self.assertEqual(view.units[spare]["hex_key"], origin)
        traced = view.trace_counter_supply(receiver, origin, national_source=True)
        self.assertTrue(traced.found, traced.report)
        self.assertIn("port-to-port ferry", traced.report)

        def hit(dialog):
            dialog.damage_service.setCurrentIndex(dialog.damage_service.findData(service))
            dialog.damage_note.setText("Reviewed naval interception inflicted one hit.")
            dialog.damage_commit.click()
            return dialog.damage_report.text()
        self.assertIn("1 marked hit", self.use_water_dialog(origin, spare, hit))
        traced = view.trace_counter_supply(receiver, origin, national_source=True)
        self.assertFalse(traced.found)
        self.assertIn("E1", traced.report)
        saved = self.root / "open-ferry.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(view.trace_counter_supply(receiver, origin, national_source=True).found)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.supply_stock("germany", origin), (3, Fraction(16)))
        self.assertTrue(view.redo_counter_action())
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.supply_stock("germany", target), (0, Fraction(16)))
        self.assertFalse(view.trace_counter_supply(receiver, origin, national_source=True).found)

    def test_river_general_requires_navigation_evidence_and_shares_stretch_capacity(self):
        view = self.view
        path, mover, spare, _ = self.setup_ferry_ports(river=True)
        catalog = self.root / "assets" / "counters" / "unit_definitions.json"
        data = json.loads(catalog.read_text())
        data["definitions"]["pos-aa"] = {**data["definitions"]["same-type"], "unit_type": "Light Antiaircraft",
                                          "unit_size": "Not applicable", "ground": {"front": {"movement": "0"}}}
        catalog.write_text(json.dumps(data))
        view.selected_hex_key = path[0]
        static = view.place_counter({"type_id": "pos-aa", "name": "Positional AA", "image_path": str(self.image)})
        missing = self.select_ferry_service(path, mover, "river_general")
        self.assertIn("navigable stretch", missing)
        self.assertFalse(WaterRoutes(view).ledger.services)
        approved = self.select_ferry_service(path, mover, "river_general", review=True)
        self.assertIn("2 river hexsides", approved)
        self.assertIn("Service recorded", approved)
        service = next(iter(WaterRoutes(view).ledger.services))
        while current_substep(view.turn_state)["substep_id"] != "movement_ground_and_air":
            view.advance_turn_phase()
        def plan(dialog, commit=False):
            dialog.service.setCurrentIndex(dialog.service.findData(service))
            dialog.heavy.setCurrentIndex(dialog.heavy.findData(False))
            dialog.trip_note.setText("Unfrozen river, open stretch and confirmed port access.")
            dialog.trip_preview.click()
            report = dialog.trip_report.toPlainText()
            if commit:
                dialog.trip_commit.click()
            return report
        with patch.object(view, "evaluate_hex_weather", return_value={"value": {"frozen_tier": 2}}):
            self.assertIn("Frozen rivers", self.use_water_dialog(path[0], mover, plan))
        static_report = self.use_water_dialog(path[0], static, lambda dialog: plan(dialog, commit=True))
        self.assertIn("1/4 SP", static_report)
        self.assertIn("0 MP", static_report)
        self.assertEqual(view.units[static]["hex_key"], path[-1])
        self.assertTrue(view.undo_counter_action())
        report = self.use_water_dialog(path[0], mover, lambda dialog: plan(dialog, commit=True))
        self.assertIn("4 SP · 4 SP available", report)
        self.assertIn("3 MP · 2 navigable hexsides", report)
        self.assertEqual(view.units[mover]["hex_key"], path[-1])
        self.assertIn("0 SP left", self.use_water_dialog(path[0], spare, plan))
        saved = self.root / "river-ferry.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[mover]["hex_key"], path[0])
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[mover]["hex_key"], path[-1])

    def test_river_rail_ferry_charges_printed_major_river_cost_and_rail_capacity(self):
        self.check_rail_ferry(river=True)

    def test_open_rail_ferry_keeps_entrainment_and_shares_theatre_and_rail_capacity(self):
        self.check_rail_ferry(river=False)

    def check_rail_ferry(self, *, river):
        view = self.view
        path, mover, _, receiver = self.setup_ferry_ports(river=river, rail=True)
        kind = "river_rail" if river else "open_rail"
        self.assertIn("Service recorded", self.select_ferry_service(path, mover, kind, continental=True))
        service = next(iter(WaterRoutes(view).ledger.services))
        view.record_supply_logistics("germany", path[0], "receipt", gsp=Fraction(8))
        phase = "movement_ground_and_air" if river else "movement_naval_segments"
        while current_substep(view.turn_state)["substep_id"] != phase:
            view.advance_turn_phase()
        view.selected_hex_key = path[0]
        view.select_unit(mover)
        with patch.object(view, "hex_zoi_contest", return_value=("Full", False)):
            with self.assertRaisesRegex(ValueError, "4 friendly non-support SP"):
                WaterTransport(view).plan(service, heavy=False, confirm_start=True)
        def cross(dialog):
            dialog.service.setCurrentIndex(dialog.service.findData(service))
            dialog.heavy.setCurrentIndex(dialog.heavy.findData(False))
            dialog.start_ownership.setChecked(True)
            dialog.trip_note.setText("Reviewed rail continuity and phasing ferry crossing.")
            dialog.trip_preview.click()
            report = dialog.trip_report.toPlainText()
            dialog.trip_commit.click()
            return report
        report = self.use_water_dialog(path[0], mover, cross)
        self.assertIn("Movement · 2 MP", report)
        self.assertIn("Rail capacity · 1 SP", report)
        self.assertEqual(view.units[mover]["hex_key"], path[-1])
        self.assertTrue(view.units[mover]["entrained"])
        self.assertEqual(view.units[mover]["rail_travel"]["networks"], ["germany"])
        self.assertEqual(CapacityLedger(RailNetwork(view).entries).spent(view.turn_state["game_turn"], "germany"), 1)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[mover]["hex_key"], path[0])
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[mover]["hex_key"], path[-1])
        def freight(dialog):
            dialog.service.setCurrentIndex(dialog.service.findData(service))
            dialog.cargo_type.setCurrentIndex(dialog.cargo_type.findData(True))
            dialog.gsp.setText("4")
            dialog.start_ownership.setChecked(True)
            dialog.trip_note.setText("A new freight booking with a reviewed load at the departure port.")
            dialog.trip_preview.click()
            pending = dialog.trip_report.toPlainText()
            dialog.freight.setChecked(True)
            dialog.trip_preview.click()
            report = dialog.trip_report.toPlainText()
            dialog.trip_commit.click()
            return pending, report
        pending, report = self.use_water_dialog(path[0], None, freight)
        self.assertIn("loaded on a freight train", pending)
        self.assertIn("Rail capacity · 1 SP", report)
        self.assertEqual(view.supply_stock("germany", path[-1]), (0, Fraction(4)))
        self.assertEqual(CapacityLedger(RailNetwork(view).entries).spent(view.turn_state["game_turn"], "germany"), 2)
        traced = view.trace_counter_supply(receiver, path[0], national_source=True)
        self.assertTrue(traced.found, traced.report)
        save = self.root / f"{kind}.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.supply_stock("germany", path[-1]), (0, Fraction(4)))
        if not river:
            WaterTransport(view).damage(service, "hit", hits=3, ruling="Fixture: three resolved hits sank the rail ferry.")
            traced = view.trace_counter_supply(receiver, path[0], national_source=True)
            self.assertFalse(traced.found)
            self.assertIn("sunk", traced.report)

    def test_field_construction_pools_engineers_and_follows_permanent_ownership(self):
        view, key = self.view, self.key
        view.hexes[key] = {**view.movement_hex_record(key), "owner_side": "axis"}
        view.map_definitions[key].update(surface="Land")
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Germany", unit_type="Construction Engineer", unit_size="Regiment")
        catalog["definitions"]["small"] = {**base, "unit_type": "Combat Engineer", "unit_size": "Battalion"}
        catalog["definitions"]["other"] = {**base, "nationality": "Soviet Union",
                                           "unit_type": "Infantry", "unit_size": "Battalion"}
        path.write_text(json.dumps(catalog))
        first = self.place()
        second = view.place_counter({"type_id": "small", "name": "Engineer battalion", "image_path": str(self.image)})
        view.turn_state = advance_turn_state(view.turn_state)
        view.review_ground_supply(first, "General")
        view.review_ground_supply(second, "General")
        self.prepare_movement_phase()
        self.inspector.refresh()

        def build(amounts):
            reports = []
            def do_build(dialog):
                for uid, amount in zip((first, second), amounts):
                    dialog.contributions[uid].setValue(amount)
                dialog.note.setText("Fixture: General Supply and verified engineers in the same German hex.")
                reports.append(dialog.preview.text())
                dialog.build_button.click()
                return dialog.result()
            with patch.object(FieldFortificationDialog, "exec", do_build):
                self.inspector.field_button.click()
            self.assertEqual(len(reports), 1)
            return reports[0]

        good = {"value": {"weather": "G", "temperature": "C", "mud": False, "frozen_tier": 0}}
        severe = {"value": {"weather": "S", "temperature": "C", "mud": False, "frozen_tier": 0}}
        with patch.object(view, "evaluate_hex_weather", return_value=good):
            self.assertIn("1 of 1 levels funded", build((2, 4)))
        self.assertEqual(view.field_fortification_level(key), 1)
        with patch.object(view, "evaluate_hex_weather", return_value=severe):
            with self.assertRaisesRegex(ValueError, "Contributions complete"):
                FieldWorks(view).build(key, 1, {first: 4, second: 2}, ruling="Severe weather doubles both rates.")
        # The two engineers can finish a second level in Good weather.
        with patch.object(view, "evaluate_hex_weather", return_value=good):
            self.assertIn("1 of 1 levels funded", build((3, 2)))
        self.assertEqual(view.field_fortification_level(key), 2)
        with self.assertRaisesRegex(ValueError, "at most two levels"):
            FieldWorks(view).build(key, 1, {first: 1}, ruling="Third level attempt.")
        self.assertEqual(view.movement_points_spent(view.units[first]), 5)
        self.assertEqual(view.movement_points_spent(view.units[second]), 6)

        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.field_fortification_level(key), 1)
        saved = self.root / "field-works-construction.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.field_fortification_level(key), 2)
        view.selected_hex_key = key
        enemy = view.place_counter({"type_id": "other", "name": "Temporary control", "image_path": str(self.image)})
        self.assertEqual(view.assess_hex_occupation(key, units_by_id={enemy: view.units[enemy]}), ("allied", None))
        self.assertEqual(view.field_fortification_level(key), 2)
        self.assertTrue(view.set_selected_hex_owner("allied"))
        self.assertEqual(view.field_fortification_level(key), 0)
        self.assertTrue(view.set_selected_hex_owner("axis"))
        self.assertEqual(view.field_fortification_level(key), 0)
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.field_fortification_level(key), 2)
        self.assertTrue(view.undo_counter_action())  # Remove the temporary controller.
        self.rail_next_initial()
        view.review_ground_supply(first, "General")
        view.review_ground_supply(second, "General")
        while current_substep(view.turn_state)["substep_id"] != "movement_ground_and_air":
            view.advance_turn_phase()
        self.inspector.refresh()
        with patch.object(view, "evaluate_hex_weather", return_value=good):
            build((2, 4))
            self.assertEqual(view.field_fortification_level(key), 3)
            build((3, 2))
            self.assertEqual(view.field_fortification_level(key), 4)
        self.assertIn("Deep Defences", self.inspector.field_button.text())

    def test_field_works_combat_preview_and_overrun_use_current_level(self):
        view = self.view
        source, target, attacker, defender = self.prepare_ground_overrun("movement_ground_and_air")
        # Pin an existing Allied work through its Initial Phase review.
        saved_turn = view.turn_state
        while (current_substep(view.turn_state)["substep_id"] != "initial_administration"
               or phasing_side(view.turn_state) != "allied"):
            view.turn_state = advance_turn_state(view.turn_state)
        FieldWorks(view).record_existing(target, 3, "Fixture: existing Level 3 field network reviewed.")
        view.turn_state = saved_turn
        with self.assertRaisesRegex(ValueError, "Recorded Level 3 field fortifications"):
            GroundOverrun(view, target, [attacker], attack_values={attacker: 20}, defence=1, fort=0,
                          exceptions_reviewed=True)
        view.selected_hex_key = source
        view.select_unit(attacker)
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        view.declare_selected_ground_attack(target)
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        panel = TurnPanel(view, self.window)
        self.addCleanup(panel.close)
        weather = {"status": "allowed", "value": {"weather": "G", "temperature": "C", "frozen_tier": 0, "combat_drm": 0}}
        reports = []

        def inspect(dialog):
            choice = dialog.target_choice.currentData()
            dialog.assume_supply.setChecked(True)
            factors = dialog.current_factors(choice)
            reports.append((factors.attack, factors.modifiers, factors.details))
            if choice.combined_factors:
                dialog.review_fortification.click()
                factors = dialog.current_factors(choice)
                reports.append((factors.attack, factors.modifiers, factors.details))
            return 0

        attack = pending_ground_attacks(view.turn_state)[0]
        edge = view.ground_attacker_edges(attack)[attacker]
        view.map_definitions[target]["hexsides"][str(edge)]["fortification"] = "Absent"
        with (patch.object(GroundCombatOddsDialog, "exec", inspect),
              patch.object(view, "evaluate_hex_weather", return_value=weather)):
            panel.combat_odds_button.click()
            self.assertEqual(len(reports), 1)
            self.assertEqual(reports[0][0], Fraction(25, 2))
            self.assertIn(("Fortified Network", -2), reports[0][1])
            self.assertTrue(any("quarter ASE" in line for line in reports[0][2]))
            view.map_definitions[target]["hexsides"][str(edge)]["fortification"] = "Fortifications"
            with (patch("game.turn_panel.QInputDialog.getInt", return_value=(2, True)),
                  patch("game.turn_panel.QInputDialog.getText", return_value=("Reviewed the other two contributing levels.", True))):
                panel.combat_odds_button.click()
            self.assertEqual(len(reports), 3)
            self.assertTrue(any("Level 4 cap" in line for line in reports[1][2]))
            self.assertIn(("Fortified Network", -1), reports[2][1])
            self.assertEqual(reports[2][0], 25)
            self.assertTrue(any("contribution 2" in line for line in reports[2][2]))

    def test_initial_field_maintenance_uses_25_hexes_garrisons_and_pending_rulings(self):
        view = self.view
        enemy_site = view.canonical_hex_key(("Map 5", "HP-A", 10, 44))
        distances = view.hex_distances({enemy_site}, 26)
        near = next(site for site, distance in distances.items() if distance == 25)
        far, garrison, pending = sorted(site for site, distance in distances.items() if distance == 26)[:3]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Germany", unit_size="Regiment")
        catalog["definitions"]["enemy"] = {**base, "nationality": "Soviet Union"}
        catalog["definitions"]["unknown"] = {**base, "review_status": "Needs review"}
        path.write_text(json.dumps(catalog))
        for site in (enemy_site, near, far, garrison, pending):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "allied" if site == enemy_site else "axis"}
            view.map_definitions[site] = {"review_status": "Verified", "terrain": ["Clear"],
                                          "surface": "Land", "weather_zone": "CC"}
        view.selected_hex_key = garrison
        self.place()
        view.selected_hex_key = pending
        view.place_counter({"type_id": "unknown", "name": "Unreviewed garrison", "image_path": str(self.image)})
        view.selected_hex_key = enemy_site
        enemy = view.place_counter({"type_id": "enemy", "name": "Supplied enemy", "image_path": str(self.image)})
        view.turn_state = advance_turn_state(view.turn_state)
        view.review_ground_supply(enemy, "General")
        view.advance_turn_phase()
        for site in (near, far, garrison, pending):
            FieldWorks(view).record_existing(site, 1, "Fixture: reviewed starting field works.")
        statuses = {site: finding["status"] for site, finding in FieldWorks(view).initial_findings().items()}
        self.assertEqual(statuses, {near: "retained", far: "remove", garrison: "retained", pending: "pending"})
        with self.assertRaisesRegex(ValueError, "Field Fortification Maintenance"):
            view.advance_turn_phase()
        panel = TurnPanel(view, self.window)
        self.addCleanup(panel.close)
        chosen = []
        def review(dialog):
            for index in range(dialog.findings.count()):
                item = dialog.findings.item(index)
                if tuple(item.data(Qt.ItemDataRole.UserRole)[0]) == pending:
                    dialog.findings.setCurrentRow(index)
                    dialog.note.setText("Fixture: scenario review confirms one SP in the garrison.")
                    dialog.retain.click()
                    chosen.append(index)
                    break
            return dialog.result()
        with patch.object(FieldFortificationDialog, "exec", review):
            panel.field_maintenance.click()
        self.assertEqual(len(chosen), 1)
        self.assertEqual(FieldWorks(view).initial_findings()[far]["status"], "remove")
        view.advance_turn_phase()
        self.assertEqual([view.field_fortification_level(x) for x in (near, far, garrison, pending)], [1, 0, 1, 1])
        saved = self.root / "field-works-decay.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.field_fortification_level(far), 1)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.field_fortification_level(far), 0)

    def test_continental_hq_trace_and_stockpile_transactions_survive_save(self):
        view = self.view
        catalog_path = self.write_definition()
        catalog = json.loads(catalog_path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Germany", unit_size="Division", faces={"front": {"status": "Full strength"}})
        locations = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in range(39, 43)]
        national_source, terminal, army, corps = locations
        edge = {"waterway": "None", "escarpment": "Absent", "high_mountain": "Absent"}
        for key in locations:
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": "axis"}
            view.map_definitions[key].update(
                surface="Land", transport_review_status="Verified",
                hexsides={str(i): edge for i in range(6)},
            )
        view.map_definitions[terminal].update(
            review_status="Verified", settlement={"type": "Major City"}, port={"type": "Large Port"},
        )
        rail = {"source_key": national_source, "target_key": terminal, "type": "Tarmac Road"}
        view.transport_segments["terminal route"] = rail
        ids = {}
        for role, key in (("Supply Terminal", terminal), ("Army HQ", army),
                          ("Corps HQ", corps), ("Infantry", corps), ("Armour", army)):
            catalog["definitions"][role] = {**base, "unit_type": role}
            view.selected_hex_key = key
            ids[role] = view.place_counter({"type_id": role, "name": role, "image_path": str(self.image)})
        terminal_face = {"printed_rating": "ST"}
        catalog["definitions"]["Supply Terminal"]["ground"] = {"front": terminal_face}
        catalog_path.write_text(json.dumps(catalog))
        view.turn_state = advance_turn_state(view.turn_state)
        view.turn_state["weather_state"] = advance_weather_state(view.turn_state["weather_state"], 6, faces=[5, 1])
        nation = "germany"
        st = view.verify_continental_terminal(nation, terminal, national_source)
        self.assertFalse(st.operational)
        self.assertIn("faces show ST", st.report)
        terminal_face["printed_rating"] = "OP"
        catalog_path.write_text(json.dumps(catalog))
        self.assertFalse(view.verify_continental_terminal(nation, terminal, national_source).operational)
        rail["type"] = "High Capacity Railway"
        view.map_definitions[national_source]["transport_review_status"] = "In progress"
        draft = view.verify_continental_terminal(nation, terminal, national_source)
        self.assertFalse(draft.operational)
        self.assertIn("unresolved transport", draft.report)
        view.map_definitions[national_source]["transport_review_status"] = "Verified"
        valid = view.verify_continental_terminal(nation, terminal, national_source)
        self.assertEqual(valid.rail_path, (national_source, terminal))
        self.assertIn("Large or Great Port", valid.report)
        view.map_definitions[terminal]["port"] = {"type": "None"}
        existing = view.verify_continental_terminal(nation, terminal, national_source)
        self.assertTrue(existing.operational)
        self.assertIn("eligibility remains unconfirmed", existing.report)
        terminal_id, army_trace, corps_traces = view.trace_continental_hq(
            nation, terminal, ids["Army HQ"], national_source=national_source,
        )
        self.assertEqual(terminal_id, ids["Supply Terminal"])
        self.assertTrue(army_trace.found)
        self.assertTrue(corps_traces[ids["Corps HQ"]].found)
        view.selected_hex_key = terminal
        view.select_unit(None)
        dialog = LogisticsDialog(view)
        dialog.nation.setCurrentIndex(dialog.nation.findData(nation))
        self.assertTrue(dialog.form.isRowVisible(dialog.lp))
        self.assertFalse(dialog.form.isRowVisible(dialog.national_source))
        dialog.lp.setText("1")
        dialog.record.click()
        self.assertIn("Recorded 1 LP", dialog.report.toPlainText())
        dialog.operation.setCurrentIndex(dialog.operation.findData("army_lp"))
        self.assertTrue(dialog.form.isRowVisible(dialog.national_source))
        self.assertTrue(dialog.form.isRowVisible(dialog.target))
        self.assertFalse(dialog.form.isRowVisible(dialog.lp))
        dialog.national_source.setCurrentIndex(dialog.national_source.findData(national_source))
        dialog.verify_terminal.click()
        self.assertIn("rail-only LOC verified", dialog.report.toPlainText())
        dialog.close()
        view.record_supply_logistics(nation, terminal, "convert", lp_thirds=1)
        view.record_supply_logistics(nation, terminal, "gsp_general", unit_id=ids["Armour"])
        self.assertEqual(view.ground_supply_status(view.units[ids["Armour"]]), "General")
        self.assertEqual(view.supply_stock(nation, terminal), (2, 3))
        with self.assertRaisesRegex(ValueError, "adjacent"):
            view.record_supply_logistics(nation, terminal, "gsp_general", unit_id=ids["Infantry"])
        with self.assertRaisesRegex(ValueError, "Confirm"):
            view.record_supply_logistics(nation, terminal, "army_lp", unit_id=ids["Army HQ"])
        with self.assertRaisesRegex(ValueError, "Select the nation's confirmed"):
            view.record_supply_logistics(nation, terminal, "army_lp", unit_id=ids["Army HQ"], terminal_confirmed=True)
        view.record_supply_logistics(nation, terminal, "army_lp", unit_id=ids["Army HQ"],
                                     terminal_confirmed=True, national_source=national_source)
        with self.assertRaisesRegex(ValueError, "already"):
            view.record_supply_logistics(nation, terminal, "army_lp", unit_id=ids["Army HQ"],
                                         terminal_confirmed=True, national_source=national_source)
        infantry = ids["Infantry"]
        view.review_ground_supply(infantry, "General")
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        view.record_supply_logistics(
            nation, terminal, "hq_offensive", unit_id=infantry, terminal_confirmed=True,
            army_id=ids["Army HQ"], corps_id=ids["Corps HQ"], national_source=national_source,
        )
        self.assertEqual(view.ground_supply_status(view.units[infantry]), "Offensive")
        self.assertEqual(view.supply_stock(nation, terminal), (1, 3))
        path = self.root / "stockpiles.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertEqual(view.supply_stock(nation, terminal), (1, 3))
        self.assertIn(list(national_source), [event["payload"].get("national_source")
                      for event in view.action_history["entries"] if event["kind"] == "supply_logistics"])
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.ground_supply_status(view.units[infantry]), "General")
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.ground_supply_status(view.units[infantry]), "Offensive")

    def test_initial_supply_review_traces_both_sides_and_records_only_on_confirmation(self):
        from game.history_panel import HistoryPanel

        view = self.view
        view.turn_state = advance_turn_state(view.turn_state)
        view.turn_state["weather_state"] = advance_weather_state(view.turn_state["weather_state"], 6, faces=[5, 1])
        self.assertEqual(current_substep(view.turn_state)["substep_id"], "initial_supply_and_events")
        catalog = self.write_definition()
        catalog_data = json.loads(catalog.read_text())
        axis_def = catalog_data["definitions"]["same-type"]
        axis_def["nationality"] = "Germany"
        axis_def["unit_size"] = "Division"
        catalog_data["definitions"]["allied"] = {**axis_def, "nationality": "Soviet Union"}
        catalog.write_text(json.dumps(catalog_data))
        axis_keys = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in range(40, 44)]
        allied_key = view.canonical_hex_key(("Map 5", "HP-A", 10, 45))
        edge = {"waterway": "None", "escarpment": "Absent", "high_mountain": "Absent"}
        for key in axis_keys + [allied_key]:
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": "axis" if key in axis_keys else "allied"}
            view.map_definitions[key] = {
                "surface": "Land", "review_status": "None", "terrain_review_status": "Verified",
                "details_review_status": "Verified",
                "transport_review_status": "Verified", "weather_zone": "CC",
                "terrain": ["Mountain"], "hexsides": {str(i): edge for i in range(6)},
            }
        view.selected_hex_key = axis_keys[-1]
        axis = self.place()
        view.selected_hex_key = allied_key
        allied = view.place_counter({"type_id": "allied", "name": "Allied counter", "image_path": str(self.image)})
        view.select_unit(axis)
        result = view.trace_counter_supply(axis, axis_keys[0])
        self.assertFalse(result.found)
        self.assertIn("Supply status remains unresolved", result.report)
        self.assertIn("Edges with no saved link", result.report)
        self.assertIsNone(view.ground_supply_status(view.units[axis]))
        for key in axis_keys:
            view.map_definitions[key].update(terrain=["Hills"], transport_review_status="In progress")
        los_only = view.trace_counter_supply(axis, axis_keys[0], national_source=True)
        self.assertFalse(los_only.found)
        self.assertIn("Direct overland LOS found", los_only.report)
        self.assertIn("before recording Overextended", los_only.report)
        for key in axis_keys:
            view.map_definitions[key].update(terrain=["Mountain"], transport_review_status="Verified")
        view.map_definitions[axis_keys[0]]["hexsides"] = {}
        no_crossing = view.trace_counter_supply(axis, axis_keys[0])
        self.assertFalse(no_crossing.found)
        self.assertIn("Edges with unverified crossing details", no_crossing.report)
        view.map_definitions[axis_keys[0]]["hexsides"] = {str(i): edge for i in range(6)}
        view.transport_segments["test"] = {
            "source_key": axis_keys[0], "target_key": axis_keys[1], "type": "High Capacity Railway",
        }
        view.map_definitions[axis_keys[1]]["transport_review_status"] = "In progress"
        draft = view.trace_counter_supply(axis, axis_keys[0], national_source=True)
        self.assertFalse(draft.found)
        self.assertIn("LOC transport review is incomplete", draft.report)
        view.map_definitions[axis_keys[1]]["transport_review_status"] = "Verified"
        panel = TurnPanel(view, self.window)
        cursor = view.action_history["cursor"]

        def check_dialog(dialog):
            self.assertEqual(dialog.units.count(), 2)
            self.assertFalse(dialog.trace.isEnabled())
            dialog.source.setCurrentIndex(dialog.source.findData(axis_keys[0]))
            target = axis_keys[-1]
            view.hexes[target]["owner_side"] = "allied"
            dialog.trace.click()
            self.assertTrue(dialog.report.toPlainText().startswith("Blocked"))
            self.assertFalse(dialog.record.isEnabled())
            self.assertEqual(view.action_history["cursor"], cursor)
            view.hexes[target].pop("owner_side")
            dialog.trace.click()
            self.assertTrue(dialog.report.toPlainText().startswith("Pending"))
            self.assertIn("Hex ownership is unknown", dialog.report.toPlainText())
            self.assertFalse(dialog.record.isEnabled())
            view.hexes[target]["owner_side"] = "axis"
            view.map_definitions[target]["terrain_review_status"] = "In progress"
            dialog.trace.click()
            self.assertIn("terrain is unverified", dialog.report.toPlainText())
            self.assertFalse(dialog.record.isEnabled())
            view.map_definitions[target]["terrain_review_status"] = "Verified"
            neighbor = {**view.units[allied], "hex_key": axis_keys[1]}
            with patch.dict(view.units, {allied: neighbor}):
                dialog.trace.click()
                self.assertIn("Enemy influence is unknown", dialog.report.toPlainText())
                self.assertIn("Allied counter: supply is unrecorded", dialog.report.toPlainText())
                neighbor["ground_supply"] = {"status": "General", "player_turn": view.movement_window()[:2]}
                dialog.trace.click()
                self.assertIn("Full enemy ZOI", dialog.report.toPlainText())
                self.assertFalse(dialog.record.isEnabled())
            dialog.trace.click()
            self.assertIn("unknown", dialog.report.toPlainText().lower())
            self.assertIsNone(dialog.status.currentData())
            dialog.source_kind.setCurrentIndex(1)
            view.map_definitions[axis_keys[1]]["transport_review_status"] = "In progress"
            dialog.trace.click()
            self.assertIn("LOC transport review is incomplete", dialog.report.toPlainText())
            self.assertFalse(dialog.record.isEnabled())
            view.map_definitions[axis_keys[1]]["transport_review_status"] = "Verified"
            dialog.trace.click()
            self.assertIn("Direct Continental MSR costs 6 of 6", dialog.report.toPlainText())
            self.assertIn("off-road steps", dialog.report.toPlainText())
            self.assertEqual(dialog.status.currentData(), "General")
            self.assertFalse(dialog.record.isEnabled())
            self.assertIsNone(view.ground_supply_status(view.units[axis]))
            dialog.source_kind.setCurrentIndex(0)
            self.assertIsNone(dialog.status.currentData())
            dialog.source_kind.setCurrentIndex(1)
            dialog.trace.click()
            route = dialog.report.toPlainText()
            self.assertIn("National source:", route)
            self.assertIn("low rail 0/20, road 0/10, combined 0/40", route)
            dialog.route_confirmed.setChecked(True)
            dialog.record.click()
            self.assertEqual(view.ground_supply_status(view.units[axis]), "General")
            self.assertEqual(view.units[axis]["ground_supply"]["continental_trace"], route)
            dialog.units.setCurrentItem(dialog.rows[allied])
            self.assertGreaterEqual(dialog.source.findData(allied_key), 0)
            self.assertEqual(dialog.source.findData(axis_keys[0]), -1)
            self.assertIsNone(view.ground_supply_status(view.units[allied]))
            dialog.units.setCurrentItem(dialog.rows[axis])
            self.assertIn("Confirmed route for this Player Turn", dialog.report.toPlainText())
            self.assertEqual(dialog.source.currentData(), axis_keys[0])
            self.assertTrue(dialog.source_kind.currentData())
            self.assertEqual(view.action_history["cursor"], cursor + 1)
            return 0

        with patch.object(SupplyReviewDialog, "exec", check_dialog):
            self.assertTrue(panel.supply_review_button.isEnabled())
            panel.supply_review_button.click()
        view.select_unit(None)
        path = self.root / "supply-review.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertEqual(view.ground_supply_status(view.units[axis]), "General")
        confirmed = view.units[axis]["ground_supply"]["continental_trace"]
        history = HistoryPanel(view, self.window)
        self.assertIn(confirmed, history.details.toPlainText())
        self.assertTrue(history.undo_button.isEnabled())
        history.undo_button.click()
        self.assertIsNone(view.ground_supply_status(view.units[axis]))
        self.assertNotIn("ground_supply", view.units[axis])
        self.assertTrue(history.redo_button.isEnabled())
        history.redo_button.click()
        self.assertEqual(view.ground_supply_status(view.units[axis]), "General")
        self.assertEqual(view.units[axis]["ground_supply"]["continental_trace"], confirmed)
        history.close()

    def test_range_routes_around_prohibited_terrain_and_hides_for_mapping(self):
        self.prepare_movement_phase()
        self.write_definition()
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        self.view.selected_hex_key = self.key
        self.view.hexes[self.key] = {"units": [], "game_reference": "detour start"}
        uid = self.place()
        blocked = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 41))
        goal = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 42))
        self.view.map_definitions[blocked] = {
            "review_status": "Verified", "terrain": ["Lake/Sea"], "weather_zone": "CC"}
        self.view.turn_state["weather_state"] = advance_weather_state(
            self.view.turn_state["weather_state"], 6, faces=[5, 1])
        self.view.refresh_movement_range()
        self.assertNotIn(blocked, self.view.movement_routes)
        self.assertIn(goal, self.view.movement_routes)
        self.assertNotIn(blocked, self.view.movement_routes[goal]["path"])
        self.assertTrue(self.view.begin_counter_move())
        self.assertTrue(self.view.move_counter_to(goal))
        self.assertNotIn(blocked, self.view.move_path)
        self.assertEqual(self.view.units[uid]["hex_key"], goal)
        self.view.set_edge_pick_mode(True)
        self.assertEqual(self.view.units[uid]["hex_key"], self.key)
        self.assertFalse(self.view.movement_range_items)
        self.view.set_edge_pick_mode(False)
        self.assertTrue(self.view.movement_range_items)

    def test_range_paints_each_reachable_hex_with_distinct_borders(self):
        self.prepare_movement_phase()
        self.write_definition()
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        self.view.selected_hex_key = self.key
        self.view.hexes[self.key] = {"units": [], "game_reference": "overlay origin"}
        self.place()
        for key in self.view.movement_routes:
            if key == self.key:
                continue
            with self.subTest(hex=key):
                grid, x, y = self.view.hex_key_geometry(key)
                a, b = hex_vertices(grid, x, y)[:2]
                gap = QPointF(x + ((a[0] + b[0]) / 2 - x) * .97,
                             y + ((a[1] + b[1]) / 2 - y) * .97)
                self.assertTrue(any(item.path().contains(QPointF(x, y))
                                    for item in self.view.movement_range_items))
                self.assertFalse(any(item.path().contains(gap)
                                     for item in self.view.movement_range_items))
        for item in self.view.movement_range_items:
            self.assertTrue(item.pen().isCosmetic())
            self.assertNotEqual(item.pen().style(), Qt.PenStyle.NoPen)
            self.assertEqual(item.acceptedMouseButtons(), Qt.MouseButton.NoButton)
        # Verify actual painting on an outer-ring hex, away from the counter.
        goal = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 46))
        grid, x, y = self.view.hex_key_geometry(goal)
        image = QImage(200, 200, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.white)
        painter = QPainter(image)
        self.view.map_scene.render(painter, QRectF(0, 0, 200, 200), QRectF(x - 100, y - 100, 200, 200))
        painter.end()
        self.assertNotEqual(image.pixelColor(100, 100).name(), "#ffffff")
        a, b = hex_vertices(grid, x, y)[:2]
        gap_x = round(100 + ((a[0] + b[0]) / 2 - x) * .97)
        gap_y = round(100 + ((a[1] + b[1]) / 2 - y) * .97)
        self.assertEqual(image.pixelColor(gap_x, gap_y).name(), "#ffffff")
        self.assertIn(f"{len(self.view.movement_routes) - 1} reachable hexes", self.inspector.move_reason.text())

    def test_hover_previews_route_without_spending_and_clears_after_move(self):
        view = self.view
        self.prepare_movement_phase()
        self.write_definition()
        self.key = view.selected_hex_key = view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        view.hexes[self.key] = view.movement_hex_record(self.key)
        uid = self.place()
        goal = view.canonical_hex_key(("Map 5", "HP-A", 10, 42))
        _, x, y = view.hex_key_geometry(goal)
        self.assertTrue(view.begin_counter_move())
        cursor = view.action_history["cursor"]
        with patch.object(view, "calculate_movement_routes", side_effect=AssertionError("Hover must use the cached range")):
            view.setSceneRect(x - 300, y - 300, 600, 600)
            view.centerOn(x, y)
            pixel = view.mapFromScene(x, y)
            event = QMouseEvent(QEvent.Type.MouseMove, QPointF(pixel), QPointF(view.viewport().mapToGlobal(pixel)),
                                Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(view.viewport(), event)
            preview = view.move_preview_item
            self.assertIsNotNone(preview)
            self.assertIn("2 MP", view.move_hint.text())
            self.assertEqual(preview.pen().style(), Qt.PenStyle.DashLine)
            view.preview_move_at(QPointF(x + 1, y + 1))
            self.assertIs(view.move_preview_item, preview)
        self.assertEqual(view.units[uid]["hex_key"], self.key)
        self.assertEqual(view.move_spent_mps, 0)
        self.assertEqual(view.action_history["cursor"], cursor)
        self.assertTrue(view.move_counter_to(goal))
        self.assertIsNone(preview.scene())
        self.assertIsNone(view.move_preview_item)
        self.assertEqual(view.highlighted_hex_key, goal)
        self.assertEqual(view.move_path_items[0].pen().style(), Qt.PenStyle.SolidLine)
        view.cancel_counter_move()
        self.assertEqual(view.highlighted_hex_key, self.key)
        self.assertEqual(view.move_path_items, [])

    def test_live_range_report_distinguishes_budget_from_expensive_first_steps(self):
        self.prepare_movement_phase()
        self.write_definition()
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 10, 40))
        self.view.selected_hex_key = self.key
        self.view.hexes[self.key] = {"units": [], "game_reference": "range diagnosis"}
        self.place()
        units = copy.deepcopy(self.view.units)
        history = copy.deepcopy(self.view.action_history)
        before = self.view.movement_range_report()
        self.assertIn("Allowance: 6 MP", before)
        self.assertIn("longest affordable route: 6 steps", before)
        with patch.object(self.view, "movement_edge_cost", return_value=(Fraction(4), False, "")):
            report = self.view.movement_range_report()
            self.assertIn("Allowance: 6 MP", report)
            self.assertIn("longest affordable route: 1 steps", report)
            self.assertIn("4 MP; terrain=", report)
            previous_clipboard = self.app.clipboard().text()
            try:
                self.inspector.copy_movement_details.click()
                self.assertEqual(self.app.clipboard().text(), report)
            finally:
                self.app.clipboard().setText(previous_clipboard)
        self.assertEqual(self.view.units, units)
        self.assertEqual(self.view.action_history, history)

    def test_nord_cavalry_red_neighbors_and_click_reasons_including_draft_hex(self):
        self.prepare_movement_phase()
        path = self.write_definition()
        data = json.loads(path.read_text(encoding="utf-8"))
        definition = data["definitions"]["same-type"]
        definition.update(unit_type="Cavalry", nationality="Germany")
        definition["ground"]["front"]["movement"] = "9"
        path.write_text(json.dumps(data), encoding="utf-8")
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 2, 48))
        self.view.selected_hex_key = self.key
        self.view.hexes[self.key] = {"units": [], "game_reference": "HP-A:1015"}
        neighbors = list(self.view.movement_neighbors(self.key, {}))
        self.assertEqual(len(neighbors), 6)
        draft = self.view.canonical_hex_key(("Map 5", "HP-A", 2, 47))
        # The reported case: five reviewed SA18 neighbors and one draft.
        for key, _ in neighbors:
            self.view.map_definitions[key] = {
                "review_status": "In progress" if key == draft else "Verified",
                "terrain": ["Mountain", "Steppe", "Lakes"] if key == draft else ["Mountain"],
                "weather_zone": "SA18"}
        self.view.turn_state["weather_state"] = advance_weather_state(
            self.view.turn_state["weather_state"], 6, faces=[5, 1])
        uid = self.place()
        self.assertEqual(set(self.view.movement_routes), {self.key})
        self.assertEqual(set(self.view.movement_blocked_reasons), {key for key, _ in neighbors})
        red_items = [item for item in self.view.movement_range_items if item.data(1) == "blocked"]
        self.assertTrue(red_items)
        for key, _ in neighbors:
            _, x, y = self.view.hex_key_geometry(key)
            self.assertTrue(any(item.path().contains(QPointF(x, y)) for item in red_items))
        self.assertGreater(red_items[0].brush().color().red(), red_items[0].brush().color().green())
        before = copy.deepcopy(self.view.units)
        history = copy.deepcopy(self.view.action_history)
        _, x, y = self.view.hex_key_geometry(draft)
        event = SimpleNamespace(position=lambda: QPointF(0, 0))
        with patch.object(self.view, "mapToScene", return_value=QPointF(x, y)):
            self.view.select_hex(event)  # Preview clicks also explain red hexes.
        self.assertEqual(self.view.selected_unit_id, uid)
        self.assertIn("Horse cavalry", self.inspector.move_reason.text())
        self.assertTrue(self.view.begin_counter_move())
        self.assertFalse(self.view.move_counter_to(draft))
        self.assertIn("Horse cavalry", self.inspector.move_reason.text())
        self.assertEqual(self.view.units, before)
        self.assertEqual(self.view.action_history, history)
        self.assertEqual(self.view.move_spent_mps, 0)
        self.view.cancel_counter_move()
        # A permissible climate neighbor is green; red isn't drawn over it.
        self.view.map_definitions = {**self.view.map_definitions, draft: {
            "review_status": "Verified", "terrain": ["Clear"], "weather_zone": "CC10"}}
        self.view.refresh_movement_range()
        self.assertIn(draft, self.view.movement_routes)
        self.assertNotIn(draft, self.view.movement_blocked_reasons)
        _, x, y = self.view.hex_key_geometry(draft)
        green_items = [item for item in self.view.movement_range_items
                       if item.data(1) in ("reachable", "estimated") and item.path().contains(QPointF(x, y))]
        self.assertTrue(green_items)
        self.assertGreater(green_items[0].brush().color().green(), green_items[0].brush().color().red())
        self.view.select_unit(None)
        self.assertFalse(self.view.movement_blocked_reasons)

    def test_342_infantry_yellow_unknown_does_not_create_a_cheap_six_hex_route(self):
        self.prepare_movement_phase()
        self.write_definition()
        self.key = self.view.canonical_hex_key(("Map 5", "HP-A", 1, 48))
        self.view.selected_hex_key = self.key
        self.view.hexes[self.key] = {"units": [], "game_reference": "HP-A:1116"}
        self.view.map_definitions[self.key] = {
            "review_status": "Verified", "terrain": ["Mountain"], "weather_zone": "SA18",
            "hexsides": {"2": {"high_mountain": "Present"}}}
        neighbors = list(self.view.movement_neighbors(self.key, {}))
        yellow = ("Map 5", "HP-A", 0, 49)
        red = ("Map 5", "HP-A", 2, 49)
        for key, _ in neighbors:
            self.view.map_definitions[key] = {
                "review_status": "In progress" if key == yellow else "Verified",
                "terrain": ["Mountain", "Lakes"] if key in (yellow, ("Map 5", "HP-A", 1, 47)) else ["Mountain"],
                "weather_zone": "SA18"}
        self.view.turn_state["weather_state"] = advance_weather_state(
            self.view.turn_state["weather_state"], 6, faces=[5, 0])
        uid = self.place()
        self.assertEqual(len(self.view.movement_routes) - 1, 4)
        self.assertEqual(set(self.view.movement_unknown_reasons), {yellow})
        self.assertEqual(set(self.view.movement_blocked_reasons), {red})
        self.assertNotIn(yellow, self.view.movement_routes)
        for key, route in self.view.movement_routes.items():
            if key != self.key:
                self.assertEqual(len(route["path"]), 2)
                self.assertTrue(route["minimum_move"])
                self.assertEqual(route["cost"], 6)
                self.assertGreater(route["terrain_cost"], 6)
        yellow_items = [item for item in self.view.movement_range_items if item.data(1) == "unknown"]
        _, x, y = self.view.hex_key_geometry(yellow)
        self.assertTrue(any(item.path().contains(QPointF(x, y)) for item in yellow_items))
        self.assertGreater(yellow_items[0].brush().color().red(), yellow_items[0].brush().color().blue())
        before = copy.deepcopy(self.view.units)
        history = copy.deepcopy(self.view.action_history)
        event = SimpleNamespace(position=lambda: QPointF(0, 0))
        with patch.object(self.view, "mapToScene", return_value=QPointF(x, y)):
            self.view.select_hex(event)
        self.assertEqual(self.view.selected_unit_id, uid)
        self.assertIn("not yet Verified", self.inspector.move_reason.text())
        self.assertTrue(self.view.begin_counter_move())
        self.assertFalse(self.view.move_counter_to(yellow))
        self.assertEqual(self.view.units, before)
        self.assertEqual(self.view.action_history, history)
        green = next(key for key in self.view.movement_routes if key != self.key)
        self.assertTrue(self.view.move_counter_to(green))
        self.assertEqual(self.view.move_spent_mps, 6)  # All MPs, never an 8/12-MP debt.
        self.assertIn("One-hex minimum move", self.inspector.move_reason.text())
        self.assertEqual(set(self.view.movement_routes), {green})

    def test_absent_terrain_and_unrolled_weather_are_yellow_not_red_or_green(self):
        self.prepare_movement_phase()
        self.write_definition()
        absent = self.destination()
        self.view.map_definitions.pop(absent)
        self.place()
        self.assertIn(absent, self.view.movement_unknown_reasons)
        self.assertNotIn(absent, self.view.movement_routes)
        self.assertNotIn(absent, self.view.movement_blocked_reasons)
        self.view.map_definitions = {**self.view.map_definitions, absent: {
            "review_status": "Verified", "terrain": ["Clear"], "weather_zone": ""}}
        self.view.refresh_movement_range()
        self.assertIn("Climate Zone is unknown", self.view.movement_unknown_reasons[absent])

    def test_history_undo_redo_entire_sequence(self):
        from game.history_panel import HistoryPanel
        self.prepare_movement_phase()
        panel = HistoryPanel(self.view)
        try:
            self.write_definition()
            first, second = self.place(), self.place()
            initial = copy.deepcopy(self.view.units)
            self.view.select_unit(first)
            self.assertTrue(self.view.flip_selected_counter())
            destination = self.destination()
            self.assertTrue(self.view.begin_counter_move())
            self.assertTrue(self.view.finish_counter_move(destination))
            final = copy.deepcopy(self.view.units)
            self.assertEqual([e["kind"] for e in self.view.action_history["entries"]],
                             ["place", "place", "flip", "move"])
            self.assertEqual(panel.results.count(), 4)
            self.assertTrue(self.view.undo_counter_action())
            self.assertEqual(stack_ids(self.view.units, self.key), [first, second])
            self.assertEqual(self.view.units[first]["active_face"], "back")
            self.assertTrue(self.view.undo_counter_action())
            self.assertEqual(self.view.units, initial)
            self.assertTrue(self.view.undo_counter_action())
            self.assertNotIn(second, self.view.unit_items)
            self.assertTrue(self.view.undo_counter_action())
            self.assertEqual(self.view.units, {})
            self.assertFalse(panel.undo_button.isEnabled())
            self.assertTrue(panel.redo_button.isEnabled())
            self.assertFalse(self.view.undo_counter_action())
            for _ in range(4):
                self.assertTrue(self.view.redo_counter_action())
            self.assertEqual(self.view.units, final)
            self.assertEqual(set(self.view.unit_items), set(final))
            self.assertFalse(self.view.redo_counter_action())
            self.assertEqual(panel.results.count(), 4)
        finally:
            panel.close()

    def test_history_persistence_with_redo_and_branch(self):
        self.write_definition("Blank color")
        uid = self.place()
        self.view.flip_selected_counter()
        flipped = copy.deepcopy(self.view.units)
        self.view.undo_counter_action()
        path = self.root / "history.json"
        self.view.save_campaign(path)
        saved = json.loads(path.read_text(encoding="utf-8"))["action_history"]
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.action_history["cursor"], 1)
        self.assertTrue(self.view.redo_counter_action())
        self.assertEqual(self.view.units, flipped)
        self.view.undo_counter_action()
        self.place()
        self.assertFalse(self.view.can_redo_counter_action())
        self.assertEqual(len(self.view.action_history["entries"]), 2)
        self.assertEqual(self.view.action_history["entries"][-1]["kind"], "place")
        self.assertNotEqual(self.view.action_history["entries"][-1]["action_id"], saved["entries"][-1]["action_id"])
        self.assertIn(uid, self.view.units)

    def test_history_excludes_cancel_and_selection_and_guards_modes(self):
        self.prepare_movement_phase()
        uid = self.place()
        self.place()  # Keep the selected counter beneath another counter.
        self.view.select_unit(uid)
        original = copy.deepcopy(self.view.action_history)
        self.view.select_unit(None)
        self.view.select_unit(uid)
        self.assertTrue(self.view.begin_counter_move())
        self.assertFalse(self.view.undo_counter_action())
        self.view.cancel_counter_move()
        self.assertTrue(self.view.begin_counter_move())
        before = copy.deepcopy(self.view.units)
        self.assertTrue(self.view.finish_counter_move(self.key))
        self.assertEqual(self.view.units, before)
        self.assertEqual(self.view.action_history, original)
        self.view.set_edge_pick_mode(True)
        self.assertFalse(self.view.undo_counter_action())
        self.view.set_edge_pick_mode(False)
        self.assertTrue(self.view.undo_counter_action())

    def test_invalid_history_rejected_before_replacing_campaign(self):
        self.place()
        path = self.root / "invalid-history.json"
        self.view.save_campaign(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        before = copy.deepcopy(self.view.units)
        for mutate in (
            lambda h: h.update(cursor=999),
            lambda h: h["entries"][0].update(kind="unknown"),
            lambda h: h["entries"][0]["after"].update(name="inconsistent"),
            lambda h: h["entries"].append(copy.deepcopy(h["entries"][0])),
        ):
            bad = copy.deepcopy(data)
            mutate(bad["action_history"])
            path.write_text(json.dumps(bad), encoding="utf-8")
            with patch.object(self.view, "load_campaign") as loader:
                with self.assertRaises(ValueError):
                    self.view.load_campaign_save(path, self.root)
                loader.assert_not_called()
            self.assertEqual(self.view.units, before)

    def test_failed_redo_leaves_state_and_cursor_unchanged(self):
        self.place()
        self.view.undo_counter_action()
        before = copy.deepcopy(self.view.action_history)
        self.image.unlink()
        self.assertFalse(self.view.redo_counter_action())
        self.assertEqual(self.view.units, {})
        self.assertEqual(self.view.action_history, before)

    def test_legacy_counter_save_starts_new_history(self):
        uid = self.place()
        path = self.root / "legacy-counters.json"
        self.view.save_campaign(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        data.pop("action_history")
        path.write_text(json.dumps(data), encoding="utf-8")
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertFalse(self.view.can_undo_counter_action())
        destination = self.destination()
        self.view.begin_counter_move()
        self.view.finish_counter_move(destination)
        self.view.undo_counter_action()
        self.assertEqual(self.view.units[uid]["hex_key"], self.key)
        self.assertFalse(self.view.can_undo_counter_action())
        self.assertIn(uid, self.view.units)

    def test_dice_attack_events_persist_and_redo_without_reroll(self):
        from rules import attack_result_record
        from game.history_panel import HistoryPanel
        uid = self.place()
        before = copy.deepcopy(self.view.units)
        roll = self.view.record_dice_roll("percentile", manual_faces=[0, 0], purpose="test")
        self.assertEqual(roll["value"], 100)
        result = attack_result_record(attacker_ids=[uid], defender_ids=["defender-instance"],
                                      target_hex=list(self.key), result="DR", rolls=[roll], notes="Manual example")
        self.view.record_attack_result(result)
        self.assertEqual(self.view.units, before)
        panel = HistoryPanel(self.view)
        self.assertEqual(panel.results.count(), 3)
        panel.results.setCurrentRow(2)
        self.assertIn("Manual example", panel.details.toPlainText())
        panel.close()
        self.view.undo_counter_action()  # attack result
        self.view.undo_counter_action()  # dice record
        path = self.root / "recorded-results.json"
        self.view.save_campaign(path)
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        with patch.object(self.view.dice_service, "roll") as roller:
            self.assertTrue(self.view.redo_counter_action())
            self.assertTrue(self.view.redo_counter_action())
            roller.assert_not_called()
        self.assertEqual(self.view.action_history["entries"][1]["payload"], roll)
        self.assertEqual(self.view.action_history["entries"][2]["payload"], result)
        self.assertEqual(self.view.units, before)
        # Counter replay still works with result-only entries interleaved.
        for _ in range(3):
            self.assertTrue(self.view.undo_counter_action())
        self.assertEqual(self.view.units, {})
        for _ in range(3):
            self.assertTrue(self.view.redo_counter_action())
        self.assertEqual(self.view.units, before)

    def test_dice_dialog_manual_and_ai_modes(self):
        from game.dice_dialog import DiceDialog
        dialog = DiceDialog(self.view)
        try:
            self.assertEqual(len(self.view.action_history["entries"]), 0)
            dialog.roll_type.setCurrentIndex(2)
            dialog.method.setCurrentIndex(1)
            dialog.first.setValue(0)
            dialog.second.setValue(0)
            dialog.record_roll()
            self.assertIn("100", dialog.result.text())
            self.assertEqual(self.view.action_history["entries"][-1]["payload"]["method"], "manual")
        finally:
            dialog.close()
        ai = DiceDialog(self.view, controller="ai")
        try:
            self.assertEqual(ai.method.count(), 1)
            self.assertFalse(ai.method.isEnabled())
            ai.record_roll()
            self.assertEqual(self.view.action_history["entries"][-1]["payload"]["controller"], "ai")
            self.assertEqual(self.view.action_history["entries"][-1]["payload"]["method"], "automatic")
        finally:
            ai.close()

    def test_tampered_dice_save_rejected(self):
        self.view.record_dice_roll("1D10", manual_faces=[0])
        path = self.root / "bad-dice.json"
        self.view.save_campaign(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["action_history"]["entries"][0]["payload"]["value"] = 0
        path.write_text(json.dumps(data), encoding="utf-8")
        before = copy.deepcopy(self.view.action_history)
        with patch.object(self.view, "load_campaign") as loader:
            with self.assertRaises(ValueError):
                self.view.load_campaign_save(path, self.root)
            loader.assert_not_called()
        self.assertEqual(self.view.action_history, before)

    def test_player_setup_persistence_and_invalid_load(self):
        from tests.test_sides import team_setup
        from rules.sides import default_setup
        from game.nation_roster import initial_roster
        self.view.player_setup = team_setup(2, 1)
        self.view.player_setup["future"] = {"keep": True}
        path = self.root / "players.json"
        self.view.save_campaign(path)
        expected = copy.deepcopy(self.view.player_setup)
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.player_setup, expected)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["player_setup"]["assignments"]["axis-0"] = "allied-1"
        path.write_text(json.dumps(data), encoding="utf-8")
        with patch.object(self.view, "load_campaign") as loader:
            with self.assertRaises(ValueError):
                self.view.load_campaign_save(path, self.root)
            loader.assert_not_called()
        self.assertEqual(self.view.player_setup, expected)
        data.pop("player_setup")
        path.write_text(json.dumps(data), encoding="utf-8")
        with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
            self.view.load_campaign_save(path, self.root)
        self.assertEqual(self.view.player_setup, default_setup(initial_roster()))

    def test_initiative_review_records_location_evidence_and_replays_roll(self):
        view = self.view
        view.turn_state = default_turn_state(year=1941, month=10, half="I")
        view.map_definitions[self.key].update(
            details_review_status="Verified", settlement={"type": "Major City", "name": "Moscow"},
        )
        panel = TurnPanel(view, self.window)
        self.addCleanup(panel.close)
        self.assertFalse(panel.initiative_button.isEnabled())
        view.roll_turn_weather(manual_faces=[5, 1])
        self.assertTrue(panel.initiative_button.isEnabled())
        cursor = view.action_history["cursor"]
        with self.assertRaisesRegex(ValueError, "missing scope or ownership"):
            view.record_turn_initiative(view.initiative_location_evidence())
        self.assertEqual(view.action_history["cursor"], cursor)
        view.set_selected_hex_owner("axis")

        def confirm_no_roll(dialog):
            self.assertEqual(dialog.findings[0].currentData(), "owned")
            self.assertFalse(dialog.confirm.isEnabled())
            for choice in dialog.findings[1:-1]:
                choice.setCurrentIndex(choice.findData("owned"))
            suez = dialog.findings[-1]
            suez.setCurrentIndex(suez.findData("outside"))
            self.assertEqual(dialog.confirm.text(), "Confirm No Roll")
            dialog.confirm.click()
            return dialog.result()

        with patch.object(InitiativeReviewDialog, "exec", confirm_no_roll):
            panel.initiative_button.click()
        skip = view.action_history["entries"][-1]["payload"]
        self.assertIsNone(skip["roll"])
        self.assertEqual(skip["evidence"][-1]["status"], "outside")
        self.assertTrue(view.undo_counter_action())
        view.set_selected_hex_owner("allied")

        for percentile, first in ((45, "axis"), (46, "allied")):
            def confirm_roll(dialog):
                self.assertEqual(dialog.findings[0].currentData(), "not_owned")
                self.assertEqual(dialog.findings[1].currentData(), "pending")
                dialog.manual_roll.setValue(percentile)
                self.assertTrue(dialog.confirm.isEnabled())
                dialog.confirm.click()
                return dialog.result()

            with patch.object(InitiativeReviewDialog, "exec", confirm_roll):
                panel.initiative_button.click()
            self.assertEqual(view.turn_state["side_order"][0], first)
            self.assertEqual(view.turn_state["initiative_check"]["percentile"], percentile)
            self.assertTrue(view.undo_counter_action())
        path = self.root / "initiative.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        with patch.object(view.dice_service, "roll") as roller:
            self.assertTrue(view.redo_counter_action())
            roller.assert_not_called()
        self.assertEqual(view.turn_state["side_order"][0], "allied")
        history = HistoryPanel(view, self.window)
        self.addCleanup(history.close)
        self.assertIn("Moscow: not owned", history.details.toPlainText())

    def test_turn_panel_advance_undo_redo_and_save_round_trip(self):
        from game.turn_panel import TurnPanel
        panel = TurnPanel(self.view)
        try:
            self.assertTrue(self.view.turn_state["at_game_turn_start"])
            self.assertFalse(self.view.turn_state["weather_determined"])
            self.assertIs(panel.active_primary, panel.roll_weather_button)
            self.assertEqual(panel.phase_title.text(), "Game Turn Start")
            self.assertIn("Special Events", panel.next_label.text())
            # Cannot leave Game Turn Start until Weather is rolled
            with self.assertRaisesRegex(ValueError, "Weather"):
                self.view.advance_turn_phase()

            self.view.roll_turn_weather(manual_faces=[5, 1])
            self.assertTrue(self.view.turn_state["weather_determined"])
            self.assertIn("CC:", panel.weather_summary.text())
            self.assertIs(panel.active_primary, panel.advance_button)
            self.assertTrue(panel.weather_summary.isHidden())
            panel.weather_toggle.click()
            self.assertFalse(panel.weather_summary.isHidden())

            self.view.advance_turn_phase()
            self.assertFalse(self.view.turn_state["at_game_turn_start"])
            self.assertEqual(self.view.turn_state["substep_index"], 0)
            self.assertIs(panel.active_primary, panel.supply_review_button)
            self.assertIn("Both Players", panel.acting_label.text())
            self.assertIn("Administration", panel.next_label.text())
            reminder = panel.reminders_list.item(0)
            reminder.setCheckState(Qt.CheckState.Checked)
            panel.refresh()
            self.assertEqual(panel.reminders_list.item(0).checkState(), Qt.CheckState.Checked)

            self.view.advance_turn_phase()
            self.assertEqual(self.view.turn_state["substep_index"], 1)
            self.assertIs(panel.active_primary, panel.advance_button)
            self.assertEqual(panel.reminders_list.item(0).checkState(), Qt.CheckState.Unchecked)

            # Undo reverses the phase transition
            self.assertTrue(self.view.undo_counter_action())
            self.assertEqual(self.view.turn_state["substep_index"], 0)

            # Undo twice more reverses back before weather roll without rerolling on redo
            self.assertTrue(self.view.undo_counter_action())
            self.assertTrue(self.view.undo_counter_action())
            self.assertFalse(self.view.turn_state["weather_determined"])
            with patch.object(self.view.dice_service, "roll") as roller:
                self.assertTrue(self.view.redo_counter_action())
                self.assertTrue(self.view.redo_counter_action())
                self.assertTrue(self.view.redo_counter_action())
                roller.assert_not_called()
            self.assertTrue(self.view.turn_state["weather_determined"])
            self.assertEqual(self.view.turn_state["substep_index"], 1)

            path = self.root / "turn-save.json"
            self.view.save_campaign(path)
            with patch.object(self.view, "load_campaign", side_effect=self.load_maps):
                self.view.load_campaign_save(path, self.root)
            self.assertEqual(self.view.turn_state["substep_index"], 1)
            self.assertFalse(self.view.turn_state["at_game_turn_start"])
            self.assertTrue(self.view.turn_state["weather_determined"])
            self.assertEqual(self.view.turn_state["weather_state"]["last_roll"]["faces"], [5, 1])
        finally:
            panel.close()

if __name__ == "__main__":
    unittest.main()
