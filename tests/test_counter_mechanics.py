"""Counter mechanics tests use temporary saves/images and no original artwork."""
import copy
from fractions import Fraction
from itertools import pairwise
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
from rules.overrun import opening_shock_usage
from game.ground_movement import MotorBreakdown, StackMovement
from game.water_dialog import WaterTransportDialog
from game.water_transport import WaterRoutes, WaterTransport
from rules.rail_capacity import CAPTURED_SOVIET_RAIL, CapacityLedger
from game.supply_review import CollapseDialog, SupplyReviewDialog
from game.swedish_supply_data import HAPARANDA, TORNIO, TORNIO_RAIL_TYPE
from game.swedish_transit_dialog import SwedishRailConcessionDialog, SwedishTransitDialog
from game.national_rules import (
    axis_rail_garrison_check, current_swedish_concession, current_swedish_dominance, german_transit_remaining,
    leningrad_war_aims, record_axis_rail_boundary, record_german_transit, record_national_operation,
    record_swedish_concession, record_swedish_dominance,
)
from game.national_operations_dialog import NationalOperationsDialog
from game.national_campaign_dialogs import NorwaySSFLossDialog, SovietYardCaptureDialog
from game.norway_ssf import pending_norway_ssfs
from game.soviet_northern_supply import SovietNorthernSupply
from game.soviet_rail import SovietRailOperations
from game.soviet_rail_dialog import SovietRailDialog
from game.soviet_fuel import record_baku_air_review, record_baku_loss
from game.soviet_campaign import capital_affected_sites, factory_review, record_campaign_review, soviet_campaign_state
from game.soviet_politics_dialog import SovietPoliticalOrdersDialog
from game.soviet_recovery import KHARKOV_WEST, MOSCOW_CORE, record_manpower, record_recovery, soviet_recovery_state
from game.soviet_recovery_dialog import SovietRecoveryDialog
from game.soviet_guards import convert_guards, convert_guards_formation
from game.partisan_operations import raid_partisan, recruit_partisan
from game.partisan_allocation import allocate_partisan_losses, pending_partisan_losses
from game.ground_intelligence import contact_ground_nim, search_ground_nim
from game.barbarossa_victory import current_score, objective_rows, record_victory
from rules.barbarossa_victory import victory_level
from rules.ground_intelligence import ground_nim_allowance
from game.stack_reveal import record_stack_reveal, visible_stack_markers
from rules.rail import RailState
from game.soviet_special_operations import occupied_passage, omsbon_support, partisan_zone, special_action
from game.soviet_special_dialog import SovietSpecialDialog
from game.ground_reconnaissance import recce_combat, resolve_recce, surviving_attackers
from rules.ground_reconnaissance import recce_outcome
from rules.soviet_guards import GUARDS_AIR, GUARDS_JANUARY, GUARDS_RIFLE
from rules.naval_combat import maneuver_efficiencies, surface_gunnery_drms
from game.soviet_opening import surrender_opening_pocket
from game.soviet_opening_air import SovietOpeningAir
from game.soviet_factory_reconstruction import SovietFactoryReconstruction
from game.soviet_naval_maintenance import SovietNavalMaintenance
from game.soviet_naval_maintenance_dialog import SovietNavalMaintenanceDialog
from game.stavka_combat import StavkaCombat
from game.soviet_politics import (
    check_combat_withdrawal, issue_order_227, issue_order_270, order_227_status, order_270_status, politics_history,
    record_stavka_withdrawal, stavka_constraint,
)
from game.logistics_dialog import LogisticsDialog
from game.ground_replacements import GroundReplacements
from game.replacements_dialog import (DonateGroundSRPsDialog, GroundReplacementsDialog, RebuildGroundUnitDialog,
                                      ReviewGroundLossDialog)
from game.history_panel import HistoryPanel
from game.territory import TerritoryReview
from game.opening_campaign import OpeningCampaign
from game.territory_dialog import TerritoryDialog
from game.sea_ice import record_sea_ice, sea_ice_conditions
from game.air_readiness import AirReadiness
from game.air_readiness_dialog import AirReadinessDialog
from game.air_transfer import AirTransfer
from game.air_transfer_dialog import AirTransferDialog
from game.air_transport import AirTransport
from game.air_transport_dialog import AirTransportDialog
from game.air_defense import AirDefense
from game.air_supply import AirSupply
from game.close_air_support import CloseAirSupport
from game.air_supply_dialog import AirSupplyDialog
from game.airbases import AirbaseOperations, airbase_access_issue, recorded_airbase
from game.airbase_strike import AirbaseStrike
from game.airborne import Airborne
from game.infrastructure_strike import InfrastructureStrike
from game.naval_gunfire import NavalGunfire, recorded_naval_support
from game.airborne import resolve_airborne_surprise
from game.tactical_surprise import ground_surprise_plan, resolve_ground_surprise
from game.coastal_defence import CoastalDefence
from game.coastal_artillery import CoastalArtillery
from game.coastal_supply import CoastalSupply
from game.rail_work import RailNetwork, RailWork
from rules.rail_marshalling import is_yard_work, yard_hits_remaining, yard_repair_cost
from rules.infrastructure_strike import port_hits, port_capacity
from game.air_replacements import AirReplacements
from game.air_replacements_dialog import AirReplacementsDialog
from game.naval_routes import NavalRoutes
from game.naval_spotting import NavalSpotting
from game.naval_transit import NavalTransit
from game.naval_task_group_dialog import CoastalFireDialog, NavalSpottingDialog, NavalTransitDialog
from game.naval_replenishment import NavalReplenishment
from game.naval_cargo import NavalCargo
from game.convoy_scatter import ConvoyScatter
from game.naval_port_service import NavalPortService
from game.naval_intelligence import NavalIntelligence
from game.naval_port_service_dialog import NavalPortServiceDialog
from game.naval_task_groups import NavalTaskGroups
from rules.opening_setup import on_map_location_id
from rules.air_transport import airlift_cost, airlift_group_cost, extended_airlift_available
from rules.air_defense import air_to_air_result, antiaircraft_result, day_interception_range
from rules.air_replacements import loss_credit
from rules.close_air_support import cas_factors
from rules.armour_engineers import antitank_effect, armour_shock, combat_points, engineer_drm, engineer_points
from rules.artillery_effects import artillery_factors
from rules.convoy_scatter import scatter_losses
from rules.coastal_defence import coastal_fire_result, validate_coastal_torpedo_orders
from rules.logistics import air_supply_available, infantry_air_stock, supply_balances
from rules.national_operations import LENINGRAD_CORE, dkm_operation_interval, withdrawal_outcome
from rules.replacements import CARRIED_REDUCED
from rules.naval_task_groups import TASK_GROUP_WINDOWS, cruising_allowance, naval_segment, search_sailing
from rules.naval_intelligence import nim_result
from rules.naval_ras import capital_ras_navy
from rules.turn_sequence import (advance_turn_state, current_substep, declare_ground_attack,
                                 default_turn_state, pending_ground_attacks, phasing_side)
from rules.supply import ContinentalSupplyTrace
from rules.soviet_politics import ROSTOV_CORE, STALINGRAD_CORE, VORONEZH_CORE, active_order_270
from rules.soviet_fuel import BAKU
from rules.soviet_special_units import DOVATOR_COUNTER_ID
from rules.soviet_northern_supply import (
    KOBONO, KRONSHTADT, LADOGA_ENGINEER, NOVAYA_LADOGA, ONEGA_RAIL, ONEGA_ROUTE, ORANIENBAUM, ROAD_OF_LIFE_PATHS,
    VOLKHOV, onega_project,
)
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

        reach("movement_ground_and_air")
        with patch.object(MotorBreakdown, "needs_check", return_value=True):
            MotorBreakdown(view).record(survivor, 6, ruling="Confirmed Eastern Front mud.", manual_faces=[6])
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
            if dialog.key[1] == dead[-1]:
                dialog.basis["armour"].setText("3")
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

        self.assertEqual(actions.motor_pools(view.units[survivor]), {scope: Fraction(1)})
        with self.assertRaisesRegex(ValueError, "insufficient Armour SRPs"):
            actions.restore_motorisation(survivor, scope, "3", ruling="Confirmed theatre and Armour value.")
        actions.restore_motorisation(survivor, scope, "1", ruling="Confirmed theatre and Armour value.")
        self.assertNotIn("demotorised", view.units[survivor])
        self.assertEqual(actions.ledger()[0][scope]["armour"], Fraction(1, 2))
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[survivor]["demotorised"], {"infantry_ma": "6"})
        self.assertEqual(actions.ledger()[0][scope]["armour"], 1)
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn("demotorised", view.units[survivor])
        self.assertEqual(actions.ledger()[0][scope]["armour"], Fraction(1, 2))

        air_stock = AirSupply(view)
        with patch.object(air_stock, "airbases", return_value={origin: {}}):
            air_stock.infantry_stock(origin, scope, "1/2", "stage", "Confirmed Infantry SRPs at the departure base.")
            self.assertEqual(actions.ledger()[0][scope]["infantry"], 0)
            self.assertEqual(infantry_air_stock(air_stock.entries())[(*scope[:3], origin)], Fraction(1, 2))
            air_stock.infantry_stock(origin, scope, "1/4", "release", "Confirmed release to the theatre.")
            self.assertEqual(actions.ledger()[0][scope]["infantry"], Fraction(1, 4))
            self.assertTrue(view.undo_counter_action())
            self.assertEqual(actions.ledger()[0][scope]["infantry"], 0)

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

    def test_guards_rifle_conversion_uses_the_date_and_preserves_the_campaign_counter(self):
        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        source = catalog["definitions"]["same-type"]
        source.update(nationality="Soviet Union", unit_size="Division", designation="Infantry Division 100",
                      faces={"front": {"status": "Full strength"}, "back": {"status": "Reduced"}})
        target_id = GUARDS_RIFLE["1"][0]
        catalog["definitions"][target_id] = {**source, "service": "Soviet Guards", "designation": "Infantry Division 1"}
        path.write_text(json.dumps(catalog))
        uid = self.place()
        view.select_unit(uid)
        self.assertTrue(view.flip_selected_counter())
        view.units[uid]["future_state"] = {"keep": True}
        view.action_history["entries"][-1]["after"]["future_state"] = {"keep": True}
        view.turn_state.update(at_game_turn_start=False, player_turn_index=1, substep_index=1)
        options = {"historical": True, "confirmed": True, "ruling": "Reviewed the September II OB entry."}
        with self.assertRaisesRegex(ValueError, "dated Guards"):
            convert_guards(view, "1", **options)
        view.turn_state.update(game_turn=7, month=9, half="II")
        convert_guards(view, "1", **options)
        self.assertEqual(view.units[uid]["type_id"], target_id)
        self.assertEqual(view.units[uid]["hex_key"], self.key)
        self.assertEqual(view.units[uid]["future_state"], {"keep": True})
        save = self.root / "guards-conversion.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[uid]["type_id"], "same-type")
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[uid]["active_face"], "back")

    def test_guards_cavalry_formation_keeps_one_instance_and_replays_source_removals(self):
        view = self.view
        site = view.canonical_hex_key(("Map 8", "FB-QF", 37, 87))
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Soviet Union", unit_type="Cavalry", unit_size="Brigade",
                    faces={"front": {"status": "Full strength"}})
        for number in (240099, 240104, 240111, 240112, 241431):
            label = f"vassal:133:{number}"
            catalog["definitions"][label] = {**base, "designation": str(number),
                                             "ground": {"front": {"combat_strength": "2", "movement": "9"}}}
        path.write_text(json.dumps(catalog))
        view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "allied"}
        view.selected_hex_key = site
        ids = [view.place_counter({"type_id": f"vassal:133:{number}", "name": str(number), "image_path": str(self.image)})
               for number in (240099, 240104, 240111, 240112)]
        view.turn_state.update(at_game_turn_start=False, player_turn_index=1, substep_index=1,
                               game_turn=12, month=12, half="I")
        options = {"theatre": "Barbarossa", "confirmed": True, "ruling": "Reviewed December II formation."}
        with self.assertRaisesRegex(ValueError, "dated Guards formation"):
            convert_guards_formation(view, "3gkc-formation", ids, **options)
        view.turn_state.update(game_turn=13, half="II")
        convert_guards_formation(view, "3gkc-formation", ids, **options)
        self.assertEqual(set(view.units), {ids[0]})
        self.assertEqual(view.units[ids[0]]["type_id"], "vassal:133:241431")
        save = self.root / "guards-formation.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(set(view.units), set(ids))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(set(view.units), {ids[0]})

    def test_partisan_recruitment_allowance_and_rail_raid_replay(self):
        view = self.view
        site = self.key
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Soviet Union", unit_size="Regiment")
        for number in (241215, 241216):
            catalog["definitions"][f"vassal:133:{number}"] = {
                **base, "designation": str(number), "ground": {"front": {"combat_strength": "(1)", "movement": "4"}},
            }
        path.write_text(json.dumps(catalog))
        view.hexes[site]["owner_side"] = "axis"
        view.map_definitions[site].update(surface="Land", starting_nation="Soviet Union")
        view.turn_state.update(at_game_turn_start=False, player_turn_index=1, substep_index=1)
        review = {"confirmed": True, "ruling": "Reviewed allowance and Soviet terrain."}
        row = recruit_partisan(view, reference="June band", limit=1, type_id="vassal:133:241215", **review)
        uid = row["counter_changes"][0]["unit_id"]
        self.assertEqual(view.ground_supply_status(view.units[uid]), "General")
        with self.assertRaisesRegex(ValueError, "allowance is already used"):
            recruit_partisan(view, reference="June band", limit=1, **review)
        while view.movement_window()[2] != "movement_ground_and_air":
            view.turn_state = advance_turn_state(view.turn_state)
        view.select_unit(uid)
        with (patch("game.partisan_operations.RailNetwork") as network,
              patch.object(view, "counter_movement_allowance", return_value=(4, "Tactical"))):
            network.return_value.links = {site: [(site, "Broad Gauge Low Cap RR")]}
            network.return_value.reviewed.return_value = True
            result = raid_partisan(view, "rail", site, manual_faces=[3], **review)
            self.assertEqual(result["outcome"], "rail_hit")
            self.assertEqual(view.movement_points_spent(view.units[uid]), 1)
            with self.assertRaisesRegex(ValueError, "unused printed attack point"):
                raid_partisan(view, "rail", site, manual_faces=[3], **review)
        self.assertIn(site, RailState(view.action_history["entries"], view.turn_state).breaks)
        save = self.root / "partisan-rail.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.movement_points_spent(view.units[uid]), 0)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.movement_points_spent(view.units[uid]), 1)

    def test_partisan_port_allocates_fractional_damage_and_recovers_pending_result_on_undo(self):
        view = self.view
        site = self.key
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Soviet Union", unit_size="Regiment",
                    ground={"front": {"combat_strength": "(1)", "movement": "4"}})
        catalog["definitions"]["vassal:133:241215"] = base
        catalog["definitions"]["cargo-ship"] = {**base, "nationality": "Germany", "counter_category": "Naval unit",
                                               "naval": {"front": {"ship_type": "NSP", "capacity_code": "3"}}}
        path.write_text(json.dumps(catalog))
        view.hexes[site]["owner_side"] = "axis"
        view.map_definitions[site]["port"] = {"type": "Small Port"}
        ship = view.place_counter({"type_id": "cargo-ship", "name": "NSP", "image_path": str(self.image)})
        band = view.place_counter({"type_id": "vassal:133:241215", "name": "Partisan", "image_path": str(self.image)})
        self.prepare_movement_phase()
        view.turn_state.update(player_turn_index=1)
        view.select_unit(band)
        options = {"confirmed": True, "ruling": "Reviewed docked shipping and raid rolls."}
        with patch.object(view, "counter_movement_allowance", return_value=(4, "Tactical")):
            raid = raid_partisan(view, "port", site, manual_faces=[0, 5], **options)
        self.assertEqual((raid["outcome"], raid["quantity"]), ("shipping_hits", "5/2"))
        source = next(iter(pending_partisan_losses(view)))
        allocate_partisan_losses(view, source, draw=lambda count: 0, **options)
        self.assertEqual(view.units[ship]["nsp_losses"], 2)
        self.assertEqual(view.units[ship]["partisan_half_hit"], "1/2")
        self.assertFalse(pending_partisan_losses(view))
        self.assertTrue(view.undo_counter_action())
        self.assertNotIn("nsp_losses", view.units[ship])
        self.assertIn(source, pending_partisan_losses(view))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[ship]["partisan_half_hit"], "1/2")

    def test_partisan_port_sinks_embarked_unit_and_scores_shipping_once(self):
        from game.ground_replacements import GroundReplacements

        view = self.view
        site = view.canonical_hex_key(("Map 5", "HP-A", 10, 38))
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        infantry = catalog["definitions"]["same-type"]
        infantry.update(nationality="Germany", unit_type="Infantry", unit_size="Regiment")
        catalog["definitions"]["lift"] = {**infantry, "counter_category": "Naval unit",
                                          "naval": {"front": {"ship_type": "NSP", "capacity_code": "1D", "tactical_speed": "2"}}}
        catalog["definitions"]["vassal:133:241215"] = {**infantry, "nationality": "Soviet Union",
            "ground": {"front": {"combat_strength": "(1)", "movement": "4"}}}
        path.write_text(json.dumps(catalog))
        view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "axis"}
        view.map_definitions[site].update(surface="Mixed land/water", port={"type": "General Port"},
                                         port_component_verification_source="Reviewed test port.")
        view.selected_hex_key = site
        troop = self.place()
        lift = view.place_counter({"type_id": "lift", "name": "Test NSP", "image_path": str(self.image)})
        while view.movement_window()[2] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        groups = NavalTaskGroups(view)
        convoy = groups.form([lift], "Test convoy", 25, "Reviewed shipping.")
        NavalCargo(view).record(convoy, operation="load", unit_id=troop, ruling="Reviewed embarked infantry.")
        band = view.place_counter({"type_id": "vassal:133:241215", "name": "Partisan", "image_path": str(self.image)})
        self.prepare_movement_phase()
        view.turn_state["player_turn_index"] = 1
        view.select_unit(band)
        options = {"confirmed": True, "ruling": "Reviewed docked shipping and raid rolls."}
        with patch.object(view, "counter_movement_allowance", return_value=(4, "Tactical")):
            raid_partisan(view, "port", site, manual_faces=[0, 2], **options)
        source = next(iter(pending_partisan_losses(view)))
        allocate_partisan_losses(view, source, draw=lambda count: 0, **options)
        self.assertNotIn(troop, view.units)
        self.assertNotIn(lift, view.units)
        self.assertNotIn(convoy, groups.states())
        entry = view.action_history["entries"][view.action_history["cursor"] - 1]
        self.assertEqual(current_score(view)["totals"]["allied"], 3)
        with self.assertRaisesRegex(ValueError, "already scores automatically"):
            record_victory(view, "award", category="escort_shipping", side="allied", quantity=1,
                           reference="source:" + entry["action_id"], **options)
        save = self.root / "partisan-convoy.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertNotIn(troop, view.units)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[troop]["naval_cargo"], convoy)
        self.assertEqual(current_score(view)["totals"]["allied"], 0)
        self.assertTrue(view.redo_counter_action())
        view.turn_state.update(game_turn=2, player_turn_index=0)
        self.assertIn((entry["action_id"], troop), GroundReplacements(view).losses())

    def test_surviving_srp_unloads_into_the_replacement_pool_once(self):
        from game.action_history import replacement_history

        view = self.view
        site = view.canonical_hex_key(("Map 5", "HP-A", 10, 38))
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        infantry = catalog["definitions"]["same-type"]
        infantry.update(nationality="Germany", service="Heer", unit_type="Infantry", unit_size="Division")
        infantry.setdefault("faces", {}).setdefault("front", {})["status"] = "Full strength"
        infantry["faces"].setdefault("back", {})["status"] = "Not applicable"
        points = view.combat_stacking_points(infantry, "front", "Reviewed infantry division")
        self.assertGreater(points, 1)
        catalog["definitions"]["lift"] = {**infantry, "counter_category": "Naval unit",
            "naval": {"front": {"ship_type": "NSP", "capacity_code": str(points) + "D", "tactical_speed": "2"}}}
        catalog["definitions"]["vassal:133:241215"] = {**infantry, "nationality": "Soviet Union", "unit_size": "Regiment",
            "ground": {"front": {"combat_strength": "(1)", "movement": "4"}}}
        path.write_text(json.dumps(catalog))
        view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "axis"}
        view.map_definitions[site].update(surface="Mixed land/water", port={"type": "General Port"},
                                         port_component_verification_source="Reviewed test port.")
        view.selected_hex_key = site
        troop = self.place()
        lift = view.place_counter({"type_id": "lift", "name": "Test NSP", "image_path": str(self.image)})
        while view.movement_window()[2] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        groups, cargo = NavalTaskGroups(view), NavalCargo(view)
        convoy = groups.form([lift], "Test convoy", 25, "Reviewed shipping.")
        sailing_state = copy.deepcopy(view.turn_state)
        shipment = cargo.record(convoy, operation="load", unit_id=troop, ruling="Reviewed division.")["cargo_id"]
        band = view.place_counter({"type_id": "vassal:133:241215", "name": "Partisan", "image_path": str(self.image)})
        self.prepare_movement_phase()
        view.turn_state["player_turn_index"] = 1
        view.select_unit(band)
        review = {"confirmed": True, "ruling": "Reviewed convoy and raid."}
        with patch.object(view, "counter_movement_allowance", return_value=(4, "Tactical")):
            raid_partisan(view, "port", site, manual_faces=[0, 2], **review)
        allocate_partisan_losses(view, next(iter(pending_partisan_losses(view))), **review)
        survivor = groups.states()[convoy]["cargo"][shipment]
        self.assertEqual((survivor["kind"], Fraction(survivor["sp"])), ("srp", points - 1))
        self.assertNotIn(troop, view.units)
        view.turn_state = {**sailing_state, "game_turn": 2}
        view.selected_hex_key = site
        with (patch.object(view, "assess_hex_occupation", return_value=("axis", None)),
              patch.object(view, "enemy_ground_hexes", return_value=set())):
            cargo.record(convoy, operation="unload", cargo_id=shipment, theatre="Barbarossa", ruling="Reviewed receiving theatre.")
        self.assertNotIn(shipment, groups.states()[convoy]["cargo"])
        scope = ("axis", "germany", "heer", "barbarossa")

        def balance():
            history = view.action_history
            pools, _, _ = replacement_history(history["entries"][:history["cursor"]])
            return sum(pools.get(scope, {}).values())

        self.assertEqual(balance(), points - 1)
        save = self.root / "surviving-srp.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(balance(), points - 1)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(balance(), 0)
        self.assertEqual(groups.states()[convoy]["cargo"][shipment], survivor)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(balance(), points - 1)

    def test_partisan_defection_removes_only_the_reviewed_bands(self):
        view = self.view
        site = self.key
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Soviet Union", unit_size="Regiment",
                    ground={"front": {"combat_strength": "(1)", "movement": "4"}})
        catalog["definitions"]["vassal:133:241215"] = base
        catalog["definitions"]["vassal:133:241216"] = base
        catalog["definitions"]["army-hq"] = {**base, "nationality": "Germany", "unit_type": "Army HQ"}
        path.write_text(json.dumps(catalog))
        view.hexes[site]["owner_side"] = "axis"
        hq = view.place_counter({"type_id": "army-hq", "name": "Enemy HQ", "image_path": str(self.image)})
        a, b = [view.place_counter({"type_id": f"vassal:133:{number}", "name": "Partisan", "image_path": str(self.image)})
                for number in (241215, 241216)]
        self.prepare_movement_phase()
        view.turn_state.update(player_turn_index=1)
        view.select_unit(a)
        options = {"confirmed": True, "ruling": "Reviewed the implicated bands."}
        with patch.object(view, "counter_movement_allowance", return_value=(4, "Tactical")):
            row = raid_partisan(view, "hq", site, manual_faces=[8, 6], **options)
        self.assertEqual(row["quantity"], 2)
        source = next(iter(pending_partisan_losses(view)))
        with self.assertRaisesRegex(ValueError, "Choose 2"):
            allocate_partisan_losses(view, source, bands=[a], **options)
        allocate_partisan_losses(view, source, bands=[a, b], **options)
        self.assertEqual(set(view.units), {hq})
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(set(view.units), {a, b, hq})

    def test_ground_nim_uses_chart_dice_and_does_not_persist_transient_strength(self):
        view = self.view
        target = self.key
        origin = next(iter(view.movement_neighbors(target, {})))[0]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Germany", unit_size="Regiment",
                    ground={"front": {"format": "Combined combat strength / movement", "combat_strength": "6", "movement": "6"}})
        catalog["definitions"]["soviet"] = {**base, "nationality": "Soviet Union"}
        path.write_text(json.dumps(catalog))
        view.hexes[origin] = view.movement_hex_record(origin)
        view.selected_hex_key = origin
        view.place_counter({"type_id": "soviet", "name": "Soviet", "image_path": str(self.image)})
        view.selected_hex_key = target
        self.place()
        view.turn_state.update(at_game_turn_start=False, substep_index=1)
        view.turn_state["rules_profile"]["options"]["fog_of_war"] = "foggy"
        record_stack_reveal(view, mode="hide", destination=None, category="ASE", confirmed=True, ruling="H marker.")
        view.turn_state.update(player_turn_index=1)
        row = search_ground_nim(view, "ussr_germany", ruling="C16 1941 Germans.", manual_faces=[1, 1])
        self.assertEqual(row["allowance"], 2)
        search = view.action_history["entries"][-1]["action_id"]
        with self.assertRaisesRegex(ValueError, "within 50%"):
            contact_ground_nim(view, search, target, estimate=10, ruling="Out of range.")
        report = contact_ground_nim(view, search, target, estimate=8, ruling="Reviewed disclosure.")
        self.assertEqual(report, {"count": 1, "one_strength": "6", "estimate": "8"})
        self.assertEqual(visible_stack_markers(view)[target], ("R", None))
        self.assertIsNone(view.action_history["entries"][-1]["payload"]["report"])
        self.assertEqual(ground_nim_allowance("ussr_italy", "allied", 1941, [2], 67), 1)
        self.assertEqual(ground_nim_allowance("ussr_italy", "allied", 1941, [2], 68), 0)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(visible_stack_markers(view)[target], ("H", None))

    def test_barbarossa_victory_scores_dated_events_and_freezes_reviewed_result(self):
        view = self.view
        view.turn_state.update(year=1942, month=4, half="I", game_turn=20, at_game_turn_start=False)
        for _, sites, _ in objective_rows(view).values():
            for site in sites:
                view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "allied"}
        view.hexes[self.key]["owner_side"] = "axis"
        review = {"confirmed": True, "ruling": "Reviewed chart condition and campaign evidence."}
        record_victory(view, "objective", name="Reviewed port", sites=[self.key], kind="city_port", **review)
        record_victory(view, "award", category="motorised", side="axis", quantity=2, reference="Logged motorised losses", **review)
        record_victory(view, "award", category="factory", side="allied", quantity=1, reference="Factory recovered", **review)
        with self.assertRaisesRegex(ValueError, "already posted"):
            record_victory(view, "award", category="factory", side="allied", quantity=1, reference="Factory recovered", **review)
        self.assertEqual(current_score(view)["totals"], {"axis": 40, "allied": 30})
        self.assertEqual(victory_level(151, 0)[0], "Decisive Axis victory")
        self.assertEqual(victory_level(0, 101)[0], "Major Allied victory")
        with self.assertRaisesRegex(ValueError, "June II 1943"):
            record_victory(view, "final", **review)
        view.turn_state.update(year=1943, month=7, half="I")
        self.assertEqual(record_victory(view, "final", **review)["result"], "Draw")
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.action_history["entries"][view.action_history["cursor"] - 1]["payload"]["operation"], "award")

    def test_strategic_oil_damage_and_confirmed_berlin_hits_replay(self):
        from game.strategic_strike import record_strategic_strike
        from rules.strategic_strike import oil_production, oil_state

        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"].update(unit_type="Oil Field", counter_category="Marker", nationality="Germany")
        path.write_text(json.dumps(catalog))
        view.hexes[self.key]["owner_side"] = "axis"
        facility = self.place()
        self.prepare_movement_phase()
        view.turn_state["player_turn_index"] = 1
        review = {"confirmed": True, "ruling": "Reviewed strategic mission and air-defense results."}
        with patch.object(view, "evaluate_hex_weather", return_value={"value": {"weather": "G"}}):
            strike = record_strategic_strike(view, "oil", facility=facility, targeted="160", bomber_group="other_bombers",
                                             weather="Severe", reference="Oil mission A", damage_faces=[7], duration_faces=[9], **review)
        self.assertEqual((strike["hits"], strike["new_damage"], strike["added_turns"]), (6, 1, 5))
        record_strategic_strike(view, "berlin", berlin_hits=2, reference="Berlin mission B", **review)
        self.assertEqual(current_score(view)["totals"]["allied"], 90)
        with self.assertRaisesRegex(ValueError, "already recorded"):
            record_strategic_strike(view, "berlin", berlin_hits=2, reference="Berlin mission B", **review)
        save = self.root / "strategic-strikes.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        history = view.action_history
        self.assertEqual(oil_state(history["entries"][:history["cursor"]], facility)["required"], 5)
        self.assertEqual(oil_production(history["entries"][:history["cursor"]], facility, 20, [2, 0], ("axis", "allied")), 0)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(current_score(view)["totals"]["allied"], 60)

    def test_romanian_defection_rolls_once_changes_allegiance_and_replays(self):
        from game.romanian_defection import record_romanian_instability, record_romanian_peace
        from rules.romanian_defection import replacement_blackout

        view = self.view
        other = next(iter(view.movement_neighbors(self.key, {})))[0]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Romania", unit_type="Infantry", unit_size="Regiment")
        catalog["definitions"]["mounted"] = {**base, "unit_type": "Cavalry"}
        catalog["definitions"]["western"] = {**base, "nationality": "United Kingdom",
            "ground": {"front": {"format": "Combined combat strength / movement", "combat_strength": "70", "movement": "4"}}}
        path.write_text(json.dumps(catalog))
        for site in (self.key, other):
            view.map_definitions[site].update(surface="Land", transport_review_status="Verified")
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "axis"}
        first = self.place()
        view.place_counter({"type_id": "western", "name": "Western Allied force", "image_path": str(self.image)})
        view.selected_hex_key = other
        mounted = view.place_counter({"type_id": "mounted", "name": "Romanian cavalry", "image_path": str(self.image)})
        view.turn_state.update(year=1943, month=1, half="I", game_turn=38, at_game_turn_start=True)
        with self.assertRaisesRegex(ValueError, "more than"):
            record_romanian_instability(view, romanian_cf="45", axis_isolated_sp="30", ruling="At both thresholds.")
        record_romanian_instability(view, romanian_cf="46", axis_isolated_sp="0", ruling="Reviewed Romanian replacement records.")
        kwargs = {"basis": "western", "sites": [self.key], "ruling": "Reviewed May 1941 border and combat factors."}
        with (patch.object(view, "starting_nationality", side_effect=lambda site: "Romania" if site in (self.key, other) else None),
              patch.object(view, "hex_zoi_contest", return_value=("None", False))):
            fail = record_romanian_peace(view, decision="demand", decision_faces=[4], **kwargs)
            self.assertEqual(fail["result"], "stays_axis")
            with self.assertRaisesRegex(ValueError, "one peace decision"):
                record_romanian_peace(view, decision="demand", decision_faces=[5], **kwargs)
            self.assertTrue(view.undo_counter_action())
            surrender = record_romanian_peace(view, decision="accept", **kwargs)
            self.assertEqual(surrender["result"], "surrendered")
            self.assertNotIn(first, view.units)
            self.assertTrue(view.undo_counter_action())
            self.assertIn(first, view.units)
            self.assertEqual(view.campaign_unit_side(base), "axis")
            success = record_romanian_peace(view, decision="demand", decision_faces=[5], unit_faces=[4, 4], **kwargs)
        self.assertEqual(success["result"], "defected")
        self.assertEqual(success["dispositions"][mounted]["modifier"], 2)
        self.assertNotIn(mounted, view.units)
        self.assertIn(first, view.units)
        self.assertEqual(view.campaign_unit_side(base), "allied")
        self.assertEqual(view.hexes[other]["owner_side"], "allied")
        self.assertTrue(replacement_blackout("romania", 44, 38))
        self.assertFalse(replacement_blackout("romania", 45, 38))
        save = self.root / "romanian-peace.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.campaign_unit_side(base), "allied")
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.campaign_unit_side(base), "axis")
        self.assertIn(mounted, view.units)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.campaign_unit_side(base), "allied")

    def test_romanian_defection_splits_a_mixed_task_group_at_sea(self):
        from game.romanian_defection import record_romanian_instability, record_romanian_peace

        view = self.view
        port, sea = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 42)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        template = catalog["definitions"]["same-type"]
        template.update(counter_category="Naval unit", unit_type="Destroyer", nationality="Romania",
                        naval={"front": {"ship_type": "DD", "tactical_speed": "7", "protection": "4"}})
        catalog["definitions"]["german"] = {**template, "nationality": "Germany"}
        catalog["definitions"]["western"] = {**template, "nationality": "United Kingdom", "counter_category": "Ground unit",
            "unit_type": "Infantry", "ground": {"front": {"format": "Combined combat strength / movement", "combat_strength": "70", "movement": "4"}}}
        path.write_text(json.dumps(catalog))
        view.hexes[port] = {**view.movement_hex_record(port), "owner_side": "axis"}
        view.hexes[sea] = view.movement_hex_record(sea)
        view.map_definitions[port].update(surface="Mixed land/water", port={"type": "General Port"},
                                          port_component_verification_source="Reviewed port.")
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.place_counter({"type_id": "western", "name": "Western Allied force", "image_path": str(self.image)})
        view.selected_hex_key = port
        romanian = self.place()
        german = view.place_counter({"type_id": "german", "name": "German destroyer", "image_path": str(self.image)})
        while view.movement_window()[2] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        groups = NavalTaskGroups(view)
        fleet = groups.form([romanian, german], "Mixed destroyers", 15, "Reviewed group.")
        routes = NavalRoutes(view)
        routes.record("Alpha", ruling="Reviewed port anchor.")
        view.selected_hex_key = sea
        routes.record("Bravo", ruling="Reviewed sea anchor.")
        routes.record("Alpha", adjacent="Bravo", ruling="Reviewed open edge.")
        groups.sail(fleet, sea, ["Alpha", "Bravo"], arrive=False, ruling="Reviewed sailing.")
        view.turn_state.update(year=1943, month=1, half="I", game_turn=38, at_game_turn_start=True)
        record_romanian_instability(view, romanian_cf="46", axis_isolated_sp="0", ruling="Reviewed losses.")
        with patch.object(view, "starting_nationality", side_effect=lambda site: "Romania" if site == self.key else None):
            row = record_romanian_peace(view, basis="western", decision="demand", sites=[self.key], decision_faces=[5], unit_faces=[],
                                       ruling="Reviewed 70 Western combat factors and Romanian defection.")
        self.assertEqual(row["dispositions"][romanian], {"mode": "sea", "result": "defects"})
        allied = view.units[romanian]["naval_task_group"]
        self.assertNotEqual(allied, fleet)
        self.assertEqual(groups.group_side(allied), "allied")
        self.assertEqual(groups.states()[fleet]["members"], [german])
        self.assertEqual(groups.states()[allied]["members"], [romanian])
        self.assertEqual(groups.states()[allied]["site"], list(sea))
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(groups.states()[fleet]["members"], [romanian, german])
        self.assertNotIn(allied, groups.states())

    def test_slovak_surrender_counts_qualifying_combat_factors_and_restores_on_undo(self):
        from game.national_surrender import record_national_decision

        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        slovak = catalog["definitions"]["same-type"]
        slovak.update(nationality="Slovakia", unit_type="Infantry")
        catalog["definitions"]["allied"] = {**slovak, "nationality": "Soviet Union",
            "ground": {"front": {"format": "Combined combat strength / movement", "combat_strength": "35", "movement": "4"}}}
        path.write_text(json.dumps(catalog))
        defender = self.place()
        view.place_counter({"type_id": "allied", "name": "Allied ground force", "image_path": str(self.image)})
        review = {"confirmed": True, "ruling": "Reviewed entry of Allied forces into Slovakia."}
        with patch.object(view, "starting_nationality", side_effect=lambda site: "Slovakia" if site == self.key else None):
            with self.assertRaisesRegex(ValueError, "threshold"):
                record_national_decision(view, "slovakia", "national_terms", policy="slovakia_entry", sites=[self.key], **review)
            second = view.place_counter({"type_id": "allied", "name": "Second ground force", "image_path": str(self.image)})
            row = record_national_decision(view, "slovakia", "national_terms", policy="slovakia_entry", sites=[self.key], **review)
        self.assertEqual(row["terms"]["strength"], "70")
        self.assertNotIn(defender, view.units)
        self.assertIn(second, view.units)
        self.assertTrue(view.undo_counter_action())
        self.assertIn(defender, view.units)

    def test_exile_retains_only_selected_contingent_with_reviewed_sponsor(self):
        from game.national_surrender import record_national_decision
        from rules.national_surrender import exiled_sponsor

        view = self.view
        origin = self.key
        host = next(iter(view.movement_neighbors(origin, {})))[0]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"].update(nationality="Poland", unit_type="Infantry")
        path.write_text(json.dumps(catalog))
        for site in (origin, host):
            view.map_definitions[site].update(surface="Land", settlement={"type": "Town"})
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "allied"}
        loyal, recalled = self.place(), self.place()
        review = {"confirmed": True, "ruling": "Reviewed allied refuge and British-equipped Polish contingent."}
        with patch.object(view, "starting_nationality", side_effect=lambda site: {origin: "Poland", host: "United Kingdom"}.get(site)):
            record_national_decision(view, "poland", "seat", destination=origin, **review)
            self.prepare_movement_phase()
            view.turn_state["player_turn_index"] = 1
            row = record_national_decision(view, "poland", "exile", destination=host, exile_basis="allied_water",
                                           remove_exiles=True, loyal_ids=[loyal], sponsor_id="uk", **review)
        self.assertEqual(row["sponsor"]["units"], [loyal])
        self.assertIn(loyal, view.units)
        self.assertNotIn(recalled, view.units)
        self.assertEqual(exiled_sponsor(view.action_history["entries"], loyal), "United Kingdom")
        self.assertTrue(view.undo_counter_action())
        self.assertIn(recalled, view.units)
        self.assertIsNone(exiled_sponsor(view.action_history["entries"][:view.action_history["cursor"]], loyal))

    def test_national_surrender_validates_evasion_and_transfers_after_one_game_turn(self):
        from game.national_surrender import record_national_decision, seat_status

        view = self.view
        start = self.key
        haven, exempt = [key for key, _ in view.movement_neighbors(start, {})][:2]
        for site in (start, haven, exempt):
            view.map_definitions[site].update(surface="Land", settlement={"type": "Town"})
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "axis"}
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        soldier = catalog["definitions"]["same-type"]
        soldier.update(nationality="Germany", unit_type="Infantry")
        catalog["definitions"]["surrender-ship"] = {**soldier, "counter_category": "Naval unit",
            "naval": {"front": {"ship_type": "DE", "protection": "2"}}}
        catalog["definitions"]["loyal-facility"] = {**soldier, "counter_category": "Naval unit"}
        path.write_text(json.dumps(catalog))
        view.selected_hex_key = start
        ground = self.place()
        ship = view.place_counter({"type_id": "surrender-ship", "name": "Surrendering escort", "image_path": str(self.image)})
        view.selected_hex_key = exempt
        view.place_counter({"type_id": "loyal-facility", "name": "Second fleet counter", "image_path": str(self.image)})
        review = {"confirmed": True, "ruling": "Reviewed government and surrender evidence."}
        nation = next(item["nation_id"] for item in view.player_setup["nations"] if item["name"] == "Germany")
        with patch.object(view, "starting_nationality", side_effect=lambda site: "Germany" if site in (start, haven, exempt) else None):
            record_national_decision(view, nation, "seat", destination=start, **review)
            self.prepare_movement_phase()
            with self.assertRaisesRegex(ValueError, "General Supply"):
                record_national_decision(view, nation, "evade", destination=haven, **review)
            with patch.object(view, "get_hex_ezoi_level", return_value="Full"):
                with self.assertRaisesRegex(ValueError, "outside enemy ZOI"):
                    record_national_decision(view, nation, "evade", destination=haven, supplied=True, **review)
            with patch.object(view, "get_hex_ezoi_level", return_value="None"):
                record_national_decision(view, nation, "evade", destination=haven, supplied=True, **review)
            self.assertEqual(seat_status(view)[0][nation], list(haven))
            result = record_national_decision(view, nation, "unconditional", no_evasion=True, no_exile=True,
                                              naval_faces=[0, 6], **review)
            self.assertNotIn(ground, view.units)
            self.assertEqual({order["result"] for order in result["naval_orders"].values()},
                             {"capture", "scuttle_at_nearest_neutral"})
            self.assertIn(ship, view.units)
            with self.assertRaisesRegex(ValueError, "following surrender"):
                record_national_decision(view, nation, "transfer", **review)
            view.turn_state["game_turn"] += 1
            changes = record_national_decision(view, nation, "transfer", **review)
            self.assertEqual([tuple(item["key"]) for item in changes["ownership_changes"]], [haven])
            self.assertEqual(view.hexes[exempt]["owner_side"], "axis")
            self.assertTrue(view.undo_counter_action())
            self.assertEqual(view.hexes[haven]["owner_side"], "axis")
            self.assertTrue(view.redo_counter_action())
            self.assertEqual(view.hexes[haven]["owner_side"], "allied")
            captured = next(uid for uid, order in result["naval_orders"].items() if order["result"] == "capture")
            port = view.units[captured]["hex_key"]
            view.map_definitions[port].update(port={"type": "General Port"},
                                             port_component_verification_source="Reviewed surrender port.")
            view.selected_hex_key = port
            self.assertTrue(view.set_selected_hex_owner("allied"))
            record_national_decision(view, nation, "fleet_arrival", destination=port, fleet_unit=captured, **review)
            self.assertNotIn(captured, view.units)
            self.assertTrue(view.undo_counter_action())
            self.assertIn(captured, view.units)

    def test_stack_reveal_reports_only_permitted_fields_and_keeps_enemy_counters_screened(self):
        view = self.view
        origin = self.key
        target = next(iter(view.movement_neighbors(origin, {})))[0]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Germany", unit_size="Regiment",
                    ground={"front": {"format": "Combined combat strength / movement", "combat_strength": "5", "movement": "6"}})
        catalog["definitions"][DOVATOR_COUNTER_ID] = {**base, "nationality": "Soviet Union", "unit_type": "Cavalry",
                                                    "designation": "Dovator", "unit_size": "Division"}
        path.write_text(json.dumps(catalog))
        view.hexes[target] = view.movement_hex_record(target)
        view.selected_hex_key = target
        defender = self.place()
        view.selected_hex_key = origin
        uid = view.place_counter({"type_id": DOVATOR_COUNTER_ID, "name": "Dovator", "image_path": str(self.image)})
        self.prepare_movement_phase()
        view.turn_state["rules_profile"]["options"]["fog_of_war"] = "foggy"
        view.selected_hex_key = target
        review = {"confirmed": True, "ruling": "Reviewed adjacent hidden stack."}
        record_stack_reveal(view, mode="hide", destination=None, category="ASE", **review)
        self.assertEqual(visible_stack_markers(view)[target], ("H", None))
        view.turn_state.update(player_turn_index=1)
        view.turn_changed.emit()
        self.assertFalse(view.unit_items[defender].isVisible())
        view.selected_hex_key = origin
        view.select_unit(uid)
        with (patch.object(view, "movement_points_spent", return_value=1),
              patch.object(view, "counter_movement_allowance", return_value=(3, "Tactical"))):
            result = record_stack_reveal(view, mode="spot", destination=target, category="ASE", manual_faces=[5], **review)
        self.assertEqual(visible_stack_markers(view)[target][0], "R")
        self.assertEqual(result["report"]["strength"], "5")
        self.assertEqual(result["report"]["fortifications"], {"field_works": False})
        self.assertNotIn("ATE", result["report"])
        self.assertFalse(view.unit_items[defender].isVisible())
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(visible_stack_markers(view)[target], ("H", None))

    def test_later_guards_conversion_requires_the_january_source_and_date(self):
        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Soviet Union", unit_size="Division",
                    faces={"front": {"status": "Full strength"}, "back": {"status": "Reduced"}})
        source_id, target_id, _, _, _ = GUARDS_JANUARY["13"]
        catalog["definitions"][source_id] = {**base, "designation": "Infantry Division 87"}
        catalog["definitions"][target_id] = {**base, "designation": "Infantry Division 13", "service": "Soviet Guards"}
        path.write_text(json.dumps(catalog))
        uid = view.place_counter({"type_id": source_id, "name": "87 Rifle", "image_path": str(self.image)})
        view.select_unit(uid)
        self.assertTrue(view.flip_selected_counter())
        view.turn_state.update(at_game_turn_start=False, player_turn_index=1, substep_index=1,
                               game_turn=14, year=1942, month=1, half="I")
        review = {"historical": True, "confirmed": True, "ruling": "Jan II Order of Appearance reviewed."}
        with self.assertRaisesRegex(ValueError, "dated Guards"):
            convert_guards(view, "13", **review)
        view.turn_state.update(game_turn=15, half="II")
        convert_guards(view, "13", **review)
        self.assertEqual(view.units[uid]["type_id"], target_id)
        self.assertEqual(view.units[uid]["active_face"], "back")

    def test_ski_conversion_limits_normal_flip_to_friendly_city_and_twice_per_year(self):
        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        ski_type = "vassal:133:241182"
        base = catalog["definitions"]["same-type"]
        catalog["definitions"][ski_type] = {
            **base, "nationality": "Soviet Union", "unit_type": "Light Infantry", "unit_size": "Regiment",
            "faces": {"front": {"descriptors": ["Ski"]}, "back": {"descriptors": [], "unit_type_override": "Light Infantry"}},
        }
        path.write_text(json.dumps(catalog))
        view.hexes[self.key]["owner_side"] = "allied"
        uid = view.place_counter({"type_id": ski_type, "name": "Ski 1", "image_path": str(self.image)})
        view.select_unit(uid)
        view.turn_state.update(at_game_turn_start=False, player_turn_index=1)
        self.assertFalse(view.flip_selected_counter())
        view.map_definitions[self.key]["settlement"] = {"type": "Major City", "name": "Test City"}
        self.assertTrue(view.flip_selected_counter(), self.window.statusBar().currentMessage())
        self.assertEqual(view.units[uid]["active_face"], "back")
        self.assertTrue(view.flip_selected_counter())
        self.assertFalse(view.flip_selected_counter())
        self.assertIn("twice", self.window.statusBar().currentMessage())
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[uid]["active_face"], "back")
        self.assertTrue(view.redo_counter_action())
        save = self.root / "ski-conversion.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        view.select_unit(uid)
        self.assertFalse(view.flip_selected_counter())
        view.turn_state.update(year=1942, month=1, half="I")
        self.assertTrue(view.flip_selected_counter())

    def test_ground_recce_contest_replays_standalone_losses_and_leaves_organic_divisions(self):
        from rules.turn_sequence import declare_ground_attack

        view = self.view
        origin, target = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (43, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        infantry = {**catalog["definitions"]["same-type"], "nationality": "Germany", "unit_size": "Division"}
        infantry["ground"]["front"].update(format="Combined combat strength / movement", combat_strength="4")
        catalog["definitions"].update({
            "same-type": infantry, "axis-recce": {**infantry, "unit_type": "Cavalry", "unit_size": "Regiment"},
            "soviet": {**infantry, "nationality": "Soviet Union"},
            DOVATOR_COUNTER_ID: {**infantry, "nationality": "Soviet Union", "unit_type": "Cavalry", "designation": "Dovator"},
        })
        path.write_text(json.dumps(catalog))
        self.review_attack_fixture(target, origin)
        for site in (target, origin):
            view.hexes[site] = view.movement_hex_record(site)
        view.selected_hex_key = origin
        attackers = [view.place_counter({"type_id": kind, "name": kind, "image_path": str(self.image)})
                     for kind in ("axis-recce", "axis-recce", "axis-recce", "same-type")]
        view.selected_hex_key = target
        defenders = [view.place_counter({"type_id": kind, "name": kind, "image_path": str(self.image)})
                     for kind in ("soviet", "soviet", "soviet", DOVATOR_COUNTER_ID)]
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        for uid in attackers:
            view.turn_state = declare_ground_attack(view.turn_state, target, uid, "test-recce")
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        attack = pending_ground_attacks(view.turn_state)[0]
        self.assertIsNone(recce_combat(view, attack))
        view.turn_state["rules_profile"]["options"]["fog_of_war"] = "mist"
        self.assertEqual(recce_combat(view, attack)["counts"], [3, 2])
        with self.assertRaisesRegex(ValueError, "contested ground reconnaissance"):
            view.complete_manual_ground_combat(attack["attack_id"], "Test outcome")
        weather = {"value": {"weather": "G", "temperature": "C", "frozen_tier": 0, "combat_drm": 0}}
        with (patch.object(view, "evaluate_hex_weather", return_value=weather),
              patch.object(view, "ground_supply_status", return_value="Offensive")):
            edges = view.ground_attacker_edges(attack)
            baseline = view.ground_combat_factors(attack, edges=edges)
            self.assertGreater(baseline.attack, 0)
            self.assertEqual(resolve_recce(view, attack["attack_id"], manual_faces=[4])["outcome"], "defender")
            revised = view.ground_combat_factors(attack, edges=edges)
            self.assertEqual(revised.attack, baseline.attack * Fraction(4, 5))
            self.assertEqual(revised.defence, baseline.defence)
        self.assertTrue(view.undo_counter_action())
        row = resolve_recce(view, attack["attack_id"], manual_faces=[7])
        self.assertEqual(row["outcome"], "losses")
        self.assertEqual(set(view.units), set(attackers[-1:] + defenders[:3]))
        self.assertEqual(surviving_attackers(view, attack), attackers[-1:])
        self.assertEqual(set(view.ground_attacker_edges(attack)), {attackers[-1]})
        self.assertEqual([recce_outcome(3, 2, roll) for roll in (1, 4, 7, 10)],
                         ["attacker", "defender", "losses", "none"])
        save = self.root / "ground-recce.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(set(view.units), set(attackers + defenders))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(set(view.units), set(attackers[-1:] + defenders[:3]))

    def test_guards_air_upgrade_debits_matching_type_and_keeps_the_airbase(self):
        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        source_id, target_id, _ = GUARDS_AIR["Yak-1PFA"]
        base.update(nationality="Soviet Union", counter_category="Air unit", unit_type="Fighter", designation="Yak-1PFA",
                    service="Red Air Force (VVS)", unit_size="Wing",
                    faces={"front": {"status": "Full strength"}, "back": {"status": "Reduced", "unit_size_override": "Squadron"}},
                    aircraft={"front": {"aircraft_type_code": "F"}, "back": {"aircraft_type_code": "F"}})
        catalog["definitions"][source_id] = base
        catalog["definitions"][target_id] = {**base, "service": "Soviet Guards aviation"}
        path.write_text(json.dumps(catalog))
        uid = view.place_counter({"type_id": source_id, "name": "Yak-1PFA", "image_path": str(self.image)})
        view.select_unit(uid)
        self.assertTrue(view.flip_selected_counter())
        view.units[uid]["air_base"] = {"kind": "airbase", "hex_key": list(self.key)}
        view.turn_state.update(game_turn=12, month=12, half="I", at_game_turn_start=False, player_turn_index=1)
        while view.movement_window()[2] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        replacements = AirReplacements(view)
        review = {"historical": True, "confirmed": True, "ruling": "Reviewed the December I OB entry."}
        view.select_unit(None)
        dialog = SovietSpecialDialog(view)
        self.addCleanup(dialog.close)
        dialog.operation.setCurrentIndex(dialog.operation.findData("air"))
        self.assertEqual(dialog.aircraft.currentData(), uid)
        replacements.record_receipt("allied", "Soviet Union", "Red Air Force (VVS)", "Barbarossa", "Type A", 3, "Review")
        with self.assertRaisesRegex(ValueError, "Two Type F"):
            convert_guards(view, "Yak-1PFA", uid=uid, **review)
        replacements.record_receipt("allied", "Soviet Union", "Red Air Force (VVS)", "Barbarossa", "Type F", 2, "Review")
        dialog.ruling.setText(review["ruling"])
        dialog.confirmed.setChecked(True)
        dialog.record()
        self.assertEqual(view.units[uid]["type_id"], target_id)
        self.assertEqual(view.units[uid]["air_base"]["hex_key"], list(self.key))
        balances = replacements.ledger()[0]
        scope = ("allied", "soviet union", "red air force (vvs)", "barbarossa")
        self.assertEqual((balances[(*scope, "type f")], balances[(*scope, "type a")]), (0, 3))
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(replacements.ledger()[0][(*scope, "type f")], 2)

    def test_omsbon_retreat_records_the_bonus_before_crt_and_moves_only_the_unit(self):
        view = self.view
        target = view.canonical_hex_key(("Map 5", "HP-A", 10, 44))
        origin, escape = [key for key, _ in view.movement_neighbors(target, {})][:2]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        source = catalog["definitions"]["same-type"]
        source.update(nationality="Germany", unit_size="Regiment")
        catalog["definitions"]["omsbon"] = {**source, "unit_type": "Commando/Special Forces", "nationality": "Soviet Union",
                                           "designation": "OMSBON 1"}
        path.write_text(json.dumps(catalog))
        for site in (target, origin, escape):
            view.hexes[site] = view.movement_hex_record(site)
        self.review_attack_fixture(target, origin, escape)
        view.selected_hex_key = target
        uid = view.place_counter({"type_id": "omsbon", "name": "OMSBON 1", "image_path": str(self.image)})
        view.selected_hex_key = origin
        attacker = self.place()
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        view.select_unit(attacker)
        view.declare_selected_ground_attack(target)
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        view.select_unit(uid)
        with (patch.object(view, "get_hex_ezoi_level", return_value="None"),
              patch.object(view, "movement_edge_cost", return_value=(1, False, ""))):
            row = special_action(view, escape, recon=False, confirmed=True, ruling="Reviewed legal retreat.", manual_faces=[6])
        self.assertEqual((row["modifier"], row["success"]), (1, True))
        self.assertEqual(view.units[uid]["hex_key"], escape)
        self.assertEqual(view.units[attacker]["hex_key"], origin)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[uid]["hex_key"], target)
        catalog["definitions"]["omsbon"].update(unit_type="Cavalry", designation="Dovator")
        path.write_text(json.dumps(catalog))
        view.select_unit(uid)
        with (patch.object(view, "get_hex_ezoi_level", return_value="Full"),
              patch.object(view, "movement_edge_cost", return_value=(1, False, ""))):
            row = special_action(view, escape, recon=False, confirmed=True, ruling="Reviewed Dovator's legal retreat.")
        self.assertTrue(row["success"])
        self.assertNotIn("roll", row)

    def test_soviet_occupied_passage_distinguishes_axis_motorisation_and_omsbon_support(self):
        view = self.view
        start = self.key
        site = next(iter(view.movement_neighbors(start, {})))[0]
        soviet = {"review_status": "Verified", "nationality": "Soviet Union", "counter_category": "Ground unit",
                  "unit_size": "Division", "ground": {"front": {"movement": "6"}}}
        defs = {"dovator": {**soviet, "unit_type": "Cavalry", "designation": "Dovator"},
                "partisan": {**soviet, "unit_type": "Partisan"},
                "omsbon": {**soviet, "unit_type": "Commando/Special Forces", "designation": "OMSBON 1"},
                "axis": {**soviet, "nationality": "Germany", "unit_type": "Security"}}
        enemy = {"unit_id": "axis", "type_id": "axis", "hex_key": site, "active_face": "front"}
        soviet_unit = {"unit_id": "soviet", "type_id": "dovator", "hex_key": start, "active_face": "front"}
        sf = {"unit_id": "support", "type_id": "omsbon", "hex_key": start, "active_face": "front"}
        units = {"axis": enemy, "soviet": soviet_unit}
        args = (start, site, defs, {site}, "Tactical", units)
        self.assertTrue(occupied_passage(view, soviet_unit, *args))
        defs["axis"]["unit_type"] = "Armour"
        self.assertFalse(occupied_passage(view, soviet_unit, *args))
        defs["axis"]["unit_type"] = "Security"
        soviet_unit["type_id"] = "partisan"
        with patch.object(view, "get_hex_ezoi_level", return_value="Reduced"):
            self.assertTrue(partisan_zone(view, site, defs, units))
            self.assertFalse(occupied_passage(view, soviet_unit, *args))
            units["support"] = sf
            self.assertTrue(omsbon_support(view, start, defs, units))
            self.assertTrue(occupied_passage(view, soviet_unit, *args))

    def test_dovator_spots_once_and_cannot_resume_ground_movement_after_spotting(self):
        view = self.view
        origin = self.key
        target = next(iter(view.movement_neighbors(origin, {})))[0]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Germany", unit_size="Regiment")
        catalog["definitions"][DOVATOR_COUNTER_ID] = {**base, "nationality": "Soviet Union", "unit_type": "Cavalry",
                                                    "designation": "Dovator", "unit_size": "Division"}
        path.write_text(json.dumps(catalog))
        view.hexes[target] = view.movement_hex_record(target)
        view.selected_hex_key = target
        self.place()
        view.selected_hex_key = origin
        uid = view.place_counter({"type_id": DOVATOR_COUNTER_ID, "name": "Dovator", "image_path": str(self.image)})
        view.select_unit(uid)
        self.prepare_movement_phase()
        view.turn_state.update(player_turn_index=1)
        self.assertTrue(view.begin_counter_move())
        self.assertFalse(view.finish_counter_move(target))
        self.assertIn("transit only", view.move_feedback)
        view.cancel_counter_move()
        self.assertEqual(view.units[uid]["hex_key"], origin)
        options = {"confirmed": True, "ruling": "Reviewed the adjacent enemy stack.", "recon": True}
        with self.assertRaisesRegex(ValueError, "Fog of War"):
            special_action(view, target, **options)
        view.turn_state["rules_profile"]["options"]["fog_of_war"] = "mist"
        with patch.object(view, "counter_movement_allowance", return_value=(2, "Tactical")):
            row = special_action(view, target, **options)
            self.assertEqual(row["destination"], list(target))
            with self.assertRaisesRegex(ValueError, "already spotted"):
                special_action(view, target, **options)
        context = {"definitions": view.load_unit_definitions_lookup(), "mode": "Tactical", "ezoi": {},
                   "allow_occupied_passage": True}
        _, _, reason = view.movement_edge_cost(view.units[uid], origin, target, 0, context)
        self.assertIn("finished movement", reason)
        self.assertTrue(view.undo_counter_action())

    def test_commando_retreat_into_empty_enemy_zoi_saves_and_replays(self):
        view = self.view
        target = view.canonical_hex_key(("Map 5", "HP-A", 10, 44))
        neighbors = [key for key, _ in view.movement_neighbors(target, {})]
        origin, empty, occupied = neighbors[:3]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Germany", unit_size="Regiment")
        catalog["definitions"]["commando"] = {**base, "unit_type": "Commando/Special Forces", "nationality": "Soviet Union"}
        catalog["definitions"]["resident"] = {**base, "nationality": "Soviet Union"}
        path.write_text(json.dumps(catalog))
        for site, side in ((target, "allied"), (origin, "axis"), (occupied, "allied")):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": side}
        self.review_attack_fixture(target, origin, empty, occupied)
        view.selected_hex_key = target
        commando = view.place_counter({"type_id": "commando", "name": "Commando", "image_path": str(self.image)})
        view.selected_hex_key = occupied
        view.place_counter({"type_id": "resident", "name": "Resident", "image_path": str(self.image)})
        view.selected_hex_key = origin
        attacker = self.place()
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        view.select_unit(attacker)
        view.declare_selected_ground_attack(target)
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        attack_id = pending_ground_attacks(view.turn_state)[0]["attack_id"]
        with (patch.object(view, "get_hex_ezoi_level", return_value="Full"),
              patch.object(view, "movement_edge_cost", side_effect=lambda unit, start, end, side, ctx:
                           (1, False, "") if end in (empty, occupied) else (None, False, "Cannot enter hex: blocked"))):
            plan = view.plan_combat_retreat(attack_id)
            choices = plan.choices(commando)
            self.assertEqual([(step.destination, step.effect) for step in choices], [(empty, "commando retreat")])
            plan.choose(commando, choices[0])
        view.apply_combat_retreat(plan)
        self.assertEqual(view.units[commando]["hex_key"], empty)
        self.assertEqual(view.action_history["entries"][-1]["payload"]["counter_changes"][0]["effects"], ["commando retreat"])
        self.assertTrue(view.undo_counter_action())
        save = self.root / "commando-retreat.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.units[commando]["hex_key"], target)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[commando]["hex_key"], empty)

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

    def test_mountain_and_light_infantry_use_terrain_and_attacking_sp_in_the_preview(self):
        view = self.view
        origin, target = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (43, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Germany", unit_size="Regiment")
        base["ground"]["front"].update(format="Combined combat strength / movement", combat_strength="4")
        catalog["definitions"]["mountain"] = {**base, "faces": {"front": {"descriptors": ["Mountain"]}}}
        catalog["definitions"]["light"] = {**base, "unit_type": "Light Infantry"}
        catalog["definitions"]["defender"] = {**base, "nationality": "Soviet Union"}
        path.write_text(json.dumps(catalog))
        self.review_attack_fixture(target, origin)
        for site in (target, origin):
            view.hexes[site] = view.movement_hex_record(site)
        view.selected_hex_key = target
        view.place_counter({"type_id": "defender", "name": "Defender", "image_path": str(self.image)})
        view.selected_hex_key = origin
        mountain, light, regular = [
            view.place_counter({"type_id": kind, "name": kind, "image_path": str(self.image)})
            for kind in ("mountain", "light", "same-type")
        ]
        side = next(side for key, side in view.movement_neighbors(target, {}) if key == origin)
        props = view.map_definitions[target]
        edge = props["hexsides"][str(side)]
        edge.update(fortification="None")
        weather_value = {"weather": "G", "temperature": "C", "frozen_tier": 0, "combat_drm": 0}
        attack = {"attack_id": "test-infantry", "target_hex": list(target), "attacker_ids": [mountain]}
        edges = dict.fromkeys((mountain, light, regular), side)
        with (patch.object(view, "evaluate_hex_weather", return_value={"value": weather_value}),
              patch.object(view, "ground_supply_status", return_value="Offensive")):
            props["terrain"] = ["Mountain"]
            result = view.ground_combat_factors(attack, edges=edges)
            self.assertEqual(result.attack, 6)
            self.assertIn(("Mountain troop majority", 2), result.modifiers)
            self.assertIn(("Mountains/Desert Mtn", -2), result.modifiers)
            props["terrain"] = ["Hills", "Woods"]
            edge["waterway"] = "Major River"
            result = view.ground_combat_factors(attack, edges=edges)
            self.assertEqual(result.attack, 3)
            self.assertIn(("Mountain troop majority", 2), result.modifiers)
            result = view.ground_combat_factors({**attack, "attacker_ids": [mountain, regular]}, edges=edges)
            self.assertNotIn(("Mountain troop majority", 2), result.modifiers)
            props["terrain"] = ["Hills"]
            edge.update(waterway="None", escarpment="Present", higher_ground="This hex")
            weather_value["weather"] = "P"
            light_attack = {**attack, "attacker_ids": [light]}
            result = view.ground_combat_factors(light_attack, edges=edges)
            self.assertEqual(result.attack, Fraction(15, 4))
            self.assertIn(("strongest hexside", -1), result.modifiers)
            self.assertIn(("Light Infantry majority", 2), result.modifiers)
            edge["higher_ground"] = "Neighbor hex"
            self.assertEqual(view.ground_combat_factors(light_attack, edges=edges).attack, 4)
            edge["higher_ground"] = "Unknown"
            self.assertFalse(view.ground_combat_factors(light_attack, edges=edges).attack_crossings_known)

    def test_cavalry_and_automatic_weapons_use_reviewed_ground_composition(self):
        view = self.view
        origin, target = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (43, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base["ground"]["front"].update(format="Combined combat strength / movement", combat_strength="2")
        for key, kind, nation in (("same-type", "Cavalry", "Germany"), ("armour", "Armour", "Germany"),
                                  ("mg", "Machine Gun", "Soviet Union"),
                                  ("aa", "Light Antiaircraft", "Soviet Union"),
                                  ("infantry", "Infantry", "Soviet Union")):
            catalog["definitions"][key] = {**base, "unit_type": kind, "unit_size": "Regiment", "nationality": nation}
        path.write_text(json.dumps(catalog))
        self.review_attack_fixture(target, origin)
        units = {}
        for key, side, types in ((origin, "axis", ("same-type", "armour", "armour", "armour", "armour")),
                                 (target, "allied", ("mg", "aa", "infantry"))):
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": side}
            view.selected_hex_key = key
            units[side] = [view.place_counter({"type_id": kind, "name": kind, "image_path": str(self.image)}) for kind in types]
        weather = {"value": {"weather": "G", "temperature": "C", "frozen_tier": 0, "combat_drm": 0}}
        attack = {"attack_id": "test-composition", "target_hex": list(target), "attacker_ids": units["axis"][:4]}
        edges = {uid: next(side for key, side in view.movement_neighbors(target, {}) if key == origin)
                 for uid in units["axis"]}
        with (patch("maps.map_view.terrain_combat_factor", return_value=Fraction(1)),
              patch.object(view, "evaluate_hex_weather", return_value=weather),
              patch.object(view, "ground_supply_status", return_value="Offensive")):
            result = view.ground_combat_factors(attack, edges=edges)
            self.assertEqual((result.attack, result.defence), (9, 8))
            smaller_share = view.ground_combat_factors({**attack, "attacker_ids": units["axis"]}, edges=edges)
            self.assertEqual((smaller_share.attack, smaller_share.defence), (11, 6))
            definitions = view.load_unit_definitions_lookup()
            for change in ({"unit_size": "Division"}, {"unit_type": "Artillery"}):
                changed = {**definitions, "infantry": {**definitions["infantry"], **change}}
                with patch.object(view, "load_unit_definitions_lookup", return_value=changed):
                    self.assertEqual(view.ground_combat_factors(attack, edges=edges).attack, 8)

    def test_regular_and_commando_surprise_change_crt_and_record_only_one_roll(self):
        view = self.view
        origin, target = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (43, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Germany", unit_size="Regiment")
        base["ground"]["front"].update(format="Combined combat strength / movement", combat_strength="2")
        catalog["definitions"]["commando"] = {**base, "unit_type": "Commando/Special Forces", "unit_size": "Battalion"}
        catalog["definitions"]["defender"] = {**base, "nationality": "Soviet Union"}
        path.write_text(json.dumps(catalog))
        self.review_attack_fixture(target, origin)
        for site in (target, origin):
            view.hexes[site] = view.movement_hex_record(site)
        view.selected_hex_key = target
        view.place_counter({"type_id": "defender", "name": "Defender", "image_path": str(self.image)})
        view.selected_hex_key = origin
        infantry = self.place()
        commando = view.place_counter({"type_id": "commando", "name": "Commando", "image_path": str(self.image)})
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        view.select_unit(infantry)
        view.declare_selected_ground_attack(target)
        before_commando = copy.deepcopy(view.action_history)
        before_turn = copy.deepcopy(view.turn_state)
        view.select_unit(commando)
        view.declare_selected_ground_attack(target)
        attack = pending_ground_attacks(view.turn_state)[0]
        self.assertEqual(ground_surprise_plan(view, {**attack, "attacker_ids": [commando]}), ({commando: "1/2"}, True, 5))
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        row = resolve_ground_surprise(view, attack["attack_id"], manual_faces=[5])
        self.assertEqual((row["modifier"], row["combat_drm"]), (1, 0))
        self.assertTrue(view.undo_counter_action())
        row = resolve_ground_surprise(view, attack["attack_id"], manual_faces=[6])
        self.assertEqual(row["combat_drm"], 2)
        self.assertIn(("commando tactical surprise", 2), view.ground_combat_factors(attack).modifiers)
        with self.assertRaisesRegex(ValueError, "already rolled"):
            resolve_ground_surprise(view, attack["attack_id"], manual_faces=[8])
        save = self.root / "ground-surprise.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertIn(("commando tactical surprise", 2), view.ground_combat_factors(attack).modifiers)
        view.action_history, view.turn_state = before_commando, before_turn
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        attack = pending_ground_attacks(view.turn_state)[0]
        row = resolve_ground_surprise(view, attack["attack_id"], manual_faces=[6])
        self.assertEqual((row["modifier"], row["combat_drm"]), (0, -4))
        self.assertIn(("ground tactical surprise", -4), view.ground_combat_factors(attack).modifiers)

    def test_omsbon_gets_its_national_tactical_surprise_bonus(self):
        view = self.view
        origin, target = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (43, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Germany", unit_size="Regiment")
        base["ground"]["front"].update(format="Combined combat strength / movement", combat_strength="2")
        catalog["definitions"]["omsbon"] = {
            **base, "nationality": "Soviet Union", "unit_type": "Commando/Special Forces", "unit_size": "Battalion",
            "designation": "OMSBON-1",
        }
        path.write_text(json.dumps(catalog))
        self.review_attack_fixture(target, origin)
        for site in (target, origin):
            view.hexes[site] = view.movement_hex_record(site)
        view.selected_hex_key = target
        self.place()
        view.selected_hex_key = origin
        commando = view.place_counter({"type_id": "omsbon", "name": "OMSBON-1", "image_path": str(self.image)})
        view.turn_state.update(at_game_turn_start=False, player_turn_index=1)
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        view.select_unit(commando)
        view.declare_selected_ground_attack(target)
        attack = pending_ground_attacks(view.turn_state)[0]
        self.assertEqual(ground_surprise_plan(view, attack), ({commando: "1/2"}, True, 6))
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        row = resolve_ground_surprise(view, attack["attack_id"], manual_faces=[1])
        self.assertEqual((row["omsbon"], row["modifier"], row["combat_drm"]), ([commando], 6, 2))
        save = self.root / "omsbon-surprise.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertIn(("commando tactical surprise", 2), view.ground_combat_factors(attack).modifiers)

    def test_dovator_keeps_offensive_supply_and_ignores_axis_zoi_during_ground_movement(self):
        view = self.view
        origin = self.key
        destination, side = next(iter(view.movement_neighbors(origin, {})))
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Soviet Union", unit_type="Cavalry", unit_size="Division")
        catalog["definitions"][DOVATOR_COUNTER_ID] = {**base, "designation": "Cavalry Division Dovator"}
        path.write_text(json.dumps(catalog))
        normal = self.place()
        special = view.place_counter({"type_id": DOVATOR_COUNTER_ID, "name": "Dovator", "image_path": str(self.image)})
        self.prepare_movement_phase()
        self.review_attack_fixture(destination, origin)
        self.assertEqual(view.ground_supply_status(view.units[special]), "Offensive")
        self.assertIsNone(view.ground_supply_status(view.units[normal]))
        for key in (origin, destination):
            view.map_definitions[key].update(surface="Land")
        shared = {"definitions": view.load_unit_definitions_lookup(), "mode": "Tactical",
                  "unit_side": "allied", "enemy_ground_hexes": set()}
        ordinary = view.movement_edge_cost(
            view.units[normal], origin, destination, side, {**shared, "ezoi": {origin: "Full", destination: "None"}},
        )
        dovator = view.movement_edge_cost(
            view.units[special], origin, destination, side, {**shared, "ezoi": {origin: "Full", destination: "None"}},
        )
        self.assertIsNotNone(ordinary[0])
        self.assertEqual(ordinary[0] - dovator[0], 4)

    def test_opening_pocket_surrender_checks_the_connected_perimeter_and_removes_only_isolated_soviets(self):
        view = self.view
        origin = self.key
        ally = next(iter(view.movement_neighbors(origin, {})))[0]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Soviet Union", unit_size="Division")
        catalog["definitions"]["axis"] = {**base, "nationality": "Germany"}
        path.write_text(json.dumps(catalog))
        self.prepare_movement_phase()
        view.campaign_metadata["opening_setup"] = {"stage": "complete", "fortified_regions": {}}
        isolated = self.place()
        view.set_ground_supply(isolated, "U1")
        view.hexes[ally] = view.movement_hex_record(ally)
        view.selected_hex_key = ally
        protected = self.place()
        view.set_ground_supply(protected, "General")
        adjacent = {key for key, _ in view.movement_neighbors(origin, {})}
        ally_boundary = {key for key, _ in view.movement_neighbors(ally, {})} - adjacent - {origin}
        escape = sorted(ally_boundary)[0]
        ring = (adjacent | ally_boundary) - {origin, ally}
        for site in sorted(ring - {escape}):
            view.hexes[site] = view.movement_hex_record(site)
            view.selected_hex_key = site
            view.place_counter({"type_id": "axis", "name": "Axis ring", "image_path": str(self.image)})
        options = {"confirmed": True, "ruling": "Reviewed isolated stack and the encircling force."}
        with patch.object(view, "get_hex_ezoi_level", return_value="None"):
            with self.assertRaisesRegex(ValueError, "outside Axis"):
                surrender_opening_pocket(view, origin, **options)
        with patch.object(view, "get_hex_ezoi_level", return_value="Reduced"):
            row = surrender_opening_pocket(view, origin, **options)
        self.assertEqual(set(map(tuple, row["group"])), {origin, ally})
        self.assertEqual(len(row["counter_changes"]), 1)
        self.assertNotIn(isolated, view.units)
        self.assertIn(protected, view.units)
        save = self.root / "opening-surrender.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertIn(isolated, view.units)
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn(isolated, view.units)

    def test_guided_invasion_ground_shock_uses_artillery_cover_and_dated_stacking_zoi_and_pursuit(self):
        view = self.view
        target = self.key
        origin = next(iter(view.movement_neighbors(target, {})))[0]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base["ground"]["front"].update(format="Combined combat strength / movement", combat_strength="6")
        base["unit_size"] = "Division"
        soviet = {**base, "nationality": "Soviet Union", "unit_type": "Infantry", "unit_size": "Division"}
        gun = {**soviet, "unit_type": "Artillery", "unit_size": "Brigade"}
        gun["ground"] = {**gun["ground"], "front": {**gun["ground"]["front"], "combat_strength": "0"}}
        catalog["definitions"].update({
            "axis": {**base, "nationality": "Germany"}, "soviet": soviet, "gun": gun,
            "army": {**soviet, "unit_type": "Army HQ"}, "brigade": {**soviet, "unit_size": "Brigade"},
        })
        path.write_text(json.dumps(catalog))
        view.hexes[origin] = view.movement_hex_record(origin)

        def place_at(key, type_id):
            view.selected_hex_key = key
            uid = view.place_counter({"type_id": type_id, "name": type_id, "image_path": str(self.image)})
            view.set_ground_supply(uid, "General")
            return uid

        self.prepare_movement_phase()
        self.review_attack_fixture(target, origin)
        attacker = place_at(origin, "axis")
        defender = place_at(target, "soviet")
        attack = {"target_hex": list(target), "attacker_ids": [attacker], "attack_id": "opening-shock-test"}
        ordinary = view.ground_combat_factors(attack).defence
        view.campaign_metadata["opening_setup"] = {"stage": "complete", "fortified_regions": {}}
        self.assertEqual(view.ground_combat_factors(attack).defence, ordinary * Fraction(3, 8))
        self.assertEqual(view.projected_hex_zoi(target, "allied", None, None, None), "Reduced")
        self.assertEqual(view.pursuit_allowance_for_unit(view.units[defender])["status"], "prohibited")
        view.map_definitions[target]["weather_zone"] = "A"
        self.assertEqual(view.projected_hex_zoi(target, "allied", None, None, None), "Full")
        view.map_definitions[target]["weather_zone"] = "CC"
        place_at(target, "gun")
        self.assertEqual(view.ground_combat_factors(attack).defence, ordinary * Fraction(3, 4))
        self.assertEqual(view.evaluate_selected_hex_stacking(target)["value"]["normal_limit"], "12")
        view.map_definitions[target]["settlement"] = {"type": "Major City"}
        self.assertEqual(view.evaluate_selected_hex_stacking(target)["value"]["normal_limit"], "16")
        place_at(target, "army")
        self.assertEqual(view.evaluate_selected_hex_stacking(target)["value"]["normal_limit"], "20")
        view.turn_state.update(game_turn=2, month=7, half="I")
        self.assertEqual(view.evaluate_selected_hex_stacking(target)["value"]["normal_limit"], "22")
        self.assertEqual(view.pursuit_allowance_for_unit(view.units[defender])["status"], "prohibited")
        brigade = place_at(origin, "brigade")
        self.assertEqual(view.projected_hex_zoi(origin, "allied", {brigade: view.units[brigade]}, None, None), "Reduced")
        view.turn_state.update(game_turn=4, month=8, half="I")
        view.set_ground_supply(defender, "General")
        self.assertEqual(view.evaluate_selected_hex_stacking(target)["value"]["normal_limit"], "44")
        self.assertEqual(view.pursuit_allowance_for_unit(view.units[defender])["status"], "allowed")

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
        catalog["definitions"]["cas"] = {**base, "nationality": "Germany", "unit_size": "Squadron",
                                          "counter_category": "Air unit", "aircraft": {"front": {
                                              "aircraft_type_code": "D", "capacity_code": "N/A", "range": "8",
                                              "close_air_support": "5", "air_defense": "3", "attack_factor": "3"}}}
        catalog["definitions"]["interceptor"] = {**catalog["definitions"]["cas"], "nationality": "Soviet Union",
                                                 "aircraft": {"front": {"aircraft_type_code": "F", "capacity_code": "N/A",
                                                                        "range": "8", "attack_factor": "10", "air_defense": "5"}}}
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
        origin = neighbors[0]
        view.map_definitions.setdefault(origin, {})["surface"] = "Land"
        view.hexes[origin]["owner_side"] = "axis"
        view.selected_hex_key = origin
        base_location = {"id": on_map_location_id("airbase", origin), "kind": "airbase", "name": "CAS base",
                         "reference": "CAS base", "hex_key": list(origin), "source": {
                             "file": "Synthetic fixture", "edition": "1", "printed_page": 1, "pdf_page": 1}}
        plane = view.place_counter({"type_id": "cas", "category": "Air unit", "active_face": "front",
                                    "name": "Support squadron", "image_path": str(self.image)},
                                   opening_entry_id="cas-squadron", setup_location=base_location)
        view.hexes[target]["owner_side"] = "allied"
        view.selected_hex_key = target
        defender_base = {**base_location, "id": on_map_location_id("airbase", target), "hex_key": list(target)}
        fighter = view.place_counter({"type_id": "interceptor", "category": "Air unit", "active_face": "front",
                                      "name": "Target interceptor", "image_path": str(self.image)},
                                     opening_entry_id="interceptor", setup_location=defender_base)
        while current_substep(view.turn_state)["substep_id"] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        AirReadiness(view, origin).record("axis", [plane], 1, 0, ruling="Reviewed launch availability.")
        AirReadiness(view, target).record("allied", [fighter], 1, 0, ruling="Reviewed interception availability.")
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
        confirmed_weather = {"value": {"weather": "G", "temperature": "C", "frozen_tier": 0, "combat_drm": 0},
                             "explanation": "Confirmed fixture weather."}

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
            view.map_definitions[target]["hexsides"]["1"] = {**edge, "waterway": "Minor River"}
            while current_substep(view.turn_state)["substep_id"] != "combat_cas_and_carpet_bombing":
                view.turn_state = advance_turn_state(view.turn_state)
            cas = CloseAirSupport(view)
            row = cas.record(attack["attack_id"], "axis", {plane: "5"}, terrain_multiplier="1/2",
                             ruling="Resolved defenses; reviewed attacking support terrain factor.", manual_faces=[2])
            self.assertEqual(row["factors"], 2)
            self.assertEqual(cas_factors([{"delivered": "5", "code_t": False}], 3), 1)
            self.assertEqual(cas_factors([{"delivered": "5", "code_t": True}]), 5)
            self.assertEqual(view.ground_combat_factors(attack, edges=view.ground_attacker_edges(attack)).attack, 9)
            self.assertEqual(view.units[plane]["last_air_mission"]["kind"], "cas")
            self.assertTrue(view.undo_counter_action())
            screened = cas.record(attack["attack_id"], "axis", {plane: "5"}, terrain_multiplier="1",
                                  ruling="Reviewed fighter defenses.", defense={"interceptions": {plane: fighter}},
                                  defense_faces=[7])
            self.assertEqual(screened["factors"], 0)
            self.assertNotIn(plane, view.units)
            self.assertEqual(view.units[fighter]["last_air_mission"]["kind"], "interception")
            self.assertTrue(view.undo_counter_action())
            dispersed = cas.record(attack["attack_id"], "axis", {plane: "5"}, terrain_multiplier="1",
                                   ruling="Reviewed target AA.", defense={"aa": 20},
                                   defense_faces=[4], manual_faces=[7])
            self.assertEqual(dispersed["loads"][0]["delivered"], "3")
            self.assertEqual(dispersed["factors"], 1)
            self.assertTrue(view.undo_counter_action())
            self.assertNotIn("last_air_mission", view.units[plane])
            save = self.root / "cas-review.json"
            view.save_campaign(save)
            with patch.object(view, "load_campaign", side_effect=self.load_maps):
                view.load_campaign_save(save, self.root)
            with patch.object(view.dice_service, "roll", side_effect=AssertionError("History must not reroll")):
                self.assertTrue(view.redo_counter_action())
            self.assertEqual(view.units[plane]["last_air_mission"]["kind"], "cas")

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

    def test_coastal_artillery_requires_a_turn_to_emplace_and_release(self):
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"].update(unit_type="Artillery", nationality="Germany", ground={
            "front": {"format": "Combined combat strength / movement", "movement": "6"},
            "back": {"format": "Coastal defense", "cd_level": "3", "cd_long": "2"},
        })
        path.write_text(json.dumps(catalog))
        view = self.view
        view.hexes[self.key]["owner_side"] = "axis"
        view.map_definitions[self.key]["surface"] = "Mixed land/water"
        uid = self.place()

        def initial_admin(game_turn):
            while (view.turn_state["game_turn"] != game_turn or phasing_side(view.turn_state) != "axis"
                   or current_substep(view.turn_state)["substep_id"] != "initial_administration"):
                self.assertLessEqual(view.turn_state["game_turn"], game_turn)
                view.turn_state = advance_turn_state(view.turn_state)
            view.select_unit(uid)

        initial_admin(1)
        self.inspector.refresh()
        self.assertTrue(self.inspector.coastal_artillery_button.isEnabled())
        self.assertFalse(view.flip_selected_counter())
        self.inspector.coastal_artillery_button.click()
        self.assertEqual(view.units[uid]["coastal_emplacement"], {"state": "emplacing", "ready_turn": 2})
        self.assertIn("un-emplacing", view.move_unavailable_reason())
        service = CoastalArtillery(view)
        with self.assertRaisesRegex(ValueError, "ready on game turn 2"):
            service.record(uid)
        naval_support = {"payload": {"side": "allied"}}
        self.assertNotIn(uid, CoastalDefence(view).batteries(naval_support))

        initial_admin(2)
        service.record(uid)
        self.assertEqual(view.units[uid]["active_face"], "back")
        self.assertEqual(view.units[uid]["coastal_emplacement"], {"state": "emplaced"})
        self.assertIn(uid, CoastalDefence(view).batteries(naval_support))
        service.record(uid)
        self.assertNotIn(uid, CoastalDefence(view).batteries(naval_support))
        self.assertEqual(view.units[uid]["coastal_emplacement"], {"state": "unemplacing", "ready_turn": 3})
        with self.assertRaisesRegex(ValueError, "ready on game turn 3"):
            service.record(uid)

        initial_admin(3)
        service.record(uid)
        self.assertEqual(view.units[uid]["active_face"], "front")
        self.assertNotIn("coastal_emplacement", view.units[uid])
        self.assertNotIn("un-emplacing", view.move_unavailable_reason())
        self.assertTrue(view.undo_counter_action())
        save = self.root / "coastal-artillery.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.units[uid]["coastal_emplacement"]["state"], "unemplacing")
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[uid]["active_face"], "front")
        self.assertNotIn("coastal_emplacement", view.units[uid])
        self.assertEqual(view.units[uid]["hex_key"], self.key)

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

    def test_opening_soviet_reaction_requires_a_legal_step_toward_the_nearest_axis_force(self):
        view = self.view
        self.prepare_movement_phase()
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Soviet Union", unit_size="Division")
        base["ground"]["front"]["movement"] = "9"
        catalog["definitions"]["axis"] = {**base, "nationality": "Germany"}
        path.write_text(json.dumps(catalog))
        def key(row):
            return view.canonical_hex_key(("Map 5", "HP-A", 10, row))
        start, axis, trigger = map(key, (40, 37, 44))
        for site in (start, axis, trigger):
            view.hexes[site] = view.movement_hex_record(site)
        view.selected_hex_key = axis
        axis_uid = view.place_counter({"type_id": "axis", "name": "Axis force", "image_path": str(self.image)})
        view.selected_hex_key = start
        unit = self.place()
        view.campaign_metadata["opening_setup"] = {"stage": "complete", "fortified_regions": {}}
        while view.movement_window()[2] != "reaction_movement":
            view.turn_state = advance_turn_state(view.turn_state)
        view.set_ground_supply(unit, "General")
        view.set_ground_supply(axis_uid, "General")
        for site in set(view.hex_distances({axis}, 1)) | {key(39), start}:
            edge = {"high_mountain": "Absent", "waterway": "None", "escarpment": "Absent"}
            view.map_definitions.setdefault(site, {"review_status": "Verified", "terrain": ["Clear"],
                                                   "weather_zone": "CC"})["hexsides"] = {str(i): edge.copy() for i in range(6)}
        view.turn_state["cleared_overruns"] = [list(trigger)]
        definitions = view.load_unit_definitions_lookup()
        self.assertEqual(view.reaction_targets(view.units[unit], definitions), {axis: 3})
        with self.assertRaisesRegex(ValueError, "Finish mandatory Soviet Reaction"):
            view.advance_turn_phase()
        def choose_target(_parent, _title, prompt, choices, **_kwargs):
            self.assertEqual(prompt, "Nearest Axis force")
            return choices[0], True
        with (patch("maps.map_view.QInputDialog.getItem", side_effect=choose_target),
              patch("maps.map_view.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes)):
            self.assertTrue(view.begin_counter_move())
        self.assertFalse(view.move_counter_to(key(41)))
        self.assertTrue(view.move_counter_to(key(38)), view.move_feedback)
        self.assertTrue(view.finish_counter_move())
        self.assertEqual(view.units[unit]["ground_movement"]["reaction_target"], list(axis))
        self.assertEqual(view.pending_soviet_opening_reaction(), [])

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

    def test_july_axis_shock_spends_an_overrun_without_clearing_a_small_defender(self):
        source, target, attacker, defender = self.prepare_ground_overrun("movement_ground_and_air")
        view = self.view
        view.campaign_metadata["opening_setup"] = {"stage": "complete", "fortified_regions": {}}
        view.turn_state.update(game_turn=2, month=7, half="I")
        path = self.root / "assets/counters/unit_definitions.json"
        catalog = json.loads(path.read_text())
        catalog["definitions"]["defender"]["unit_size"] = "Brigade"
        path.write_text(json.dumps(catalog))
        view.set_ground_supply(attacker, "Offensive")
        view.set_ground_supply(defender, "General")
        options = {"attack_values": {attacker: "6"}, "defence": "1", "fort": 0,
                   "exceptions_reviewed": True, "july_shock": True}
        view.map_definitions[target]["weather_zone"] = "A"
        with self.assertRaisesRegex(ValueError, "outside Zone A"):
            GroundOverrun(view, target, [attacker], **options)
        view.map_definitions[target]["weather_zone"] = "CC"
        plan = GroundOverrun(view, target, [attacker], **options)
        self.assertEqual((plan.odds, plan.loss_odds, plan.defenders_hold), (6, 10, True))
        roll = view.dice_service.roll("percentile", manual_faces=[8, 6], purpose="July overrun")
        self.assertEqual(plan.losses(roll), (0, False))
        view.apply_ground_overrun(plan, roll, {})
        self.assertEqual(view.units[attacker]["hex_key"], source)
        self.assertEqual(view.units[defender]["hex_key"], target)
        self.assertEqual(view.movement_points_spent(view.units[attacker]), 7)
        self.assertNotIn(list(target), view.turn_state.get("cleared_overruns", []))
        event = view.action_history["entries"][-1]
        with self.assertRaisesRegex(ValueError, "four July"):
            opening_shock_usage([event] * 5)
        save = self.root / "july-overrun.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.movement_points_spent(view.units[attacker]), 0)
        self.assertTrue(view.redo_counter_action())

    def test_first_turn_axis_shock_overrun_uses_twelve_to_one_without_attacker_losses(self):
        source, target, attacker, defender = self.prepare_ground_overrun("movement_ground_and_air")
        view = self.view
        view.campaign_metadata["opening_setup"] = {"stage": "complete", "fortified_regions": {}}
        options = {"attack_values": {attacker: "6"}, "defence": "1", "fort": 0, "exceptions_reviewed": True}
        ordinary = GroundOverrun(view, target, [attacker], **options)
        self.assertEqual((ordinary.odds, ordinary.roll_type), (6, "percentile"))
        plan = GroundOverrun(view, target, [attacker], opening_shock=True, **options)
        self.assertEqual((plan.odds, plan.roll_type, plan.review["opening_shock_ase"]), (12, None, "4"))
        self.assertEqual(plan.costs[attacker]["surcharge"], 4)
        self.assertEqual(plan.losses(None), (0, False))
        view.apply_ground_overrun(plan, None, {})
        self.assertEqual(view.units[attacker]["hex_key"], target)
        self.assertNotIn(defender, view.units)
        event = view.action_history["entries"][-1]
        with self.assertRaisesRegex(ValueError, "already used"):
            opening_shock_usage([event, event])
        save = self.root / "opening-shock-overrun.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[attacker]["hex_key"], source)
        self.assertIn(defender, view.units)
        self.assertTrue(view.redo_counter_action())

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

    def test_ski_face_ignores_only_reduced_enemy_zoi_in_snow(self):
        self.prepare_movement_phase()
        self.write_definition()
        view = self.view
        first = self.place()
        self.place()
        unit = view.units[first]
        definitions = view.load_unit_definitions_lookup()
        definitions["same-type"]["faces"] = {"back": {"descriptors": ["Ski"]}}
        destination, side = next(iter(view.movement_neighbors(self.key, {})))

        def cost(origin_zoi, destination_zoi, mode="Tactical"):
            context = {"definitions": definitions, "mode": mode, "unit_side": "axis",
                       "enemy_ground_hexes": set(),
                       "ezoi": {self.key: origin_zoi, destination: destination_zoi}}
            return view.movement_edge_cost(unit, self.key, destination, side, context)

        view.turn_state["weather_state"] = advance_weather_state(
            default_turn_state()["weather_state"], 1, faces=[1, 9])
        unit["active_face"] = "back"
        self.assertEqual(cost("Reduced", "Reduced")[0], 1)
        self.assertEqual(cost("Reduced", "Reduced", "Operational")[0], 1)
        self.assertEqual(cost("Full", "Full")[0], 6)
        self.assertIn("Operational Movement", cost("None", "Full", "Operational")[2])
        self.assertIn("enemy influence", cost("Unknown", "Reduced")[2])
        unit["active_face"] = "front"
        self.assertEqual(cost("Reduced", "Reduced")[0] - cost("None", "None")[0], 3)

        unit["active_face"] = "back"
        view.map_definitions[self.key]["weather_zone"] = "NW"
        view.turn_state["weather_state"] = advance_weather_state(
            default_turn_state()["weather_state"], 6, faces=[1, 9])
        self.assertEqual(cost("Reduced", "Reduced")[0], 4)
        view.map_definitions[self.key]["weather_zone"] = ""
        self.assertIn("starting-hex weather", cost("Reduced", "Reduced")[2])

    def test_phase_start_stack_excludes_late_arrival_and_replays_each_cost(self):
        view = self.view
        catalog_path = self.write_definition()
        catalog = json.loads(catalog_path.read_text())
        infantry = catalog["definitions"]["same-type"]
        infantry["nationality"] = "Germany"
        catalog["definitions"]["armour"] = {**infantry, "unit_type": "Armour"}
        catalog_path.write_text(json.dumps(catalog))
        foot = self.place()
        armour = view.place_counter({"type_id": "armour", "name": "Armour", "image_path": str(self.image)})
        view.turn_state = advance_turn_state(view.turn_state)
        view.turn_state["weather_state"] = advance_weather_state(view.turn_state["weather_state"], 6, faces=[5, 1])
        while current_substep(view.turn_state)["substep_id"] != "movement_ground_and_air":
            view.advance_turn_phase()
        late = self.place()
        view.select_unit(foot)
        destination = next(iter(view.movement_neighbors(self.key, {})))[0]
        view.map_definitions[destination]["terrain"] = ["Mountain"]
        stack = StackMovement(view)
        _, quotes = stack.quotes()
        charges = {unit["unit_id"]: mp for unit, mp in quotes[destination]}
        self.assertEqual(set(charges), {foot, armour})
        self.assertNotEqual(charges[foot], charges[armour])
        stack.step(destination)
        self.assertEqual(view.units[late]["hex_key"], self.key)
        for uid in charges:
            self.assertEqual(view.units[uid]["hex_key"], destination)
            self.assertEqual(view.movement_points_spent(view.units[uid]), charges[uid])
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[foot]["hex_key"], self.key)
        self.assertEqual(view.units[armour]["hex_key"], self.key)
        self.assertTrue(view.redo_counter_action())
        save = self.root / "stack-move.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.units[armour]["hex_key"], destination)
        self.assertEqual(view.movement_points_spent(view.units[armour]), charges[armour])

    def test_eastern_mud_breakdown_keeps_rolled_effect_and_uses_infantry_movement(self):
        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        definition = catalog["definitions"]["same-type"]
        definition.update(nationality="Germany", unit_type="Armour")
        definition["ground"]["front"]["movement"] = "12"
        path.write_text(json.dumps(catalog))
        failure, success = self.place(), self.place()
        self.prepare_movement_phase()
        for faces in ([5, 6], [5, 6]):
            view.turn_state["weather_state"] = advance_weather_state(view.turn_state["weather_state"], 6, faces=faces)
        self.assertTrue(view.evaluate_hex_weather(self.key)["value"]["mud"])
        breakdown = MotorBreakdown(view)
        self.assertTrue(breakdown.needs_check(view.units[failure], self.key))
        neighbor, side = next(iter(view.movement_neighbors(self.key, {})))
        view.transport_segments[0] = {"source_key": self.key, "target_key": neighbor, "type": "High Capacity Railway"}
        self.assertFalse(breakdown.needs_check(view.units[failure], self.key))
        view.transport_segments.pop(0)
        self.assertEqual(breakdown.record(success, 6, ruling="Confirmed Eastern Front mud.", manual_faces=[5])["value"], 5)
        self.assertFalse(breakdown.needs_check(view.units[success], self.key))
        self.assertNotIn("demotorised", view.units[success])
        self.assertEqual(breakdown.record(failure, 6, ruling="Confirmed Eastern Front mud.", manual_faces=[6])["value"], 6)
        self.assertEqual(view.counter_movement_allowance(view.units[failure]), (6, "Tactical"))
        self.assertEqual(view.counter_movement_allowance(view.units[success]), (12, "Tactical"))
        context = {"definitions": view.load_unit_definitions_lookup(), "mode": "Tactical", "ezoi": {}}
        self.assertEqual(view.movement_edge_cost(view.units[failure], self.key, neighbor, side, context)[0], 4)
        self.assertEqual(view.movement_edge_cost(view.units[success], self.key, neighbor, side, context)[0], 6)
        with patch.object(view.dice_service, "roll", side_effect=AssertionError("History must not reroll")):
            self.assertTrue(view.undo_counter_action())
            self.assertNotIn("demotorised", view.units[failure])
            self.assertTrue(view.redo_counter_action())
        save = self.root / "motor-breakdown.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.units[failure]["demotorised"], {"infantry_ma": "6"})
        self.assertEqual(view.units[failure]["motor_breakdown_check"]["value"], 6)

    def test_initial_air_readiness_tracks_reviewed_capacity_and_round_trips(self):
        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        definition = catalog["definitions"]["same-type"]
        definition.update(counter_category="Air unit", nationality="Germany", unit_size="Wing",
                          faces={"back": {"unit_size_override": "Squadron"}})
        path.write_text(json.dumps(catalog))
        view.hexes[self.key]["owner_side"] = "axis"
        base = {"id": on_map_location_id("airbase", self.key), "kind": "airbase", "name": "Test Airfield",
                "reference": "Test Airfield", "hex_key": list(self.key),
                "source": {"file": "Test fixture", "edition": "1", "printed_page": 1, "pdf_page": 1}}

        def place_aircraft(name, face):
            return view.place_counter({"type_id": "same-type", "name": name, "image_path": str(self.image),
                                       "category": "Air unit", "active_face": face},
                                      opening_entry_id=name, setup_location=base)

        wing = place_aircraft("Test Wing", "front")
        squadron = place_aircraft("Test Squadron", "back")
        review = AirReadiness(view, self.key)
        with self.assertRaisesRegex(ValueError, "Air Pool Balancing"):
            review.record("axis", [wing], 2, 1, ruling="Reviewed base.")
        while current_substep(view.turn_state)["substep_id"] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        view.stack_changed.emit()
        self.assertTrue(self.inspector.air_readiness_button.isEnabled())

        def use_dialog(dialog):
            dialog.capacity.setValue(2)
            dialog.hits.setValue(1)
            dialog.ruling.setText("Confirmed friendly control, Wing Allowance and operating conditions.")
            for index in range(dialog.roster.count()):
                dialog.roster.item(index).setCheckState(Qt.CheckState.Checked)
            dialog.record()
            self.assertIn("exceed", dialog.feedback.text())
            dialog.roster.item(0).setCheckState(Qt.CheckState.Unchecked)
            dialog.record()
            return dialog.result()

        with patch.object(AirReadinessDialog, "exec", use_dialog):
            self.inspector.air_readiness_button.click()
        snapshot = review.saved("axis")
        self.assertEqual(snapshot["aircraft"], [{"unit_id": squadron, "wings": "1/2"}])
        self.assertEqual(view.units[wing]["air_base"], base)
        self.assertTrue(view.undo_counter_action())
        self.assertIsNone(review.saved("axis"))
        saved = self.root / "air-readiness.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(review.saved("axis"), snapshot)
        while view.movement_window()[:2] == snapshot["player_turn"]:
            view.turn_state = advance_turn_state(view.turn_state)
        self.assertIsNone(review.saved("axis"))

    def test_river_movement_tracks_connected_edges_allowance_stacking_and_history(self):
        from game.river_movement import RiverMovement
        from game.river_movement_dialog import RiverMovementDialog

        view = self.view
        self.prepare_movement_phase()
        origin = self.key
        by_side = {direction: neighbor for neighbor, direction in view.movement_neighbors(origin, {})}
        middle, end, disconnected = (by_side[direction] for direction in (1, 2, 4))
        definition = {
            "counter_category": "Naval unit", "nationality": "Germany", "review_status": "Verified",
            "unit_type": "River Shipping Points", "naval": {"front": {"ship_type": "RSP", "capacity_code": "3"}},
        }
        for site in (origin, middle, end, disconnected):
            view.map_definitions[site].update(surface="Land", review_status="Verified")

        def mark(a, b, navigation):
            for bank, other in ((a, b), (b, a)):
                direction = dict(view.movement_neighbors(bank, {}))[other]
                view.map_definitions[bank].setdefault("hexsides", {})[str(direction)] = {
                    "waterway": "Major River", "navigation": navigation,
                }

        first, second, unrelated = [tuple(sorted((origin, site))) for site in (middle, end, disconnected)]
        for site in (middle, end, disconnected):
            mark(origin, site, "Navigable")
        uid = self.place()
        view.select_unit(uid)
        with patch.object(view, "load_unit_definitions_lookup", return_value={"same-type": definition}), \
                patch.object(view, "get_hex_ezoi_level", side_effect=lambda key, _: "Full" if key == middle else "None"):
            dialog = RiverMovementDialog(view)
            option = next(i for i in range(dialog.edge.count())
                          if dialog.edge.itemData(i) == (first, middle))
            dialog.edge.setCurrentIndex(option)
            dialog.add_step.click()
            dialog.finish.click()
            self.assertEqual(view.units[uid]["hex_key"], middle)
            view.selected_hex_key = middle
            view.select_unit(uid)
            plan = RiverMovement(view)
            self.assertEqual(plan.spent, 1)
            with self.assertRaisesRegex(ValueError, "share a corner"):
                plan.commit([(unrelated, disconnected)])
            with patch.object(view, "evaluate_hex_weather", return_value={"status": "allowed", "value": {"frozen_tier": 2}}):
                with self.assertRaisesRegex(ValueError, "Frozen rivers"):
                    plan.commit([(second, end)])
            enemy = {"counter_category": "Ground unit", "review_status": "Verified", "nationality": "Soviet Union",
                     "ground": {"front": {"format": "Combined combat strength / movement", "combat_strength": "2"}}}
            plan.definitions["enemy"] = enemy
            plan.residents[end].append({**view.units[uid], "unit_id": "enemy", "type_id": "enemy", "hex_key": end})
            with self.assertRaisesRegex(ValueError, "defence factor blocks this bank"):
                plan.commit([(second, end)])
            enemy["ground"]["front"]["combat_strength"] = "0"
            self.assertEqual(plan.quote([(second, end)])[1], 6)
            plan.residents[end].clear()
            mark(origin, end, "Unknown")
            with self.assertRaisesRegex(ValueError, "navigation evidence"):
                plan.commit([(second, end)], navigation_review=True)
            fake_resident = {**view.units[uid], "unit_id": "other-rsp", "hex_key": end}
            plan.residents[end].append(fake_resident)
            with self.assertRaisesRegex(ValueError, "At most five"):
                plan.commit([(second, end)], navigation_review=True, ruling="Reviewed navigable reach")
            plan.residents[end].clear()
            row = plan.commit([(second, end)], navigation_review=True, ruling="Reviewed navigable reach")
            self.assertEqual(Fraction(row["spent_after"]), 6)
            self.assertEqual(view.units[uid]["hex_key"], end)
            self.assertTrue(view.undo_counter_action())
            self.assertEqual(view.units[uid]["hex_key"], middle)
            saved = self.root / "river-move.json"
            view.save_campaign(saved)
            with patch.object(view, "load_campaign", side_effect=self.load_maps):
                view.load_campaign_save(saved, self.root)
            self.assertTrue(view.redo_counter_action())
            self.assertEqual(view.units[uid]["hex_key"], end)

    def test_river_flotilla_artillery_counts_for_declared_attack_once(self):
        from game.river_movement import record_river_support, river_support_factors
        from game.river_movement_dialog import RiverSupportDialog

        view = self.view
        origin = self.key
        target = next(site for site, _ in view.movement_neighbors(origin, {}))
        self.review_attack_fixture(target, origin)
        view.hexes[target] = view.movement_hex_record(target)
        for site, other in ((origin, target), (target, origin)):
            direction = dict(view.movement_neighbors(site, {}))[other]
            view.map_definitions[site].setdefault("hexsides", {}).setdefault(str(direction), {}).update(
                waterway="Minor River", navigation="Navigable")
        definitions = {"same-type": {"counter_category": "Ground unit", "nationality": "Germany",
                                     "review_status": "Verified", "unit_type": "Infantry", "unit_size": "Division",
                                     "front_image": str(self.image),
                                     "ground": {"front": {"format": "Combined combat strength / movement",
                                                          "combat_strength": "6", "movement": "6"}}},
                       "flotilla": {"counter_category": "Naval unit", "nationality": "Germany", "review_status": "Verified",
                                    "unit_type": "River Flotilla", "naval": {"front": {"ship_type": "RF"}}}}
        ground = self.place()
        flotilla = view.place_counter({"type_id": "flotilla", "name": "Flotilla", "image_path": str(self.image)})
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        before = view.turn_state
        after = declare_ground_attack(before, target, ground, "river-support-test")
        view.commit_combat_turn_action("combat_declaration", before, after, "Declared test attack")
        attack = pending_ground_attacks(view.turn_state)[0]
        view.select_unit(flotilla)
        with (patch.object(view, "load_unit_definitions_lookup", return_value=definitions),
              patch.object(view, "ground_supply_status", return_value="Offensive")):
            edges = view.ground_attacker_edges(attack)
            baseline = view.ground_combat_factors(attack, edges=edges)
            self.assertIsNotNone(baseline.attack, baseline.details)
            dialog = RiverSupportDialog(view)
            self.assertEqual(dialog.attack.currentData(), attack["attack_id"])
            dialog.record()
            supported = view.ground_combat_factors(attack, edges=edges)
            self.assertEqual(supported.attack, baseline.attack + 2)
            self.assertEqual(supported.modifiers, baseline.modifiers)
            self.assertEqual(river_support_factors(view, {**attack, "attacker_ids": []}), 0)
            with self.assertRaisesRegex(ValueError, "available River Flotilla"):
                record_river_support(view, flotilla, attack["attack_id"])
            self.assertTrue(view.undo_counter_action())
            self.assertEqual(river_support_factors(view, attack), 0)
            saved = self.root / "river-support.json"
            view.save_campaign(saved)
            with patch.object(view, "load_campaign", side_effect=self.load_maps):
                view.load_campaign_save(saved, self.root)
            self.assertTrue(view.redo_counter_action())
            self.assertEqual(river_support_factors(view, attack), 2)

    def test_river_water_reaches_check_weather_mouths_and_stopping_hex(self):
        from game.river_movement import RiverMovement

        view = self.view
        self.prepare_movement_phase()
        origin = self.key
        neighbors = {side: key for key, side in view.movement_neighbors(origin, {})}
        bank, water = neighbors[0], neighbors[1]
        exit_bank = next(key for key, _ in view.movement_neighbors(water, {}) if key not in (origin, bank))
        for site, surface in ((origin, "Land"), (bank, "Land"), (water, "Mixed land/water"), (exit_bank, "Land")):
            view.map_definitions[site].update(surface=surface, review_status="Verified")
        for one, other in ((origin, bank), (water, exit_bank)):
            for a, b in ((one, other), (other, one)):
                side = dict(view.movement_neighbors(a, {}))[b]
                view.map_definitions[a].setdefault("hexsides", {})[str(side)] = {
                    "waterway": "Minor River", "navigation": "Navigable",
                }
        definition = {"counter_category": "Naval unit", "nationality": "Germany", "review_status": "Verified",
                      "unit_type": "River Flotilla", "naval": {"front": {"ship_type": "RF"}}}
        uid = self.place()
        view.select_unit(uid)
        entry = (tuple(sorted((origin, bank))), origin)
        coastal_reach = (tuple(sorted((origin, water))), water, "Partial Sea")
        exit_leg = (tuple(sorted((water, exit_bank))), exit_bank)
        with (patch.object(view, "load_unit_definitions_lookup", return_value={"same-type": definition}),
              patch.object(view, "get_hex_ezoi_level", return_value="None"),
              patch.object(view, "evaluate_hex_weather",
                           return_value={"status": "allowed", "value": {"frozen_tier": 0, "sea_condition": "Calm"}}) as weather):
            plan = RiverMovement(view)
            with self.assertRaisesRegex(ValueError, "navigable river edge"):
                plan.quote([coastal_reach], navigation_review=True)
            with self.assertRaisesRegex(ValueError, "cannot finish"):
                plan.commit([entry, coastal_reach], navigation_review=True, ruling="Two navigable river mouths.")
            weather.return_value["value"]["sea_condition"] = "Rough"
            with self.assertRaisesRegex(ValueError, "Calm"):
                plan.quote([entry, coastal_reach, exit_leg], navigation_review=True)
            weather.return_value["value"]["sea_condition"] = "Calm"
            self.assertEqual(plan.commit([entry])["spent_after"], "1")
            row = RiverMovement(view).commit([coastal_reach, exit_leg], navigation_review=True,
                                            ruling="Two navigable river mouths.")
            self.assertEqual([s["cost"] for s in row["steps"]], ["2", "1"])
            self.assertEqual(view.units[uid]["hex_key"], exit_bank)
            self.assertTrue(view.undo_counter_action())
            self.assertTrue(view.undo_counter_action())
            view.select_unit(uid)
            view.map_definitions[water].update(surface="Water", terrain=["Lake/Sea"])
            view.map_definitions[exit_bank].update(surface="Mixed land/water")
            lake = (coastal_reach[0], water, "Full Lake")
            shore = (*exit_leg, "Partial Lake")
            plan = RiverMovement(view)
            with self.assertRaisesRegex(ValueError, "cannot finish"):
                plan.commit([lake], navigation_review=True, ruling="Reviewed Caspian shore.")
            row = plan.commit([lake, shore], navigation_review=True, ruling="Reviewed Caspian shore.")
            self.assertEqual(row["spent_after"], "4")
            saved = self.root / "river-water.json"
            view.save_campaign(saved)
            with patch.object(view, "load_campaign", side_effect=self.load_maps):
                view.load_campaign_save(saved, self.root)
            self.assertEqual(view.units[uid]["hex_key"], exit_bank)

    def test_river_ferry_uses_friendly_banks_and_shares_ground_and_river_allowances(self):
        from game.river_movement import RiverMovement
        from game.river_movement_dialog import RiverFerryDialog

        view = self.view
        self.prepare_movement_phase()
        origin = self.key
        target = next(key for key, _ in view.movement_neighbors(origin, {}))
        for site, other in ((origin, target), (target, origin)):
            direction = dict(view.movement_neighbors(site, {}))[other]
            view.map_definitions[site].update(surface="Land", review_status="Verified", terrain=["Clear"],
                                             hexsides={str(direction): {"waterway": "Minor River"}})
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "axis"}
        definitions = {"same-type": {"counter_category": "Ground unit", "nationality": "Germany", "review_status": "Verified",
                                     "unit_type": "Infantry", "unit_size": "Division", "front_image": str(self.image),
                                     "ground": {"front": {"format": "Combined combat strength / movement",
                                                          "combat_strength": "6", "movement": "6"}}},
                       "flotilla": {"counter_category": "Naval unit", "nationality": "Germany", "review_status": "Verified",
                                    "unit_type": "River Flotilla", "naval": {"front": {"ship_type": "RF"}}}}
        ground = self.place()
        ferry = view.place_counter({"type_id": "flotilla", "name": "Flotilla", "image_path": str(self.image)})
        view.select_unit(ferry)
        with (patch.object(view, "load_unit_definitions_lookup", return_value=definitions),
              patch.object(view, "ground_supply_status", return_value="Offensive"),
              patch.object(view, "get_hex_ezoi_level", return_value="None")):
            dialog = RiverFerryDialog(view)
            self.assertEqual(dialog.unit.currentData(), ground)
            self.assertEqual(dialog.destination.currentData(), target)
            dialog.evidence.setText("Verified river and land banks.")
            dialog.move_button.click()
            self.assertEqual(view.units[ground]["hex_key"], target, dialog.status.text())
            self.assertEqual(view.movement_points_spent(view.units[ground]), 1)
            self.assertEqual(view.units[ferry]["hex_key"], origin)
            self.assertTrue(view.undo_counter_action())
            view.select_unit(ferry)
            for site in (origin, target):
                view.map_definitions[site]["hexsides"].clear()
            view.map_definitions[target]["surface"] = "Mixed land/water"
            view.hexes[target]["owner_side"] = "allied"
            with self.assertRaisesRegex(ValueError, "friendly ownership"):
                RiverMovement(view).ferry(ground, target, "lake", ruling="Reviewed full lake side.")
            view.hexes[target]["owner_side"] = "axis"
            row = RiverMovement(view).ferry(ground, target, "lake", ruling="Reviewed full lake side.")
            self.assertEqual(row["spent_after"], "18")
            self.assertEqual(view.movement_points_spent(view.units[ground]), 3)
            view.selected_hex_key = origin
            view.select_unit(ferry)
            self.assertEqual(RiverMovement(view).spent, 18)
            self.assertTrue(view.undo_counter_action())
            saved = self.root / "lake-ferry.json"
            view.save_campaign(saved)
            with patch.object(view, "load_campaign", side_effect=self.load_maps):
                view.load_campaign_save(saved, self.root)
            self.assertTrue(view.redo_counter_action())
            self.assertEqual(view.movement_points_spent(view.units[ground]), 3)

    def test_river_cargo_boards_moves_and_unloads_the_same_counter(self):
        from game.river_cargo import RiverCargo
        from game.river_movement import RiverMovement
        from rules.river_battle import RIVER_DAMAGE
        from rules.river_cargo import cargo_manifest

        view = self.view
        self.prepare_movement_phase()
        origin = self.key
        target = next(site for site, _ in view.movement_neighbors(origin, {}))
        for a, b in ((origin, target), (target, origin)):
            self.review_attack_fixture(a, b)
            side = dict(view.movement_neighbors(a, {}))[b]
            view.map_definitions[a]["hexsides"][str(side)].update(waterway="Minor River", navigation="Navigable")
            view.hexes[a] = {**view.movement_hex_record(a), "owner_side": "axis"}
        definitions = {"same-type": {"counter_category": "Ground unit", "nationality": "Germany",
                                     "review_status": "Verified", "unit_type": "Infantry", "unit_size": "Regiment",
                                     "front_image": str(self.image),
                                     "ground": {"front": {"format": "Combined combat strength / movement",
                                                          "combat_strength": "3", "movement": "6"}}},
                       "flotilla": {"counter_category": "Naval unit", "nationality": "Germany", "review_status": "Verified",
                                    "unit_type": "River Flotilla", "naval": {"front": {"ship_type": "RF"}}}}
        ground = self.place()
        ferry = view.place_counter({"type_id": "flotilla", "name": "Flotilla", "image_path": str(self.image)})
        view.select_unit(ferry)
        with (patch.object(view, "load_unit_definitions_lookup", return_value=definitions),
              patch.object(view, "ground_supply_status", return_value="Offensive"),
              patch.object(view, "get_hex_ezoi_level", return_value="None")):
            row = RiverCargo(view).record("load", ground, ruling="Verified river berth and loading.")
            self.assertEqual(row["capacity"], 3)
            self.assertIsNone(view.units[ground]["hex_key"])
            self.assertEqual(view.units[ground]["naval_cargo"], f"river:{ferry}")
            history = view.action_history["entries"][:view.action_history["cursor"]]
            sink = {"kind": RIVER_DAMAGE, "payload": {"unit_id": ferry, "capacity": 0,
                    "counter_changes": [{"unit_id": ferry, "after": None}]}}
            with self.assertRaisesRegex(ValueError, "match the embarked cargo"):
                cargo_manifest([*history, sink], ferry)
            sink["payload"]["counter_changes"].append({"unit_id": ground, "after": None})
            self.assertEqual(cargo_manifest([*history, sink], ferry), {})
            RiverMovement(view).commit([(tuple(sorted((origin, target))), target)])
            self.assertIsNone(view.units[ground]["hex_key"])
            RiverCargo(view).record("unload", ground, ruling="Reviewed Clear river bank.")
            self.assertEqual(view.units[ground]["hex_key"], target)
            self.assertEqual(view.units[ground]["type_id"], "same-type")
            self.assertTrue(view.undo_counter_action())
            save = self.root / "river-cargo.json"
            view.save_campaign(save)
            with patch.object(view, "load_campaign", side_effect=self.load_maps):
                view.load_campaign_save(save, self.root)
            self.assertTrue(view.redo_counter_action())
            self.assertEqual(view.units[ground]["hex_key"], target)

    def test_rsp_supply_shares_lift_and_preserves_stock_through_reload(self):
        from game.river_cargo import RiverCargo
        from game.river_cargo_dialog import RiverCargoDialog
        from game.river_movement import RiverMovement
        from rules.river_cargo import cargo_manifest
        from rules.river_operations import RIVER_OPERATION

        view = self.view
        origin = self.key
        destination = next(site for site, _ in view.movement_neighbors(origin, {}))
        for a, b in ((origin, destination), (destination, origin)):
            self.review_attack_fixture(a, b)
            edge = dict(view.movement_neighbors(a, {}))[b]
            view.map_definitions[a]["hexsides"][str(edge)].update(waterway="Minor River", navigation="Navigable")
            view.map_definitions[a]["port"] = {"type": "General Port"}
            view.hexes[a] = {**view.movement_hex_record(a), "owner_side": "axis"}
        definitions = {"rsp": {"counter_category": "Naval unit", "nationality": "Germany", "review_status": "Verified",
                               "unit_type": "River Shipping Points", "naval": {"front": {"ship_type": "RSP", "capacity_code": "3"}}}}
        while current_substep(view.turn_state)["substep_id"] != "initial_administration":
            view.turn_state = advance_turn_state(view.turn_state)
        view.record_supply_logistics("germany", origin, "receipt", lp_thirds=1, gsp=5)
        self.prepare_movement_phase()
        lift = view.place_counter({"type_id": "rsp", "name": "RSP", "image_path": str(self.image)})
        view.select_unit(lift)
        with (patch.object(view, "load_unit_definitions_lookup", return_value=definitions),
              patch.object(view, "get_hex_ezoi_level", return_value="None")):
            dialog = RiverCargoDialog(view)
            self.assertGreaterEqual(dialog.operation.findText("Load LP or GSP stockpile"), 0)
            cargo = RiverCargo(view)
            with self.assertRaisesRegex(ValueError, "consignment"):
                cargo.record_stock("load", nation="Germany", lp_thirds=1, gsp="5", ruling="Too much freight")
            row = cargo.record_stock("load", nation="Germany", lp_thirds=1, gsp="4", ruling="Reviewed river port")
            self.assertEqual(view.supply_stock("germany", origin), (0, 1))
            stock_id = row["stock_id"]
            remaining = {**row["cargo"], "gsp": "0"}
            damage = {"kind": RIVER_OPERATION, "payload": {"hulls": {lift: {
                "before_capacity": 3, "hits": 1, "cargo_rolls": [{"faces": [0]}],
                "cargo_losses": [], "stock_losses": {stock_id: remaining}}}}}
            self.assertEqual(cargo_manifest([*view.action_history["entries"], damage], lift), {stock_id: remaining})
            cargo = RiverCargo(view)
            with self.assertRaisesRegex(ValueError, "exceed"):
                cargo.record_stock("load", nation="Germany", gsp="1", ruling="No remaining lift")
            RiverMovement(view).commit([(tuple(sorted((origin, destination))), destination)])
            RiverCargo(view).record_stock("unload", stock_id=row["stock_id"], ruling="Reviewed river port")
            self.assertEqual(view.supply_stock("germany", destination), (1, 4))
            self.assertTrue(view.undo_counter_action())
            save = self.root / "river-stock.json"
            view.save_campaign(save)
            with patch.object(view, "load_campaign", side_effect=self.load_maps):
                view.load_campaign_save(save, self.root)
            self.assertIn(row["stock_id"], cargo_manifest(view.action_history["entries"][:view.action_history["cursor"]], lift))
            self.assertEqual(view.supply_stock("germany", destination), (0, 0))
            self.assertTrue(view.redo_counter_action())
            self.assertEqual(view.supply_stock("germany", destination), (1, 4))

    def test_tactical_river_landing_requires_separate_attack(self):
        from game.river_cargo import RiverCargo

        view = self.view
        self.prepare_movement_phase()
        origin = self.key
        target = next(site for site, _ in view.movement_neighbors(origin, {}))
        follow = next(site for site, _ in view.movement_neighbors(target, {}) if site != origin)
        attacker_site = next(site for site, _ in view.movement_neighbors(follow, {}) if site not in (target, origin))
        for a, b in ((origin, target), (target, origin), (follow, attacker_site), (attacker_site, follow)):
            self.review_attack_fixture(a, b)
            view.hexes[a] = {**view.movement_hex_record(a), "owner_side": "axis" if a in (origin, attacker_site) else "allied"}
        for a, b in ((origin, target), (target, origin)):
            edge = dict(view.movement_neighbors(a, {}))[b]
            view.map_definitions[a]["hexsides"][str(edge)].update(waterway="Minor River", navigation="Navigable")
        view.map_definitions[origin]["port"] = {"type": "General Port"}
        infantry = {"counter_category": "Ground unit", "nationality": "Germany", "review_status": "Verified",
                    "unit_type": "Infantry", "unit_size": "Regiment", "front_image": str(self.image),
                    "ground": {"front": {"format": "Combined combat strength / movement", "combat_strength": "3", "movement": "6"}}}
        definitions = {"same-type": infantry, "defender": {**infantry, "nationality": "Soviet Union"},
                       "flotilla": {"counter_category": "Naval unit", "nationality": "Germany", "review_status": "Verified",
                                    "unit_type": "River Flotilla", "naval": {"front": {"ship_type": "RF"}}}}
        ground = self.place()
        lift = view.place_counter({"type_id": "flotilla", "name": "Flotilla", "image_path": str(self.image)})
        view.selected_hex_key = attacker_site
        attacker = self.place()
        view.selected_hex_key = follow
        view.place_counter({"type_id": "defender", "name": "Defender", "image_path": str(self.image)})
        view.selected_hex_key = origin
        view.select_unit(lift)
        with (patch.object(view, "load_unit_definitions_lookup", return_value=definitions),
              patch.object(view, "ground_supply_status", return_value="Offensive"),
              patch.object(view, "get_hex_ezoi_level", return_value="None")):
            RiverCargo(view).record("load", ground, ruling="Reviewed tactical approach", target=target, follow_through=follow)
            RiverCargo(view).record("land", ground, ruling="Reviewed opening of Ground Movement")
            self.assertTrue(view.overrun_movement_ended(view.units[ground]))
            while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
                view.turn_state = advance_turn_state(view.turn_state)
            with self.assertRaisesRegex(ValueError, "follow-through"):
                view.advance_turn_phase()
            view.selected_hex_key = attacker_site
            view.select_unit(attacker)
            view.declare_selected_ground_attack(follow)
            view.advance_turn_phase()
            while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
                view.turn_state = advance_turn_state(view.turn_state)
            view.selected_hex_key = origin
            view.select_unit(lift)
            with self.assertRaisesRegex(ValueError, "associated combat"):
                RiverCargo(view).record("withdraw", ground, ruling="Too early")
            attack = pending_ground_attacks(view.turn_state)[0]
            view.complete_manual_ground_combat(attack["attack_id"], "Defenders held")
            RiverCargo(view).record("withdraw", ground, ruling="Withdraw on the original flotilla")
            self.assertIsNone(view.units[ground]["hex_key"])
            self.assertTrue(view.undo_counter_action())
            self.assertEqual(view.units[ground]["hex_key"], target)

    def test_river_landing_into_occupied_hex_requires_battle_and_settles_control(self):
        from game.river_cargo import RiverCargo, finish_river_assaults

        view = self.view
        self.prepare_movement_phase()
        origin = self.key
        target = next(site for site, _ in view.movement_neighbors(origin, {}))
        for a, b in ((origin, target), (target, origin)):
            self.review_attack_fixture(a, b)
            side = dict(view.movement_neighbors(a, {}))[b]
            view.map_definitions[a]["hexsides"][str(side)].update(waterway="Minor River", navigation="Navigable")
            view.hexes[a] = {**view.movement_hex_record(a), "owner_side": "axis" if a == origin else "allied"}
        view.map_definitions[origin]["port"] = {"type": "Small Port"}
        infantry = {"counter_category": "Ground unit", "nationality": "Germany", "review_status": "Verified",
                    "unit_type": "Infantry", "unit_size": "Regiment", "front_image": str(self.image),
                    "faces": {"front": {"descriptors": ["Amphibious"]}},
                    "ground": {"front": {"format": "Combined combat strength / movement",
                                         "combat_strength": "3", "movement": "6"}}}
        definitions = {"same-type": infantry, "defender": {**infantry, "nationality": "Soviet Union"},
                       "flotilla": {"counter_category": "Naval unit", "nationality": "Germany", "review_status": "Verified",
                                    "unit_type": "River Flotilla", "naval": {"front": {"ship_type": "RF"}}}}
        ground = self.place()
        ferry = view.place_counter({"type_id": "flotilla", "name": "Flotilla", "image_path": str(self.image)})
        view.selected_hex_key = target
        view.place_counter({"type_id": "defender", "name": "Defender", "image_path": str(self.image)})
        view.selected_hex_key = origin
        view.select_unit(ferry)
        with (patch.object(view, "load_unit_definitions_lookup", return_value=definitions),
              patch.object(view, "ground_supply_status", return_value="Offensive"),
              patch.object(view, "get_hex_ezoi_level", return_value="None")):
            RiverCargo(view).record("load", ground, ruling="Reviewed D-Day and training.", target=target)
            RiverCargo(view).record("land", ground, ruling="Reviewed landing shore and opening of Ground Movement.")
            self.assertEqual(view.movement_points_spent(view.units[ground]), 4)
            self.assertEqual(view.units[ground]["hex_key"], target)
            self.assertTrue(view.overrun_movement_ended(view.units[ground]))
            save = self.root / "river-landing.json"
            view.save_campaign(save)
            with patch.object(view, "load_campaign", side_effect=self.load_maps):
                view.load_campaign_save(save, self.root)
            self.assertEqual(view.units[ground]["river_landing"]["target"], list(target))
            while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
                view.turn_state = advance_turn_state(view.turn_state)
            with self.assertRaisesRegex(ValueError, "occupied-hex river assault"):
                view.advance_turn_phase()
            view.selected_hex_key = target
            view.select_unit(ground)
            self.assertEqual(view.ground_attack_targets(), [target])
            view.declare_selected_ground_attack(target)
            attack = pending_ground_attacks(view.turn_state)[0]
            factors = view.ground_combat_factors(attack, edges=view.ground_attacker_edges(attack))
            self.assertTrue(any("doubles its river assault strength" in line for line in factors.details))
            while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
                view.turn_state = advance_turn_state(view.turn_state)
            view.complete_manual_ground_combat(attack["attack_id"], "Defenders held.")
            finish_river_assaults(view)
            self.assertNotIn(ground, view.units)
            self.assertEqual(view.hexes[target]["owner_side"], "allied")
            self.assertTrue(view.undo_counter_action())
            self.assertEqual(view.units[ground]["hex_key"], target)

    def test_river_defence_hull_damage_and_one_turn_repair(self):
        from game.action_history import river_hull_history
        from game.river_battle import RiverBattle
        from rules.river_movement import RIVER_SUPPORT

        view = self.view
        origin = self.key
        target = next(site for site, _ in view.movement_neighbors(origin, {}))
        self.review_attack_fixture(target, origin)
        view.hexes[target] = {**view.movement_hex_record(target), "owner_side": "allied"}
        attacker = self.place()
        view.selected_hex_key = target
        defender = view.place_counter({"type_id": "river-defender", "name": "River defender", "image_path": str(self.image)})
        view.selected_hex_key = origin
        view.select_unit(attacker)
        infantry = {"counter_category": "Ground unit", "nationality": "Germany", "review_status": "Verified",
                    "unit_type": "Infantry", "unit_size": "Regiment", "front_image": str(self.image),
                    "ground": {"front": {"format": "Combined combat strength / movement",
                                         "combat_strength": "6", "movement": "6"}}}
        flotilla = {"counter_category": "Naval unit", "nationality": "Soviet Union", "review_status": "Verified",
                    "unit_type": "River Flotilla", "naval": {"front": {"ship_type": "RF"}}}
        definitions = {"same-type": infantry, "river-defender": flotilla}
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        with (patch.object(view, "load_unit_definitions_lookup", return_value=definitions),
              patch.object(view, "ground_supply_status", return_value="Offensive")):
            self.assertIn(target, view.ground_attack_targets())
            view.declare_selected_ground_attack(target)
            attack = pending_ground_attacks(view.turn_state)[0]
            edges = view.ground_attacker_edges(attack)
            against_flotilla = view.ground_combat_factors(attack, edges=edges)
            self.assertEqual(against_flotilla.defence, 2)
            definitions["river-defender"] = {**flotilla, "unit_type": "River Shipping Points",
                                             "naval": {"front": {"ship_type": "RSP", "capacity_code": "1"}}}
            against_rsp = view.ground_combat_factors(attack, edges=edges)
            self.assertEqual(against_rsp.defence, 1)
            self.assertEqual(against_rsp.attack, 2 * against_flotilla.attack)
            definitions["river-defender"] = flotilla
            while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
                view.turn_state = advance_turn_state(view.turn_state)
            view.select_unit(defender)
            with self.assertRaisesRegex(ValueError, "declared ground attack"):
                RiverBattle(view).record_damage("unrelated-attack", "H", [], ruling="Ground battle result")
            damage = RiverBattle(view).record_damage(attack["attack_id"], "H", [], ruling="Ground battle result")
            view.complete_manual_ground_combat(attack["attack_id"], "Half damage to the flotilla.")
            self.assertEqual(damage["capacity"], 1)
            self.assertEqual(view.units[defender]["naval_hits"], 2)
            self.assertEqual(view.ground_combat_factors(attack, edges=edges).defence, 1)
            view.select_unit(defender)
            with self.assertRaisesRegex(ValueError, "once per declared"):
                RiverBattle(view).record_damage(attack["attack_id"], "Q", [], ruling="Duplicate")
            while (phasing_side(view.turn_state) != "allied"
                   or current_substep(view.turn_state)["substep_id"] != "initial_administration"):
                view.turn_state = advance_turn_state(view.turn_state)
            view.map_definitions[target]["settlement"] = {"type": "Town", "name": "Test town"}
            for a, b in ((target, origin), (origin, target)):
                side = dict(view.movement_neighbors(a, {}))[b]
                edge = view.map_definitions[a].setdefault("hexsides", {}).setdefault(str(side), {})
                edge.update(waterway="Minor River", navigation="Navigable")
            self.assertEqual(RiverBattle(view).record_repair(ruling="Friendly river town")["operation"], "start")
            view.select_unit(defender)
            with self.assertRaisesRegex(ValueError, "full idle Game Turn"):
                RiverBattle(view).record_repair(ruling="Too early")
            history = view.action_history["entries"][:view.action_history["cursor"]]
            self.assertIn(defender, river_hull_history(history))
            support = {"kind": RIVER_SUPPORT, "payload": {"unit_id": defender, "counter_changes": []}}
            self.assertNotIn(defender, river_hull_history([*history, support]))
            view.turn_state = {**view.turn_state, "game_turn": view.turn_state["game_turn"] + 1}
            self.assertEqual(RiverBattle(view).record_repair(ruling="Remained idle")["operation"], "finish")
            self.assertEqual(view.units[defender]["naval_hits"], 1)
            self.assertTrue(view.undo_counter_action())
            self.assertEqual(view.units[defender]["naval_hits"], 2)
            self.assertTrue(view.redo_counter_action())
            self.assertEqual(view.units[defender]["naval_hits"], 1)
            saved = self.root / "river-hull.json"
            view.save_campaign(saved)
            with patch.object(view, "load_campaign", side_effect=self.load_maps):
                view.load_campaign_save(saved, self.root)
            self.assertEqual(view.units[defender]["naval_hits"], 1)

    def test_river_only_retreat_forced_entry_and_authorized_rsp_rebuild(self):
        from game.river_operations import RiverOperations
        from rules.river_operations import RSP_POOL

        view = self.view
        origin = self.key
        target = next(site for site, _ in view.movement_neighbors(origin, {}))
        retreat, inland = [site for site, _ in view.movement_neighbors(target, {}) if site != origin][:2]
        self.review_attack_fixture(target, origin, retreat, inland)
        for site in (target, retreat):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "allied"}
        for a, b in ((origin, target), (target, retreat)):
            for left, right in ((a, b), (b, a)):
                edge = dict(view.movement_neighbors(left, {}))[right]
                view.map_definitions[left].setdefault("hexsides", {}).setdefault(str(edge), {}).update(
                    waterway="Minor River", navigation="Navigable")
        view.map_definitions[retreat]["port"] = {"type": "General Port"}
        definitions = {
            "same-type": {"counter_category": "Ground unit", "nationality": "Germany", "review_status": "Verified",
                          "unit_type": "Infantry", "unit_size": "Regiment", "front_image": str(self.image),
                          "ground": {"front": {"format": "Combined combat strength / movement", "combat_strength": "6", "movement": "6"}}},
            "rf": {"counter_category": "Naval unit", "nationality": "Soviet Union", "review_status": "Verified",
                   "unit_type": "River Flotilla", "naval": {"front": {"ship_type": "RF"}}},
            "rsp": {"counter_category": "Naval unit", "nationality": "Soviet Union", "review_status": "Verified",
                    "unit_type": "River Shipping Points", "naval": {"front": {"ship_type": "RSP", "capacity_code": "5"}}},
        }
        attacker = self.place()
        view.selected_hex_key = target
        rf = view.place_counter({"type_id": "rf", "name": "Flotilla", "image_path": str(self.image)})
        rsp = view.place_counter({"type_id": "rsp", "name": "Shipping", "image_path": str(self.image)})
        view.selected_hex_key = origin
        view.select_unit(attacker)
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        with (patch.object(view, "load_unit_definitions_lookup", return_value=definitions),
              patch.object(view, "get_hex_ezoi_level", return_value="None")):
            view.declare_selected_ground_attack(target)
            attack = pending_ground_attacks(view.turn_state)[0]
            while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
                view.turn_state = advance_turn_state(view.turn_state)
            with self.assertRaisesRegex(ValueError, "navigable stretch"):
                RiverOperations(view).retreat(rf, [inland], ruling="Reviewed retreat")
            RiverOperations(view).retreat(rf, [retreat], ruling="Reviewed retreat along the minor river")
            self.assertIn(rf, view.recorded_retreat_ids(retreat, include_river=True))
            RiverOperations(view).rsp_damage(rsp, "H", ruling="Reviewed ground combat loss")
            self.assertEqual(view.units[rsp]["nsp_losses"], 2)
            with self.assertRaisesRegex(ValueError, "once at the declared"):
                RiverOperations(view).rsp_damage(rsp, "Q", ruling="Duplicate")
            RiverOperations(view).force_entry(rsp, origin, ruling="Defender forced onto the enemy bank")
            self.assertIsNone(view.units[rsp]["hex_key"])
            self.assertEqual(view.units[rsp]["off_map_location"]["id"], RSP_POOL)
            self.assertTrue(view.undo_counter_action())
            self.assertEqual(view.units[rsp]["hex_key"], target)
            self.assertTrue(view.redo_counter_action())
            view.complete_manual_ground_combat(attack["attack_id"], "Defenders withdrew.")
            while (phasing_side(view.turn_state) != "allied"
                   or current_substep(view.turn_state)["substep_id"] != "initial_administration"):
                view.turn_state = advance_turn_state(view.turn_state)
            RiverOperations(view).rebuild(rsp, retreat, 2, "OA example entry", ruling="Reviewed two replacement RSPs at a friendly shipyard")
            self.assertEqual(view.units[rsp]["hex_key"], retreat)
            self.assertEqual(view.units[rsp]["nsp_losses"], 3)
            self.assertNotIn("off_map_location", view.units[rsp])
            with self.assertRaisesRegex(ValueError, "authority has already been used"):
                RiverOperations(view).rebuild(rsp, retreat, 1, "OA example entry", ruling="Duplicate arrival")
            save = self.root / "river-shipping.json"
            view.save_campaign(save)
            with patch.object(view, "load_campaign", side_effect=self.load_maps):
                view.load_campaign_save(save, self.root)
            self.assertEqual(view.units[rsp]["nsp_losses"], 3)

    def test_river_naval_engagement_uses_short_range_and_simultaneous_hits(self):
        from game.river_operations import RiverOperations
        from rules.dice import DiceService

        view = self.view
        self.prepare_movement_phase()
        origin = self.key
        target = next(site for site, _ in view.movement_neighbors(origin, {}))
        self.review_attack_fixture(target, origin)
        for a, b in ((origin, target), (target, origin)):
            direction = dict(view.movement_neighbors(a, {}))[b]
            view.map_definitions[a].setdefault("hexsides", {}).setdefault(str(direction), {}).update(
                waterway="Minor River", navigation="Navigable")
        flotilla = {"counter_category": "Naval unit", "review_status": "Verified", "unit_type": "River Flotilla",
                    "naval": {"front": {"ship_type": "RF"}}}
        definitions = {"axis-rf": {**flotilla, "nationality": "Germany"},
                       "allied-rf": {**flotilla, "nationality": "Soviet Union"}}
        first = view.place_counter({"type_id": "axis-rf", "name": "Axis craft", "image_path": str(self.image)})
        view.selected_hex_key = target
        second = view.place_counter({"type_id": "allied-rf", "name": "Allied craft", "image_path": str(self.image)})
        dice = DiceService()
        with (patch.object(view, "load_unit_definitions_lookup", return_value=definitions),
              patch.object(view.dice_service, "roll", side_effect=lambda label, **kwargs: dice.roll(label, manual_faces=[0], **kwargs))):
            result = RiverOperations(view).engage(first, second, ruling="Adjacent, confirmed river contact")
            self.assertEqual([volley["hits"] for volley in result["volleys"]], [1, 1])
            self.assertEqual([view.units[uid]["naval_hits"] for uid in (first, second)], [1, 1])
            with self.assertRaisesRegex(ValueError, "already resolved"):
                RiverOperations(view).engage(first, second, ruling="Duplicate contact")
            self.assertTrue(view.undo_counter_action())
            self.assertTrue(all("naval_hits" not in view.units[uid] for uid in (first, second)))
            self.assertTrue(view.redo_counter_action())
            self.assertEqual([view.units[uid]["naval_hits"] for uid in (first, second)], [1, 1])

    def test_river_coastal_interception_uses_recorded_transit_and_spends_surface_fuel(self):
        from game.river_movement import RiverMovement
        from game.river_operations import RiverOperations
        from rules.dice import DiceService

        view = self.view
        origin = self.key
        adjacent = {side: key for key, side in view.movement_neighbors(origin, {})}
        first_bank, coastal = adjacent[0], adjacent[1]
        exit_bank = next(key for key, _ in view.movement_neighbors(coastal, {}) if key not in (origin, first_bank))
        port, sea = [view.canonical_hex_key(("Map 5", "HP-A", 10, r)) for r in (40, 42)]
        for site, surface in ((origin, "Land"), (first_bank, "Land"), (coastal, "Mixed land/water"),
                              (exit_bank, "Land"), (port, "Mixed land/water"), (sea, "Water")):
            view.map_definitions[site].update(surface=surface, review_status="Verified")
        view.map_definitions[coastal]["sea_zone"] = "Bravo"
        view.map_definitions[sea]["terrain"] = ["Lake/Sea"]
        view.map_definitions[port].update(port={"type": "General Port"}, port_component_verification_source="Reviewed port")
        view.hexes[port] = {**view.movement_hex_record(port), "owner_side": "allied"}
        for left, right in ((origin, first_bank), (coastal, exit_bank)):
            for a, b in ((left, right), (right, left)):
                side = dict(view.movement_neighbors(a, {}))[b]
                view.map_definitions[a].setdefault("hexsides", {})[str(side)] = {"waterway": "Minor River", "navigation": "Navigable"}
        definitions = {
            "rf": {"counter_category": "Naval unit", "nationality": "Germany", "review_status": "Verified",
                   "unit_type": "River Flotilla", "naval": {"front": {"ship_type": "RF"}}},
            "cruiser": {"counter_category": "Naval unit", "nationality": "Soviet Union", "review_status": "Verified",
                        "unit_type": "Cruiser", "naval": {"front": {"ship_type": "CA", "gunnery": "3",
                        "protection": "4", "tactical_speed": "6"}}},
        }
        flotilla = view.place_counter({"type_id": "rf", "name": "River craft", "image_path": str(self.image)})
        view.selected_hex_key = port
        cruiser = view.place_counter({"type_id": "cruiser", "name": "Cruiser", "image_path": str(self.image)})
        dice = DiceService()
        with (patch.object(view, "load_unit_definitions_lookup", return_value=definitions),
              patch.object(view, "get_hex_ezoi_level", return_value="None"),
              patch.object(view, "evaluate_hex_weather", return_value={"status": "allowed", "value": {
                  "frozen_tier": 0, "sea_condition": "Calm"}}),
              patch.object(view.dice_service, "roll", side_effect=lambda label, **kwargs: dice.roll(label, manual_faces=[5], **kwargs))):
            NavalRoutes(view).record("Bravo", ruling="Reviewed coastal home port")
            while current_substep(view.turn_state)["substep_id"] != "movement_naval_segments":
                view.turn_state = advance_turn_state(view.turn_state)
            groups = NavalTaskGroups(view)
            group = groups.form([cruiser], "Patrol", 20, "Reviewed fuel and gunnery")
            groups.sail(group, sea, ["Bravo"], arrive=False, ruling="Patrol in the coastal zone")
            fuel = groups.states()[group]["fuel"]
            self.prepare_movement_phase()
            with self.assertRaisesRegex(ValueError, "recorded sea reach"):
                RiverOperations(view).engage(flotilla, cruiser, coastal=True, ruling="Reviewed patrol")
            view.select_unit(flotilla)
            RiverMovement(view).commit([(tuple(sorted((origin, first_bank))), origin),
                                       (tuple(sorted((origin, coastal))), coastal, "Partial Sea"),
                                       (tuple(sorted((coastal, exit_bank))), exit_bank)],
                                       navigation_review=True, ruling="Confirmed coastal leg between mouths")
            row = RiverOperations(view).engage(flotilla, cruiser, coastal=True, ruling="Confirmed coastal interception")
            self.assertEqual(row["volleys"][1]["effective"], "12")
            self.assertEqual(row["volleys"][1]["drm"], 1)
            self.assertEqual(groups.states()[group]["fuel"], fuel - 1)
            self.assertEqual(view.units[cruiser]["naval_ammo_spent"], 1)
            self.assertEqual(view.units[flotilla]["naval_hits"], 1)
            self.assertTrue(view.undo_counter_action())
            self.assertEqual(groups.states()[group]["fuel"], fuel)
            self.assertTrue(view.redo_counter_action())
            saved = self.root / "river-interception.json"
            view.save_campaign(saved)
            with patch.object(view, "load_campaign", side_effect=self.load_maps):
                view.load_campaign_save(saved, self.root)
            self.assertEqual(groups.states()[group]["fuel"], fuel - 1)

    def test_basic_air_transfer_uses_active_face_range_and_friendly_bases_in_either_player_turn(self):
        view = self.view
        start, goal, far, enemy = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 46, 47, 42)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        definition = catalog["definitions"]["same-type"]
        definition.update(counter_category="Air unit", nationality="Soviet Union", unit_size="Wing",
                          aircraft={"front": {"aircraft_type_code": "F", "range": "2"},
                                    "back": {"aircraft_type_code": "F", "range": "1"}})
        path.write_text(json.dumps(catalog))

        def place_at(key, name):
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": "axis" if key == enemy else "allied"}
            view.selected_hex_key = key
            base = {"id": on_map_location_id("airbase", key), "kind": "airbase", "name": f"{name} Airfield",
                    "reference": view.mapped_hex_reference(key), "hex_key": list(key),
                    "source": {"file": "Test fixture", "edition": "1", "printed_page": 1, "pdf_page": 1}}
            return view.place_counter({"type_id": "same-type", "name": name, "image_path": str(self.image),
                                       "category": "Air unit", "active_face": "back"},
                                      opening_entry_id=name, setup_location=base)

        for key, name in ((goal, "Destination"), (far, "Distant"), (enemy, "Opposing")):
            place_at(key, name)
        uid = place_at(start, "Transfer fighter")
        transfer = AirTransfer(view)
        with self.assertRaisesRegex(ValueError, "Non-CAS Air Missions"):
            transfer.destinations(uid)
        while current_substep(view.turn_state)["substep_id"] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        self.assertEqual(phasing_side(view.turn_state), "axis")
        AirReadiness(view, start).record("allied", [uid], 1, 0, ruling="Reviewed source and Wing Allowance.")
        AirReadiness(view, goal).record("allied", [], 1, 1, ruling="Damaged base can receive a landing.")
        self.prepare_movement_phase()
        options = view.turn_state["rules_profile"]["options"]
        options["tactical_rebasing"] = True
        with self.assertRaisesRegex(ValueError, "Tactical Rebasing off"):
            transfer.destinations(uid)
        options["tactical_rebasing"] = False
        self.assertEqual(transfer.distances(start, [goal, far], 7), {goal: 6, far: 7})
        self.assertEqual({key: distance for key, (_, distance) in transfer.destinations(uid).items()}, {goal: 6})
        self.assertEqual(transfer.distances(start, [goal], 6)[goal], view.hex_distances({start}, 6)[goal])
        with self.assertRaisesRegex(ValueError, "outside the 6-hex"):
            transfer.fly(uid, far, ruling="Reviewed route.")
        with self.assertRaisesRegex(ValueError, "friendly owned"):
            transfer.fly(uid, enemy, ruling="Reviewed route.")

        def use_dialog(dialog):
            self.assertEqual(dialog.destination.currentData(), goal)
            dialog.ruling.setText("Reviewed base operating conditions and resolved route checks.")
            dialog.fly_button.click()
            return dialog.result()

        with patch.object(AirTransferDialog, "exec", use_dialog):
            self.inspector.air_transfer_button.click()
        self.assertEqual(view.units[uid]["hex_key"], goal)
        self.assertEqual(tuple(view.units[uid]["air_base"]["hex_key"]), goal)
        with self.assertRaisesRegex(ValueError, "already flown"):
            transfer.fly(uid, start, ruling="Reviewed route.")
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[uid]["hex_key"], start)
        self.assertNotIn("last_air_mission", view.units[uid])
        saved = self.root / "air-transfer.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[uid]["hex_key"], goal)
        self.assertEqual(view.units[uid]["last_air_mission"]["player_turn"], view.movement_window()[:2])

    def test_baku_fuel_reduces_eligible_ground_allowance_and_gates_flight_for_twelve_turns(self):
        view = self.view
        site = view.canonical_hex_key(BAKU)
        view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "allied"}
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base_ground = catalog["definitions"]["same-type"]
        base_ground.update(nationality="Soviet Union", unit_type="Armour")
        catalog["definitions"]["plane"] = {
            **base_ground, "counter_category": "Air unit", "unit_type": "Fighter", "unit_size": "Wing",
            "aircraft": {"front": {"aircraft_type_code": "F", "range": "2"}},
        }
        path.write_text(json.dumps(catalog))
        start = self.key
        view.hexes[start]["owner_side"] = "allied"
        armour = self.place()
        base = {"id": on_map_location_id("airbase", start), "kind": "airbase", "name": "Test airfield",
                "reference": "Test airfield", "hex_key": list(start),
                "source": {"file": "Test fixture", "edition": "1", "printed_page": 1, "pdf_page": 1}}
        aircraft = [
            view.place_counter({"type_id": "plane", "name": uid, "image_path": str(self.image), "category": "Air unit",
                                "active_face": "front"},
                               opening_entry_id=uid, setup_location=base)
            for uid in ("Even", "Odd")
        ]
        self.prepare_movement_phase()
        ordinary, mode = view.counter_movement_allowance(view.units[armour])
        self.assertEqual((ordinary, mode), (6, "Tactical"))
        with self.assertRaisesRegex(ValueError, "Axis-owned"):
            record_baku_loss(view, confirmed=True, ruling="Reviewed capture.")
        view.hexes[site]["owner_side"] = "axis"
        record_baku_loss(view, confirmed=True, ruling="Reviewed capture.")
        self.assertEqual(view.counter_movement_allowance(view.units[armour])[0], ordinary)
        view.turn_state["game_turn"] = 2
        view.turn_state["substep_index"] = 0
        while view.movement_window()[2] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        AirReadiness(view, start).record("allied", aircraft, 2, 0, ruling="Reviewed wings and airfield.")
        self.prepare_movement_phase()
        self.assertEqual(view.turn_state["game_turn"], 2)
        self.assertEqual(view.counter_movement_allowance(view.units[armour])[0], ordinary / 2)
        transfer = AirTransfer(view)
        with self.assertRaisesRegex(ValueError, "needs a Baku fuel"):
            transfer.ready_aircraft(aircraft[0])
        for uid, value in zip(aircraft, (4, 7)):
            record_baku_air_review(view, uid, ruling="Reviewed Soviet aircraft fuel availability.", manual_faces=[value])
        with self.assertRaisesRegex(ValueError, "grounded"):
            transfer.ready_aircraft(aircraft[0])
        self.assertEqual(transfer.ready_aircraft(aircraft[1])[0]["unit_id"], aircraft[1])
        with self.assertRaisesRegex(ValueError, "has not had"):
            record_baku_air_review(view, aircraft[1], ruling="Duplicate", manual_faces=[9])
        save = self.root / "baku-fuel.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(transfer.ready_aircraft(aircraft[1])[0]["unit_id"], aircraft[1])
        self.assertTrue(view.undo_counter_action())
        with self.assertRaisesRegex(ValueError, "needs a Baku fuel"):
            transfer.ready_aircraft(aircraft[1])
        self.assertTrue(view.redo_counter_action())
        view.turn_state["game_turn"] = 13
        self.assertEqual(view.counter_movement_allowance(view.units[armour])[0], ordinary / 2)
        view.turn_state["game_turn"] = 14
        self.assertEqual(view.counter_movement_allowance(view.units[armour])[0], ordinary)

    def test_airlift_checks_capacity_and_keeps_ground_spending_and_aircraft_home(self):
        view = self.view
        approach, origin, short, normal, onward = [view.canonical_hex_key(("Map 5", "HP-A", 10, row))
                                                   for row in (39, 40, 42, 43, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        ground = catalog["definitions"]["same-type"]
        ground.update(nationality="Germany", unit_size="Regiment")
        catalog["definitions"]["transport"] = {**ground, "counter_category": "Air unit", "unit_type": "Transport",
                                               "unit_size": "Wing", "aircraft": {"front": {
                                                   "aircraft_type_code": "T", "range": "8", "capacity_code": "1*"}}}
        catalog["definitions"]["armour"] = {**ground, "unit_type": "Armour"}
        path.write_text(json.dumps(catalog))
        for key in (approach, origin, short, normal, onward):
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": "axis"}
            view.map_definitions[key].update(surface="Land", weather_zone="CC")

        def air_at(key, label):
            view.selected_hex_key = key
            base = {"id": on_map_location_id("airbase", key), "kind": "airbase", "name": label,
                    "reference": view.mapped_hex_reference(key), "hex_key": list(key),
                    "source": {"file": "Test fixture", "edition": "1", "printed_page": 1, "pdf_page": 1}}
            return view.place_counter({"type_id": "transport", "name": label, "image_path": str(self.image),
                                       "category": "Air unit", "active_face": "front"},
                                      opening_entry_id=label, setup_location=base)

        plane = air_at(origin, "Departure")
        second_plane = air_at(origin, "Second transport")
        air_at(short, "Nearby")
        air_at(normal, "Destination")
        view.selected_hex_key = origin
        armour = view.place_counter({"type_id": "armour", "name": "Armour", "image_path": str(self.image)})
        view.selected_hex_key = approach
        cargo = self.place()
        while current_substep(view.turn_state)["substep_id"] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        AirReadiness(view, origin).record("axis", [plane, second_plane], 2, 0, ruling="Reviewed departure launch capacity.")
        AirReadiness(view, normal).record("axis", [], 1, 1, ruling="Damaged base can accept arrivals.")
        self.prepare_movement_phase()
        view.movement_mode = "Operational"
        self.assertTrue(view.begin_counter_move())
        self.assertTrue(view.move_counter_to(origin))
        self.assertTrue(view.finish_counter_move())
        self.assertEqual(view.movement_points_spent(view.units[cargo]), 1)
        transport = AirTransport(view)
        with self.assertRaisesRegex(ValueError, "light-unit airlift"):
            transport.load(plane, armour)
        warm = view.turn_state["weather_state"]
        view.turn_state["weather_state"] = advance_weather_state(warm, 1, faces=[1, 1])
        cold_quotes = transport.destinations(plane, cargo)
        self.assertEqual(cold_quotes[short][2]["capacity"], "1")
        self.assertIn("carries 0.5 SP", cold_quotes[normal][2])
        self.assertEqual(transport.destinations([plane, second_plane], cargo)[normal][2]["capacity"], "1")

        def apply_airlift(dialog):
            self.assertEqual(dialog.cargo.currentData(), cargo)
            self.assertEqual(dialog.aircraft_ids(), [plane])
            dialog.aircraft.item(1).setCheckState(Qt.CheckState.Checked)
            dialog.destination.setCurrentIndex(dialog.destination.findData(normal))
            self.assertIn("Normal Range · 1 SP capacity · 3 Operational MP · Freezing", dialog.feedback.text())
            dialog.ruling.setText("Confirmed both bases and reviewed operating and route conditions.")
            dialog.fly_button.click()
            return dialog.result()

        with patch.object(AirTransportDialog, "exec", apply_airlift):
            self.inspector.air_transport_button.click()
        view.turn_state["weather_state"] = warm
        self.assertEqual(view.units[cargo]["hex_key"], normal)
        self.assertEqual(view.movement_points_spent(view.units[cargo]), 4)
        self.assertEqual(view.units[plane]["hex_key"], origin)
        self.assertEqual(view.units[second_plane]["last_air_mission"], view.units[plane]["last_air_mission"])
        with self.assertRaisesRegex(ValueError, "already flown"):
            AirTransfer(view).destinations(plane)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.movement_points_spent(view.units[cargo]), 1)
        self.assertNotIn("last_air_mission", view.units[plane])
        self.assertNotIn("last_air_mission", view.units[second_plane])
        saved = self.root / "ground-airlift.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[cargo]["hex_key"], normal)
        self.assertEqual(view.units[plane]["hex_key"], origin)
        view.select_unit(cargo)
        self.assertTrue(view.begin_counter_move())
        self.assertTrue(view.move_counter_to(onward))
        self.assertTrue(view.finish_counter_move())
        self.assertEqual(view.movement_points_spent(view.units[cargo]), 5)

    def test_airlift_extended_and_long_range_apply_nationality_and_range_rounding(self):
        printed, cargo = Fraction(8), Fraction(5)
        self.assertTrue(extended_airlift_available({"nationality": "Germany"}))
        self.assertFalse(extended_airlift_available({"nationality": "Soviet Union"}))
        self.assertEqual(airlift_cost(12, printed, cargo, False, extended_allowed=True), ("Extended", 2, 3))
        self.assertEqual(airlift_cost(12, printed, cargo, False), ("Long", 1, 4))
        self.assertEqual(airlift_cost(13, printed, cargo, False, extended_allowed=True), ("Long", 1, 4))
        self.assertEqual(airlift_cost(16, printed, cargo, True), ("Long", Fraction(1, 2), 4))
        with self.assertRaisesRegex(ValueError, "twice printed range"):
            airlift_cost(17, printed, cargo, False)
        loads = [{"printed_range": "8", "printed_capacity": "5", "extended_allowed": True},
                 {"printed_range": "12", "printed_capacity": "1", "extended_allowed": True}]
        self.assertEqual(airlift_group_cost(12, loads, False), ("Extended", 3, 3))

    def test_air_supply_lifts_stock_and_drops_gsp_with_recorded_group_losses(self):
        view = self.view
        origin, waypoint, landing, drop = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 41, 42, 43)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        definition = catalog["definitions"]["same-type"]
        for key, kind, ratings in (("transport", "T", {"capacity_code": "2"}),
                                   ("bomber", "B", {"strategic_bombing": "10"})):
            catalog["definitions"][key] = {**definition, "counter_category": "Air unit", "nationality": "Germany",
                                           "unit_size": "Wing", "aircraft": {"front": {
                                               "aircraft_type_code": kind, "range": "16", **ratings}}}
        catalog["definitions"]["screened_transport"] = {**catalog["definitions"]["transport"], "unit_size": "Squadron"}
        catalog["definitions"]["fighter"] = {**catalog["definitions"]["transport"], "unit_size": "Squadron",
                                              "nationality": "Soviet Union", "aircraft": {"front": {
                                                  "aircraft_type_code": "F", "range": "8", "capacity_code": "N/A",
                                                  "attack_factor": "6", "air_defense": "6"}}}
        catalog["definitions"]["screened_transport"]["aircraft"] = {"front": {
            **catalog["definitions"]["transport"]["aircraft"]["front"], "attack_factor": "6", "air_defense": "6"}}
        catalog["definitions"]["escort"] = {**catalog["definitions"]["fighter"], "nationality": "Germany"}
        path.write_text(json.dumps(catalog))
        for site in (origin, waypoint, landing, drop):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "allied" if site in (waypoint, drop) else "axis"}
            view.map_definitions[site].update(surface="Land", weather_zone="CC")

        def based(key, type_id, name):
            view.selected_hex_key = key
            record = {"id": on_map_location_id("airbase", key), "kind": "airbase", "name": name,
                      "reference": view.mapped_hex_reference(key), "hex_key": list(key), "source": {
                          "file": "Test fixture", "edition": "1", "printed_page": 1, "pdf_page": 1}}
            return view.place_counter({"type_id": type_id, "name": name, "image_path": str(self.image),
                                       "category": "Air unit", "active_face": "front"},
                                      opening_entry_id=name, setup_location=record)

        bomber = based(origin, "bomber", "Bomber transport")
        transport = based(origin, "transport", "GSP transport")
        relay = based(landing, "transport", "Relay transport")
        screened = based(origin, "screened_transport", "Screened transport")
        escort = based(origin, "escort", "Escort fighter")
        fighter = based(drop, "fighter", "Defending fighter")
        reserve = based(drop, "fighter", "Second defender")
        extra = based(drop, "fighter", "Third defender")
        returning = based(drop, "fighter", "Return-leg defender")
        while current_substep(view.turn_state)["substep_id"] != "initial_administration":
            view.turn_state = advance_turn_state(view.turn_state)
        view.record_supply_logistics("germany", origin, "receipt", gsp=10)
        view.turn_state["game_turn"] += 1
        view.record_supply_logistics("germany", origin, "receipt", gsp=4)
        view.record_supply_logistics("germany", origin, "receipt", gsp=1,
                                     air_qualification={"kind": "qm", "ruling": "Confirmed Quartermaster delivery."})
        view.turn_state = advance_turn_state(view.turn_state)
        AirReadiness(view, origin).record("axis", [bomber, transport, screened, escort], 3, 0, ruling="Reviewed departure availability.")
        AirReadiness(view, landing).record("axis", [relay], 1, 0, ruling="Reviewed onward availability.")
        AirReadiness(view, drop).record("allied", [fighter, reserve, extra, returning], 2, 0, ruling="Reviewed defensive availability.")
        self.prepare_movement_phase()
        view.selected_hex_key = origin
        supply = AirSupply(view)
        identity = "gsp", "germany", ""
        with self.assertRaisesRegex(ValueError, "Only 11.*eligible"):
            supply.quote([transport], "airlift", identity, "12", landing)

        def use_dialog(dialog):
            dialog.amount.setText("2")
            dialog.ruling.setText("Confirmed route and compatible receiving base.")
            dialog.fly()
            self.assertEqual(dialog.feedback.text(), "Delivered 2 of 2.")
            return dialog.result()

        with patch.object(AirSupplyDialog, "exec", use_dialog):
            self.inspector.air_supply_button.click()
        self.assertEqual(view.supply_stock("germany", landing)[1], 2)
        view.selected_hex_key = landing
        with self.assertRaisesRegex(ValueError, "Only 0.*eligible"):
            supply.quote([relay], "airlift", identity, "2", origin)

        view.selected_hex_key = origin
        self.assertEqual(supply.resolve_drop_reference(view.mapped_hex_reference(drop)), drop)
        payload = supply.fly([transport], "airdrop", identity, "5", drop, ruling="Checked disruption DRM and route.",
                             modifier=0, manual_faces=[4, 1])
        self.assertEqual(payload["delivered"], "3")
        self.assertEqual(view.supply_stock("germany", origin)[1], 8)
        self.assertEqual(view.supply_stock("germany", drop)[1], 3)
        self.assertEqual(view.hexes[drop]["owner_side"], "allied")
        self.assertEqual(view.units[transport]["hex_key"], origin)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.supply_stock("germany", drop)[1], 0)
        self.assertEqual(view.supply_stock("germany", origin)[1], 13)
        self.assertNotIn("last_air_mission", view.units[transport])
        path = self.root / "air-supplies.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        with patch.object(view.dice_service, "roll", side_effect=AssertionError("History must not reroll")):
            self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.supply_stock("germany", drop)[1], 3)
        self.assertEqual(view.supply_stock("germany", origin)[1], 8)

        defended = supply.fly([screened], "airdrop", identity, "2", drop, ruling="Resolved target combat.",
                              defense={"fighter": fighter, "intercept_differential": 0, "intercept_drm": 0,
                                       "aa": 20, "aa_drm": 5}, defense_faces=[1, 0])
        self.assertEqual([shot["result"] for shot in defended["defense"]["shots"]], ["-", "2"])
        self.assertNotIn(screened, view.units)
        self.assertEqual(view.units[fighter]["last_air_mission"]["kind"], "interception")
        self.assertEqual(view.supply_stock("germany", origin)[1], 6)
        self.assertEqual(view.supply_stock("germany", drop)[1], 3)
        self.assertTrue(view.undo_counter_action())
        self.assertIn(screened, view.units)
        self.assertNotIn("last_air_mission", view.units[fighter])
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        with patch.object(view.dice_service, "roll", side_effect=AssertionError("History must not reroll")):
            self.assertTrue(view.redo_counter_action())
        self.assertNotIn(screened, view.units)
        self.assertTrue(view.undo_counter_action())
        aborted = supply.fly([screened], "airdrop", identity, "2", drop, ruling="Reviewed target defenses.",
                             defense={"fighter": fighter, "intercept_differential": 0, "intercept_drm": 0}, defense_faces=[4])
        self.assertTrue(aborted["defense"]["returned"])
        self.assertEqual(aborted["amount"], "0")
        self.assertEqual(view.supply_stock("germany", origin)[1], 8)
        self.assertEqual(view.units[screened]["hex_key"], origin)
        self.assertTrue(view.undo_counter_action())
        settings = {"fighter": fighter, "escort": escort, "waypoint": waypoint, "intercept_differential": 7,
                    "intercept_drm": 0, "return_differential": 0, "return_drm": 0, "aa": 5, "aa_drm": 0}
        with self.assertRaisesRegex(ValueError, "optional mid-course rule"):
            supply.fly([screened], "airdrop", identity, "2", drop, ruling="Reviewed waypoint.", defense=settings)
        view.turn_state["rules_profile"]["options"].update(mid_course_interception=True, mid_course_aa=True)
        flight = supply.fly([screened], "airdrop", identity, "2", drop, ruling="Reviewed overflight and escorted drop.",
                            defense=settings, defense_faces=[7, 1, 6, 1], manual_faces=[4])
        self.assertEqual([shot["kind"] for shot in flight["defense"]["shots"]], ["interception", "return fire", "overflight", "aa"])
        self.assertEqual(flight["defense"]["shots"][2]["engaging_aa"], 3)
        self.assertNotIn(escort, view.units)
        self.assertEqual(view.units[screened]["last_air_mission"]["kind"], "airdrop")
        self.assertEqual(view.units[fighter]["last_air_mission"]["kind"], "interception")
        self.assertEqual(flight["delivered"], "2")
        self.assertTrue(view.undo_counter_action())
        self.assertIn(escort, view.units)
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        with patch.object(view.dice_service, "roll", side_effect=AssertionError("History must not reroll")):
            self.assertTrue(view.redo_counter_action())
        self.assertNotIn(escort, view.units)
        self.assertTrue(view.undo_counter_action())
        contacts = [
            {"leg": "outbound", "site": waypoint, "fighters": [{"id": fighter, "drm": -10, "return_drm": -10}]},
            {"leg": "target", "fighters": [{"id": reserve, "drm": -10, "return_drm": -10},
                                           {"id": extra, "drm": -10, "return_drm": 0}]},
            {"leg": "return", "site": waypoint, "fighters": [{"id": returning, "drm": 8, "return_drm": 0}]},
        ]
        with patch.object(view.dice_service, "roll", wraps=view.dice_service.roll) as recorded:
            flight = supply.fly([screened], "airdrop", identity, "2", drop, ruling="Reviewed all route contacts.",
                                contacts=contacts, escort=escort, defense_faces=[1, 1, 1, 1, 1, 1], manual_faces=[4])
        self.assertEqual([call.kwargs["purpose"] for call in recorded.call_args_list[-2:]],
                         ["GSP airdrop disruption", "Air route interception"])
        first, second, third = flight["contact_route"]["contacts"]
        self.assertEqual([row["escort_engagements"] for row in (first, second, third)], [1, 2, 2])
        self.assertEqual([shot["strength"] for shot in second["shots"]], [3, -3, 0])
        self.assertTrue(second["escort_home"])
        self.assertEqual(third["shots"][0]["target"], screened)
        self.assertNotIn(screened, view.units)
        self.assertEqual(flight["delivered"], "2")
        self.assertEqual(view.supply_stock("germany", drop)[1], 5)
        self.assertTrue(view.undo_counter_action())
        self.assertIn(screened, view.units)
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        with patch.object(view.dice_service, "roll", side_effect=AssertionError("History must not reroll")):
            self.assertTrue(view.redo_counter_action())
        self.assertNotIn(screened, view.units)

    def test_airbase_strike_damages_capacity_and_replays_based_losses(self):
        view = self.view
        origin, target = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (43, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        template = catalog["definitions"]["same-type"]
        template.update(counter_category="Air unit", unit_size="Squadron", nationality="Germany",
                        aircraft={"front": {"aircraft_type_code": "B", "range": "8", "close_air_support": "3"}})
        catalog["definitions"]["based"] = {**template, "nationality": "Soviet Union"}
        path.write_text(json.dumps(catalog))
        planes = []
        for site, side, kind in ((origin, "axis", "same-type"), (target, "allied", "based")):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": side}
            view.map_definitions[site]["surface"] = "Land"
            AirbaseOperations(view, site).record("register", capacity=2, amount=0, ruling="Reviewed test airbase.")
            view.selected_hex_key = site
            planes.append(view.place_counter({"type_id": kind, "category": "Air unit", "active_face": "front",
                                             "name": side, "image_path": str(self.image)},
                                             opening_entry_id=side, setup_location=recorded_airbase(view, site)["base"]))
        while current_substep(view.turn_state)["substep_id"] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        AirReadiness(view, origin).record("axis", [planes[0]], 2, 0, ruling="Reviewed availability.")
        while current_substep(view.turn_state)["substep_id"] != "movement_pre_airbase_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        strike = AirbaseStrike(view).record(target, "axis", {planes[0]: "3"}, ruling="Reviewed target conditions.",
                                            ground_faces=[0, 1])
        self.assertEqual(strike["hits"], 1)
        self.assertNotIn(planes[1], view.units)
        self.assertEqual(recorded_airbase(view, target)["hits"], 1)
        self.assertTrue(view.undo_counter_action())
        self.assertIn(planes[1], view.units)
        path = self.root / "bombed-airbase.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn(planes[1], view.units)

    def test_opening_soviet_air_uses_frontline_bombing_and_local_interception_rules(self):
        view = self.view
        axis, soviet, adjacent, distant = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (43, 44, 45, 47)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(counter_category="Air unit", unit_size="Squadron", nationality="Germany",
                    aircraft={"front": {"aircraft_type_code": "B", "range": "8", "close_air_support": "2",
                                        "strategic_bombing": "3"}})
        catalog["definitions"]["fighter"] = {
            **base, "nationality": "Soviet Union", "aircraft": {"front": {"aircraft_type_code": "F", "range": "6",
                                                                         "attack_factor": "3", "air_defense": "2"}},
        }
        path.write_text(json.dumps(catalog))
        ids = []
        for site, side, kind in ((axis, "axis", "same-type"), (soviet, "allied", "fighter")):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": side}
            view.map_definitions[site]["surface"] = "Land"
            AirbaseOperations(view, site).record("register", capacity=2, amount=0, ruling="Reviewed airbase.")
            view.selected_hex_key = site
            ids.append(view.place_counter({"type_id": kind, "category": "Air unit", "active_face": "front",
                                           "name": side, "image_path": str(self.image)},
                                          opening_entry_id=side, setup_location=recorded_airbase(view, site)["base"]))
        bomber, fighter = ids
        view.campaign_metadata["opening_setup"] = {"stage": "complete", "fortified_regions": {}}
        while view.movement_window()[2] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        AirReadiness(view, axis).record("axis", [bomber], 2, 0, ruling="Reviewed availability.")
        AirReadiness(view, soviet).record("allied", [fighter], 2, 0, ruling="Reviewed availability.")
        opening = SovietOpeningAir(view)
        self.assertEqual(opening.front_review(soviet, axis, ruling="Reviewed Axis frontline.")["distance"], 1)
        opening = SovietOpeningAir(view)
        self.assertEqual(AirDefense(view, soviet).interceptors("allied"), [])
        opening.interception_review(fighter, ruling="Reviewed Success Table.", manual_faces=[6])
        self.assertEqual(AirDefense(view, soviet).interceptors("allied"), [])
        self.assertTrue(view.undo_counter_action())
        SovietOpeningAir(view).interception_review(fighter, ruling="Reviewed Success Table.", manual_faces=[7])
        self.assertEqual(AirDefense(view, soviet).interceptors("allied", include_ids=True)[0][0], fighter)
        self.assertEqual(AirDefense(view, adjacent).interceptors("allied", require_target_control=False), [])
        with self.assertRaisesRegex(ValueError, "bomb without escorts"):
            SovietOpeningAir(view).check_mission(view.units[fighter], view.load_unit_definitions_lookup()["fighter"], "escort")
        while view.movement_window()[2] != "movement_pre_airbase_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        strike = AirbaseStrike(view).record(soviet, "axis", {bomber: "6"}, ruling="Reviewed opening raid.", ground_faces=[0, 1])
        self.assertEqual((strike["loads"][0]["printed"], strike["hits"]), ("6", 2))
        save = self.root / "opening-air.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertIn(fighter, view.units)
        view.turn_state.update(game_turn=2, month=7, half="I", substep_index=2)
        AirReadiness(view, soviet).record("allied", [fighter], 2, 0, ruling="Reviewed July availability.")
        self.assertEqual(AirDefense(view, adjacent).interceptors("allied", include_ids=True, require_target_control=False)[0][0], fighter)
        self.assertEqual(AirDefense(view, distant).interceptors("allied", require_target_control=False), [])

    def test_operational_bombing_applies_port_capacity_and_rail_break(self):
        view = self.view
        origin, port, rail = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (42, 43, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        for key, kind in (("port-engineer", "Port Engineer"), ("builder", "Construction Engineer")):
            catalog["definitions"][key] = {**base, "unit_type": kind, "unit_size": "Regiment",
                                             "nationality": "Soviet Union"}
        catalog["definitions"]["same-type"].update(
            counter_category="Air unit", unit_size="Squadron", nationality="Germany",
            aircraft={"front": {"aircraft_type_code": "B", "capacity_code": "N/A", "range": "12", "close_air_support": "10"}},
        )
        path.write_text(json.dumps(catalog))
        for site, side in ((origin, "axis"), (port, "allied"), (rail, "allied")):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": side}
            view.map_definitions[site].update(surface="Land", transport_review_status="Verified")
        view.map_definitions[port].update(port={"type": "General Port"}, port_component_verification_source="Reviewed port")
        view.transport_segments["test-rail"] = {"source_key": port, "target_key": rail, "type": "High Capacity Railway"}
        view.selected_hex_key = port
        port_engineer, builder = [
            view.place_counter({"type_id": key, "name": key, "image_path": str(self.image)})
            for key in ("port-engineer", "builder")
        ]
        AirbaseOperations(view, origin).record("register", capacity=2, amount=0, ruling="Reviewed base.")
        view.selected_hex_key = origin
        planes = [view.place_counter({"type_id": "same-type", "category": "Air unit", "active_face": "front",
                                      "name": f"Bomber {index}", "image_path": str(self.image)},
                                     opening_entry_id=f"bomber-{index}", setup_location=recorded_airbase(view, origin)["base"])
                  for index in range(2)]
        while current_substep(view.turn_state)["substep_id"] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        AirReadiness(view, origin).record("axis", planes, 2, 0, ruling="Reviewed availability.")
        self.prepare_movement_phase()
        row = InfrastructureStrike(view, "port").record(port, "axis", {planes[0]: 4}, ruling="Reviewed port strike.")
        self.assertEqual(row["after_hits"], 1)
        self.assertEqual(port_capacity(12, port_hits(view.action_history["entries"], port)), 10)
        InfrastructureStrike(view, "rail").record(rail, "axis", {planes[1]: 10}, ruling="Reviewed rail strike.")
        self.assertIn("Rail break", RailNetwork(view).state.hex_break(rail))
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(RailNetwork(view).state.hex_break(rail), "")
        path = self.root / "bombed-infrastructure.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertIn("Rail break", RailNetwork(view).state.hex_break(rail))
        while phasing_side(view.turn_state) != "allied":
            view.turn_state = advance_turn_state(view.turn_state)
        self.prepare_movement_phase()
        view.selected_hex_key = port
        with patch.object(view, "ground_supply_status", return_value="General"):
            view.select_unit(port_engineer)
            RailWork(view).repair_port("Reviewed port specialist.", mp="2", reviewed_weather="G")
            view.select_unit(builder)
            RailWork(view).repair_port("Reviewed shared engineer work.", reviewed_weather="G")
            with self.assertRaisesRegex(ValueError, "no hits awaiting repair"):
                RailWork(view).repair_port("The hit is already repaired.", reviewed_weather="G")
        self.assertEqual(view.units[port_engineer]["ground_movement"]["spent"], "2")
        self.assertEqual(view.units[builder]["ground_movement"]["spent"], "4")
        self.assertTrue(view.undo_counter_action())
        turn = view.movement_window()[0]
        path = self.root / "repaired-port.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        history = view.action_history
        self.assertEqual(port_hits(history["entries"][:history["cursor"]], port, turn + 1), 1)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(port_hits(history["entries"], port, turn), 1)
        self.assertEqual(port_hits(history["entries"], port, turn + 1), 0)

    def test_daylight_oil_sortie_uses_aircraft_readiness_aa_range_and_victory_credit(self):
        from game.strategic_strike import DaylightOilFlight
        from rules.air_defense import antiaircraft_result

        view = self.view
        origin, target = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (38, 43)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        catalog["definitions"]["oil"] = {**base, "unit_type": "Oil Field", "counter_category": "Marker", "nationality": "Germany"}
        base.update(counter_category="Air unit", unit_size="Squadron", nationality="United Kingdom",
                    aircraft={"front": {"aircraft_type_code": "B", "capacity_code": "N/A",
                                         "range": "12", "strategic_bombing": "40", "close_air_support": "0"}})
        path.write_text(json.dumps(catalog))
        for site, side in ((origin, "allied"), (target, "axis")):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": side}
            view.map_definitions[site].update(surface="Land")
        view.selected_hex_key = target
        facility = view.place_counter({"type_id": "oil", "name": "Oil target", "image_path": str(self.image)})
        AirbaseOperations(view, origin).record("register", capacity=1, amount=0, ruling="Reviewed base.")
        view.selected_hex_key = origin
        bomber = view.place_counter({"type_id": "same-type", "category": "Air unit", "active_face": "front",
                                     "name": "Strategic bomber", "image_path": str(self.image)}, opening_entry_id="oil-bomber",
                                    setup_location=recorded_airbase(view, origin)["base"])
        while phasing_side(view.turn_state) != "allied" or view.movement_window()[2] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        AirReadiness(view, origin).record("allied", [bomber], 1, 0, ruling="Reviewed availability.")
        self.prepare_movement_phase()
        raid = DaylightOilFlight(view)
        digit = next(face for face in range(1, 10) if antiaircraft_result(4, face, 0)["result"] == "-")
        kwargs = {"reference": "Oil flight A", "confirmed": True, "ruling": "Reviewed daylight flight and Heavy AA."}
        with patch.object(view, "evaluate_hex_weather", return_value={"value": {"weather": "G"}}):
            row = raid.record(facility, {bomber: "40"}, defense={"aa": 4}, defense_faces=[digit], hit_faces=[9, 0], **kwargs)
            with self.assertRaises(ValueError):
                raid.rating(bomber, target)
        self.assertEqual((row["loads"][0]["ceiling"], row["factors"], row["hits"]), ("40", 12, 1))
        self.assertEqual(row["defense"]["shots"][0]["strength"], 4)
        self.assertEqual(view.units[bomber]["last_air_mission"]["kind"], "strategic_bombing")
        self.assertEqual(current_score(view)["totals"]["allied"], 10)
        saved = self.root / "strategic-sortie.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertNotIn("last_air_mission", view.units[bomber])
        self.assertEqual(current_score(view)["totals"]["allied"], 0)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(current_score(view)["totals"]["allied"], 10)

    def test_rail_marshalling_strike_caps_damage_replays_and_recovers(self):
        view = self.view
        origin, yard, neighbor = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (42, 43, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["engineer"] = {**catalog["definitions"]["same-type"], "nationality": "Soviet Union",
                                              "unit_size": "Regiment", "unit_type": "Construction Engineer"}
        catalog["definitions"]["same-type"].update(
            counter_category="Air unit", unit_size="Squadron", nationality="Germany",
            aircraft={"front": {"aircraft_type_code": "B", "capacity_code": "N/A", "range": "12", "close_air_support": "12"}},
        )
        path.write_text(json.dumps(catalog))
        for site, side in ((origin, "axis"), (yard, "allied"), (neighbor, "allied")):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": side}
            view.map_definitions[site].update(surface="Land", transport_review_status="Verified")
        view.map_definitions[yard].update(settlement={"type": "Major City"}, starting_nation="Soviet Union")
        self.review_attack_fixture(yard, neighbor)
        view.transport_segments["test-yard-link"] = {"source_key": yard, "target_key": neighbor,
                                                    "type": "Broad Gauge High Cap RR"}
        view.selected_hex_key = yard
        engineer = view.place_counter({"type_id": "engineer", "name": "Yard engineer", "image_path": str(self.image)})
        AirbaseOperations(view, origin).record("register", capacity=1, amount=0, ruling="Reviewed base.")
        view.selected_hex_key = origin
        bomber = view.place_counter({"type_id": "same-type", "category": "Air unit", "active_face": "front",
                                     "name": "Bomber", "image_path": str(self.image)},
                                    opening_entry_id="yard-bomber", setup_location=recorded_airbase(view, origin)["base"])
        while current_substep(view.turn_state)["substep_id"] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        AirReadiness(view, origin).record("axis", [bomber], 1, 0, ruling="Reviewed availability.")
        self.prepare_movement_phase()
        strike = InfrastructureStrike(view, "yard")
        with self.assertRaisesRegex(ValueError, "functioning rail supply line"):
            strike.record(yard, "axis", {bomber: 12}, ruling="Reviewed yard strike.")
        result = strike.record(yard, "axis", {bomber: 12}, ruling="Confirmed functioning rail LOC and yard.",
                               functioning_yard=True)
        self.assertEqual((result["hits"], result["yard_hits"], result["yard_network"]), (3, 2, "ussr_on_map"))
        self.assertIn("marshalling-yard", RailNetwork(view).state.hex_break(yard))
        self.assertTrue(view.undo_counter_action())
        path = self.root / "bombed-yard.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertTrue(view.redo_counter_action())
        window = view.movement_window()
        ledger = CapacityLedger(view.action_history["entries"])
        self.assertEqual(ledger.limit(window[0], "ussr_on_map", window=window), 63)
        while view.movement_window()[:2] == window[:2]:
            view.turn_state = advance_turn_state(view.turn_state)
        next_window = view.movement_window()
        self.assertEqual(RailNetwork(view).state.hex_break(yard), "")
        self.assertEqual(ledger.limit(next_window[0], "ussr_on_map", window=next_window), 63)
        self.prepare_movement_phase()
        view.selected_hex_key = yard
        view.select_unit(engineer)
        with patch.object(view, "ground_supply_status", return_value="General"):
            RailWork(view).work("yard_repair", "Reviewed construction engineer and capacity repairs.")
        self.assertEqual(view.units[engineer]["ground_movement"]["spent"], "4")
        self.assertEqual(yard_repair_cost("Railway Engineer", True, "6"), 3)
        events = view.action_history["entries"]
        self.assertEqual(yard_hits_remaining([entry["payload"] for entry in events if is_yard_work(entry)],
                                            yard, view.movement_window()), 0)
        self.assertEqual(CapacityLedger(events).limit(next_window[0], "ussr_on_map", window=next_window), 63)
        self.assertTrue(view.undo_counter_action())
        path = self.root / "yard-repair.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[engineer]["ground_movement"]["spent"], "4")
        while view.movement_window()[:2] == next_window[:2]:
            view.turn_state = advance_turn_state(view.turn_state)
        self.assertEqual(ledger.limit(view.movement_window()[0], "ussr_on_map", window=view.movement_window()), 65)

    def test_friendly_parachute_landing_disruption_and_replay(self):
        view = self.view
        origin, target = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (43, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        ground = catalog["definitions"]["same-type"]
        ground.update(unit_type="Airborne", unit_size="Regiment", nationality="Germany")
        catalog["definitions"]["transport"] = {
            **ground, "counter_category": "Air unit", "unit_type": "Air Transport", "unit_size": "Squadron",
            "aircraft": {"front": {"aircraft_type_code": "T", "capacity_code": "4", "range": "8"}},
        }
        path.write_text(json.dumps(catalog))
        for site in (origin, target):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "axis"}
            view.map_definitions[site]["surface"] = "Land"
        AirbaseOperations(view, origin).record("register", capacity=1, amount=0, ruling="Reviewed base.")
        view.selected_hex_key = origin
        ground_id = self.place()
        plane = view.place_counter({"type_id": "transport", "category": "Air unit", "active_face": "front",
                                    "name": "Transport", "image_path": str(self.image)},
                                   opening_entry_id="transport", setup_location=recorded_airbase(view, origin)["base"])
        while current_substep(view.turn_state)["substep_id"] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        AirReadiness(view, origin).record("axis", [plane], 1, 0, ruling="Reviewed availability.")
        self.prepare_movement_phase()
        row = Airborne(view).fly_drop([plane], ground_id, target, modifier=-3,
                                     ruling="Reviewed terrain, weather and no interception.", manual_faces=[2])
        self.assertEqual(row["result"], "cannot_attack")
        self.assertEqual(view.units[ground_id]["hex_key"], target)
        self.assertEqual(view.units[plane]["hex_key"], origin)
        self.assertTrue(view.overrun_movement_ended(view.units[ground_id]))
        self.assertEqual(view.ground_attack_eligibility(view.units[ground_id], origin, catalog["definitions"])[0], "blocked")
        self.assertTrue(view.undo_counter_action())
        path = self.root / "parachute-landing.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[ground_id]["airborne_landing"]["result"], "cannot_attack")

    def test_occupied_airborne_landing_requires_battle_and_eliminates_survivors_if_held(self):
        view = self.view
        origin, target = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (43, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(unit_type="Airborne", unit_size="Regiment", nationality="Germany")
        base["ground"]["front"].update(format="Combined combat strength / movement", combat_strength="2")
        catalog["definitions"]["defender"] = {**base, "nationality": "Soviet Union", "unit_type": "Infantry"}
        catalog["definitions"]["transport"] = {
            **base, "counter_category": "Air unit", "unit_size": "Squadron",
            "aircraft": {"front": {"aircraft_type_code": "T", "capacity_code": "4", "range": "8"}},
        }
        path.write_text(json.dumps(catalog))
        for site, side in ((origin, "axis"), (target, "allied")):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": side}
            view.map_definitions[site]["surface"] = "Land"
        view.selected_hex_key = target
        defender = view.place_counter({"type_id": "defender", "name": "Defender", "image_path": str(self.image)})
        AirbaseOperations(view, origin).record("register", capacity=1, amount=0, ruling="Reviewed base.")
        view.selected_hex_key = origin
        paratroops = self.place()
        transport = view.place_counter({"type_id": "transport", "category": "Air unit", "active_face": "front",
                                         "name": "Transport", "image_path": str(self.image)}, opening_entry_id="parachute-transport",
                                        setup_location=recorded_airbase(view, origin)["base"])
        while current_substep(view.turn_state)["substep_id"] != "initial_administration":
            view.turn_state = advance_turn_state(view.turn_state)
        with patch.object(view, "ground_supply_status", return_value="General"):
            Airborne(view).plan(paratroops, target, ruling="Reviewed the preceding turn's occupied landing plan.")
        while view.turn_state["game_turn"] < 2 or phasing_side(view.turn_state) != "axis" or (
                current_substep(view.turn_state)["substep_id"] != "initial_air_and_naval_coop"):
            view.turn_state = advance_turn_state(view.turn_state)
        AirReadiness(view, origin).record("axis", [transport], 1, 0, ruling="Reviewed availability.")
        self.prepare_movement_phase()
        with (patch.object(view, "ground_supply_status", return_value="Offensive"),
              patch.object(view, "get_hex_ezoi_level", return_value="None")):
            loss = Airborne(view).fly_drop([transport], paratroops, target, modifier=-3,
                                          ruling="Confirmed target defenses.", manual_faces=[2])
            self.assertEqual(loss["result"], "eliminated")
            self.assertTrue(view.undo_counter_action())
            landing = Airborne(view).fly_drop([transport], paratroops, target, modifier=0,
                                             ruling="Confirmed target defenses.", manual_faces=[4])
        self.assertTrue(landing["occupied"])
        self.assertEqual(view.units[paratroops]["hex_key"], target)
        self.assertEqual(view.hexes[target]["owner_side"], "allied")
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        with self.assertRaisesRegex(ValueError, "Declare each occupied-hex"):
            view.advance_turn_phase()
        view.select_unit(paratroops)
        self.assertEqual(view.ground_attack_targets(), [target])
        view.declare_selected_ground_attack(target)
        attack = pending_ground_attacks(view.turn_state)[0]
        self.assertEqual(view.ground_attacker_edges(attack), {paratroops: None})
        self.assertEqual(view.combat_defending_points(target), 1)
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        surprise = resolve_airborne_surprise(view, attack["attack_id"], manual_faces=[1])
        self.assertEqual((surprise["modifier"], surprise["combat_drm"]), (5, 0))
        with self.assertRaisesRegex(ValueError, "already rolled"):
            resolve_airborne_surprise(view, attack["attack_id"], manual_faces=[2])
        self.assertTrue(view.undo_counter_action())
        surprise = resolve_airborne_surprise(view, attack["attack_id"], manual_faces=[2])
        self.assertEqual(surprise["combat_drm"], 2)
        self.assertIn(("airborne tactical surprise", 2), view.ground_combat_factors(attack).modifiers)
        view.complete_manual_ground_combat(attack["attack_id"], "Defender holds.")
        view.finish_occupied_airborne_assaults()
        self.assertNotIn(paratroops, view.units)
        self.assertIn(defender, view.units)
        self.assertTrue(view.undo_counter_action())
        save = self.root / "opposed-parachute-landing.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn(paratroops, view.units)
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(view.undo_counter_action())
        plan = view.plan_combat_retreat(attack["attack_id"])
        self.assertEqual(plan.pending, [defender])
        with (patch.object(view, "get_hex_ezoi_level", return_value="None"),
              patch.object(view, "movement_edge_cost", return_value=(1, False, ""))):
            choice = next(item for item in plan.choices(defender) if item.destination and item.destination != origin)
            plan.choose(defender, choice)
        view.apply_combat_retreat(plan)
        view.finish_occupied_airborne_assaults()
        self.assertEqual(view.hexes[target]["owner_side"], "axis")
        self.assertIn(paratroops, view.units)
        self.assertNotIn("assault_hex", view.units[paratroops]["airborne_landing"])

    def test_airbase_repair_and_capture_update_capacity_and_remove_based_aircraft(self):
        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        ground = catalog["definitions"]["same-type"]
        ground.update(nationality="Germany", unit_type="Construction Engineer", unit_size="Regiment")
        catalog["definitions"]["fighter"] = {**ground, "counter_category": "Air unit", "unit_type": "Fighter", "service": "Luftwaffe",
                                              "unit_size": "Wing", "faces": {"back": {"unit_size_override": "Squadron"}},
                                              "aircraft": {face: {"aircraft_type_code": "F", "range": "8",
                                                                  "capacity_code": "S" if face == "front" else "N/A"}
                                                           for face in ("front", "back")}}
        path.write_text(json.dumps(catalog))
        view.hexes[self.key]["owner_side"] = "axis"
        view.map_definitions[self.key]["surface"] = "Land"
        model = AirbaseOperations(view, self.key)
        model.record("register", capacity=2, amount=0, ruling="Reviewed printed airport.")
        model.record("damage", capacity=2, amount=2, ruling="Recorded resolved air attack damage.")
        self.assertIn("zero", airbase_access_issue(view, self.key, "axis"))
        engineer = self.place()
        while current_substep(view.turn_state)["substep_id"] != "initial_administration":
            view.turn_state = advance_turn_state(view.turn_state)
        model.record("repair", capacity=2, amount=1, engineer_id=engineer, ruling="Confirmed construction work.")
        self.assertEqual(recorded_airbase(view, self.key)["hits"], 1)
        self.assertEqual(view.units[engineer]["ground_movement"]["spent"], "1")
        record = recorded_airbase(view, self.key)["base"]
        fighter = view.place_counter({"type_id": "fighter", "name": "Based fighter", "image_path": str(self.image),
                                      "category": "Air unit", "active_face": "front"},
                                     opening_entry_id="based-fighter", setup_location=record)
        view.turn_state = advance_turn_state(view.turn_state)
        availability = AirReadiness(view, self.key)
        with self.assertRaisesRegex(ValueError, "recorded airbase capacity and damage"):
            availability.record("axis", [fighter], 2, 0, ruling="Reviewed availability.")
        availability.record("axis", [fighter], 2, 1, ruling="Reviewed availability.")
        self.prepare_movement_phase()
        self.assertEqual(AirTransfer(view).launch_limit(fighter)[2], 48)
        model.record("damage", capacity=2, amount=1, ruling="Confirmed new hit after airbase attack.")
        with self.assertRaisesRegex(ValueError, "capacity to zero"):
            AirTransfer(view).launch_limit(fighter)
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(view.set_selected_hex_owner("allied"))
        self.assertIn("capture", airbase_access_issue(view, self.key, "allied"))
        model.record("capture", capacity=2, amount=0, ruling="Confirmed enemy control of the airport.")
        self.assertNotIn(fighter, view.units)
        self.assertTrue(airbase_access_issue(view, self.key, "allied", landing=True))
        self.assertTrue(view.undo_counter_action())
        self.assertIn(fighter, view.units)
        path = self.root / "captured-airbase.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn(fighter, view.units)
        self.assertEqual(recorded_airbase(view, self.key)["side"], "allied")
        site = view.canonical_hex_key(("Map 5", "HP-A", 10, 43))
        view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "axis"}
        view.map_definitions[site]["surface"] = "Land"
        AirbaseOperations(view, site).record("register", capacity=2, amount=0, ruling="Reviewed secondary base.")
        while current_substep(view.turn_state)["substep_id"] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        replacements = AirReplacements(view)
        [(loss, casualty)] = replacements.casualties("axis")
        self.assertEqual((casualty["disposition"], casualty["steps"]), ("EFT", 2))
        self.assertEqual(loss_credit(1, "EHT"), Fraction(1, 4))

        def post_from_dialog(dialog):
            dialog.side.setCurrentIndex(dialog.side.findData("axis"))
            dialog.theatre.setText("Eastern")
            dialog.aircraft_model.setText("Bf 109")
            dialog.ruling.setText("Airbase capture.")
            dialog.commit()
            self.assertEqual(dialog.result(), 1, dialog.feedback.text())
            return dialog.result()

        with patch.object(AirReplacementsDialog, "exec", post_from_dialog):
            self.inspector.air_replacements_button.click()
        with self.assertRaisesRegex(ValueError, "once|already"):
            replacements.record_credit("axis", loss, "Eastern", "Bf 109", "EFT", "Duplicate loss.")
        view.selected_hex_key = site
        with self.assertRaisesRegex(ValueError, "sufficient ARPs"):
            replacements.rebuild(loss, "front", ruling="Confirmed supply and Wing Allowance.")
        replacements.record_allowance("axis", "germany", "Luftwaffe", "Eastern", "1/2", "Reviewed half-wing limit.")
        replacements.rebuild(loss, "back", ruling="Rebuilt one step with the available ARP.")
        self.assertEqual(view.units[fighter]["active_face"], "back")
        turn = view.movement_window()[:2]
        due = [turn[0] + (turn[1] == 1), 1 - turn[1]]
        replacements.record_receipt("axis", "germany", "Luftwaffe", "Eastern", "Bf 109", "1", "Reviewed OA entry.",
                                    specialist=True, due=due, source_ref="Fixture OA p1 row 1")
        self.assertFalse(any(replacements.ledger()[3].values()))
        with self.assertRaisesRegex(ValueError, "already been scheduled"):
            replacements.record_receipt("axis", "germany", "Luftwaffe", "Eastern", "Bf 109", "1", "Reviewed OA entry.",
                                        specialist=True, due=due, source_ref="Fixture OA p1 row 1")
        while view.movement_window() != [*due, "initial_air_and_naval_coop"]:
            view.turn_state = advance_turn_state(view.turn_state)
        self.assertEqual(list(replacements.ledger()[3].values()), [1])
        with self.assertRaisesRegex(ValueError, "Wing Allowance"):
            replacements.rebuild(loss, "front", ruling="Confirmed airbase supply.")
        replacements.record_allowance("axis", "germany", "Luftwaffe", "Eastern", "1", "Reviewed revised allowance.")
        replacements.rebuild(loss, "front", ruling="Confirmed supply and Wing Allowance.")
        self.assertEqual(view.units[fighter]["hex_key"], site)
        self.assertEqual(list(replacements.ledger()[0].values()), [0])
        self.assertEqual(list(replacements.ledger()[3].values()), [0])
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[fighter]["active_face"], "back")
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[fighter]["hex_key"], site)
        self.assertEqual(view.units[fighter]["active_face"], "front")

    def test_naval_fuel_depleted_return_records_damage_and_replenishment(self):
        view = self.view
        port, sea = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 42)]
        catalog_path = self.write_definition()
        catalog = json.loads(catalog_path.read_text())
        catalog["definitions"]["same-type"].update(counter_category="Naval unit", unit_type="Destroyer", nationality="Germany",
                                                     naval={"front": {"ship_type": "DD", "tactical_speed": "6", "protection": "4"}})
        catalog_path.write_text(json.dumps(catalog))
        view.hexes[port] = {**view.movement_hex_record(port), "owner_side": "axis"}
        view.map_definitions[port].update(surface="Mixed land/water", port={"type": "General Port", "facilities": "Present"},
                                          port_component_verification_source="Reviewed dockyard")
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.selected_hex_key = port
        ship = self.place()
        groups, service = NavalTaskGroups(view), NavalPortService(view)

        def advance_to_segment(segment):
            while (current_substep(view.turn_state)["substep_id"] not in TASK_GROUP_WINDOWS
                   or naval_segment(view.movement_window()) != segment):
                self.assertLessEqual(view.turn_state["game_turn"], segment // 4 + 1)
                view.turn_state = advance_turn_state(view.turn_state)

        advance_to_segment(0)
        uid = groups.form([ship], "Short of fuel", 1, "Reviewed remaining SMA.")
        groups.sail(uid, sea, ["Alpha"], arrive=False, ruling="Reviewed departure.")
        self.assertEqual(groups.states()[uid]["fuel"], 0)
        advance_to_segment(1)
        with self.assertRaisesRegex(ValueError, "confirmed direct route"):
            groups.sail(uid, port, ["Alpha", "Port"], arrive=True, ruling="Reviewed route.")
        with self.assertRaisesRegex(ValueError, "fuel-depleted movement allowance"):
            groups.sail(uid, port, ["Alpha", "Bravo", "Charlie", "Delta", "Port"], arrive=True,
                        emergency_port_confirmed=True, ruling="Port too far.")
        groups.sail(uid, port, ["Alpha", "Port"], arrive=True, emergency_port_confirmed=True,
                    ruling="Direct route to the friendly supplied port.", manual_faces=[3, 2])
        self.assertEqual(view.units[ship]["naval_fuel_repair_turns"], 2)
        self.assertEqual(groups.states()[uid]["depleted_refuel_segments"], 2)
        self.assertTrue(view.undo_counter_action())
        save = self.root / "naval-depleted-return.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        with patch.object(view.dice_service, "roll", side_effect=AssertionError("Redo must use the recorded dice")):
            self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[ship]["naval_fuel_repair_turns"], 2)
        view.selected_hex_key = port
        with self.assertRaisesRegex(ValueError, "Complete the task group's port work"):
            groups.sail(uid, sea, ["Port"], arrive=False, ruling="Early departure.")
        refuel = {"facility": "Naval dockyard", "supplied": True, "ruling": "Reviewed supply and port facility."}
        groups.refuel(uid, **refuel, full_fuel=14, fuel_points=5)
        work = service.record(ship, "fuel_damage", **refuel)
        self.assertEqual(work["ready"], 3)
        advance_to_segment(3)
        with self.assertRaisesRegex(ValueError, "full naval movement segments"):
            groups.refuel(uid, **refuel)
        advance_to_segment(4)
        groups.refuel(uid, **refuel)
        self.assertNotIn("depleted_refuel_segments", groups.states()[uid])
        with self.assertRaisesRegex(ValueError, "port work has not finished"):
            service.record(ship, "complete", **refuel)
        advance_to_segment(8)
        service.record(ship, "complete", **refuel)
        self.assertNotIn("naval_fuel_repair_turns", view.units[ship])
        groups.sail(uid, sea, ["Port"], arrive=False, ruling="Repairs and replenishment completed.")

    def test_naval_extended_supply_reduces_cruising_speed_and_requires_port_recovery(self):
        view = self.view
        origin, sea, other_sea = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 42, 43)]
        catalog_path = self.write_definition()
        catalog = json.loads(catalog_path.read_text())
        catalog["definitions"]["same-type"].update(counter_category="Naval unit", unit_type="Destroyer", nationality="Germany",
                                                     naval={"front": {"ship_type": "DD", "tactical_speed": "7", "protection": "4"}})
        catalog_path.write_text(json.dumps(catalog))
        view.hexes[origin] = {**view.movement_hex_record(origin), "owner_side": "axis"}
        view.map_definitions[origin].update(surface="Mixed land/water", port={"type": "General Port"},
                                            port_component_verification_source="Reviewed port fixture")
        for site in (sea, other_sea):
            view.map_definitions[site].update(surface="Water", terrain=["Lake/Sea"])
        view.selected_hex_key = origin
        ship = self.place()
        groups = NavalTaskGroups(view)

        def advance_to_segment(segment):
            while (current_substep(view.turn_state)["substep_id"] not in TASK_GROUP_WINDOWS
                   or naval_segment(view.movement_window()) != segment):
                self.assertLessEqual(view.turn_state["game_turn"], segment // 4 + 1)
                view.turn_state = advance_turn_state(view.turn_state)

        advance_to_segment(0)
        uid = groups.form([ship], "Patrol", 40, "Reviewed full-tank SMA of the limiting ship.")
        with self.assertRaisesRegex(ValueError, "Full Supply"):
            groups.sail(uid, sea, ["Alpha"], arrive=False, ruling="Reviewed route.", extend_supply=True)
        groups.sail(uid, sea, ["Alpha"], arrive=False, ruling="Reviewed departure.", full_supply=True)
        advance_to_segment(1)
        too_long = ["Alpha", *[str(i) for i in range(15)]]
        with self.assertRaisesRegex(ValueError, "movement or fuel allowance"):
            groups.sail(uid, other_sea, too_long, arrive=False, ruling="Reviewed route.", extend_supply=True)
        groups.sail(uid, other_sea, ["Alpha", "Bravo"], arrive=False, ruling="Reviewed Extended Supply.", extend_supply=True)
        state = groups.states()[uid]
        self.assertEqual(state["fuel"], 58)
        self.assertEqual(cruising_allowance(state), 14)
        for segment in (2, 3):
            advance_to_segment(segment)
            groups.hold(uid, "Reviewed station time.")
        advance_to_segment(4)
        groups.sail(uid, sea, ["Bravo", "Alpha"], arrive=False, ruling="Reviewed fifth naval segment at sea.")
        advance_to_segment(5)
        groups.sail(uid, origin, ["Alpha"], arrive=True, ruling="Reviewed port access.")
        arrival = groups.states()[uid]
        self.assertEqual(arrival["recovery_until"], 8)
        self.assertEqual(arrival["fuel"], 21)
        self.assertNotIn("extended_supply", arrival)
        self.assertTrue(view.undo_counter_action())
        save = self.root / "extended-supply.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        for segment in (6, 7):
            advance_to_segment(segment)
            with self.assertRaisesRegex(ValueError, "two full naval segments"):
                groups.sail(uid, sea, ["Alpha"], arrive=False, ruling="Reviewed departure after recovery.")
        advance_to_segment(8)
        groups.sail(uid, sea, ["Alpha"], arrive=False, ruling="Reviewed departure after recovery.")
        self.assertNotIn("recovery_until", groups.states()[uid])
        self.assertEqual(cruising_allowance(groups.states()[uid]), 21)

    def test_naval_task_group_forms_sails_and_arrives_with_segment_and_fuel_spent(self):
        view = self.view
        origin, sea, port, opponent_port = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 42, 43, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        template = catalog["definitions"]["same-type"]
        template.update(counter_category="Naval unit", unit_type="Destroyer", nationality="Germany",
                        naval={"front": {"ship_type": "DD", "tactical_speed": "7", "protection": "4"}})
        catalog["definitions"]["slow"] = {**template, "naval": {"front": {"ship_type": "DD", "tactical_speed": "6", "protection": "4"}}}
        catalog["definitions"]["opponent"] = {**template, "nationality": "Soviet Union"}
        path.write_text(json.dumps(catalog))
        for key in (origin, port, opponent_port):
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": "allied" if key == opponent_port else "axis"}
            view.map_definitions[key].update(surface="Mixed land/water", port={"type": "General Port"},
                                             port_component_verification_source="Reviewed port fixture")
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.hexes[sea] = view.movement_hex_record(sea)
        view.selected_hex_key = origin
        fast = self.place()
        slow = view.place_counter({"type_id": "slow", "name": "Slow destroyer", "image_path": str(self.image)})
        while current_substep(view.turn_state)["substep_id"] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        groups = NavalTaskGroups(view)
        uid = groups.form([fast, slow], "North Fleet", 15, "Reviewed surface ships and remaining fuel.")
        self.assertEqual(groups.states()[uid]["allowance"], 14)
        routes = NavalRoutes(view)
        routes.record("Alpha", ruling="Reviewed starting port zone.")
        for key in (sea, port, opponent_port):
            view.selected_hex_key = key
            routes.record("Bravo", ruling="Reviewed water or port anchor.")
        with self.assertRaisesRegex(ValueError, "Review the printed connection"):
            groups.sail(uid, sea, ["Alpha", "Bravo"], arrive=False, ruling="Missing reviewed edge.")
        routes.record("Alpha", adjacent="Bravo", allowed=False, ruling="Reviewed closed edge.")
        with self.assertRaisesRegex(ValueError, "Review the printed connection"):
            groups.sail(uid, sea, ["Alpha", "Bravo"], arrive=False, ruling="Closed reviewed edge.")
        routes.record("Alpha", adjacent="Bravo", ruling="Reviewed open edge.")
        groups.sail(uid, sea, ["Alpha", "Bravo"], arrive=False, ruling="Confirmed adjacent printed sea zones.")
        self.assertEqual(view.units[fast]["hex_key"], sea)
        self.assertEqual(groups.states()[uid]["fuel"], 13)
        with self.assertRaisesRegex(ValueError, "recorded sea zone"):
            groups.sail(uid, port, ["Wrong zone"], arrive=True, ruling="Reviewed route.")
        groups.sail(uid, port, ["Bravo"], arrive=True, ruling="Reviewed friendly port access.")
        self.assertEqual(view.units[slow]["hex_key"], port)
        self.assertTrue(groups.states()[uid]["port"])
        self.assertEqual(groups.states()[uid]["spent"], 2)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[slow]["hex_key"], sea)
        path = self.root / "naval-task-group.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[slow]["hex_key"], port)
        self.assertTrue(groups.states()[uid]["port"])
        groups.sail(uid, sea, ["Bravo"], arrive=False, ruling="Confirmed second departure route.")
        while current_substep(view.turn_state)["substep_id"] != "pursuit_movement":
            view.turn_state = advance_turn_state(view.turn_state)
        groups.hold(uid, "Whole segment on station.")
        self.assertEqual(groups.states()[uid]["fuel"], 4)
        self.assertEqual(groups.states()[uid]["spent"], 8)
        with self.assertRaisesRegex(ValueError, "entire naval movement segment"):
            groups.sail(uid, port, ["Bravo"], arrive=True, ruling="Reviewed port.")
        view.selected_hex_key = opponent_port
        opponent_ship = view.place_counter({"type_id": "opponent", "name": "Opposing destroyer", "image_path": str(self.image)})
        opponent = groups.form([opponent_ship], "Opposing fleet", 15, "Reviewed opposing destroyer.")
        groups.sail(opponent, sea, ["BRAVO"], arrive=False, ruling="Confirmed route in Bravo.")
        spotting = NavalSpotting(view)
        self.assertIn(opponent, spotting.candidates(uid))
        result, reciprocal = spotting.record(uid, opponent, 0, reciprocal_modifier=0,
                                              ruling="Reviewed spotting and reciprocal checks.", manual_faces=[8, 5])
        self.assertTrue(result["spotted"])
        self.assertTrue(reciprocal["spotted"])
        self.assertEqual(spotting.spotted_groups("axis"), {opponent})
        self.assertEqual(spotting.spotted_groups("allied"), {uid})
        with self.assertRaisesRegex(ValueError, "untried"):
            spotting.record(uid, opponent, 0, ruling="Duplicate attempt.", manual_faces=[8])
        self.assertTrue(view.undo_counter_action())
        self.assertFalse(spotting.spotted_groups("axis"))
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        with patch.object(view.dice_service, "roll", side_effect=AssertionError("History must not reroll")):
            self.assertTrue(view.redo_counter_action())
        self.assertEqual(spotting.spotted_groups("axis"), {opponent})
        transit = NavalTransit(view)
        first = transit.resolve(uid, opponent, withdrawals={1: 0}, combat_range="Long",
                                volleys={0: (opponent_ship, 8, 0, False, 0), 1: (fast, 8, 0, False, 0)},
                                ruling="Reviewed speed, protection and net allocations.", manual_faces=[1, 7, 7])
        self.assertEqual(first["withdrawals"][0]["result"], "F")
        self.assertEqual(first["status"], "engaged")
        self.assertEqual(groups.states()[uid]["fuel"], 3)
        self.assertEqual(view.units[fast]["naval_hits"], 1)
        self.assertEqual(view.units[opponent_ship]["naval_hits"], 1)
        self.assertEqual(view.units[fast]["naval_ammo_spent"], 1)
        self.assertEqual(view.units[slow]["naval_ammo_spent"], 1)
        with self.assertRaisesRegex(ValueError, "active naval transit"):
            view.advance_turn_phase()
        sunk = transit.resolve(uid, opponent, withdrawals={}, combat_range="Long",
                               volleys={0: (opponent_ship, 8, 0, False, 0), 1: (fast, 1, 0, False, 0)},
                               ruling="Reviewed alternate combat result.", manual_faces=[7, 1])
        self.assertEqual(sunk["status"], "sunk")
        self.assertNotIn(opponent_ship, view.units)
        self.assertFalse(groups.states()[opponent]["members"])
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[opponent_ship]["naval_hits"], 1)
        second = transit.resolve(uid, opponent, withdrawals={0: 0}, combat_range="Long", volleys={},
                                 ruling="Reviewed disengagement.", manual_faces=[0])
        self.assertEqual(second["status"], "disengaged")
        self.assertFalse(groups.engagements())
        self.assertEqual(groups.states()[uid]["fuel"], 3)
        self.assertTrue(view.undo_counter_action())
        self.assertIn(uid, groups.engagements())
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        with patch.object(view.dice_service, "roll", side_effect=AssertionError("History must not reroll")):
            self.assertTrue(view.redo_counter_action())
        self.assertFalse(groups.engagements())
        for charge in (2, 3, 4):
            volleys = {0: (opponent_ship, 1, 0, False, 0), 1: (fast, 1, 0, False, 0)}
            transit.resolve(uid, opponent, withdrawals={}, combat_range="Long", volleys=volleys,
                            ruling="Reviewed combat and battery expenditure.", manual_faces=[1, 1])
            self.assertEqual(view.units[fast]["naval_ammo_spent"], charge)
            continuation = transit.resolve(uid, opponent, withdrawals={}, combat_range="Long", volleys=volleys,
                                           ruling="The same engagement retains its ammunition.", manual_faces=[1, 1]) if charge == 4 else None
            if continuation:
                self.assertEqual(len(continuation["shots"]), 2)
                self.assertEqual(view.units[fast]["naval_ammo_spent"], 4)
            transit.resolve(uid, opponent, withdrawals={0: 0, 1: 0}, combat_range="Long", volleys={},
                            ruling="Mutual disengagement.")
        depleted = transit.resolve(opponent, uid, withdrawals={}, combat_range="Long", volleys={},
                                   ruling="Both sides start with depleted batteries.", manual_faces=[])
        self.assertEqual(depleted["armed"], [[], []])
        self.assertEqual(depleted["shots"], [])
        transit.resolve(opponent, uid, withdrawals={0: 0, 1: 0}, combat_range="Long", volleys={},
                        ruling="Both sides disengage without firing.")
        turn = view.movement_window()[:2]
        while view.movement_window()[:2] == turn:
            view.turn_state = advance_turn_state(view.turn_state)
        self.assertFalse(spotting.spotted_groups("axis"))
        self.assertFalse(spotting.spotted_groups("allied"))

    def test_armour_and_engineer_rules_use_strength_thresholds_and_dates(self):
        self.assertEqual(artillery_factors("siege", support=0, city=True, major_fort=True, major_river=True),
                         (Fraction(1, 2), 4, Fraction(1, 2)))
        self.assertEqual(artillery_factors("heavy", support=1, ice=True, major_river=True), (1, 2, 1))
        self.assertEqual(combat_points("Armour", True, Fraction(3), (1941, 6, 2)), (6, 6))
        self.assertEqual(combat_points("Anti Tank", False, Fraction(2), (1943, 6, 1)), (0, 3))
        self.assertEqual(armour_shock(Fraction(1, 4)), 1)
        self.assertEqual(armour_shock(13), 4)
        self.assertEqual(antitank_effect(9, 6), -2)
        self.assertEqual(antitank_effect(3, 13), -2)
        engineers = engineer_points("Assault Engineer", Fraction(1), city=True, fort=False, field=False)
        self.assertEqual(engineer_drm(engineers, [Fraction(2), Fraction(1)]),
                         [("combat engineers", 2), ("river crossing engineers", 1)])
        view = self.view
        target = view.canonical_hex_key(("Map 5", "HP-A", 10, 44))
        origin = next(key for key, side in view.movement_neighbors(target, {}) if side == 0)
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base["ground"]["front"].update(format="Separate attack / defense / movement", attack="8", defense="6")
        catalog["definitions"]["same-type"] = {**base, "unit_type": "Armour", "nationality": "Germany", "unit_size": "Division"}
        catalog["definitions"]["at"] = {**base, "unit_type": "Anti Tank", "nationality": "Soviet Union", "unit_size": "Division"}
        catalog["definitions"]["engineer"] = {**base, "unit_type": "Combat Engineer", "nationality": "Germany", "unit_size": "Regiment"}
        path.write_text(json.dumps(catalog))
        for key, owner in ((origin, "axis"), (target, "allied")):
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": owner}
        self.review_attack_fixture(target, origin)
        view.map_definitions[target]["hexsides"]["0"]["fortification"] = "Absent"
        view.selected_hex_key = origin
        armour = [self.place(), self.place()]
        engineer = view.place_counter({"type_id": "engineer", "name": "Combat engineers", "image_path": str(self.image)})
        view.selected_hex_key = target
        defenders = [view.place_counter({"type_id": "at", "name": f"AT {index}", "image_path": str(self.image)}) for index in range(2)]
        with patch.object(view, "ground_supply_status", side_effect=lambda unit: "General" if unit["unit_id"] in defenders else "Offensive"):
            result = view.ground_combat_factors({"attack_id": "test-effects", "target_hex": target, "attacker_ids": [*armour, engineer]},
                                                edges={uid: 0 for uid in [*armour, engineer]})
            self.assertIn(("armour shock", 2), result.modifiers)
            self.assertIn(("anti-tank", -1), result.modifiers)
            view.map_definitions[target]["hexsides"]["0"]["waterway"] = "Minor River"
            river = view.ground_combat_factors({"attack_id": "test-effects", "target_hex": target, "attacker_ids": [*armour, engineer]},
                                               edges={uid: 0 for uid in [*armour, engineer]})
            self.assertIn(("river crossing engineers", 1), river.modifiers)

    def test_amphibious_evacuation_embarks_in_both_segments_and_posts_srp_on_arrival(self):
        from game.action_history import replacement_history
        from game.amphibious_evacuation import AmphibiousEvacuation
        from game.amphibious_evacuation_dialog import AmphibiousEvacuationDialog
        from game.naval_spotting import NavalSpotting

        view = self.view
        beach = self.key
        sea, port = [site for site, _ in view.movement_neighbors(beach, {})][:2]
        for site in (beach, sea, port):
            self.review_attack_fixture(site)
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "axis"}
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.map_definitions[port].update(surface="Mixed land/water", port={"type": "General Port"},
                                         port_component_verification_source="Reviewed test port")
        catalog_path = self.write_definition()
        catalog = json.loads(catalog_path.read_text())
        infantry = catalog["definitions"]["same-type"]
        infantry.update(nationality="Germany", unit_size="Regiment", service="Army")
        for uid, code, points in (("lift", "NSP", "4"), ("lc", "LC", "1")):
            catalog["definitions"][uid] = {**infantry, "counter_category": "Naval unit",
                                            "unit_type": "Naval Shipping Points" if code == "NSP" else "Landing Craft",
                                            "naval": {"front": {"ship_type": code, "capacity_code": points, "tactical_speed": "2"}}}
        catalog_path.write_text(json.dumps(catalog))
        first, second = self.place(), self.place()
        view.selected_hex_key = port
        ships = [view.place_counter({"type_id": kind, "name": kind, "image_path": str(self.image)}) for kind in ("lift", "lc")]
        while view.turn_state["at_game_turn_start"]:
            view.turn_state = advance_turn_state(view.turn_state)
        view.selected_hex_key = beach
        dialog = AmphibiousEvacuationDialog(view)
        self.assertEqual(dialog.operation.currentData(), "declare")
        evacuation = AmphibiousEvacuation(view)
        evacuation.declare(beach, "Reviewed beach for both segments")
        with self.assertRaisesRegex(ValueError, "once"):
            AmphibiousEvacuation(view).declare(beach, "Duplicate declaration")
        while view.movement_window()[2] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        routes = NavalRoutes(view)
        for site in (port, sea):
            view.selected_hex_key = site
            routes.record("Bravo", ruling="Reviewed test approach")
        view.selected_hex_key = port
        groups = NavalTaskGroups(view)
        group = groups.form(ships, "Evacuation convoy", 25, "Reviewed shipping")
        groups.sail(group, sea, ["Bravo"], arrive=False, ruling="First-segment approach")
        basis = {"infantry": "1", "armour": "1", "artillery": "1", "heavy_armour": "0"}
        first_row = AmphibiousEvacuation(view).embark(group, beach, first, landing_craft=1, basis=basis,
                                                     ruling="One landing craft for equipment rescue")
        self.assertNotIn(first, view.units)
        self.assertEqual(first_row["left"]["armour"], "3/4")
        self.assertIn(group, NavalSpotting(view).spotted_groups("allied"))
        self.assertEqual(replacement_history(view.action_history["entries"])[0], {})
        while view.movement_window()[2] != "pursuit_movement":
            view.turn_state = advance_turn_state(view.turn_state)
        second_row = AmphibiousEvacuation(view).embark(group, beach, second, landing_craft=0, basis=basis,
                                                      ruling="Second-segment embarkation")
        self.assertNotIn(second, view.units)
        groups.sail(group, port, ["Bravo"], arrive=True, ruling="Friendly port arrival")
        for row in (first_row, second_row):
            AmphibiousEvacuation(view).arrive(group, row["reference"], "North", "Reviewed unloading port")
        scope = ("axis", "germany", "army", "north")
        pools, posts, _ = replacement_history(view.action_history["entries"])
        self.assertEqual(pools[scope]["infantry"], 2)
        self.assertEqual(pools[scope]["armour"], Fraction(1, 4))
        self.assertEqual({uid for _, uid in posts}, {first, second})
        self.assertTrue(view.undo_counter_action())
        save = self.root / "evacuation.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertIn(second_row["reference"], groups.states()[group]["cargo"])
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn(second_row["reference"], groups.states()[group]["cargo"])
        while phasing_side(view.turn_state) != "allied" or view.movement_window()[2] != "initial_administration":
            view.turn_state = advance_turn_state(view.turn_state)
        view.hexes[beach]["owner_side"] = "allied"
        captured = AmphibiousEvacuation(view).capture(first_row["reference"], nation="Soviet Union", service="Red Army",
                                                     theatre="North", ruling="Allied forces controlled the beach", manual_faces=[0])
        self.assertEqual(captured["recovered"]["artillery"], "7/8")
        entries = view.action_history["entries"]
        opponent = ("allied", "soviet union", "red army", "north")
        self.assertNotIn(opponent, replacement_history(entries)[0])
        early = {"kind": "turn_advance", "payload": {"after_turn": {"game_turn": captured["available_turn"] - 1}}}
        self.assertNotIn(opponent, replacement_history([*entries, early])[0])
        due = {"kind": "turn_advance", "payload": {"after_turn": {"game_turn": captured["available_turn"]}}}
        self.assertEqual(replacement_history([*entries, early, due])[0][opponent]["armour"], Fraction(7, 4))

    def test_naval_convoy_cargo_stays_aboard_and_books_ports(self):
        view = self.view
        origin, destination = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (38, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        infantry = catalog["definitions"]["same-type"]
        infantry.update(nationality="Germany", unit_size="Regiment")
        catalog["definitions"]["lift"] = {**infantry, "counter_category": "Naval unit", "unit_type": "Naval Shipping Points",
                                          "naval": {"front": {"ship_type": "NSP", "capacity_code": "4D", "tactical_speed": "2"}}}
        path.write_text(json.dumps(catalog))
        for key in (origin, destination):
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": "axis"}
            view.map_definitions[key].update(surface="Mixed land/water", port={"type": "General Port"},
                                             port_component_verification_source="Reviewed test port.")
        view.selected_hex_key = origin
        infantry_id = self.place()
        lift = view.place_counter({"type_id": "lift", "name": "Test NSP", "image_path": str(self.image)})
        while current_substep(view.turn_state)["substep_id"] != "initial_administration":
            view.turn_state = advance_turn_state(view.turn_state)
        view.record_supply_logistics("germany", origin, "receipt", gsp=4)

        def next_window():
            now = view.movement_window()
            while True:
                view.turn_state = advance_turn_state(view.turn_state)
                if view.movement_window() != now and view.movement_window()[2] == "movement_naval_segments" and phasing_side(view.turn_state) == "axis":
                    return

        next_window()
        groups = NavalTaskGroups(view)
        convoy = groups.form([lift], "Test convoy", 25, "Reviewed shipping.")
        cargo = NavalCargo(view)
        stock = cargo.record(convoy, operation="load", nation="germany", gsp="4", ruling="Reviewed four GSP for shipping.")
        self.assertEqual(view.supply_stock("germany", origin)[1], 0)
        with self.assertRaisesRegex(ValueError, "movement points"):
            cargo.record(convoy, operation="load", unit_id=infantry_id, ruling="Busy convoy.")
        next_window()
        troops = cargo.record(convoy, operation="load", unit_id=infantry_id, ruling="Reviewed regiment at the start of the segment.")
        self.assertIsNone(view.units[infantry_id]["hex_key"])
        self.assertNotIn(infantry_id, view.unit_items)
        groups.sail(convoy, destination, ["North"], arrive=True, ruling="Reviewed cargo route.")
        self.assertEqual(set(groups.states()[convoy]["cargo"]), {stock["cargo_id"], troops["cargo_id"]})
        save = self.root / "convoy-cargo.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.units[infantry_id]["naval_cargo"], convoy)
        view.selected_hex_key = destination
        cargo.record(convoy, operation="unload", cargo_id=troops["cargo_id"], ruling="Reviewed offloading berth.")
        self.assertEqual(view.units[infantry_id]["hex_key"], destination)
        self.assertEqual(view.units[infantry_id]["ground_movement"]["spent"], "2")
        next_window()
        cargo.record(convoy, operation="unload", cargo_id=stock["cargo_id"], ruling="Supplies received at the port.")
        self.assertEqual(view.supply_stock("germany", destination)[1], 4)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.supply_stock("germany", destination)[1], 0)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.supply_stock("germany", destination)[1], 4)

    def test_calculated_transit_fire_applies_ship_types_damage_and_shore_support(self):
        view = self.view
        axis_port, sea, battery_site, allied_port = [
            view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 42, 43, 44)
        ]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        for key, nation, code, protection, gunnery in (
            ("same-type", "Germany", "BB", "8", "60"), ("reserve", "Germany", "DD", "4", "5"),
            ("opponent", "Soviet Union", "DD", "4", "18"),
        ):
            catalog["definitions"][key] = {**base, "counter_category": "Naval unit", "nationality": nation,
                                             "unit_type": "Battleship" if code == "BB" else "Destroyer",
                                             "naval": {"front": {"ship_type": code, "tactical_speed": "6",
                                                                 "protection": protection, "gunnery": gunnery,
                                                                 "torpedo": "2" if code == "DD" else "0"}}}
        path.write_text(json.dumps(catalog))
        for site, side in ((axis_port, "axis"), (allied_port, "allied")):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": side}
            view.map_definitions[site].update(surface="Mixed land/water", port={"type": "General Port"},
                                              port_component_verification_source="Reviewed test port")
        view.hexes[battery_site] = view.movement_hex_record(battery_site)
        view.map_definitions[battery_site]["surface"] = "Mixed land/water"
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.selected_hex_key = axis_port
        battleship, reserve = [view.place_counter({"type_id": key, "name": key, "image_path": str(self.image)})
                               for key in ("same-type", "reserve")]
        view.selected_hex_key = allied_port
        destroyer = view.place_counter({"type_id": "opponent", "name": "Destroyer", "image_path": str(self.image)})
        while current_substep(view.turn_state)["substep_id"] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        groups = NavalTaskGroups(view)
        view.selected_hex_key = axis_port
        axis = groups.form([battleship, reserve], "Support group", 20, "Reviewed ships.")
        groups.sail(axis, sea, ["Bravo"], arrive=False, ruling="Reviewed route.")
        NavalGunfire(view).record(axis, battery_site, [battleship], gunnery=8, ruling="Reviewed shore support.")
        view.selected_hex_key = allied_port
        allied = groups.form([destroyer], "Opposing group", 20, "Reviewed destroyer.")
        groups.sail(allied, sea, ["Bravo"], arrive=False, ruling="Reviewed route.")
        NavalSpotting(view).record(axis, allied, 0, ruling="Reviewed spotting.", manual_faces=[8])
        transit = NavalTransit(view)
        storm = {"value": {"weather": "S", "sea_condition": "Stormy"}}
        with patch.object(view, "evaluate_hex_weather", return_value=storm):
            dialog = NavalTransitDialog(view, axis)
        self.addCleanup(dialog.close)
        dialog.calculated.setChecked(True)
        self.assertFalse(dialog.sources[0].isHidden())
        self.assertTrue(dialog.net[0].isHidden())
        self.assertGreaterEqual(dialog.sources[0].findData(battleship), 0)
        self.assertEqual(dialog.combat_range.currentText(), "Short")
        self.assertFalse(dialog.combat_range.isEnabled())
        self.assertEqual(dialog.sea.currentData(), "Stormy")
        for box, navy in zip(dialog.gunnery_navies, ("Germany", "USSR")):
            box.setCurrentIndex(box.findData(navy))
        options = {"withdrawals": {}, "combat_range": "Short", "ruling": "Reviewed short range and DRMs.",
                   "volleys": {0: (destroyer, 99, 0, False, 0), 1: (battleship, 99, 0, False, 0)},
                   "maneuver_navies": [box.currentData() for box in dialog.gunnery_navies]}
        night_order = {"requested": True, "polar_modifier": 0, "choice": "Torpedo",
                       "capabilities": ["Untrained", "Untrained"]}
        night_volley = {0: (destroyer, 9, 0, False, 0), 1: (battleship, 1, 0, False, 0)}
        trial = transit.resolve(axis, allied, **{**options, "combat_range": "Long", "volleys": night_volley,
                                                "withdrawals": {1: 0}},
                                range_orders=[{"direction": "Close", "nem": 0}, None],
                                night_order=night_order, manual_faces=[3, 3, 0, 1, 1, 3])
        self.assertTrue(trial["night_combat"]["active"])
        self.assertEqual(trial["bands"], ["Short", "Short"])
        self.assertIsNotNone(trial["shots"][0]["critical"])
        self.assertEqual(trial["withdrawals"][0]["night_drm"], 2)
        self.assertEqual(trial["range_checks"][0]["night_drm"], 2)
        self.assertEqual(trial["next_bands"][0], "Torpedo")
        self.assertTrue(view.undo_counter_action())
        trial = transit.resolve(axis, allied, **options, fire_sources={},
                                night_order={**night_order, "capabilities": ["NNCT", "Untrained"]},
                                torpedo_orders=[{"source": reserve, "target": destroyer, "attacks": 1,
                                                  "modifier": 0, "critical_drm": 0}, None],
                                manual_faces=[1, 0, 6, 1])
        self.assertEqual(trial["bands"], ["Torpedo", "Torpedo"])
        self.assertEqual(trial["torpedoes"][0]["hits"], 1)
        self.assertEqual(len(trial["torpedoes"][0]["critical"]), 1)
        self.assertTrue(view.undo_counter_action())
        night_save = self.root / "night-transit.json"
        view.save_campaign(night_save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(night_save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(transit.groups.engagements()[axis]["night_combat"], trial["night_combat"])
        self.assertTrue(view.undo_counter_action())
        with patch.object(view, "evaluate_hex_weather", return_value=storm):
            evasion = transit.resolve(axis, allied, **{**options, "withdrawals": {1: 0}}, fire_sources={},
                                      manual_faces=[8])
        self.assertEqual(evasion["status"], "evaded")
        self.assertIn(allied, NavalSpotting(view).spotted_groups("axis"))
        self.assertNotIn(allied, transit.targets(axis))
        following_window = [*view.movement_window()[:2], "pursuit_movement"]
        with patch.object(view, "movement_window", return_value=following_window):
            self.assertIn(allied, transit.targets(axis))
        self.assertTrue(view.undo_counter_action())
        self.assertIn(allied, transit.targets(axis))
        with patch.object(view, "evaluate_hex_weather", return_value=storm):
            first = transit.resolve(axis, allied, **{**options, "combat_range": "Long", "withdrawals": {0: 0}},
                                    fire_sources={0: battleship, 1: destroyer}, manual_faces=[2, 1, 0])
        self.assertEqual(first["range"], "Short")
        self.assertEqual(first["withdrawals"][0]["result"], "F*")
        self.assertEqual(first["withdrawals"][0]["efficiency_drm"], 1)
        self.assertEqual(first["conditions"], {"weather": "S", "sea": "Stormy"})
        self.assertEqual([shot["net"] for shot in first["shots"]], [2, 1])
        self.assertEqual(first["shots"][0]["calculation"]["effective"], "6")
        self.assertEqual(first["shots"][0]["calculation"]["ammunition_factor"], "1/5")
        self.assertEqual(first["shots"][1]["calculation"]["target_factor"], "1/2")
        self.assertEqual(view.units[battleship]["naval_hits"], 1)
        self.assertEqual(view.units[battleship]["naval_ammo_spent"], 2)
        self.assertNotIn("naval_ammo_spent", view.units[reserve])
        second = transit.resolve(axis, allied, **options, fire_sources={0: battleship},
                                 range_orders=[{"direction": "Close", "nem": 0}, None], manual_faces=[1, 7])
        self.assertEqual(second["shots"][0]["calculation"]["damage_adjusted"], "50")
        self.assertEqual(second["shots"][0]["net"], 1)
        self.assertEqual(view.units[battleship]["naval_ammo_spent"], 2)
        self.assertEqual(second["range_checks"][0]["speed_drm"], "-1")
        self.assertEqual(second["range_checks"][0]["efficiency_drm"], 2)
        self.assertEqual(second["next_bands"], ["Torpedo", "Short"])
        third = transit.resolve(axis, allied, **options, fire_sources={0: reserve},
                                range_orders=[None, {"direction": "Close", "nem": 0}], manual_faces=[1, 9])
        self.assertEqual(third["bands"], ["Torpedo", "Short"])
        self.assertEqual(third["range_checks"][0]["efficiency_drm"], -2)
        self.assertEqual(third["next_bands"], ["Torpedo", "Torpedo"])
        self.assertEqual(third["shots"][0]["calculation"]["target_factor"], "2")
        self.assertEqual(view.units[reserve]["naval_ammo_spent"], 1)
        self.assertTrue(view.undo_counter_action())
        save = self.root / "calculated-transit.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertNotIn("naval_ammo_spent", view.units[reserve])
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[reserve]["naval_ammo_spent"], 1)
        resumed = NavalTransitDialog(view, axis)
        self.addCleanup(resumed.close)
        self.assertEqual([box.currentData() for box in resumed.gunnery_navies], ["Germany", "USSR"])
        order = {"attacks": 1, "modifier": 0, "critical_drm": 0}
        fourth = transit.resolve(axis, allied, **options, fire_sources={}, torpedo_orders=[
            {**order, "source": reserve, "target": destroyer},
            {**order, "source": destroyer, "target": battleship},
        ], manual_faces=[9, 5, 0, 6, 1])
        self.assertEqual([attack["hits"] for attack in fourth["torpedoes"]], [0, 1])
        self.assertEqual(view.units[battleship]["naval_hits"], 2)
        self.assertEqual(view.units[reserve]["naval_torpedo_spent"], 1)
        self.assertTrue(view.undo_counter_action())
        self.assertNotIn("naval_torpedo_spent", view.units[reserve])
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[destroyer]["naval_torpedo_spent"], 1)
        with self.assertRaisesRegex(ValueError, "Open out of Torpedo"):
            transit.resolve(axis, allied, **{**options, "withdrawals": {1: 0}}, fire_sources={}, manual_faces=[])
        opening = transit.resolve(axis, allied, **options, fire_sources={},
                                  range_orders=[{"direction": "Open", "nem": 0}, {"direction": "Open", "nem": 0}],
                                  manual_faces=[])
        self.assertEqual(opening["next_bands"], ["Short", "Short"])
        self.assertFalse(opening["range_checks"])
        parting = transit.resolve(axis, allied, **{**options, "withdrawals": {1: 0}},
                                 fire_sources={0: battleship}, manual_faces=[4, 1])
        self.assertEqual(parting["status"], "disengaged")
        self.assertEqual(parting["withdrawals"][0]["result"], "F*")
        self.assertEqual(parting["withdrawals"][0]["efficiency_drm"], -2)
        self.assertEqual(parting["conditions"], first["conditions"])
        self.assertEqual(parting["shots"][0]["range"], "Long")
        self.assertEqual(parting["shots"][0]["calculation"]["effective"], "14/5")
        self.assertEqual(view.units[battleship]["naval_ammo_spent"], 2)

    def test_calculated_transit_multiple_gunnery_rolls_and_automatic_criticals(self):
        view = self.view
        axis_port, sea, allied_port = [
            view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 42, 44)
        ]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        for key, nation, kind, code, protection, guns in (
            ("same-type", "Germany", "Battleship", "BB", "8", "50"),
            ("escort-dd", "Germany", "Destroyer", "DD", "4", "11"),
            ("target-dd", "Soviet Union", "Destroyer", "DD", "3", "5"),
        ):
            catalog["definitions"][key] = {**base, "counter_category": "Naval unit", "nationality": nation,
                                            "unit_type": kind, "naval": {"front": {
                                                "ship_type": code, "tactical_speed": "6", "protection": protection,
                                                "gunnery": guns,
                                            }}}
        path.write_text(json.dumps(catalog))
        for site, side in ((axis_port, "axis"), (allied_port, "allied")):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": side}
            view.map_definitions[site].update(surface="Mixed land/water", port={"type": "General Port"},
                                              port_component_verification_source="Reviewed test port")
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.selected_hex_key = axis_port
        battleship = self.place()
        escort = view.place_counter({"type_id": "escort-dd", "name": "Escort", "image_path": str(self.image)})
        view.selected_hex_key = allied_port
        target, reserve = [view.place_counter({"type_id": "target-dd", "name": name, "image_path": str(self.image)})
                           for name in ("Target", "Reserve")]
        while current_substep(view.turn_state)["substep_id"] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        groups = NavalTaskGroups(view)
        view.selected_hex_key = axis_port
        axis = groups.form([battleship, escort], "Battleship group", 20, "Reviewed battleship and escort.")
        groups.sail(axis, sea, ["Bravo"], arrive=False, ruling="Reviewed route.")
        view.selected_hex_key = allied_port
        allied = groups.form([target, reserve], "Destroyer group", 20, "Reviewed destroyers.")
        groups.sail(allied, sea, ["Bravo"], arrive=False, ruling="Reviewed route.")
        NavalSpotting(view).record(axis, allied, 0, ruling="Reviewed spotting.", manual_faces=[8])
        row = NavalTransit(view).resolve(
            axis, allied, withdrawals={}, volleys={0: (target, 0, 0, False, 0)}, combat_range="Short",
            ruling="Reviewed optional secondary guns.", fire_sources={0: battleship},
            gunnery_rules={"full_secondary": True}, manual_faces=[0, 1, 1, 1, 1],
        )
        self.assertEqual([shot["net"] for shot in row["shots"]], [11, 11, 1])
        self.assertEqual([bool(shot["critical"]) for shot in row["shots"]], [True, True, False])
        self.assertEqual(row["shots"][0]["calculation"]["effective"], "32")
        self.assertNotIn(target, view.units)
        self.assertEqual(view.units[battleship]["naval_ammo_spent"], 1)
        self.assertTrue(view.undo_counter_action())
        self.assertIn(target, view.units)
        save = self.root / "multiple-gunnery-rolls.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn(target, view.units)
        self.assertEqual(view.units[battleship]["naval_ammo_spent"], 1)
        self.assertTrue(view.undo_counter_action())
        dialog = NavalTransitDialog(view, axis)
        self.addCleanup(dialog.close)
        dialog.calculated.setChecked(True)
        dialog.sources[1].setCurrentIndex(dialog.sources[1].findData(None))
        dialog.gunnery_navies[0].setCurrentIndex(dialog.gunnery_navies[0].findData("Germany"))
        self.assertTrue(dialog.gunnery_radars[0].isEnabled())
        dialog.gunnery_radars[0].setChecked(True)
        for uid, victim, share in ((battleship, target, 50), (battleship, reserve, 50), (escort, target, 100)):
            dialog.sources[0].setCurrentIndex(dialog.sources[0].findData(uid))
            dialog.target[0].setCurrentIndex(dialog.target[0].findData(victim))
            dialog.add_allocation(0, share)
        plan = dialog.gunnery_allocations()
        transit = NavalTransit(view)
        options = dict(withdrawals={}, volleys={}, combat_range="Short", ruling="Reviewed pooled and split fire.",
                       gunnery_rules={"full_secondary": True}, sea="Stormy",
                       gunnery_environment=[dialog.gunnery_profile(side) for side in (0, 1)])
        with self.assertRaisesRegex(ValueError, "at most 100%"):
            overflow = [[{**plan[0][0], "share": "3/4"}, *plan[0][1:]], []]
            transit.resolve(axis, allied, **options, gunnery_orders=overflow)
        pooled = transit.resolve(axis, allied, **options, gunnery_orders=plan, manual_faces=[0, 1, 1, 1, 1, 1])
        self.assertEqual([shot["net"] for shot in pooled["shots"]], [11, 11, 7, 11, -1])
        self.assertEqual([shot["calculation"]["split_drm"] for shot in pooled["shots"]], [-2] * 5)
        self.assertEqual([shot["calculation"]["interference_drm"] for shot in pooled["shots"]], [-1, -1, -1, 0, 0])
        self.assertTrue(all(shot["chart_drm"] == {"sea": -2, "efficiency": 1, "radar": 1} for shot in pooled["shots"]))
        self.assertEqual(view.units[target]["naval_hits"], 1)
        self.assertEqual(view.units[escort]["naval_ammo_spent"], 1)
        self.assertEqual(view.units[battleship]["naval_ammo_spent"], 1)
        self.assertTrue(view.undo_counter_action())
        save = self.root / "pooled-gunnery.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[target]["naval_hits"], 1)
        transit.resolve(axis, allied, **options, gunnery_orders=plan, manual_faces=[1] * 5)
        self.assertEqual(view.units[escort]["naval_ammo_spent"], 1)
        self.assertEqual(view.units[battleship]["naval_ammo_spent"], 1)

    def test_naval_support_debits_position_and_replays_expenditure(self):
        view = self.view
        port, sea, target = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 42, 43)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"].update(
            counter_category="Naval unit", unit_type="Cruiser", nationality="Germany",
            naval={"front": {"ship_type": "CA", "tactical_speed": "6", "protection": "4", "gunnery": "8"}},
        )
        catalog["definitions"]["battery"] = {
            **catalog["definitions"]["same-type"], "counter_category": "Ground unit", "unit_type": "Coastal Defense",
            "nationality": "Soviet Union", "ground": {"front": {"format": "Coastal defense", "cd_level": "4", "cd_long": "1"}},
        }
        path.write_text(json.dumps(catalog))
        view.hexes[port] = {**view.movement_hex_record(port), "owner_side": "axis"}
        view.map_definitions[port].update(surface="Mixed land/water", port={"type": "General Port"},
                                          port_component_verification_source="Reviewed port fixture")
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.map_definitions[target]["surface"] = "Mixed land/water"
        view.hexes[target] = {**view.movement_hex_record(target), "owner_side": "allied"}
        view.hexes[sea] = view.movement_hex_record(sea)
        view.selected_hex_key = target
        battery = view.place_counter({"type_id": "battery", "active_face": "front", "name": "Coastal battery",
                                      "image_path": str(self.image)})
        view.selected_hex_key = port
        cruiser = self.place()
        while current_substep(view.turn_state)["substep_id"] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        groups = NavalTaskGroups(view)
        group = groups.form([cruiser], "Support group", 20, "Reviewed cruiser.")
        groups.sail(group, sea, ["Bravo"], arrive=False, ruling="Reviewed route.")
        row = NavalGunfire(view).record(group, target, [cruiser], gunnery=8, ruling="Verified coastal support.")
        self.assertEqual(row["strength"], "1")
        self.assertEqual(groups.states()[group]["fuel"], 14)
        self.assertEqual(groups.states()[group]["spent"], 6)
        self.assertEqual(len(recorded_naval_support(view, target, "axis")), 1)
        self.assertIn(group, NavalSpotting(view).spotted_groups("allied"))
        self.assertTrue(view.undo_counter_action())
        self.assertNotIn("naval_ngs_spent", view.units[cruiser])
        save = self.root / "naval-support.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertTrue(view.units[cruiser]["naval_ngs_spent"])
        self.assertEqual(len(recorded_naval_support(view, target, "axis")), 1)
        with patch.object(view, "evaluate_hex_weather", return_value={"value": {"weather": "P", "sea_condition": "Rough"}}):
            reviewed = CoastalDefence(view).record(
                group, battery, weather="G", sea="Calm", waters="Fjord", drm=0, critical_drm=0,
                ruling="Recorded Poor weather and reviewed fjord.", manual_faces=[8],
            )
        self.assertEqual(reviewed["weather"], "P")
        self.assertEqual([shot["range"] for shot in reviewed["shots"]], ["Short"])
        self.assertEqual(reviewed["shots"][0]["chart_drm"], {"sea": -1, "fuel_or_river": 0, "fjord": 2})
        self.assertTrue(view.undo_counter_action())
        volley = CoastalDefence(view).record(group, battery, weather="G", drm=0, critical_drm=0,
                                             ruling="Reviewed range and firing conditions.", manual_faces=[0, 0])
        self.assertTrue(volley["simultaneous"])
        self.assertEqual([shot["range"] for shot in volley["shots"]], ["Long", "Short"])
        self.assertNotIn(cruiser, view.units)
        self.assertEqual(len(recorded_naval_support(view, target, "axis")), 1)
        self.assertTrue(view.undo_counter_action())
        save = self.root / "coastal-gunfire.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn(cruiser, view.units)
        self.assertEqual(groups.states()[group]["members"], [])

    def test_naval_intelligence_allocates_contacts_and_assigns_port_watch_to_departing_convoy(self):
        self.assertEqual(nim_result("western_allies", "allied", 1942, 6, 6)["result"], "F*")
        self.assertEqual(nim_result("western_allies", "allied", 1942, 7, 6)["allowance"], {"task_force": 1, "convoy": 1})
        self.assertEqual(nim_result("western_allies", "allied", 1943, 6, 5)["allowance"], {"task_force": 2, "convoy": "all"})
        with self.assertRaisesRegex(ValueError, "no surface contacts"):
            nim_result("ussr", "allied", 1942, 7, 9)
        view = self.view
        port, sea = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 42)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        ship = catalog["definitions"]["same-type"]
        ship.update(counter_category="Naval unit", unit_type="Cruiser", nationality="United Kingdom",
                    naval={"front": {"ship_type": "CA", "tactical_speed": "6", "protection": "4"}})
        catalog["definitions"]["lift"] = {**ship, "unit_type": "Naval Shipping Points", "naval": {
            "front": {"ship_type": "NSP", "tactical_speed": "2", "capacity_code": "1"}}}
        path.write_text(json.dumps(catalog))
        view.hexes[port] = {**view.movement_hex_record(port), "owner_side": "allied"}
        view.map_definitions[port].update(surface="Mixed land/water", port={"type": "General Port"},
                                            port_component_verification_source="Reviewed Allied port")
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.selected_hex_key = port
        cruiser = self.place()
        lift = view.place_counter({"type_id": "lift", "name": "Shipping", "image_path": str(self.image)})
        groups, nim, spots = NavalTaskGroups(view), NavalIntelligence(view), NavalSpotting(view)

        def advance(game_turn, side, phase):
            while (view.turn_state["game_turn"] != game_turn or phasing_side(view.turn_state) != side
                   or current_substep(view.turn_state)["substep_id"] != phase):
                self.assertLessEqual(view.turn_state["game_turn"], game_turn)
                view.turn_state = advance_turn_state(view.turn_state)

        advance(1, "allied", "movement_naval_segments")
        task_force = groups.form([cruiser], "Cruiser force", 18, "Reviewed type and fuel.")
        advance(2, "axis", "initial_administration")
        result = nim.search("germany", ruling="German intelligence search.", manual_faces=[6])
        self.assertEqual(result, {"drm": 2, "result": "S", "allowance": {"task_force": 1, "convoy": 1}})
        with self.assertRaisesRegex(ValueError, "already rolled"):
            nim.search("germany", ruling="Repeat search.")
        search_id, _ = nim.current_searches()["germany"]
        with self.assertRaisesRegex(ValueError, "no suitable group"):
            nim.assign(search_id, "task_force", site=port, ruling="Cruiser force is already an eligible target.")
        nim.assign(search_id, "task_force", group=task_force, ruling="Reviewed cruiser contact in port.")
        nim.assign(search_id, "convoy", site=port, ruling="No convoy to assign the second allowance to.")
        self.assertIn(task_force, spots.spotted_groups("axis"))
        self.assertNotIn(task_force, spots.spotted_groups("allied"))
        advance(2, "allied", "movement_naval_segments")
        convoy = groups.form([lift], "Outbound convoy", 16, "Reviewed ship manifest.")
        self.assertFalse(nim.port_watches(convoy))
        groups.sail(convoy, sea, ["Bravo"], arrive=False, ruling="Left the watched port.")
        watch_id, = nim.port_watches(convoy)
        nim.claim(convoy, watch_id)
        self.assertEqual(spots.spotted_groups("axis"), {task_force, convoy})
        self.assertFalse(nim.port_watches(convoy))
        self.assertTrue(view.undo_counter_action())
        save = self.root / "naval-intelligence.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(spots.spotted_groups("axis"), {task_force, convoy})
        advance(3, "axis", "initial_administration")
        self.assertFalse(spots.spotted_groups("axis"))

    def test_coastal_watchers_spot_on_partial_success_until_the_group_leaves_the_zone(self):
        view = self.view
        origin, sea, other_sea, coast = [
            view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 42, 43, 44)
        ]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        ship = catalog["definitions"]["same-type"]
        ship.update(counter_category="Naval unit", unit_type="Cruiser", nationality="Germany",
                    naval={"front": {"ship_type": "CA", "tactical_speed": "6", "protection": "4"}})
        catalog["definitions"]["battery"] = {
            **ship, "counter_category": "Ground unit", "unit_type": "Coastal Defense", "nationality": "Soviet Union",
            "ground": {"front": {"format": "Coastal defense", "cd_level": "1"}},
        }
        path.write_text(json.dumps(catalog))
        view.hexes[origin] = {**view.movement_hex_record(origin), "owner_side": "axis"}
        view.map_definitions[origin].update(surface="Mixed land/water", port={"type": "General Port"},
                                            port_component_verification_source="Reviewed friendly port")
        view.hexes[coast] = {**view.movement_hex_record(coast), "owner_side": "allied"}
        view.map_definitions[coast]["surface"] = "Mixed land/water"
        for site in (sea, other_sea):
            view.map_definitions[site].update(surface="Water", terrain=["Lake/Sea"], weather_zone="SA")
        view.selected_hex_key = coast
        battery = view.place_counter({"type_id": "battery", "name": "Coastal battery", "image_path": str(self.image)})
        NavalRoutes(view).record("Charlie", ruling="Initial shore anchor.")
        view.selected_hex_key = origin
        cruiser = self.place()
        while current_substep(view.turn_state)["substep_id"] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        groups, spots = NavalTaskGroups(view), NavalSpotting(view)
        group = groups.form([cruiser], "Coastal passage", 30, "Reviewed ship and fuel.")
        groups.sail(group, sea, ["Bravo"], arrive=False, ruling="Reviewed sailing leg.")
        with self.assertRaisesRegex(ValueError, "belong[s]? to the observing side"):
            spots.record_watchers(group, origin, sea="Rough", ruling="Friendly shore.")
        with self.assertRaisesRegex(ValueError, "another sea zone"):
            spots.record_watchers(group, coast, sea="Rough", ruling="Mismatched shore.")
        view.selected_hex_key = coast
        NavalRoutes(view).record("Bravo", ruling="Reviewed coastal zone.")
        with patch.object(spots, "recorded_sea", return_value="Rough"):
            result = spots.record_watchers(group, coast, sea="Stormy", ruling="Reviewed opposing coast.", manual_faces=[4])
        self.assertEqual(result, {"adjusted": 5, "result": "F*", "spotted": True,
                                  "chart_drm": {"watcher": 1, "sea": -1, "season": 1}})
        self.assertIn(group, spots.spotted_groups("allied"))
        self.assertNotIn(group, spots.spotted_groups("axis"))
        with self.assertRaisesRegex(ValueError, "latest entry"):
            spots.record_watchers(group, coast, sea="Rough", ruling="Already attempted.")
        self.assertTrue(view.undo_counter_action())
        view.selected_hex_key = sea
        save = self.root / "coastal-watchers.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        with patch.object(view.dice_service, "roll", side_effect=AssertionError("Redo must not reroll")):
            self.assertTrue(view.redo_counter_action())
        coastal = CoastalDefence(view)
        self.assertIsNotNone(coastal.transit(group))
        coastal.record(group, battery, transit=True, weather="G", drm=0, critical_drm=0,
                       ruling="Reviewed restricted waters and adjacent battery.", manual_faces=[1])
        old_turn = view.movement_window()[:2]
        while view.movement_window()[:2] == old_turn:
            view.turn_state = advance_turn_state(view.turn_state)
        self.assertIn(group, spots.spotted_groups("allied"))
        while current_substep(view.turn_state)["substep_id"] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        NavalRoutes(view).record("Bravo", adjacent="Charlie", allowed=True, ruling="Reviewed next leg.")
        groups.sail(group, other_sea, ["Bravo", "Charlie"], arrive=False, ruling="Left the watched sea zone.")
        self.assertNotIn(group, spots.spotted_groups("allied"))
        self.assertTrue(view.undo_counter_action())
        self.assertIn(group, spots.spotted_groups("allied"))

    def test_restricted_water_coastal_fire_requires_spotting_and_replays_one_round(self):
        view = self.view
        origin, sea, battery_site, enemy_port = [
            view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 42, 43, 44)
        ]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        ship = catalog["definitions"]["same-type"]
        ship.update(counter_category="Naval unit", unit_type="Cruiser", nationality="Germany",
                    naval={"front": {"ship_type": "CA", "tactical_speed": "6", "protection": "4"}})
        catalog["definitions"]["scout"] = {**ship, "nationality": "Soviet Union"}
        catalog["definitions"]["target-bb"] = {
            **ship, "unit_type": "Battleship", "naval": {"front": {"ship_type": "BB", "tactical_speed": "6", "protection": "8"}},
        }
        catalog["definitions"]["battery"] = {
            **ship, "counter_category": "Ground unit", "unit_type": "Coastal Defense", "nationality": "Soviet Union",
            "ground": {"front": {"format": "Coastal defense", "cd_level": "4", "cd_long": "1", "torpedoes": "Present"}},
        }
        path.write_text(json.dumps(catalog))
        for site, side in ((origin, "axis"), (enemy_port, "allied")):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": side}
            view.map_definitions[site].update(surface="Mixed land/water", port={"type": "General Port"},
                                              port_component_verification_source="Reviewed test port")
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.map_definitions[battery_site]["surface"] = "Mixed land/water"
        view.hexes[battery_site] = {**view.movement_hex_record(battery_site), "owner_side": "allied"}
        units = []
        for site, kind in ((origin, "same-type"), (origin, "target-bb"), (enemy_port, "scout"), (battery_site, "battery")):
            view.selected_hex_key = site
            units.append(view.place_counter({"type_id": kind, "name": kind, "image_path": str(self.image)}))
        cruiser, battleship, scout, battery = units
        while current_substep(view.turn_state)["substep_id"] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        groups, coastal = NavalTaskGroups(view), CoastalDefence(view)
        view.selected_hex_key = origin
        group = groups.form([cruiser, battleship], "Passing group", 1, "Reviewed group with fuel for one leg.")
        groups.sail(group, sea, ["Bravo"], arrive=False, ruling="Reviewed restricted leg.")
        kwargs = {"transit": True, "weather": "G", "sea": "Stormy", "waters": "Fjord",
                  "drm": 0, "critical_drm": 0, "manual_faces": [4, 1],
                  "ruling": "Reviewed fjord next to the battery."}
        with self.assertRaisesRegex(ValueError, "spotted sailing leg"):
            coastal.record(group, battery, **kwargs)
        view.selected_hex_key = enemy_port
        observer = groups.form([scout], "Scout", 20, "Reviewed scout.")
        groups.sail(observer, sea, ["Bravo"], arrive=False, ruling="Reviewed scouting route.")
        NavalSpotting(view).record(observer, group, 0, ruling="Reviewed sighting.", manual_faces=[8])
        volley = coastal.record(group, battery, **kwargs)
        self.assertEqual([shot["range"] for shot in volley["shots"]], ["Short", "Short"])
        self.assertEqual(volley["shots"][0]["chart_drm"], {"sea": -2, "fuel_or_river": 4, "fjord": 2})
        self.assertFalse(volley["simultaneous"])
        self.assertEqual(view.units[cruiser]["naval_hits"], 1)
        with self.assertRaisesRegex(ValueError, "already fired"):
            coastal.record(group, battery, **kwargs)
        self.assertTrue(view.undo_counter_action())
        save = self.root / "restricted-water-fire.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertNotIn("naval_hits", view.units[cruiser])
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[cruiser]["naval_hits"], 1)
        self.assertTrue(view.undo_counter_action())
        dialog = CoastalFireDialog(view, group)
        self.addCleanup(dialog.close)
        self.assertFalse(dialog.torpedo_panel.isHidden())
        self.assertEqual(set(dialog.torpedo_attempts), {cruiser, battleship})
        orders = [{"target": uid, "attacks": 2, "modifier": 0, "critical_drm": 0}
                  for uid in (cruiser, battleship)]
        with self.assertRaisesRegex(ValueError, "at most four"):
            coastal.record(group, battery, **kwargs, torpedo_orders=[{**orders[0], "attacks": 3}, orders[1]])
        torpedo_fire = coastal.record(group, battery, **{**kwargs, "drm": -20, "manual_faces": [1, 1, 3, 9, 5, 1, 4, 9, 6, 1]},
                                      torpedo_orders=orders, isolated=True)
        torpedoes = torpedo_fire["torpedoes"]["shots"]
        self.assertEqual([(shot["target"], shot["range"], shot["hits"]) for shot in torpedoes],
                         [(cruiser, "Short", 1), (battleship, "Short", 1)])
        self.assertEqual([len(shot["critical"]) for shot in torpedoes], [1, 1])
        self.assertEqual(coastal.supply.ledger().state(battery), ("Depleted", None))
        with self.assertRaisesRegex(ValueError, "ammunition depleted"):
            coastal.record(group, battery, **kwargs)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(coastal.supply.ledger().state(battery), ("Full", None))
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        with patch.object(view.dice_service, "roll", side_effect=AssertionError("History must not reroll")):
            self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[battleship]["naval_hits"], 1)
        supply = CoastalSupply(view)
        self.assertEqual(supply.ledger().state(battery), ("Depleted", None))

        def advance_to_allied_administration(game_turn):
            while (view.turn_state["game_turn"] != game_turn or phasing_side(view.turn_state) != "allied"
                   or current_substep(view.turn_state)["substep_id"] != "initial_administration"):
                self.assertLessEqual(view.turn_state["game_turn"], game_turn)
                view.turn_state = advance_turn_state(view.turn_state)

        advance_to_allied_administration(1)
        view.selected_hex_key = battery_site
        view.select_unit(battery)
        self.inspector.refresh()
        self.assertTrue(self.inspector.coastal_supply_button.isEnabled())
        evidence = "Reviewed continuous MSR to a Continental LOC."
        self.assertEqual(supply.record(battery, "begin", ruling=evidence), ("Depleted", 1))
        with self.assertRaisesRegex(ValueError, "one full game turn"):
            supply.record(battery, "partial", ruling=evidence)
        advance_to_allied_administration(2)
        self.assertEqual(supply.record(battery, "partial", ruling=evidence), ("Partial", 1))
        with self.assertRaisesRegex(ValueError, "two for full"):
            supply.record(battery, "full", ruling=evidence)
        manifest = {cruiser: {"protection": 4, "code": "CA"}}
        shots, _ = coastal_fire_result(4, 1, "G", 0, 0, manifest, {cruiser: view.units[cruiser]},
                                        lambda _: {"value": 1}, transit=True, supply="Partial")
        self.assertEqual([shot["net"] for shot in shots], [1])
        with self.assertRaisesRegex(ValueError, "ammunition strength"):
            validate_coastal_torpedo_orders("Present", [orders[0] | {"attacks": 3}], manifest, supply="Partial")
        advance_to_allied_administration(3)
        self.assertEqual(supply.record(battery, "full", ruling=evidence), ("Full", None))
        supply.record(battery, "deplete", ruling="Reviewed isolated ground combat expenditure.")
        with self.assertRaisesRegex(ValueError, "at least one GSP"):
            supply.record(battery, "gsp", ruling="One GSP", nation="soviet union")
        view.record_supply_logistics("soviet union", battery_site, "receipt", gsp=1,
                                     air_qualification={"kind": "qm", "ruling": "Confirmed Quartermaster delivery."})
        stock = ("allied", "soviet union", battery_site)
        airlift = (*stock[:2], "", battery_site, view.movement_window()[:2], "gsp")
        self.assertEqual(air_supply_available(supply.entries(), *airlift), 1)
        self.assertEqual(supply.record(battery, "gsp", ruling="One GSP at the battery", nation="soviet union"), ("Full", None))
        self.assertEqual(supply_balances(supply.entries())[stock], (0, 0))
        self.assertEqual(air_supply_available(supply.entries(), *airlift), 0)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(supply_balances(supply.entries())[stock], (0, 1))
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(supply_balances(supply.entries())[stock], (0, 0))
        self.assertEqual(supply.ledger().state(battery), ("Full", None))

    def test_scattering_loses_shipping_capacity_and_replays_cargo_loss(self):
        self.assertEqual(scatter_losses(20, 0, False, False, False), 4)
        self.assertEqual(scatter_losses(20, 4, False, False, False), 0)
        self.assertEqual(scatter_losses(20, 0, True, True, False), 5)
        view = self.view
        origin, sea, opponent_port = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 42, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        template = catalog["definitions"]["same-type"]
        template.update(counter_category="Naval unit", unit_type="Destroyer", nationality="Germany",
                        naval={"front": {"ship_type": "DD", "tactical_speed": "7", "protection": "4", "gunnery": "10"}})
        catalog["definitions"]["lift"] = {**template, "unit_type": "Naval Shipping Points", "nationality": "Soviet Union",
                                          "naval": {"front": {"ship_type": "NSP", "capacity_code": "4D", "tactical_speed": "2"}}}
        catalog["definitions"]["escort"] = {**template, "nationality": "Soviet Union",
                                             "naval": {"front": {"ship_type": "DD", "tactical_speed": "8", "protection": "4"}}}
        path.write_text(json.dumps(catalog))
        for site, side in ((origin, "axis"), (opponent_port, "allied")):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": side}
            view.map_definitions[site].update(surface="Mixed land/water", port={"type": "General Port"},
                                               port_component_verification_source="Reviewed port fixture")
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.hexes[sea] = view.movement_hex_record(sea)
        view.selected_hex_key = origin
        cruiser = self.place()
        view.selected_hex_key = opponent_port
        lift = view.place_counter({"type_id": "lift", "name": "NSP", "image_path": str(self.image)})
        escort = view.place_counter({"type_id": "escort", "name": "Escort", "image_path": str(self.image)})
        while current_substep(view.turn_state)["substep_id"] != "initial_administration" or phasing_side(view.turn_state) != "allied":
            view.turn_state = advance_turn_state(view.turn_state)
        view.record_supply_logistics("soviet union", opponent_port, "receipt", gsp=4)
        while current_substep(view.turn_state)["substep_id"] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        groups = NavalTaskGroups(view)
        convoy = groups.form([lift, escort], "Convoy", 20, "Reviewed shipping and escort.")
        stock = NavalCargo(view).record(convoy, operation="load", nation="soviet union", gsp="4",
                                       ruling="Loaded four GSP.")
        old_window = view.movement_window()
        while view.movement_window() == old_window or current_substep(view.turn_state)["substep_id"] != "pursuit_movement":
            view.turn_state = advance_turn_state(view.turn_state)
        groups.sail(convoy, sea, ["Bravo"], arrive=False, ruling="Reviewed route.")
        view.selected_hex_key = origin
        attacker = groups.form([cruiser], "Attack group", 20, "Reviewed warship.")
        groups.sail(attacker, sea, ["Bravo"], arrive=False, ruling="Reviewed route.")
        NavalSpotting(view).record(attacker, convoy, 0, ruling="Reviewed spotting.", manual_faces=[8])
        self.assertNotIn(attacker, NavalSpotting(view).spotted_groups("allied"))
        with patch.object(view.dice_service, "_rng") as rng:
            rng.randrange.return_value = 3
            result = ConvoyScatter(view).resolve(attacker, convoy, gunnery=5, rounds=0, evaded=False,
                                                 night=False, radar=False, ruling="Escorts scatter with the convoy.")
        self.assertEqual(result["losses"], 1)
        self.assertEqual(NavalCargo(view).capacity(groups.states()[convoy]), 3)
        self.assertNotIn(stock["cargo_id"], groups.states()[convoy]["cargo"])
        self.assertNotIn(convoy, NavalTransit(view).targets(attacker))
        self.assertIn(attacker, NavalSpotting(view).spotted_groups("allied"))
        self.assertTrue(view.undo_counter_action())
        self.assertNotIn(attacker, NavalSpotting(view).spotted_groups("allied"))
        self.assertIn(stock["cargo_id"], groups.states()[convoy]["cargo"])
        save = self.root / "scattered-convoy.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        with patch.object(view.dice_service, "roll", side_effect=AssertionError("History must not reroll")):
            self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[lift]["nsp_losses"], 1)
        self.assertIn(attacker, NavalSpotting(view).spotted_groups("allied"))
        self.assertTrue(view.undo_counter_action())
        original_roll = view.dice_service.roll

        def reviewed_roll(kind, *, purpose):
            return original_roll(kind, purpose=purpose, manual_faces=[7 if purpose == "Convoy escort evasion" else 0])

        with (patch.object(view.dice_service, "roll", side_effect=reviewed_roll),
              patch.object(view, "evaluate_hex_weather", return_value={"value": {"sea_condition": "Calm"}})):
            result = ConvoyScatter(view).resolve(attacker, convoy, gunnery=5, rounds=0, evaded=False,
                                                 night=False, radar=False, escort_evasion_modifier=0,
                                                 ruling="Escort rolls to evade before scattering.")
        self.assertEqual(result["escort_evasion"]["speed_drm"], "1")
        self.assertTrue(result["evaded"])
        self.assertEqual(result["losses"], 3)
        self.assertTrue(view.undo_counter_action())
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[lift]["nsp_losses"], 3)
        self.assertTrue(view.undo_counter_action())
        light = {"mode": "attempt", "night": False, "polar_modifier": 0, "radar": False, "nnct": False}
        options = dict(gunnery=None, rounds=0, evaded=False, night=False, radar=False,
                       ruling="Reviewed calculated gunnery and night scattering.")

        def night_roll(kind, *, purpose):
            return original_roll(kind, purpose=purpose, manual_faces=[3 if purpose == "Naval night combat check" else 0])

        with patch.object(view.dice_service, "roll", side_effect=night_roll):
            result = ConvoyScatter(view).resolve(attacker, convoy, **options, lighting_order=light)
        self.assertEqual(result["gunnery"], "10")
        self.assertTrue(result["lighting"]["active"])
        self.assertEqual(result["losses"], 1)
        self.assertTrue(view.undo_counter_action())
        with patch.object(view.dice_service, "roll", side_effect=night_roll):
            result = ConvoyScatter(view).resolve(attacker, convoy, **options, lighting_order={**light, "radar": True})
        self.assertTrue(result["lighting"]["exempt"])
        self.assertEqual(result["losses"], 2)
        self.assertTrue(view.undo_counter_action())
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        with patch.object(view.dice_service, "roll", side_effect=AssertionError("History must not reroll")):
            self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[lift]["nsp_losses"], 2)

    def test_naval_capital_ship_refuels_only_eligible_escorts_and_preserves_fractional_sma(self):
        battleship = {"nation": "United Kingdom", "code": "BB", "name": "Anson", "carrier_class": ""}
        with self.assertRaisesRegex(ValueError, "January I 1944"):
            capital_ras_navy(battleship, 1943)
        self.assertEqual(capital_ras_navy(battleship, 1944), "royal_navy")
        carrier = {"nation": "United States", "code": "CV", "name": "Reviewed carrier", "carrier_class": "Essex"}
        self.assertEqual(capital_ras_navy(carrier, 1943), "us_navy")
        self.assertEqual(capital_ras_navy({**carrier, "carrier_class": "Midway"}, 1945), "us_navy")
        with self.assertRaisesRegex(ValueError, "reviewed U.S. Essex or Midway"):
            capital_ras_navy({**carrier, "carrier_class": "Yorktown"}, 1943)

        view = self.view
        port, sea = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 42)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        template = catalog["definitions"]["same-type"]
        template.update(counter_category="Naval unit", unit_type="Aircraft Carrier", nationality="United Kingdom",
                        naval={"front": {"ship_type": "CV", "ship_name": "Formidable", "tactical_speed": "7", "protection": "5"}})
        catalog["definitions"]["escort"] = {**template, "unit_type": "Destroyer",
                                                 "naval": {"front": {"ship_type": "DD", "tactical_speed": "7", "protection": "4"}}}
        path.write_text(json.dumps(catalog))
        view.hexes[port] = {**view.movement_hex_record(port), "owner_side": "allied"}
        view.map_definitions[port].update(surface="Mixed land/water", port={"type": "General Port"},
                                            port_component_verification_source="Reviewed port")
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.selected_hex_key = port
        supplier = self.place()
        escort = view.place_counter({"type_id": "escort", "name": "Escort DD", "image_path": str(self.image)})
        while (current_substep(view.turn_state)["substep_id"] != "movement_naval_segments"
               or phasing_side(view.turn_state) != "allied"):
            view.turn_state = advance_turn_state(view.turn_state)
        groups, ras = NavalTaskGroups(view), NavalReplenishment(view)
        source = groups.form([supplier], "Formidable", 45, "Reviewed full tank.")
        target = groups.form([escort], "Escort DD", 8, "Reviewed remaining SMA.")
        groups.sail(source, sea, ["Bravo"], arrive=False, ruling="Reviewed route.", full_supply=True)
        groups.sail(target, sea, ["Bravo"], arrive=False, ruling="Reviewed escort route.")
        evidence = {"ruling": "Reviewed assigned DD escort and fuel ratings.", "source_full": 45, "escort_full": 14, "sea": "Rough"}
        with self.assertRaisesRegex(ValueError, "within its tank limit"):
            ras.record_capital_transfer(source, target, target_fuel=15, **evidence)
        amounts = ras.record_capital_transfer(source, target, target_fuel=14, **evidence)
        self.assertEqual((amounts["delivered"], amounts["source_debit"]), ("7", "9/4"))
        self.assertEqual((groups.states()[source]["fuel"], groups.states()[source]["fuel_fraction"]), (41, "3/4"))
        self.assertEqual(groups.states()[target]["fuel"], 14)
        self.assertTrue(view.undo_counter_action())
        save = self.root / "capital-ras.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(groups.states()[source]["fuel_fraction"], "3/4")
        self.assertEqual(groups.states()[target]["fuel"], 14)

    def test_naval_reorganization_and_oiler_transfer_preserve_ship_state(self):
        view = self.view
        port, sea = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (39, 41)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        template = catalog["definitions"]["same-type"]
        template.update(counter_category="Naval unit", unit_type="Destroyer", nationality="United Kingdom",
                        naval={"front": {"ship_type": "DD", "tactical_speed": "7", "protection": "4"}})
        catalog["definitions"]["oiler"] = {**template, "unit_type": "Oiler", "naval": {
            "front": {"ship_type": "AO", "tactical_speed": "6", "protection": "3"}}}
        path.write_text(json.dumps(catalog))
        view.hexes[port] = {**view.movement_hex_record(port), "owner_side": "allied"}
        view.map_definitions[port].update(surface="Mixed land/water", port={"type": "General Port"},
                                         port_component_verification_source="Reviewed port fixture")
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.selected_hex_key = port
        destroyer = self.place()
        oiler = view.place_counter({"type_id": "oiler", "name": "Test oiler", "image_path": str(self.image)})
        while current_substep(view.turn_state)["substep_id"] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        groups = NavalTaskGroups(view)
        combined = groups.form([oiler, destroyer], "Screen and oiler", 9, "Reviewed groups.")
        ras = NavalReplenishment(view)
        ras.record(combined, oiler, named=False, capacity=1, points=30, supplied=True, ruling="Reviewed oiler full stock.")
        groups.sail(combined, sea, ["A", "B"], arrive=False, ruling="Reviewed route.")
        receiver = groups.reorganize(combined, detach=[destroyer], name="Screen", ruling="Reviewed split.")
        self.assertEqual(groups.states()[receiver]["fuel"], 7)
        self.assertEqual(groups.states()[receiver]["spent"], 2)
        with self.assertRaisesRegex(ValueError, "Calm or Rough"):
            ras.record(combined, oiler, target_id=receiver, sea="Stormy", points=5, target_fuel=10, ruling="Stormy.")
        with self.assertRaisesRegex(ValueError, "remaining Fuel Points"):
            ras.record(combined, oiler, target_id=receiver, sea="Rough", points=31, target_fuel=10, ruling="Exceeds stock.")
        ras.record(combined, oiler, target_id=receiver, sea="Rough", points=5, target_fuel=10, ruling="Reviewed stock and SMA.")
        self.assertEqual(groups.states()[receiver]["fuel"], 10)
        self.assertEqual(groups.states()[receiver]["spent"], 3)
        self.assertEqual(view.units[oiler]["naval_oiler"]["fuel"], "25")
        groups.reorganize(combined, join=receiver, ruling="Reviewed rendezvous and recombination.")
        self.assertNotIn(receiver, groups.states())
        self.assertEqual((groups.states()[combined]["fuel"], groups.states()[combined]["spent"]), (7, 3))
        self.assertEqual(view.units[destroyer]["naval_task_group"], combined)
        self.assertTrue(view.undo_counter_action())
        save = self.root / "naval-operations.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(groups.states()[receiver]["fuel"], 10)
        self.assertEqual(view.units[oiler]["naval_oiler"]["fuel"], "25")
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn(receiver, groups.states())
        groups.sail(combined, port, ["B"], arrive=True, ruling="Oiler returns to its supplied port.")
        ras.record(combined, oiler, named=False, capacity=1, points=30, supplied=True, ruling="Oiler reloads at port.")
        self.assertEqual(view.units[oiler]["naval_oiler"]["fuel"], "30")

    def test_asr_fuel_and_torpedo_replenishment_replays_together(self):
        view = self.view
        port, sea = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (39, 41)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        template = catalog["definitions"]["same-type"]
        template.update(counter_category="Naval unit", unit_type="Destroyer", nationality="United Kingdom",
                        naval={"front": {"ship_type": "DD", "tactical_speed": "7", "protection": "4"}})
        catalog["definitions"]["test-asr"] = {**template, "unit_type": "Replenishment Vessel",
                                               "naval": {"front": {"ship_type": "ASR", "tactical_speed": "6",
                                                                   "protection": "3"}}}
        path.write_text(json.dumps(catalog))
        view.hexes[port] = {**view.movement_hex_record(port), "owner_side": "allied"}
        view.map_definitions[port].update(surface="Mixed land/water", port={"type": "General Port"},
                                         port_component_verification_source="Reviewed port fixture")
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.selected_hex_key = port
        escort = self.place()
        # Seed a previously fired escort in this temporary campaign.
        view.units[escort].update(naval_torpedo_spent=2, naval_ammo_spent=1)
        view.action_history["entries"][-1]["after"].update(naval_torpedo_spent=2, naval_ammo_spent=1)
        asr = view.place_counter({"type_id": "test-asr", "name": "Test ASR", "image_path": str(self.image)})
        while current_substep(view.turn_state)["substep_id"] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        groups = NavalTaskGroups(view)
        supply = groups.form([asr], "Supply group", 8, "Reviewed ASR.")
        receiver = groups.form([escort], "Receiving escort", 8, "Reviewed escort.")
        ras = NavalReplenishment(view)
        with self.assertRaisesRegex(ValueError, "20 FP"):
            ras.record(supply, asr, points=21, supplied=True, ruling="Load too much.")
        ras.record(supply, asr, points=20, supplied=True, ruling="Load the ASR at a supplied port.")
        self.assertEqual(view.units[asr]["naval_oiler"]["kind"], "ASR")
        groups.sail(supply, sea, ["B"], arrive=False, ruling="Reviewed rendezvous zone.")
        groups.sail(receiver, sea, ["B"], arrive=False, ruling="Reviewed rendezvous zone.")
        ras.record(supply, asr, target_id=receiver, sea="Rough", points=20, target_fuel=10,
                   rearm_torpedoes=True, ruling="Reviewed fuel allocation and torpedo replenishment.")
        self.assertEqual(groups.states()[receiver]["fuel"], 10)
        self.assertEqual(groups.states()[receiver]["spent"], 2)
        self.assertEqual(view.units[asr]["naval_oiler"]["fuel"], "0")
        self.assertNotIn("naval_torpedo_spent", view.units[escort])
        self.assertEqual(view.units[escort]["naval_ammo_spent"], 1)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[escort]["naval_torpedo_spent"], 2)
        self.assertEqual(view.units[asr]["naval_oiler"]["fuel"], "20")
        save = self.root / "asr.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn("naval_torpedo_spent", view.units[escort])
        self.assertEqual(view.units[asr]["naval_oiler"]["fuel"], "0")

    def test_naval_search_and_refueling_follow_the_route_and_port_segment(self):
        view = self.view
        port, sea, enemy_port = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (39, 41, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        template = catalog["definitions"]["same-type"]
        template.update(counter_category="Naval unit", unit_type="Destroyer", nationality="Germany",
                        naval={"front": {"ship_type": "DD", "tactical_speed": "7", "protection": "4"}})
        catalog["definitions"]["allied_dd"] = {**template, "nationality": "Soviet Union"}
        catalog["definitions"]["lookout_bb"] = {**template, "unit_type": "Battleship",
                                                 "naval": {"front": {"ship_type": "BB", "tactical_speed": "7",
                                                                     "protection": "8"}}}
        path.write_text(json.dumps(catalog))
        for key, side in ((port, "axis"), (enemy_port, "allied")):
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": side}
            view.map_definitions[key].update(surface="Mixed land/water", port={"type": "Large Port" if key == port else "General Port"},
                                             port_component_verification_source="Reviewed port fixture")
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.selected_hex_key = port
        destroyers = [self.place() for _ in range(5)]
        battleship = view.place_counter({"type_id": "lookout_bb", "name": "Test battleship", "image_path": str(self.image)})
        reserve = self.place()
        view.selected_hex_key = enemy_port
        enemy = view.place_counter({"type_id": "allied_dd", "name": "Opposing destroyer", "image_path": str(self.image)})

        def next_segment():
            now = view.movement_window()
            while True:
                view.turn_state = advance_turn_state(view.turn_state)
                if view.movement_window() != now and view.movement_window()[2] in TASK_GROUP_WINDOWS:
                    return

        next_segment()
        groups = NavalTaskGroups(view)
        view.selected_hex_key = port
        scout = groups.form([battleship, *destroyers], "Destroyer search", 9, "Reviewed ship ratings and fuel.")
        standby = groups.form([reserve], "Reserve destroyer", 2, "Reviewed reserve ratings.")
        with self.assertRaisesRegex(ValueError, "at least two ships"):
            groups.sail(standby, sea, ["EAST"], arrive=False, ruling="One destroyer cannot search.", search=True)
        groups.sail(scout, sea, ["NORTH", "WEST", "EAST"], arrive=False, ruling="Confirmed three zones.", search=True)
        self.assertEqual(groups.states()[scout]["fuel"], 4)
        self.assertEqual(groups.states()[scout]["spent"], 3)
        window = view.movement_window()
        self.assertEqual(groups.search_modifier(scout, window, "East"), 1)
        self.assertEqual(groups.search_modifier(scout, window, "South"), 0)
        self.assertEqual(search_sailing("Naval Task Force", ["BB", *(["DD"] * 7)], ["HOME", "EAST"], True)["modifier"], 2)
        self.assertEqual(search_sailing("Naval Task Force", ["DD"] * 5, ["A", "B", "C", "D", "E"], False)["fuel"], 3)

        view.selected_hex_key = enemy_port
        opposing = groups.form([enemy], "Opposing group", 10, "Reviewed availability.")
        groups.sail(opposing, sea, ["EAST"], arrive=False, ruling="Reviewed route.")
        spotting = NavalSpotting(view)
        with patch.object(view, "evaluate_hex_weather", return_value={"value": {"sea_condition": "Rough"}}):
            dialog = NavalSpottingDialog(view, scout)
            self.addCleanup(dialog.close)
            self.assertEqual(dialog.sea.currentData(), "Rough")
            self.assertFalse(dialog.sea.isEnabled())
            result, reciprocal = spotting.record(scout, opposing, 0, reciprocal_modifier=0, radar=True, sea="Stormy",
                                                 ruling="Reviewed conditions and radar.", manual_faces=[7, 8])
        self.assertTrue(result["spotted"])
        self.assertEqual(result["adjusted"], 8)
        self.assertTrue(reciprocal["spotted"])
        self.assertEqual(reciprocal["adjusted"], 5)
        evidence = spotting.attempts()[-1]
        self.assertEqual(evidence["chart"]["drms"], {"sea": -1, "task_group": -1, "single_ship": 0,
                                                     "lookouts": 1, "radar": 1})

        next_segment()
        self.assertEqual(groups.search_modifier(scout, view.movement_window(), "East"), 0)
        groups.sail(scout, port, ["EAST", "NORTH"], arrive=True, ruling="Reviewed friendly port.")
        self.assertEqual(groups.states()[scout]["fuel"], 3)
        groups.refuel(scout, facility="None", supplied=True, ruling="Reviewed full tanks and Fuel Points.",
                      full_fuel=12, fuel_points="4")
        self.assertEqual(groups.states()[scout]["fuel"], 3)
        with self.assertRaisesRegex(ValueError, "port work"):
            groups.sail(scout, sea, ["EAST"], arrive=False, ruling="Attempt during refueling.")
        next_segment()
        with self.assertRaisesRegex(ValueError, "capacity is already booked"):
            groups.refuel(standby, facility="None", supplied=True, ruling="Attempted reservation above the shared transfer limit.",
                          full_fuel=12, fuel_points="197")
        self.assertNotIn("refueling", groups.states()[standby])
        with self.assertRaisesRegex(ValueError, "full naval movement segment"):
            groups.refuel(scout, facility="None", supplied=True, ruling="Arriving segment was partial.")
        path = self.root / "refueling.json"
        view.save_campaign(path)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(path, self.root)
        self.assertEqual(spotting.attempts()[-1], evidence)
        self.assertEqual(groups.states()[scout]["refueling"]["full_fuel"], 12)
        view.selected_hex_key = port
        next_segment()
        groups.refuel(scout, facility="None", supplied=True, ruling="Entire replenishment segment elapsed.")
        self.assertEqual(groups.states()[scout]["fuel"], 12)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(groups.states()[scout]["fuel"], 3)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(groups.states()[scout]["fuel"], 12)

    def test_soviet_naval_maintenance_counts_gunfire_and_pauses_port_refits(self):
        view = self.view
        port, sea, target = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 42, 43)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"].update(
            counter_category="Naval unit", unit_type="Cruiser", nationality="Soviet Union",
            naval={"front": {"ship_type": "CA", "tactical_speed": "6", "protection": "4", "gunnery": "8"}},
        )
        path.write_text(json.dumps(catalog))
        for key in (*LENINGRAD_CORE, port, sea, target):
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": "allied" if key in LENINGRAD_CORE or key == port else "axis"}
        view.map_definitions[port].update(surface="Mixed land/water", port={"type": "Large Port"},
                                          settlement={"name": "Poti"}, port_component_verification_source="Reviewed Poti fixture")
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.map_definitions[target]["surface"] = "Mixed land/water"
        view.selected_hex_key = port
        ship = self.place()
        while current_substep(view.turn_state)["substep_id"] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        review = lambda operation, **params: SovietNavalMaintenance(view).record(
            operation, "black_sea", ruling="Reviewed Soviet maintenance test.", **params,
        )
        review("assign", uid=ship, used=11)
        review("access", linked=False)
        groups = NavalTaskGroups(view)
        group = groups.form([ship], "Soviet support", 20, "Reviewed cruiser.")
        groups.sail(group, sea, ["Bravo"], arrive=False, ruling="Reviewed route.")
        NavalGunfire(view).record(group, target, [ship], gunnery=8, ruling="Reviewed coastal support.")
        self.assertEqual(SovietNavalMaintenance(view).ledger.ships[ship]["used"], 12)
        with self.assertRaisesRegex(ValueError, "exhausted"):
            NavalGunfire(view).record(group, target, [ship], gunnery=8, ruling="Another action.")
        for _ in range(2):
            view.turn_state = advance_turn_state(view.turn_state)
        while current_substep(view.turn_state)["substep_id"] != "movement_naval_segments":
            view.turn_state = advance_turn_state(view.turn_state)
        groups.sail(group, port, ["Bravo"], arrive=True, ruling="Direct port return.")
        view.turn_state.update(game_turn=3, player_turn_index=1, substep_index=1)
        review("access", linked=True)
        review("start", uid=ship)
        dialog = SovietNavalMaintenanceDialog(view)
        self.addCleanup(dialog.close)
        dialog.fleet.setCurrentIndex(dialog.fleet.findData("black_sea"))
        dialog.operation.setCurrentIndex(dialog.operation.findData("finish"))
        self.assertEqual(dialog.ship.count(), 1)
        view.turn_state["game_turn"] = 5
        review("access", linked=False)
        view.turn_state["game_turn"] = 8
        review("access", linked=True)
        view.turn_state["game_turn"] = 14
        with self.assertRaisesRegex(ValueError, "not completed"):
            review("finish", uid=ship)
        view.turn_state["game_turn"] = 15
        review("finish", uid=ship)
        save = self.root / "soviet-naval-maintenance.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(SovietNavalMaintenance(view).ledger.ships[ship]["used"], 0)
        self.assertTrue(view.undo_counter_action())
        self.assertIn("refit", SovietNavalMaintenance(view).ledger.ships[ship])
        self.assertTrue(view.redo_counter_action())

    def test_naval_port_service_tracks_full_segment_and_dockyard_duration(self):
        view = self.view
        origin, sea, port = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (39, 41, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        template = catalog["definitions"]["same-type"]
        template.update(counter_category="Naval unit", unit_type="Destroyer", nationality="Germany",
                        naval={"front": {"ship_type": "DD", "tactical_speed": "7", "protection": "4"}})
        catalog["definitions"]["cruiser"] = {**template, "unit_type": "Cruiser", "nationality": "Soviet Union",
                                             "naval": {"front": {"ship_type": "CL", "tactical_speed": "6", "protection": "4"}}}
        catalog["definitions"]["tender"] = {**template, "unit_type": "Destroyer Tender", "nationality": "Soviet Union",
                                             "naval": {"front": {"ship_type": "AD", "tactical_speed": "5", "protection": "3"}}}
        path.write_text(json.dumps(catalog))
        for key, side in ((origin, "axis"), (port, "allied")):
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": side}
            view.map_definitions[key].update(surface="Mixed land/water", port={"type": "Large Port", "facilities": "Present"},
                                             port_component_verification_source="Reviewed port fixture")
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.selected_hex_key = origin
        destroyer = self.place()
        view.selected_hex_key = port
        cruiser = view.place_counter({"type_id": "cruiser", "name": "Test light cruiser", "image_path": str(self.image)})

        def next_naval_segment(*, game_turn=None):
            now = view.movement_window()
            while True:
                view.turn_state = advance_turn_state(view.turn_state)
                new = view.movement_window()
                if new != now and new[2] in TASK_GROUP_WINDOWS and (game_turn is None or new[0] >= game_turn):
                    return

        next_naval_segment()
        groups = NavalTaskGroups(view)
        view.selected_hex_key = origin
        axis = groups.form([destroyer], "Destroyer group", 25, "Reviewed manifest.")
        groups.sail(axis, sea, ["North"], arrive=False, ruling="Reviewed route.")
        view.selected_hex_key = port
        allied = groups.form([cruiser], "Cruiser group", 25, "Reviewed manifest.")
        groups.sail(allied, sea, ["North"], arrive=False, ruling="Reviewed route.")
        NavalSpotting(view).record(axis, allied, 0, ruling="Reviewed spotting.", manual_faces=[8])
        transit = NavalTransit(view)
        transit.resolve(axis, allied, withdrawals={}, volleys={0: (cruiser, 8, 0, False, 0), 1: (destroyer, 1, 0, False, 0)},
                        combat_range="Long", ruling="Reviewed simultaneous volleys.", manual_faces=[7, 1])
        self.assertTrue(view.units[cruiser]["naval_emergency_required"])
        transit.resolve(axis, allied, withdrawals={0: 0, 1: 0}, volleys={}, combat_range="Long", ruling="Mutual withdrawal.")
        view.map_definitions[port]["port"] = {"type": "Small Port"}
        with self.assertRaisesRegex(ValueError, "nearest suitable"):
            groups.sail(allied, port, ["North"], arrive=True, ruling="Need a confirmed return.")
        with self.assertRaisesRegex(ValueError, "nearest suitable"):
            groups.sail(allied, port, ["North"], arrive=True, ruling="No tender here.", emergency_port_confirmed=True)
        view.selected_hex_key = port
        tender = view.place_counter({"type_id": "tender", "name": "Test tender", "image_path": str(self.image)})
        groups.sail(allied, port, ["North"], arrive=True, ruling="Nearest suitable friendly port confirmed.",
                    emergency_port_confirmed=True)
        service = NavalPortService(view)
        start = naval_segment(view.movement_window())
        def start_seaworthiness(dialog):
            dialog.action.setCurrentIndex(dialog.action.findData("seaworthy"))
            dialog.ruling.setText("One full segment in port.")
            dialog.apply()
            self.assertEqual(dialog.result(), 1, dialog.status.text())
            return dialog.result()

        with patch.object(NavalPortServiceDialog, "exec", start_seaworthiness):
            self.inspector.naval_port_service_button.click()
        work = view.units[cruiser]["naval_port_work"]
        self.assertEqual(work["ready"], start + 2)
        self.assertEqual(work["support"], {"unit_id": tender, "code": "AD"})
        tender_group = groups.form([tender], "Tender group", 20, "Reviewed support ship.")
        with self.assertRaisesRegex(ValueError, "supported by this tender"):
            groups.sail(tender_group, sea, ["North"], arrive=False, ruling="Tender would leave mid-service.")
        with self.assertRaisesRegex(ValueError, "port work"):
            groups.sail(allied, sea, ["North"], arrive=False, ruling="Would sail mid-service.")
        next_naval_segment()
        with self.assertRaisesRegex(ValueError, "has not finished"):
            service.record(cruiser, "complete", facility="None", supplied=False, ruling="Attempted too soon.")
        next_naval_segment()
        service.record(cruiser, "complete", facility="None", supplied=False, ruling="Entire service segment elapsed.")
        self.assertNotIn("naval_emergency_required", view.units[cruiser])
        self.assertEqual(view.units[cruiser]["naval_hits"], 1)
        groups.sail(allied, sea, ["North"], arrive=False, ruling="Seaworthy for the onward journey.")
        self.assertEqual(view.units[cruiser]["hex_key"], sea)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[cruiser]["hex_key"], port)
        view.map_definitions[port]["port"] = {"type": "Large Port", "facilities": "Present"}

        with self.assertRaisesRegex(ValueError, "cannot perform"):
            service.record(cruiser, "rearm", facility="None", supplied=True, ruling="No magazines available.")
        service.record(cruiser, "rearm", facility="Magazine", supplied=True, ruling="Reviewed magazine and supply.")
        next_naval_segment()
        service.record(cruiser, "complete", facility="Magazine", supplied=True, ruling="Magazine rearm complete.")
        self.assertNotIn("naval_ammo_spent", view.units[cruiser])
        self.assertEqual(view.units[cruiser]["naval_hits"], 1)

        now = view.turn_state["game_turn"]
        work = service.record(cruiser, "dockyard", facility="Shipyard", supplied=True, ruling="Reviewed repair yard and supply.",
                              manual_faces=[2, 3])
        self.assertEqual(work["ready"], now + 6)
        save = self.root / "ship-repair.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.units[cruiser]["naval_port_work"], work)
        with self.assertRaisesRegex(ValueError, "has not finished"):
            service.record(cruiser, "complete", facility="Shipyard", supplied=True, ruling="Too early.")
        next_naval_segment(game_turn=work["ready"])
        service.record(cruiser, "complete", facility="Shipyard", supplied=True, ruling="Full dockyard repair elapsed.")
        self.assertNotIn("naval_hits", view.units[cruiser])
        self.assertNotIn("naval_port_work", view.units[cruiser])
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[cruiser]["naval_hits"], 1)
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn("naval_hits", view.units[cruiser])

    def test_emergency_dockyard_and_dkm_departure_survive_campaign_reload(self):
        view = self.view
        port, sea = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (39, 41)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"].update(
            counter_category="Naval unit", unit_type="Cruiser", nationality="Germany",
            naval={"front": {"ship_type": "CL", "tactical_speed": "7", "protection": "6", "gunnery": "8"}},
        )
        path.write_text(json.dumps(catalog))
        view.hexes[port] = {**view.movement_hex_record(port), "owner_side": "axis"}
        view.map_definitions[port].update(surface="Mixed land/water", port={"type": "Large Port", "facilities": "Present"},
                                          port_component_verification_source="Reviewed port fixture")
        view.map_definitions[sea].update(surface="Water", terrain=["Lake/Sea"])
        view.selected_hex_key = port
        ship = self.place()
        reserve = self.place()
        view.units[ship]["naval_hits"] = 2
        view.units[reserve]["naval_hits"] = 1
        # Attach seeded combat damage to the original placement snapshots in this fixture.
        for entry in view.action_history["entries"]:
            entry["after"]["naval_hits"] = view.units[entry["unit_id"]]["naval_hits"]

        def advance(to_phase, gt):
            while (view.turn_state["at_game_turn_start"] or phasing_side(view.turn_state) != "axis"
                   or view.movement_window()[0] < gt or view.movement_window()[2] != to_phase):
                view.turn_state = advance_turn_state(view.turn_state)
            view.selected_hex_key = port

        advance("initial_administration", 1)
        service = NavalPortService(view)
        options = {"facility": "Naval dockyard", "supplied": True, "ruling": "German Naval Dockyard and supply confirmed."}
        dialog = NavalPortServiceDialog(view)
        self.assertEqual(dialog.action.currentData(), "emergency_dockyard")
        self.assertTrue(dialog.apply_button.isEnabled())
        dialog.close()
        with self.assertRaisesRegex(ValueError, "spending 1 FP"):
            service.record(ship, "emergency_dockyard", major_owner="Germany", **options)
        work = service.record(ship, "emergency_dockyard", major_owner="Germany", fp_confirmed=True, **options)
        self.assertEqual(work["ready"], 2)
        self.assertEqual(view.action_history["entries"][-1]["payload"]["fp_spent"], 1)
        with self.assertRaisesRegex(ValueError, "entire repair"):
            service.record(reserve, "emergency_dockyard", major_owner="Germany", fp_confirmed=True, **options)
        with self.assertRaisesRegex(ValueError, "has not finished"):
            service.record(ship, "complete", **options)
        advance("movement_naval_segments", 1)
        with self.assertRaisesRegex(ValueError, "entire repair"):
            service.record(reserve, "dockyard", **options)
        advance("initial_administration", 2)
        service.record(ship, "complete", **options)
        self.assertEqual(view.units[ship]["naval_emergency_repair"], {"original_hits": 2, "return_by": 5})
        self.assertEqual(NavalTransit(view).fire_profile(ship, reserve, view.load_unit_definitions_lookup())["printed_gunnery"], "36/5")
        advance("movement_naval_segments", 2)
        groups = NavalTaskGroups(view)
        group = groups.form([ship], "Test cruiser squadron", 30, "Reviewed ship.")
        groups.sail(group, sea, ["North"], arrive=False, ruling="Reviewed route.")
        self.assertEqual(view.action_history["entries"][-1]["payload"]["dkm"]["interval"], 6)
        groups.sail(group, port, ["North"], arrive=True, ruling="Returned to dockyard.")
        with self.assertRaisesRegex(ValueError, "Game Turn 8"):
            groups.sail(group, sea, ["North"], arrive=False, ruling="Repeat departure.")
        groups.sail(group, sea, ["North"], arrive=False, ruling="Reviewed route.", dkm_orders="OB test order")
        groups.sail(group, port, ["North"], arrive=True, ruling="Returned to dockyard.")
        work = service.record(ship, "dockyard", manual_faces=[2, 3], **options)
        self.assertEqual(work["ready"], 11)  # GT 2 + 2D10 (5) + doubled original hits (4).
        save = self.root / "emergency-dockyard.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.units[ship]["naval_port_work"], work)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[ship]["naval_emergency_repair"]["original_hits"], 2)
        self.assertTrue(view.redo_counter_action())
        advance("movement_naval_segments", work["ready"])
        service.record(ship, "complete", **options)
        self.assertNotIn("naval_emergency_repair", view.units[ship])

    def test_norway_ssf_loss_returns_automatically_in_the_fourth_game_turn(self):
        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"].update(
            nationality="Germany", service="Kriegsmarine", counter_category="Naval unit",
            naval={"front": {"ship_type": "SSF"}, "back": {"ship_type": "SSF"}},
            faces={"front": {"status": "Full strength"}, "back": {"status": "Reduced"}},
        )
        path.write_text(json.dumps(catalog))
        uid = self.place()
        self.assertTrue(view.flip_selected_counter())
        view.turn_state = advance_turn_state(view.turn_state)
        dialog = NorwaySSFLossDialog(view)
        self.assertEqual(dialog.ship.currentData(), uid)
        dialog.confirmed.setChecked(True)
        dialog.evidence.setText("Axis OB §11, allocated to Norway. Reviewed submarine combat loss.")
        dialog.record()
        self.assertEqual(dialog.result(), 1, dialog.status.text())
        self.assertNotIn(uid, view.units)
        self.assertEqual(pending_norway_ssfs(view)[uid]["due"], 5)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[uid]["active_face"], "back")
        self.assertTrue(view.redo_counter_action())

        for gt in (4, 5):
            while (view.movement_window()[0] != gt or view.turn_state["at_game_turn_start"]
                   or phasing_side(view.turn_state) != "axis" or view.movement_window()[2] != "initial_supply_and_events"):
                view.turn_state = advance_turn_state(view.turn_state)
            view.advance_turn_phase()
            self.assertEqual(uid in view.units, gt == 5)
        replacement = view.units[uid]
        self.assertEqual(replacement["off_map_location"]["name"], "Norway Holding Box")
        self.assertEqual(replacement["active_face"], "front")
        self.assertEqual(replacement["type_id"], "same-type")
        self.assertFalse(pending_norway_ssfs(view))
        save = self.root / "norway-ssf.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.units[uid], replacement)
        self.assertTrue(view.undo_counter_action())
        self.assertNotIn(uid, view.units)
        self.assertEqual(pending_norway_ssfs(view)[uid]["due"], 5)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[uid], replacement)

    def test_late_german_rebuild_checks_priority_before_spending(self):
        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        definition = catalog["definitions"]["same-type"]
        definition.update(nationality="Germany", service="German Army", unit_size="Division",
                          faces={"front": {"status": "Full strength"}, "back": {"status": "Reduced"}})
        catalogue_priority = {**definition, "service": "Waffen SS", "unit_type": "Armour"}
        catalog["definitions"]["priority"] = catalogue_priority
        path.write_text(json.dumps(catalog))
        ordinary = self.place()
        priority = view.place_counter({"type_id": "priority", "name": "Priority armour", "image_path": str(self.image)})
        self.assertTrue(view.flip_selected_counter())
        view.turn_state = advance_turn_state(default_turn_state(year=1944, month=7, half="II"))
        actions = GroundReplacements(view)
        self.assertEqual(actions.political_priority({}, {}, {}), {})
        view.turn_state = advance_turn_state(default_turn_state(year=1944, month=8, half="I"))
        view.turn_state = advance_turn_state(view.turn_state)
        view.turn_state["game_turn"] = 76
        self.assertEqual(actions.political_priority({}, {}, {}), {priority: "Priority armour"})
        key = ("ordinary-loss", ordinary)
        before = view.units[ordinary]
        change = {"before": before, "after": before}
        loss = {"definition": definition}
        post = {"side": "axis", "nation": "germany"}
        with (patch.object(actions, "ledger", return_value=({}, {key: (post, change)}, {})),
              patch.object(actions, "ready_to_rebuild", return_value={key: loss})):
            with self.assertRaisesRegex(ValueError, "requires rebuilding.*Priority armour"):
                actions.rebuild(key, target_status="Full strength", basis={}, heavy=0, heavy_class="none", ruling="Reviewed")
            view.select_unit(priority)
            self.assertTrue(view.flip_selected_counter())
            with self.assertRaisesRegex(ValueError, "confirmed friendly ownership"):
                actions.rebuild(key, target_status="Full strength", basis={}, heavy=0, heavy_class="none", ruling="Reviewed")
        view.select_unit(priority)
        self.assertTrue(view.flip_selected_counter())
        view.hexes[self.key]["owner_side"] = "axis"
        view.map_definitions[self.key]["surface"] = "Land"
        # Seed a historical combat casualty to fund the service pool through normal replacement posting.
        historical = {**view.units[priority], "unit_id": "earlier-casualty", "name": "Earlier armoured casualty"}
        history = view.action_history
        history["entries"].append({"kind": "combat_losses", "action_id": "earlier-combat", "description": "Earlier combat",
                                   "payload": {"before_turn": default_turn_state(),
                                               "counter_changes": [{"unit_id": "earlier-casualty", "before": historical,
                                                                    "after": None}]}})
        history["cursor"] += 1
        scope = ("axis", "germany", "waffen ss", "barbarossa")
        basis = {"infantry": "0", "armour": "4", "artillery": "0", "heavy_armour": "0"}
        actions.post(("earlier-combat", "earlier-casualty"), service="Waffen SS", theatre="Barbarossa", basis=basis,
                     divisor="1", share="1", mode="standard", replaceable=True, penal=False, ruling="Reviewed combat losses")
        carried = (CARRIED_REDUCED, priority)
        _, posts, rebuilt = actions.ledger()
        self.assertIn(carried, actions.carried_priority_losses(actions.losses(), posts, rebuilt))
        actions.rebuild(carried, target_status="Full strength", basis=basis, heavy=0, heavy_class="none",
                        ruling="Reviewed full strength cost and start-of-phase LOS", carried_scope=scope)
        self.assertEqual(view.units[priority]["active_face"], "front")
        self.assertEqual(actions.ledger()[0][scope]["armour"], 2)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[priority]["active_face"], "back")
        self.assertEqual(actions.ledger()[0][scope]["armour"], 4)

    def prepare_northern_supply(self, sites):
        view = self.view
        view.turn_state = advance_turn_state(default_turn_state())
        view.turn_state["player_turn_index"] = 1
        for site in sites:
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "allied"}
            view.map_definitions[site] = {
                "starting_nation": "Soviet Union", "review_status": "Verified", "surface": "Land",
                "weather_zone": "CC", "terrain": ["Clear"], "transport_review_status": "Verified",
            }
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"].update(
            nationality="Soviet Union", service="Red Army", unit_size="Division",
            faces={"front": {"status": "Full strength"}},
        )
        return path, catalog

    def prepare_soviet_rail(self):
        view = self.view
        route = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in range(39, 44)]
        path, catalog = self.prepare_northern_supply(route)
        edge = {"waterway": "None", "escarpment": "Absent", "high_mountain": "Absent"}
        for key in route:
            view.map_definitions[key]["hexsides"] = {str(side): dict(edge) for side in range(6)}
        for index, (a, b) in enumerate(pairwise(route)):
            view.transport_segments[index] = {"source_key": a, "target_key": b, "type": "Broad Gauge High Cap RR"}
        while view.movement_window()[2] != "movement_ground_and_air":
            view.turn_state = advance_turn_state(view.turn_state)
        return route, path, catalog

    def test_soviet_rail_handoff_charges_only_the_origin_network_and_continues_on_map(self):
        view = self.view
        route, path, catalog = self.prepare_soviet_rail()
        path.write_text(json.dumps(catalog))
        source, handoff = route[:2]
        view.selected_hex_key = source
        unit = self.place()
        actions = SovietRailOperations(view)
        options = {"points": 3, "confirmed": True, "ruling": "Verified Soviet interior and strategic rail distance."}
        with patch.object(view, "hex_zoi_contest", return_value=("None", False)):
            outbound = actions.transfer(unit, source, **options)
            self.assertEqual(outbound["capacity_charges"], ["ussr_on_map"])
            self.assertIsNone(view.units[unit]["hex_key"])
            with self.assertRaisesRegex(ValueError, "already made"):
                actions.transfer(unit, handoff, **options)
            view.turn_state["game_turn"] = 2
            inbound = actions.transfer(unit, handoff, **options)
            self.assertEqual(inbound["capacity_charges"], ["ussr_off_map"])
            self.assertEqual(view.units[unit]["rail_travel"]["networks"], ["ussr_off_map", "ussr_on_map"])
            view.select_unit(unit)
            RailWork(view).move(route[-1], "broad", "Remain on the same train.", confirm_start=True)
        ledger = CapacityLedger(RailNetwork(view).entries)
        self.assertEqual(ledger.spent(1, "ussr_on_map"), 4)
        self.assertEqual(ledger.spent(2, "ussr_off_map"), 4)
        self.assertEqual(ledger.spent(2, "ussr_on_map"), 0)
        save = self.root / "soviet-strategic-transfer.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[unit]["hex_key"], handoff)
        self.assertTrue(view.undo_counter_action())
        self.assertIsNone(view.units[unit]["hex_key"])
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[unit]["hex_key"], handoff)

    def test_soviet_air_factory_production_posts_model_arp_using_engine_supply_and_capacity_face(self):
        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        factory = {**catalog["definitions"]["same-type"], "nationality": "Soviet Union", "counter_category": "Marker",
                   "service": "Industry", "unit_type": "Aircraft Factory",
                   "factory": {"front": {"capacity_status": "Full capacity"}, "back": {"capacity_status": "Half Capacity"}}}
        catalog["definitions"].update({"engine": {**factory, "designation": "Engine"},
                                       "aircraft-factory": {**factory, "designation": "MiGG"}})
        path.write_text(json.dumps(catalog))
        view.hexes[self.key]["owner_side"] = "allied"
        view.place_counter({"type_id": "engine", "name": "Test engine factory", "image_path": str(self.image)})
        plant = view.place_counter({"type_id": "aircraft-factory", "name": "Test factory", "image_path": str(self.image)})
        view.turn_state.update(at_game_turn_start=False, player_turn_index=1)
        while view.movement_window()[2] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        operations = SovietRailOperations(view)
        options = {"model": "MiG-3", "service": "PVO", "theatre": "Barbarossa", "confirmed": True,
                   "ruling": "Reviewed MiG-3 variant and active engine production."}
        with self.assertRaisesRegex(ValueError, "I turn only"):
            operations.air_production(plant, engines=1, **options)
        dialog = SovietRailDialog(view)
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.air_producer.currentData(), plant)
        self.assertEqual(dialog.active_engines.minimum(), 1)
        dialog.active_engines.setValue(2)
        dialog.air_model.setText("MiG-3")
        dialog.air_service.setText("PVO")
        dialog.air_theatre.setText("Barbarossa")
        dialog.air_evidence.setText(options["ruling"])
        dialog.air_confirmed.setChecked(True)
        dialog.air_production()
        self.assertIn("3/8 ARP", dialog.air_status.text())
        with self.assertRaisesRegex(ValueError, "already posted"):
            operations.air_production(plant, engines=2, **options)
        view.select_unit(plant)
        self.assertTrue(view.flip_selected_counter())
        view.turn_state.update(game_turn=2, month=7, half="I")
        self.assertEqual(operations.air_production(plant, engines=1, **options)["amount"], "1/4")
        scope = "allied", "soviet union", "pvo", "barbarossa", "mig-3"
        self.assertEqual(AirReplacements(view).ledger()[0][scope], Fraction(5, 8))
        save = self.root / "air-factory-production.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(AirReplacements(view).ledger()[0][scope], Fraction(3, 8))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(AirReplacements(view).ledger()[0][scope], Fraction(5, 8))

    def test_soviet_campaign_reviews_persist_and_gate_city_production(self):
        view = self.view
        origin = self.key
        destination = next(iter(view.movement_neighbors(origin, {})))[0]
        here = {**view.movement_hex_record(origin), "owner_side": "allied"}
        there = {**view.movement_hex_record(destination), "owner_side": "allied"}
        view.hexes.update({origin: here, destination: there})
        view.map_definitions[origin] = {"review_status": "Verified", "settlement": {"name": "Moscow"}}
        self.prepare_movement_phase()
        view.selected_hex_key = origin
        options = {"confirmed": True, "ruling": "Confirmed capital marker and displacement."}
        record_campaign_review(view, "relocate", destination=destination, **options)
        details = HistoryPanel.event_details(view.action_history["entries"][-1])
        self.assertIn("within five hexes", details)
        self.assertIn(view.mapped_hex_reference(destination), details)
        state = soviet_campaign_state(view)
        affected = capital_affected_sites(view, state)
        self.assertEqual(affected[origin], 0)
        self.assertEqual(affected[destination], 1)
        outer = view.hex_distances((origin,), 6)
        self.assertTrue(any(distance == 6 for distance in outer.values()))
        self.assertEqual(set(affected), {site for site, distance in outer.items() if distance <= 5})
        with self.assertRaisesRegex(ValueError, "lost its production"):
            factory_review(view, here | {"hex_key": origin}, [1941, 6, "II"])
        self.assertFalse(factory_review(view, {"hex_key": destination}, [1941, 6, "II"])["don_shortfall"])
        save = self.root / "soviet-political-review.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(soviet_campaign_state(view).capital["destination"], list(destination))
        self.assertTrue(view.undo_counter_action())
        self.assertIsNone(soviet_campaign_state(view).capital)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(soviet_campaign_state(view).capital["site"], list(origin))

    def test_soviet_campaign_loss_review_schedules_exact_recovery(self):
        view = self.view
        view.turn_state.update(game_turn=2, month=7, half="I")
        dialog = SovietPoliticalOrdersDialog(view)
        self.addCleanup(dialog.close)
        dialog.operation.setCurrentIndex(dialog.operation.findData("losses"))
        dialog.confirmed.setChecked(True)
        dialog.srp.setText("300")
        dialog.evidence.setText("Reviewed destroyed Soviet ground units from both Player Turns.")
        dialog.record()
        self.assertIn("review recorded", dialog.result.text())
        ledger = soviet_campaign_state(view)
        self.assertEqual([ledger.loss_penalty(turn) for turn in range(1, 10)],
                         [0, *([Fraction(1, 4)] * 5), Fraction(3, 20), Fraction(1, 20), 0])
        with self.assertRaisesRegex(ValueError, "already has a reviewed"):
            record_campaign_review(view, "losses", srp=301, confirmed=True, ruling="Duplicate review.")
        view.turn_state.update(game_turn=3, month=7, half="II")
        record_campaign_review(view, "losses", srp="299 1/2", confirmed=True, ruling="Below the threshold.")
        self.assertEqual(soviet_campaign_state(view).loss_penalty(7), Fraction(3, 20))

    def test_soviet_campaign_combat_preview_applies_local_and_national_cev(self):
        view = self.view
        origin, target = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (43, 44)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Soviet Union", unit_size="Regiment")
        base["ground"]["front"].update(format="Combined combat strength / movement", combat_strength="4")
        catalog["definitions"]["axis"] = {**base, "nationality": "Germany"}
        path.write_text(json.dumps(catalog))
        self.review_attack_fixture(target, origin)
        view.map_definitions[origin]["settlement"] = {"name": "Moscow"}
        view.hexes[origin] = {**view.movement_hex_record(origin), "owner_side": "axis"}
        view.hexes[target] = {**view.movement_hex_record(target), "owner_side": "allied"}
        view.selected_hex_key = target
        self.place()
        view.selected_hex_key = origin
        axis = view.place_counter({"type_id": "axis", "name": "Axis attacker", "image_path": str(self.image)})
        view.turn_state.update(game_turn=2, month=7, half="I", at_game_turn_start=False)
        attack = {"attack_id": "campaign-cev", "target_hex": list(target), "attacker_ids": [axis]}
        weather = {"value": {"weather": "C", "temperature": "C", "frozen_tier": 0, "combat_drm": 0}}
        options = {"confirmed": True, "ruling": "Reviewed campaign evidence."}
        with (patch.object(view, "evaluate_hex_weather", return_value=weather),
              patch.object(view, "ground_supply_status", return_value="Offensive")):
            baseline = view.ground_combat_factors(attack)
            self.assertGreater(baseline.defence, 0)
            record_campaign_review(view, "capture", **options)
            local = view.ground_combat_factors(attack)
            self.assertEqual(local.defence, baseline.defence * Fraction(4, 5))
            record_campaign_review(view, "losses", srp=300, **options)
            combined = view.ground_combat_factors(attack)
            self.assertEqual(combined.defence, baseline.defence * Fraction(11, 20))
            self.assertEqual(combined.attack, baseline.attack)

    def test_soviet_governmental_chaos_allows_later_pocket_surrender(self):
        view = self.view
        origin = self.key
        capital = next(iter(view.movement_neighbors(origin, {})))[0]
        view.hexes[capital] = {**view.movement_hex_record(capital), "owner_side": "axis"}
        view.map_definitions[capital] = {"review_status": "Verified", "settlement": {"name": "Moscow"}}
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"].update(nationality="Soviet Union")
        path.write_text(json.dumps(catalog))
        self.prepare_movement_phase()
        view.turn_state.update(game_turn=3, month=7, half="II")
        uid = self.place()
        view.set_ground_supply(uid, "U2")
        options = {"confirmed": True, "ruling": "Reviewed pocket and capital capture."}
        with self.assertRaisesRegex(ValueError, "capital displacement"):
            surrender_opening_pocket(view, origin, governmental_chaos=True, **options)
        view.selected_hex_key = capital
        record_campaign_review(view, "capture", **options)
        with patch.object(view, "get_hex_ezoi_level", return_value="Reduced"):
            row = surrender_opening_pocket(view, origin, governmental_chaos=True, **options)
        self.assertEqual(row["trigger"], "governmental_chaos")
        self.assertNotIn(uid, view.units)
        self.assertTrue(view.undo_counter_action())
        self.assertIn(uid, view.units)

    def test_soviet_weather_cev_checks_radius_conditions_and_initiative(self):
        view = self.view
        options = {"confirmed": True, "ruling": "Reviewed regional weather from the Game Turn roll."}
        view.turn_state.update(game_turn=10, month=11, half="I", at_game_turn_start=False, weather_determined=True)
        view.selected_hex_key = self.key
        with self.assertRaisesRegex(ValueError, "within 15"):
            record_recovery(view, "first_snow", **options)
        view.selected_hex_key = view.canonical_hex_key(MOSCOW_CORE)
        with patch.object(view, "evaluate_hex_weather", return_value={"value": {"snow": False, "weather": "G"}}):
            with self.assertRaisesRegex(ValueError, "must have recorded snow"):
                record_recovery(view, "first_snow", **options)
        with patch.object(view, "evaluate_hex_weather", return_value={"value": {"snow": True, "weather": "P"}}):
            record_recovery(view, "first_snow", **options)
            view.turn_state.update(game_turn=11, half="II", side_order=["allied", "axis"])
            self.assertTrue(record_recovery(view, "second_snow", **options)["soviet_initiative"])
        view.turn_state.update(game_turn=21, year=1942, month=4, half="II")
        view.selected_hex_key = view.canonical_hex_key(KHARKOV_WEST)
        with patch.object(view, "evaluate_hex_weather", return_value={"value": {"snow": False, "weather": "G"}}):
            record_recovery(view, "spring_clear", **options)
        ledger = soviet_recovery_state(view)
        self.assertEqual([ledger.baseline_cev(turn, True) for turn in (1, 10, 11, 20, 21)],
                         [Fraction(3, 4), Fraction(3, 4), 1, 1, Fraction(3, 4)])
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(soviet_recovery_state(view).baseline_cev(21, True), 1)

    def test_soviet_food_shortage_and_relief_apply_after_completed_turns(self):
        view = self.view
        self.prepare_movement_phase()
        view.turn_state.update(game_turn=14, year=1942, month=1, half="I")
        dialog = SovietRecoveryDialog(view)
        self.addCleanup(dialog.close)
        dialog.operation.setCurrentIndex(dialog.operation.findData("food_control"))
        dialog.ruling.setText("Reviewed enemy control of the Soviet food area.")
        dialog.confirmed.setChecked(True)
        dialog.record()
        self.assertIn("review recorded", dialog.result.text())
        options = {"confirmed": True, "ruling": "Reviewed GCP food deliveries."}
        record_recovery(view, "food_import", receipt="Jan Convoy", nsp=49, **options)
        with self.assertRaisesRegex(ValueError, "already recorded"):
            record_recovery(view, "food_import", receipt="jan convoy", nsp=1, **options)
        self.assertFalse(soviet_recovery_state(view).food_effects(16).famine)
        food = soviet_recovery_state(view).food_effects(17)
        self.assertEqual((food.cev_factor, food.acev(2), food.nem(-1), food.pp_debits),
                         (Fraction(3, 4), -1, -2, 1))
        self.assertEqual(maneuver_efficiencies(1942, ["USSR", "Germany"], soviet_famine=food.famine), [-2, 1])
        self.assertEqual(surface_gunnery_drms(1942, "Calm", {"navy": "USSR", "radar": False},
                                             soviet_famine=food.famine)["efficiency"], -2)
        view.turn_state.update(game_turn=17, half="II", month=2)
        AirDefense(view, self.key).roll("allied", 1, 4, "Reviewed Soviet air-to-air shot.", manual_faces=[5],
                                       air_to_air=True, soviet_role="firing", printed_acev=2)
        atac = view.action_history["entries"][-1]["payload"]
        self.assertEqual((atac["modifier"], atac["soviet_acev"]["effective"]), (1, -1))
        for turn in range(17, 23):
            view.turn_state.update(game_turn=turn, month=1 + (turn - 14) // 2, half="II" if turn % 2 else "I")
            record_recovery(view, "food_import", receipt="Food train", nsp=50, **options)
        ledger = soviet_recovery_state(view)
        relief = ledger.food_effects(20)
        self.assertEqual((relief.cev_factor, relief.acev(2), relief.nem(-1)), (Fraction(7, 8), 0, -2))
        fully_relieved = ledger.food_effects(23)
        self.assertEqual((fully_relieved.cev_factor, fully_relieved.acev(2), fully_relieved.nem(-1)), (1, 2, -1))
        self.assertEqual(relief.pp_debits, fully_relieved.pp_debits)
        self.assertTrue(ledger.food_effects(26).famine)

    def test_soviet_manpower_posts_only_once_and_replays_liberation_and_partisan_disbanding(self):
        view = self.view
        origin = self.key
        camp = next(iter(view.movement_neighbors(origin, {})))[0]
        view.hexes[origin]["owner_side"] = "axis"
        view.hexes[camp] = {**view.movement_hex_record(camp), "owner_side": "axis"}
        view.map_definitions[origin].update(starting_nation="Soviet Union", settlement={"type": "Great City", "name": "Test City"})
        view.turn_state.update(at_game_turn_start=False, player_turn_index=1)
        options = {"service": "Red Army", "theatre": "Barbarossa", "confirmed": True, "ruling": "Reviewed manpower evidence."}
        self.assertTrue(view.set_selected_hex_owner("allied"))
        self.assertEqual(record_manpower(view, "Great City", **options)["credit"], "3")
        with self.assertRaisesRegex(ValueError, "already posted"):
            record_manpower(view, "Great City", **options)
        view.selected_hex_key = camp
        self.assertTrue(view.set_selected_hex_owner("allied"))
        self.assertEqual(record_manpower(view, "KZ or EZ", manual_faces=[8], **options)["credit"], "3/10")
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"].update(nationality="Soviet Union", unit_type="Partisan")
        path.write_text(json.dumps(catalog))
        uid = self.place()
        view.select_unit(uid)
        self.assertEqual(record_manpower(view, "Partisan", **options)["credit"], "1/4")
        self.assertNotIn(uid, view.units)
        scope = ("allied", "soviet union", "red army", "barbarossa")
        self.assertEqual(GroundReplacements(view).ledger()[0][scope]["infantry"], Fraction(71, 20))
        save = self.root / "soviet-manpower.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertIn(uid, view.units)
        self.assertEqual(GroundReplacements(view).ledger()[0][scope]["infantry"], Fraction(33, 10))
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn(uid, view.units)

    def test_don_basin_receipts_modify_only_affected_production_on_posting(self):
        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = {**catalog["definitions"]["same-type"], "nationality": "Soviet Union", "counter_category": "Marker",
                "service": "Industry"}
        catalog["definitions"].update({
            "armour": {**base, "unit_type": "Armour Factory"},
            "artillery": {**base, "unit_type": "Artillery Arsenal"},
            "air": {**base, "unit_type": "Aircraft Factory", "designation": "MiGG",
                    "factory": {"front": {"capacity_status": "Full capacity"}}},
        })
        path.write_text(json.dumps(catalog))
        view.hexes[self.key]["owner_side"] = "allied"
        plant = {kind: view.place_counter({"type_id": kind, "name": kind, "image_path": str(self.image)})
                 for kind in ("armour", "artillery", "air")}
        view.turn_state.update(game_turn=2, month=7, half="I", at_game_turn_start=False, player_turn_index=1, substep_index=1)
        options = {"confirmed": True, "ruling": "Reviewed campaign records."}
        record_campaign_review(view, "don_control", axis_held=True, **options)
        operations = SovietRailOperations(view)
        ground = {"basis": "4", "service": "Red Army", "theatre": "Barbarossa", **options}
        self.assertEqual(operations.production(plant["armour"], **ground)["credit"], "2")
        self.assertEqual(operations.production(plant["artillery"], **ground)["credit"], "4")
        while view.movement_window()[2] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        air = {"engines": 2, "model": "MiG-3", "service": "PVO", "theatre": "Barbarossa", **options}
        self.assertEqual(operations.air_production(plant["air"], **air)["amount"], "1/4")
        record_campaign_review(view, "delivery", receipt="July convoy", external_sp=100, lend_lease_nsp=19, **options)
        self.assertTrue(soviet_campaign_state(view).don_shortfall([1941, 7, "I"]))
        with self.assertRaisesRegex(ValueError, "already recorded"):
            record_campaign_review(view, "delivery", receipt=" july convoy ", external_sp=2, lend_lease_nsp=1, **options)
        record_campaign_review(view, "delivery", receipt="July rail", external_sp=1, lend_lease_nsp=1, **options)
        self.assertIn("1 NSP Lend-Lease", HistoryPanel.event_details(view.action_history["entries"][-1]))
        self.assertEqual(soviet_campaign_state(view).delivery_totals([1941, 7]), (101, 20))
        view.turn_state.update(game_turn=3, half="II")
        self.assertEqual(operations.air_production(plant["air"], **air)["amount"], "1/2")
        self.assertTrue(soviet_campaign_state(view).don_shortfall([1941, 8, "I"]))
        self.assertEqual(AirReplacements(view).ledger()[0][("allied", "soviet union", "pvo", "barbarossa", "mig-3")],
                         Fraction(3, 4))

    def test_soviet_ground_factory_production_posts_reduced_output_to_its_pool(self):
        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["factory"] = {
            **catalog["definitions"]["same-type"], "nationality": "Soviet Union", "counter_category": "Marker",
            "service": "Industry", "unit_type": "Artillery Arsenal",
        }
        path.write_text(json.dumps(catalog))
        view.hexes[self.key]["owner_side"] = "allied"
        baku = view.canonical_hex_key(BAKU)
        view.hexes[baku] = {**view.movement_hex_record(baku), "owner_side": "axis"}
        factory = view.place_counter({"type_id": "factory", "name": "Test arsenal", "image_path": str(self.image)})
        view.turn_state.update(at_game_turn_start=False, player_turn_index=1, substep_index=1)
        operations = SovietRailOperations(view)
        options = {"basis": "2", "service": "Red Army", "theatre": "Barbarossa", "confirmed": True,
                   "ruling": "Reviewed arsenal capacity and friendly rail access."}
        opening = operations.production(factory, **options)
        self.assertEqual(opening["credit"], "3/2")
        with self.assertRaisesRegex(ValueError, "already posted"):
            operations.production(factory, **options)
        record_baku_loss(view, confirmed=True, ruling="Reviewed capture.")
        view.turn_state.update(game_turn=2, month=7, half="I")
        reduced = operations.production(factory, **options)
        self.assertEqual(reduced["credit"], "1")
        scope = ("allied", "soviet union", "red army", "barbarossa")
        self.assertEqual(GroundReplacements(view).ledger()[0][scope]["artillery"], Fraction(5, 2))
        save = self.root / "factory-production.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(GroundReplacements(view).ledger()[0][scope]["artillery"], Fraction(3, 2))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(GroundReplacements(view).ledger()[0][scope]["artillery"], Fraction(5, 2))

    def test_soviet_factory_evacuation_reserves_capacity_until_arrival(self):
        view = self.view
        route, path, catalog = self.prepare_soviet_rail()
        catalog["definitions"]["factory"] = {
            **catalog["definitions"]["same-type"], "counter_category": "Marker", "service": "Industry", "unit_type": "Aircraft Factory",
            "factory": {"front": {"capacity_status": "Full capacity"}, "back": {"capacity_status": "Half Capacity"}},
        }
        path.write_text(json.dumps(catalog))
        origin, destination = route[0], route[-1]
        view.map_definitions[destination]["settlement"] = {"type": "Large Town"}
        view.selected_hex_key = origin
        factory = view.place_counter({"type_id": "factory", "name": "Test factory", "image_path": str(self.image)})
        operations = SovietRailOperations(view)
        note = {"ruling": "Reviewed factory and shortest broad-gauge route."}
        with self.assertRaisesRegex(ValueError, "within ten hexes"):
            operations.factory(factory, "entrain", goal=destination, **note)
        threat = next(key for key, distance in view.hex_distances((origin,), 3).items() if distance == 3 and key not in route)
        with (patch.object(view, "enemy_ground_hexes", return_value={threat}),
              patch.object(view, "hex_zoi_contest", return_value=("None", False))):
            with self.assertRaisesRegex(ValueError, "verified city"):
                operations.factory(factory, "entrain", goal=destination, **note)
            view.map_definitions[destination]["settlement"]["type"] = "Major City"
            operations.factory(factory, "entrain", goal=destination, **note)
            ledger = CapacityLedger(RailNetwork(view).entries)
            self.assertEqual(ledger.spent(1, "ussr_on_map"), 20)
            self.assertEqual(ledger.spent(2, "ussr_on_map"), 20)
            with self.assertRaisesRegex(ValueError, "full Game Turn"):
                operations.factory(factory, "move", **note)
            view.turn_state["game_turn"] = 2
            arrival = operations.factory(factory, "move", **note)
        self.assertEqual(arrival["operation"], "arrive")
        self.assertEqual(arrival["rail_cost"], 12)
        self.assertEqual(view.units[factory]["hex_key"], destination)
        ledger = CapacityLedger(RailNetwork(view).entries)
        self.assertEqual(ledger.spent(2, "ussr_on_map"), 20)
        self.assertEqual(ledger.spent(3, "ussr_on_map"), 0)
        save = self.root / "soviet-factory-evacuation.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[factory]["hex_key"], origin)
        self.assertEqual(CapacityLedger(RailNetwork(view).entries).spent(3, "ussr_on_map"), 20)
        self.assertTrue(view.redo_counter_action())
        view.turn_state["substep_index"] = 1
        started = operations.commission(factory, "start", ruling="No compatible factory in the destination city.")
        self.assertEqual(started["ready"], 11)
        with self.assertRaisesRegex(ValueError, "has not elapsed"):
            operations.commission(factory, "finish", **note)
        view.turn_state["game_turn"] = 11
        operations.commission(factory, "finish", ruling="Reviewed standalone half-capacity factory face.")
        self.assertEqual(view.units[factory]["active_face"], "back")
        self.assertEqual(view.units[factory]["soviet_factory_evacuation"]["stage"], "operational")
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[factory]["soviet_factory_evacuation"]["ready"], 11)

    def test_soviet_factory_capture_delays_output_and_eliminates_entrained_counters(self):
        view = self.view
        route, path, catalog = self.prepare_soviet_rail()
        base = {**catalog["definitions"]["same-type"], "counter_category": "Marker", "service": "Industry"}
        catalog["definitions"].update({"aircraft": {**base, "unit_type": "Aircraft Factory"},
                                       "arsenal": {**base, "unit_type": "Artillery Arsenal"}})
        path.write_text(json.dumps(catalog))
        origin, destination = route[0], route[-1]
        view.map_definitions[destination]["settlement"] = {"type": "Major City"}
        view.selected_hex_key = destination
        stationary = view.place_counter({"type_id": "arsenal", "name": "Test arsenal", "image_path": str(self.image)})
        view.selected_hex_key = origin
        train = view.place_counter({"type_id": "aircraft", "name": "Test aircraft factory", "image_path": str(self.image)})
        operations = SovietRailOperations(view)
        threat = next(key for key, distance in view.hex_distances((origin,), 3).items() if distance == 3 and key not in route)
        with (patch.object(view, "enemy_ground_hexes", return_value={threat}),
              patch.object(view, "hex_zoi_contest", return_value=("None", False))):
            operations.factory(train, "entrain", goal=destination, ruling="Reviewed rail and threat.")
        view.turn_state["game_turn"] = 2
        for site in (origin, destination):
            view.hexes[site]["owner_side"] = "axis"
        options = {"confirmed": True, "ruling": "Reviewed ownership and the factory's isolation on capture."}
        operations.capture_factory(train, isolated=False, **options)
        self.assertNotIn(train, view.units)
        ledger = CapacityLedger(RailNetwork(view).entries)
        self.assertEqual(ledger.spent(2, "ussr_on_map"), 20)
        self.assertEqual(ledger.spent(3, "ussr_on_map"), 0)
        operations.capture_factory(stationary, isolated=False, **options)
        self.assertEqual(view.units[stationary]["soviet_factory_capture"]["ready"], 14)
        self.assertEqual(current_score(view)["totals"]["axis"], 20)
        view.turn_state["game_turn"] = 5
        view.hexes[destination]["owner_side"] = "allied"
        self.assertNotIn(stationary, operations.ground_producers())
        operations.capture_factory(stationary, isolated=True, **options)
        self.assertEqual(view.units[stationary]["soviet_factory_capture"]["ready"], 23)
        self.assertEqual(current_score(view)["totals"]["allied"], 10)
        save = self.root / "captured-factories.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[stationary]["soviet_factory_capture"]["owner"], "axis")
        self.assertTrue(view.redo_counter_action())
        view.turn_state["game_turn"] = 22
        self.assertNotIn(stationary, operations.ground_producers())
        view.turn_state["game_turn"] = 23
        self.assertIn(stationary, operations.ground_producers())

    def test_soviet_factory_reconstruction_consumes_funded_turns_and_replays_emplacement(self):
        view = self.view
        route, path, catalog = self.prepare_soviet_rail()
        base = catalog["definitions"]["same-type"]
        catalog["definitions"]["arsenal"] = {**base, "counter_category": "Marker", "unit_type": "Artillery Arsenal"}
        catalog["definitions"]["engineer"] = {**base, "unit_type": "Construction Engineer", "unit_size": "Brigade"}
        path.write_text(json.dumps(catalog))
        origin, destination = route[:2]
        view.map_definitions[destination]["settlement"] = {"type": "Major City"}
        view.selected_hex_key = origin
        original = view.place_counter({"type_id": "arsenal", "name": "Test arsenal", "image_path": str(self.image)})
        view.selected_hex_key = destination
        engineers = [view.place_counter({"type_id": "engineer", "name": f"Engineer {i}", "image_path": str(self.image)})
                     for i in range(2)]
        view.hexes[origin]["owner_side"] = "axis"
        SovietRailOperations(view).capture_factory(original, isolated=False, confirmed=True, ruling="Reviewed factory capture.")
        loss_id = view.action_history["entries"][-1]["action_id"]
        view.turn_state["substep_index"] = 1
        reconstruction = SovietFactoryReconstruction(view)
        plan = reconstruction.plan(loss_id, capacity="1/4", site=destination, ruling="Reviewed replacement arsenal capacity.",
                                   manual_faces=[2])
        self.assertEqual(plan["ready"], 7)
        with self.assertRaisesRegex(ValueError, "lead time"):
            reconstruction.work(loss_id, labour="engineers", engineers=engineers, ruling="Reviewed engineers.")
        view.turn_state["game_turn"] = 7
        with self.assertRaisesRegex(ValueError, "Lend-Lease"):
            reconstruction.work(loss_id, labour="engineers", engineers=engineers, ruling="Reviewed engineers.")
        reconstruction.credit(gcp="3/4", gulag=0, ruling="Reviewed delivered Lend-Lease CP, receipt 7.")
        reconstruction.work(loss_id, labour="engineers", engineers=engineers, ruling="Reviewed engineers.")
        view.select_unit(engineers[0])
        self.assertIn("reconstruction", view.move_unavailable_reason())
        with self.assertRaisesRegex(ValueError, "once per Game Turn"):
            reconstruction.work(loss_id, labour="gulag", ruling="Tried an additional shift.")
        view.turn_state["game_turn"] = 9
        with self.assertRaisesRegex(ValueError, "Gulag worker points"):
            reconstruction.work(loss_id, labour="gulag", ruling="Reviewed worker assignment.")
        reconstruction.credit(gcp=0, gulag=2, ruling="Reviewed worker allocation for Game Turn 9.")
        reconstruction.work(loss_id, labour="gulag", ruling="Reviewed worker assignment.")
        view.turn_state["game_turn"] = 10
        row = reconstruction.work(loss_id, labour="engineers", engineers=engineers, ruling="Reviewed final engineer shift.")
        replacement = row["counter_changes"][0]["unit_id"]
        self.assertNotEqual(original, replacement)
        self.assertEqual(view.units[replacement]["hex_key"], destination)
        self.assertEqual(view.units[replacement]["type_id"], "arsenal")
        self.assertEqual(reconstruction.ledger().gcp, 0)
        saved = self.root / "factory-reconstruction.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertNotIn(replacement, view.units)
        self.assertEqual(reconstruction.ledger().gcp, Fraction(1, 4))
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[replacement]["factory_reconstructed_capacity"], "1/4")
        self.assertIn(replacement, SovietRailOperations(view).ground_producers())

    def test_soviet_factory_reconstruction_can_emplace_a_replacement_in_an_off_map_city(self):
        view = self.view
        route, path, catalog = self.prepare_soviet_rail()
        base = catalog["definitions"]["same-type"]
        catalog["definitions"]["arsenal"] = {**base, "counter_category": "Marker", "unit_type": "Artillery Arsenal"}
        path.write_text(json.dumps(catalog))
        view.selected_hex_key = route[0]
        factory = view.place_counter({"type_id": "arsenal", "name": "Test arsenal", "image_path": str(self.image)})
        view.hexes[route[0]]["owner_side"] = "axis"
        SovietRailOperations(view).capture_factory(factory, isolated=False, confirmed=True, ruling="Reviewed capture.")
        source = view.action_history["entries"][-1]["action_id"]
        view.turn_state["substep_index"] = 1
        project = SovietFactoryReconstruction(view)
        plan = project.plan(source, capacity="1/4", interior_city="Test Soviet city", ruling="Reviewed named off-map city.",
                            manual_faces=[9])
        self.assertEqual(plan["ready"], 25)
        self.assertEqual(plan["off_map_location"]["source"]["printed_page"], 159)
        for turn in range(25, 28):
            view.turn_state["game_turn"] = turn
            project.credit(gcp="1/4", gulag=2, ruling=f"Reviewed receipts for {turn}.")
            row = project.work(source, labour="gulag", ruling="Reviewed construction.")
        replacement = row["counter_changes"][0]["unit_id"]
        self.assertIsNone(view.units[replacement]["hex_key"])
        self.assertEqual(view.units[replacement]["off_map_location"]["name"], "Test Soviet city")
        self.assertTrue(view.undo_counter_action())
        self.assertNotIn(replacement, view.units)
        self.assertTrue(view.redo_counter_action())

    def test_soviet_factory_off_map_transit(self):
        view = self.view
        route, path, catalog = self.prepare_soviet_rail()
        catalog["definitions"]["factory"] = {
            **catalog["definitions"]["same-type"], "counter_category": "Marker",
            "service": "Industry", "unit_type": "Aircraft Factory",
        }
        path.write_text(json.dumps(catalog))
        origin, handoff = route[0], route[-1]
        view.selected_hex_key = origin
        factory = view.place_counter({"type_id": "factory", "name": "Test factory", "image_path": str(self.image)})
        operations = SovietRailOperations(view)
        note = {"ruling": "Reviewed route to a city east of the Urals."}
        threat = next(key for key, distance in view.hex_distances((origin,), 3).items() if distance == 3 and key not in route)
        with (patch.object(view, "enemy_ground_hexes", return_value={threat}),
              patch.object(view, "hex_zoi_contest", return_value=("None", False))):
            operations.factory(factory, "entrain", goal=handoff, interior_city="Test interior city", interior_points=150, **note)
            view.turn_state["game_turn"] = 2
            progress = operations.factory(factory, "move", **note)
            self.assertEqual(progress["rail_cost"], 399)
            self.assertIsNone(view.units[factory]["hex_key"])
            self.assertEqual(view.units[factory]["soviet_factory_evacuation"]["interior"]["remaining"], 63)
            view.hexes[handoff]["owner_side"] = "axis"
            view.turn_state["game_turn"] = 3
            arrival = operations.factory(factory, "move", **note)
        self.assertEqual(arrival["operation"], "arrive")
        self.assertEqual(arrival["rail_cost"], 63)
        self.assertIsNone(view.units[factory]["hex_key"])
        self.assertEqual(view.units[factory]["off_map_location"]["name"], "Test interior city")
        ledger = CapacityLedger(RailNetwork(view).entries)
        self.assertEqual(ledger.spent(3, "ussr_on_map"), 20)
        self.assertEqual(ledger.spent(4, "ussr_on_map"), 0)
        save = self.root / "soviet-factory-interior.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[factory]["soviet_factory_evacuation"]["stage"], "in_transit")
        self.assertTrue(view.redo_counter_action())
        self.assertIsNone(view.units[factory]["hex_key"])

    def test_factory_combination_debits_one_lp_and_reserves_engineers(self):
        view = self.view
        route, path, catalog = self.prepare_soviet_rail()
        base = catalog["definitions"]["same-type"]
        catalog["definitions"]["factory"] = {**base, "counter_category": "Marker", "unit_type": "Armour Factory"}
        catalog["definitions"]["engineer"] = {**base, "unit_type": "Construction Engineer", "unit_size": "Brigade"}
        path.write_text(json.dumps(catalog))
        origin, goal = route[0], route[-1]
        view.map_definitions[goal]["settlement"] = {"type": "Major City"}
        view.selected_hex_key = origin
        incoming = view.place_counter({"type_id": "factory", "name": "Evacuated armour factory", "image_path": str(self.image)})
        view.selected_hex_key = goal
        host = view.place_counter({"type_id": "factory", "name": "Stationary armour factory", "image_path": str(self.image)})
        engineer = view.place_counter({"type_id": "engineer", "name": "Construction Brigade", "image_path": str(self.image)})
        ops = SovietRailOperations(view)
        threat = next(key for key, distance in view.hex_distances((origin,), 3).items() if distance == 3 and key not in route)
        with (patch.object(view, "enemy_ground_hexes", return_value={threat}),
              patch.object(view, "hex_zoi_contest", return_value=("None", False))):
            ops.factory(incoming, "entrain", goal=goal, ruling="Reviewed threat and railway.")
            view.turn_state["game_turn"] = 2
            ops.factory(incoming, "move", ruling="Reviewed Soviet rail evacuation.")
        view.turn_state["substep_index"] = 1
        with self.assertRaisesRegex(ValueError, "one Soviet LP"):
            ops.commission(incoming, "start", host=host, engineers=[engineer], ruling="Reviewed engineer assignment.")
        view.record_supply_logistics("soviet union", goal, "receipt", lp_thirds=3)
        state = ops.commission(incoming, "start", host=host, engineers=[engineer], ruling="Reviewed engineer assignment.")
        self.assertEqual(state["ready"], 8)
        self.assertEqual(view.supply_stock("soviet union", goal)[0], 0)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.supply_stock("soviet union", goal)[0], 3)
        self.assertTrue(view.redo_counter_action())
        view.select_unit(engineer)
        self.assertIn("assigned to Soviet factory", view.move_unavailable_reason())
        view.turn_state["game_turn"] = 8
        result = ops.commission(incoming, "finish", reduced_sp="1/2", ruling="Reviewed reduced Armour production rating.")
        self.assertEqual(result["host"], host)
        self.assertEqual(result["reduced_armour_srp"], "1/2")
        self.assertNotIn("assigned to Soviet factory", view.move_unavailable_reason())

    def test_order_227_sets_movement_ratings_limits_withdrawal_and_ends_with_initiative(self):
        view = self.view
        origin = self.key
        threat = next(iter(dict(view.movement_neighbors(origin, {}))))
        approach = next(iter(dict(view.movement_neighbors(STALINGRAD_CORE[0], {}))))
        sites = {*VORONEZH_CORE, *ROSTOV_CORE, *STALINGRAD_CORE, threat, approach, origin}
        path, catalog = self.prepare_northern_supply(sites)
        catalog["definitions"]["axis"] = {**catalog["definitions"]["same-type"], "nationality": "Germany"}
        catalog["definitions"]["mortar"] = {**catalog["definitions"]["same-type"], "unit_type": "Mortar"}
        path.write_text(json.dumps(catalog))
        for key in (*VORONEZH_CORE, *ROSTOV_CORE, threat, approach):
            view.hexes[key]["owner_side"] = "axis"
        for key in (threat, approach):
            view.selected_hex_key = key
            view.place_counter({"type_id": "axis", "name": "Axis Threat", "image_path": str(self.image)})
        view.selected_hex_key = origin
        unit = self.place()
        mortar = view.place_counter({"type_id": "mortar", "name": "Soviet mortar", "image_path": str(self.image)})
        view.turn_state = advance_turn_state(default_turn_state(year=1942, month=7, half="I"))
        view.turn_state.update(player_turn_index=1, game_turn=26)
        city = ROSTOV_CORE[-1]
        view.hexes[city]["owner_side"] = "allied"
        with self.assertRaisesRegex(ValueError, "Voronezh and Rostov"):
            issue_order_227(view, confirmed=True, ruling="Reviewed city ownership and Axis approach.")
        view.hexes[city]["owner_side"] = "axis"
        issue_order_227(view, confirmed=True, ruling="Reviewed city ownership and Axis approach.")
        self.assertEqual(order_227_status(view), "Active")
        with self.assertRaisesRegex(ValueError, "once"):
            issue_order_227(view, confirmed=True, ruling="Duplicate order.")
        while view.movement_window()[2] != "movement_ground_and_air":
            view.turn_state = advance_turn_state(view.turn_state)
        view.set_ground_supply(unit, "U3")
        view.set_ground_supply(mortar, "U3")
        self.assertEqual(view.counter_movement_allowance(view.units[unit])[0], 3)
        self.assertEqual(view.counter_movement_allowance(view.units[mortar])[0], 0)
        row = record_stavka_withdrawal(view, threat, confirmed=True, ruling="Withdraw away from this Axis stack.", manual_faces=[9])
        self.assertEqual(row["roll"]["value"], 9)
        distances = view.hex_distances((threat,), 6)
        trail = [origin]
        for _ in range(3):
            trail.append(next(key for key, _ in view.movement_neighbors(trail[-1], {})
                              if distances.get(key) == distances[trail[-1]] + 1))
        check = stavka_constraint(view, unit)
        self.assertEqual(check(trail[:3]), "")
        self.assertIn("two hexes", check(trail))
        with self.assertRaisesRegex(ValueError, "already has"):
            record_stavka_withdrawal(view, threat, confirmed=True, ruling="Attempt another result.", manual_faces=[0])
        self.assertTrue(view.undo_counter_action())
        record_stavka_withdrawal(view, threat, confirmed=True, ruling="Withdraw away from this Axis stack.", manual_faces=[6])
        self.assertIn("denied", stavka_constraint(view, unit)(trail[:2]))
        save = self.root / "order-227.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertIn("denied", stavka_constraint(view, unit)(trail[:2]))
        later = default_turn_state(year=1942, month=10, half="I")
        later.update(game_turn=32, weather_determined=True)
        view.turn_state = later
        evidence = view.initiative_location_evidence()
        evidence[0]["status"] = "not_owned"
        view.record_turn_initiative(evidence, manual_faces=[5, 0])
        self.assertEqual(order_227_status(view), "Ended on Soviet recovery of initiative")
        self.assertIsNone(stavka_constraint(view, unit))

    def test_order_270_forced_retreat_respects_the_recorded_stavka_result(self):
        from game.action_history import counter_changes

        source, target, attacker, defender = self.prepare_ground_overrun("movement_ground_and_air")
        view = self.view
        view.turn_state.update(player_turn_index=1, substep_index=0)
        issue_order_270(view, confirmed=True, ruling="Reviewed 1941 issuance.")
        view.turn_state.update(player_turn_index=0)
        while view.movement_window()[2] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        view.select_unit(attacker)
        view.declare_selected_ground_attack(target)
        while view.movement_window()[2] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        view.set_ground_supply(attacker, "General")
        view.selected_hex_key = target
        attack_id = pending_ground_attacks(view.turn_state)[0]["attack_id"]
        options = {"confirmed": True, "ruling": "The reviewed Axis force caused a forced retreat."}
        record_stavka_withdrawal(view, source, manual_faces=[5], **options)
        with self.assertRaisesRegex(ValueError, "additional 4 Soviet SP"):
            view.plan_combat_retreat(attack_id)
        self.assertTrue(view.undo_counter_action())
        record_stavka_withdrawal(view, source, manual_faces=[2], **options)
        self.assertEqual(view.plan_combat_retreat(attack_id).attack_id, attack_id)
        with self.assertRaisesRegex(ValueError, "one retreat hex"):
            check_combat_withdrawal(view, attack_id, paths=[(target, source, self.key)])
        self.assertTrue(view.undo_counter_action())
        record_stavka_withdrawal(view, source, manual_faces=[8], **options)
        plan = StavkaCombat(view, attack_id, "DR")
        plan.stage({})
        plan.stage({})
        self.assertEqual(plan.choices()[:2], ("soviet_order", 4))
        plan.stage({defender: "eliminate"})
        self.assertEqual(plan.choices()[:2], ("axis_order", 1))
        plan.stage({attacker: "reduce"})
        plan.commit(advance_ids=[attacker])
        self.assertNotIn(defender, view.units)
        self.assertEqual(view.units[attacker]["hex_key"], target)
        self.assertEqual(view.units[attacker]["active_face"], "back")
        save = self.root / "stavka-hold.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[attacker]["hex_key"], source)
        self.assertIn(defender, view.units)
        self.assertTrue(view.redo_counter_action())
        self.assertTrue(view.undo_counter_action())
        combined = StavkaCombat(view, attack_id, "QH")
        combined.stage({attacker: "reduce"})
        combined.stage({defender: "reduce"})
        self.assertEqual(combined.choices()[:2], ("soviet_order", 2))
        combined.stage({defender: "eliminate"})
        combined.stage({attacker: "eliminate"})
        combined.commit()
        changes = counter_changes(view.action_history["entries"][-1])
        self.assertEqual({row["unit_id"]: row["sp"] for row in changes}, {attacker: "4", defender: "4"})
        self.assertTrue(view.undo_counter_action())
        self.assertIn(attacker, view.units)
        self.assertIn(defender, view.units)
        decisive = view.plan_decisive_combat(attack_id, "DE")
        cost = view.stage_decisive_eliminations(decisive, {defender: "reduce"})
        view.finish_decisive_plan(decisive, cost, {})
        adjusted = StavkaCombat(view, attack_id, "DE", decisive=decisive)
        self.assertEqual(adjusted.choices()[:2], ("soviet_order", 2))
        adjusted.stage({defender: "eliminate"})
        adjusted.stage({attacker: "reduce"})
        adjusted.commit(advance_ids=[attacker])
        self.assertEqual(view.units[attacker]["hex_key"], target)
        self.assertNotIn(defender, view.units)
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertIn(defender, view.units)

    def test_order_270_expires_on_schedule_and_distinguishes_the_one_hex_result(self):
        view = self.view
        origin = self.key
        threat = next(iter(dict(view.movement_neighbors(origin, {}))))
        path, catalog = self.prepare_northern_supply((origin, threat))
        catalog["definitions"]["axis"] = {**catalog["definitions"]["same-type"], "nationality": "Germany"}
        path.write_text(json.dumps(catalog))
        view.hexes[threat]["owner_side"] = "axis"
        view.selected_hex_key = threat
        axis = view.place_counter({"type_id": "axis", "name": "Axis Threat", "image_path": str(self.image)})
        view.selected_hex_key = origin
        soviet = self.place()
        issue_order_270(view, confirmed=True, ruling="Recorded 1941 Soviet political order.")
        self.assertEqual(order_270_status(view), "Active")
        self.assertIsNotNone(active_order_270(politics_history(view), 4, cev=True))
        self.assertIsNone(active_order_270(politics_history(view), 5, cev=True))
        while view.movement_window()[2] != "movement_ground_and_air":
            view.turn_state = advance_turn_state(view.turn_state)
        view.set_ground_supply(soviet, "U3")
        self.assertEqual(view.counter_movement_allowance(view.units[soviet])[0], 3)
        with self.assertRaisesRegex(ValueError, "un-isolated"):
            record_stavka_withdrawal(view, threat, confirmed=True, ruling="Reviewed intended withdrawal.", manual_faces=[3])
        view.set_ground_supply(axis, "General")
        row = record_stavka_withdrawal(view, threat, confirmed=True, ruling="Reviewed intended withdrawal.", manual_faces=[3])
        self.assertIn("one hex", row["outcome"])
        distance = view.hex_distances((threat,), 5)
        trail = [origin]
        for _ in range(2):
            trail.append(next(site for site, _ in view.movement_neighbors(trail[-1], {})
                              if distance.get(site) == distance[trail[-1]] + 1))
        self.assertEqual(stavka_constraint(view, soviet)(trail[:2]), "")
        self.assertIn("one hex", stavka_constraint(view, soviet)(trail))
        with self.assertRaisesRegex(ValueError, "already has"):
            record_stavka_withdrawal(view, threat, confirmed=True, ruling="Duplicate at the same hex.", manual_faces=[3])
        view.units[soviet]["hex_key"] = trail[1]
        view.selected_hex_key = trail[1]
        second = record_stavka_withdrawal(view, threat, confirmed=True, ruling="Reviewed the second hex.", manual_faces=[8])
        self.assertEqual(second["origin"], list(trail[1]))
        self.assertIn("denied", stavka_constraint(view, soviet)(trail[1:]))
        view.turn_state["game_turn"] = 7
        self.assertEqual(order_270_status(view), "Expired")
        self.assertIsNone(stavka_constraint(view, soviet))

    def test_oranienbaum_barge_supply_caps_recipients_and_replays_recorded_spending(self):
        view = self.view
        path, catalog = self.prepare_northern_supply(LENINGRAD_CORE | {ORANIENBAUM, KRONSHTADT})
        catalog["definitions"]["pos-aa"] = {**catalog["definitions"]["same-type"],
                                            "unit_size": "Battalion", "unit_type": "Positional AA"}
        path.write_text(json.dumps(catalog))
        view.selected_hex_key = ORANIENBAUM
        units = [self.place() for _ in range(4)]
        aa = view.place_counter({"type_id": "pos-aa", "name": "Positional AA", "image_path": str(self.image)})
        supply = SovietNorthernSupply(view)
        with self.assertRaisesRegex(ValueError, "General Supply spending"):
            supply.supply_oranienbaum([aa], status="E1", confirmed=True, ruling="Ordinary Leningrad LOC cut")
        supply.supply_oranienbaum([*units[:3], aa], status="General", confirmed=True, ruling="Verified Leningrad LOC")
        self.assertEqual(view.ground_supply_status(view.units[aa]), "General")
        with self.assertRaisesRegex(ValueError, "16 SP"):
            supply.supply_oranienbaum([units[-1]], status="General", confirmed=True, ruling="Same barge allocation")
        self.assertTrue(view.undo_counter_action())
        city = min(LENINGRAD_CORE)
        view.selected_hex_key = city
        garrison = self.place()
        view.record_supply_logistics("soviet union", city, "receipt", gsp=4)
        view.record_supply_logistics("soviet union", city, "gsp_general", unit_id=garrison)
        supply.supply_oranienbaum(units, status="E1", confirmed=True, ruling="Ordinary Leningrad LOC cut")
        self.assertEqual(view.ground_supply_status(view.units[units[0]]), "E1")
        self.assertEqual(view.supply_stock("soviet union", city), (0, 0))
        save = self.root / "oranienbaum-supply.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.ground_supply_status(view.units[units[0]]), "E1")
        self.assertTrue(view.undo_counter_action())
        self.assertIsNone(view.ground_supply_status(view.units[units[0]]))
        self.assertTrue(view.redo_counter_action())

    def test_road_of_life_swamp_leg_requires_both_engineers_and_a_free_qm_allocation(self):
        view = self.view
        path, catalog = self.prepare_northern_supply(
            LENINGRAD_CORE | {NOVAYA_LADOGA, LADOGA_ENGINEER, VOLKHOV, KOBONO},
        )
        base = catalog["definitions"]["same-type"]
        catalog["definitions"].update({
            "qm": {**base, "unit_type": "Quarter Master", "designation": "Quarter Master Brigade LF 1",
                   "ground": {"front": {"printed_rating": "OP"}}},
            "engineer": {**base, "unit_type": "Construction Engineer", "unit_size": "Battalion"},
        })
        path.write_text(json.dumps(catalog))
        view.selected_hex_key = NOVAYA_LADOGA
        qm = view.place_counter({"type_id": "qm", "name": "LF1", "image_path": str(self.image)})
        supply = SovietNorthernSupply(view)
        options = {"sp": "20", "points": "4", "confirmed": True, "ruling": "Leningrad isolated. Reviewed QMSR cost."}
        with patch.object(view, "evaluate_hex_weather", return_value={"value": {"weather": "P", "frozen_tier": 0}}):
            with self.assertRaisesRegex(ValueError, "engineer at PG:2626"):
                supply.review_road_of_life(qm, KOBONO, **options)
            view.selected_hex_key = LADOGA_ENGINEER
            first = view.place_counter({"type_id": "engineer", "name": "Ladoga engineer", "image_path": str(self.image)})
            with self.assertRaisesRegex(ValueError, "another at Volkhov"):
                supply.review_road_of_life(qm, KOBONO, **options)
            view.selected_hex_key = VOLKHOV
            second = view.place_counter({"type_id": "engineer", "name": "Volkhov engineer", "image_path": str(self.image)})
            with self.assertRaisesRegex(ValueError, "16 QMSR"):
                supply.review_road_of_life(qm, KOBONO, **{**options, "points": "17"})
            outcome = supply.review_road_of_life(qm, KOBONO, **options)
            self.assertEqual(outcome["engineers"], [first, second])
            with self.assertRaisesRegex(ValueError, "already has"):
                supply.review_road_of_life(qm, KOBONO, **options)
        for branch in ROAD_OF_LIFE_PATHS:
            for a, b in pairwise(branch):
                self.assertIn(b, dict(view.movement_neighbors(a, {})))
        save = self.root / "road-of-life.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.action_history["entries"][-1]["payload"]["engineers"], [first, second])
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(view.redo_counter_action())

    def test_onega_railheads_and_january_release_feed_the_actual_loc_graph(self):
        view = self.view
        source, target = ONEGA_ROUTE[0], ONEGA_ROUTE[-1]
        path, catalog = self.prepare_northern_supply(ONEGA_ROUTE)
        path.write_text(json.dumps(catalog))
        for site in ONEGA_ROUTE[1:-1]:
            view.map_definitions[site].update(review_status="Suggested", transport_review_status="In progress")
        view.transport_segments[1] = {"type": ONEGA_RAIL, "source_key": source, "target_key": ONEGA_ROUTE[1]}
        view.selected_hex_key = target
        uid = self.place()
        dates_and_heads = [
            ((1941, 7, "II"), (source, target)),
            ((1941, 8, "I"), (ONEGA_ROUTE[1], ONEGA_ROUTE[-2])),
            ((1941, 10, "I"), (ONEGA_ROUTE[2], ONEGA_ROUTE[-3])),
            ((1941, 12, "I"), (ONEGA_ROUTE[3], ONEGA_ROUTE[-4])),
            ((1942, 1, "I"), ()),
        ]
        for (year, month, half), heads in dates_and_heads:
            turn = default_turn_state(year=year, month=month, half=half)
            view.turn_state = turn
            self.assertEqual(onega_project(turn)["railheads"], heads)
            self.assertNotIn((ONEGA_ROUTE[1], ONEGA_RAIL), RailNetwork(view).links.get(source, ()))
        view.turn_state = default_turn_state(year=1942, month=1, half="II")
        rail = RailNetwork(view)
        for start, end in pairwise(ONEGA_ROUTE):
            self.assertTrue(rail.reviewed(start, end))
            self.assertIn((end, ONEGA_RAIL), rail.links[start])
            self.assertFalse(rail.use(start, end, ONEGA_RAIL).movement)
        with (patch("maps.map_view.national_supply_status", return_value=("eligible", "Reviewed source")),
              patch.object(view, "get_hex_ezoi_level", return_value="None"),
              patch.object(view, "hex_zoi_contest", return_value=("None", False)),
              patch.object(view, "evaluate_hex_weather", return_value={"value": {"weather": "G", "temperature": "C"}})):
            trace = view.trace_counter_supply(uid, source, national_source=True)
        self.assertTrue(trace.found, trace.report)

    def test_national_operations_record_phase_dice_and_permanent_war_aims(self):
        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"].update(nationality="Germany", unit_type="Armour")
        path.write_text(json.dumps(catalog))
        unit = self.place()
        view.turn_state = default_turn_state(year=1942, month=1, half="I")
        view.turn_state = advance_turn_state(view.turn_state)
        for key in LENINGRAD_CORE:
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": "axis"}
        disputed = next(iter(LENINGRAD_CORE))
        view.hexes[disputed]["owner_side"] = "allied"
        with self.assertRaisesRegex(ValueError, "all have Axis control"):
            record_national_operation(view, "leningrad", evidence="Reviewed printed city", confirmed=True)
        view.hexes[disputed]["owner_side"] = "axis"
        record_national_operation(view, "leningrad", evidence="Reviewed printed city", confirmed=True)
        self.assertIsNotNone(leningrad_war_aims(view))
        self.assertTrue(view.undo_counter_action())
        self.assertIsNone(leningrad_war_aims(view))
        self.assertTrue(view.redo_counter_action())
        self.prepare_movement_phase()
        view.selected_hex_key = self.key
        dialog = NationalOperationsDialog(view)
        dialog.rule.setCurrentIndex(dialog.rule.findData("army_fuel"))
        self.assertFalse(dialog.form.isRowVisible(dialog.frozen))
        self.assertTrue(dialog.form.isRowVisible(dialog.breakthrough))
        dialog.close()
        review = record_national_operation(view, "withdrawal", evidence="Front and earlier freeze confirmed",
                                           confirmed=True, prior_freezing=True, manual_faces=[0])
        self.assertEqual(review["roll"]["value"], 10)
        self.assertIn("create a counterattack force", review["outcome"])
        with self.assertRaisesRegex(ValueError, "already covers"):
            record_national_operation(view, "withdrawal", evidence="Attempt to reroll", confirmed=True, prior_freezing=True)
        fuel = record_national_operation(view, "army_fuel", evidence="No breakthrough", confirmed=True, army_group="Mitte")
        self.assertIsNone(fuel["roll"])
        view.select_unit(unit)
        self.assertIn("Movement prohibited", view.move_unavailable_reason())
        self.assertTrue(view.undo_counter_action())
        self.assertNotIn("Movement prohibited", view.move_unavailable_reason())
        with self.assertRaisesRegex(ValueError, "within five hexes"):
            record_national_operation(view, "army_fuel", evidence="Wrong breakthrough location",
                                      confirmed=True, army_group="Mitte", breakthrough=True,
                                      breakthrough_site=disputed, manual_faces=[7])
        breakthrough_site = next(view.movement_neighbors(self.key, {}))[0]
        view.hexes[breakthrough_site] = {**view.movement_hex_record(breakthrough_site), "owner_side": "allied"}
        release = record_national_operation(view, "army_fuel", evidence="Reviewed breakthrough and withdrawal",
                                             confirmed=True, army_group="Mitte", breakthrough=True,
                                             breakthrough_site=breakthrough_site, manual_faces=[7])
        self.assertIn("counterattack only", release["outcome"])
        self.assertEqual(withdrawal_outcome(1943, 5, 4), "Tactical adjustment of up to two hexes in any direction")
        self.assertEqual(withdrawal_outcome(1943, 6, 4), "Voluntary withdrawal prohibited")
        self.assertEqual([dkm_operation_interval(*date) for date in [(1942, 6, "II"), (1942, 7, "I"), (1943, 1, "I")]],
                         [6, 8, 10])

    def test_air_defense_finds_ready_interceptors_and_records_aa_table_result(self):
        view = self.view
        base, target, far = [view.canonical_hex_key(("Map 5", "HP-A", 10, row)) for row in (40, 43, 47)]
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        ground = catalog["definitions"]["same-type"]
        ground.update(nationality="Soviet Union", unit_type="Light Antiaircraft", unit_size="Battalion")
        ground["ground"]["front"]["antiaircraft"] = "5"
        fighter = {**ground, "counter_category": "Air unit", "unit_type": "Fighter", "unit_size": "Wing",
                   "aircraft": {"front": {"aircraft_type_code": "F", "range": "6", "capacity_code": "N/A"}}}
        catalog["definitions"]["fighter"] = fighter
        path.write_text(json.dumps(catalog))
        self.assertEqual(day_interception_range(fighter, "front"), 3)
        self.assertEqual(day_interception_range({**fighter, "nationality": "Germany"}, "front"), 6)
        for key in (base, target, far):
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": "allied"}
        view.selected_hex_key = target
        self.place()

        def fighter_at(key, name):
            view.selected_hex_key = key
            location = {"id": on_map_location_id("airbase", key), "kind": "airbase", "name": name,
                        "reference": name, "hex_key": list(key), "source": {
                            "file": "Test fixture", "edition": "1", "printed_page": 1, "pdf_page": 1}}
            return view.place_counter({"type_id": "fighter", "name": name, "image_path": str(self.image),
                                       "category": "Air unit", "active_face": "front"},
                                      opening_entry_id=name, setup_location=location)

        near_fighter = fighter_at(base, "Ready fighter")
        fighter_at(base, "Held fighter")
        far_fighter = fighter_at(far, "Distant fighter")
        while current_substep(view.turn_state)["substep_id"] != "initial_air_and_naval_coop":
            view.turn_state = advance_turn_state(view.turn_state)
        for key, uid in ((base, near_fighter), (far, far_fighter)):
            AirReadiness(view, key).record("allied", [uid], 1, 0, ruling="Confirmed ready fighter.")
        self.prepare_movement_phase()
        defense = AirDefense(view, target)
        self.assertEqual(defense.interceptors("allied"), [("Ready fighter", base, 3, 3)])
        self.assertEqual(defense.interceptors("axis"), [])
        self.assertEqual(defense.reviewed_light_aa("allied"), 5)
        result = defense.roll("allied", 5, 2, "Confirmed target AA and applicable DRM.", manual_faces=[8])
        self.assertEqual(result, {"column": 5, "adjusted": 10, "result": "R"})
        self.assertEqual(antiaircraft_result(1, 10, 0)["result"], "R*")
        self.assertEqual(antiaircraft_result(20, 10, 5)["result"], "2")
        self.assertEqual(air_to_air_result(-7, 10, 0)["result"], "R*")
        self.assertEqual(air_to_air_result(3, 1, -2)["result"], "R*")
        self.assertEqual(air_to_air_result(4, 10, 2)["result"], "2R")
        self.assertEqual(defense.roll("allied", 6, 0, "Confirmed effective combat strengths and DRM.",
                                      manual_faces=[7], air_to_air=True)["result"], "2")
        self.assertTrue(view.undo_counter_action())
        saved = self.root / "air-defense.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        with patch.object(view.dice_service, "roll", side_effect=AssertionError("History must not reroll")):
            self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.action_history["entries"][-2]["payload"]["result"], "R")
        self.assertEqual(view.action_history["entries"][-1]["payload"]["result"], "2")

    def make_sea_ice_battle(self, *, defender_on_ice=False):
        view = self.view
        origin = view.canonical_hex_key(("Map 5", "HP-A", 10, 44))
        ice = next(iter(dict(view.movement_neighbors(origin, {}))))
        coast = next(key for key, _ in view.movement_neighbors(ice, {}) if key != origin)
        target = ice if defender_on_ice else coast
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        attacker = catalog["definitions"]["same-type"]
        attacker.update(nationality="Germany", unit_size="Brigade", back_appearance="Printed image",
                        faces={"front": {"status": "Full strength"}, "back": {"status": "Reduced"}})
        for face in attacker["ground"].values():
            face.update(format="Combined combat strength / movement", combat_strength="4", movement="9")
        catalog["definitions"]["defender"] = {**attacker, "nationality": "Soviet Union", "unit_size": "Division"}
        path.write_text(json.dumps(catalog))
        for site in (origin, ice, coast):
            view.hexes[site] = {**view.movement_hex_record(site), "owner_side": "allied" if site == target else "axis"}
            view.map_definitions[site] = {"surface": "Water" if site == ice else "Land",
                                          "terrain": ["Lake/Sea" if site == ice else "Clear"],
                                          "weather_zone": "CC", "review_status": "Verified"}
        self.review_attack_fixture(target, origin if defender_on_ice else ice)
        view.map_definitions[target]["settlement"] = {"type": "None"}
        self.prepare_movement_phase()
        view.selected_hex_key = target
        defender = view.place_counter({"type_id": "defender", "name": "Defender", "image_path": str(self.image)})
        view.selected_hex_key = origin
        attacking = self.place()
        record_sea_ice(view, ice, "full", "Reviewed solid anchor ice.")
        return origin, ice, target, attacking, defender

    def test_staged_sea_ice_assault_requires_coastal_attack_and_advance(self):
        view = self.view
        origin, ice, target, attacker, defender = self.make_sea_ice_battle()
        with patch.object(view, "get_hex_ezoi_level", return_value="None"):
            self.assertTrue(view.begin_counter_move())
            self.assertTrue(view.move_counter_to(ice))
            self.assertTrue(view.finish_counter_move())
        self.assertEqual(view.units[attacker]["hex_key"], ice)
        self.assertEqual(view.units[attacker]["ground_movement"]["spent"], "4")
        view.advance_turn_phase()
        with self.assertRaisesRegex(ValueError, "coastal attack"):
            view.advance_turn_phase()
        view.select_unit(attacker)
        self.assertIn(target, view.ground_attack_targets())
        view.declare_selected_ground_attack(target)
        view.advance_turn_phase()
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        attack_id = pending_ground_attacks(view.turn_state)[0]["attack_id"]
        plan = view.plan_combat_retreat(attack_id)
        with (patch.object(view, "get_hex_ezoi_level", return_value="None"),
              patch.object(view, "movement_edge_cost", return_value=(1, False, ""))):
            plan.choose(defender, next(choice for choice in plan.choices(defender) if choice.destination not in (None, ice)))
            with self.assertRaisesRegex(ValueError, "must advance ashore"):
                view.apply_combat_retreat(plan)
            view.apply_combat_retreat(plan, advance_ids=[attacker])
        self.assertEqual(view.units[attacker]["hex_key"], target)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[attacker]["hex_key"], ice)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[attacker]["hex_key"], target)

    def test_full_ice_combat_doubles_losses_and_keeps_them_in_history(self):
        view = self.view
        _, ice, _, attacker, defender = self.make_sea_ice_battle(defender_on_ice=True)
        while current_substep(view.turn_state)["substep_id"] != "combat_declare_all_attacks":
            view.turn_state = advance_turn_state(view.turn_state)
        view.select_unit(attacker)
        view.declare_selected_ground_attack(ice)
        attack = pending_ground_attacks(view.turn_state)[0]
        with patch.object(view, "ground_supply_status", return_value="Offensive"):
            factors = view.ground_combat_factors(attack, edges=view.ground_attacker_edges(attack))
        self.assertEqual(factors.attack, 4)
        self.assertIn(("Sea Ice", -2), factors.modifiers)
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        projected = {uid: unit for uid, unit in view.units.items() if unit["hex_key"] != ice}
        with (patch.object(view, "ground_supply_status", return_value="Offensive"),
              patch.object(view, "get_hex_ezoi_level", return_value="None")):
            self.assertEqual(view.combat_advance_options(attack["attack_id"], units=projected)[1][attacker], "")
        with patch.object(view, "ground_supply_status", return_value="U3"):
            self.assertIn("affordable exit", view.combat_advance_options(attack["attack_id"], units=projected)[1][attacker])
        with self.assertRaisesRegex(ValueError, "fall short"):
            view.apply_combat_attacker_losses(attack["attack_id"], "AQ", 0, {attacker: "reduce"})
        view.apply_combat_attacker_losses(attack["attack_id"], "AQ", 0, {attacker: "eliminate"})
        self.assertNotIn(attacker, view.units)
        self.assertEqual(view.action_history["entries"][-1]["payload"]["ice_loss_ids"], [attacker])
        save = self.root / "ice-combat.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertIn(attacker, view.units)
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn(attacker, view.units)
        self.assertTrue(view.undo_counter_action())
        with self.assertRaisesRegex(ValueError, "fall short"):
            view.plan_combat_retreat(attack["attack_id"], result="HQ", hold=True, selections={attacker: "eliminate"},
                                     defender_selections={defender: "reduce"})
        plan = view.plan_combat_retreat(attack["attack_id"], result="HQ", hold=True, selections={attacker: "eliminate"},
                                       defender_selections={defender: "eliminate"})
        view.apply_combat_retreat(plan)
        self.assertNotIn(defender, view.units)
        self.assertEqual(view.action_history["entries"][-1]["payload"]["defender_ice_losses"]["losses"], {defender: "4"})

    def test_ice_evacuation_survival_and_thaw_remove_counters_without_combat_credit(self):
        view = self.view
        origin, ice, target, attacker, _ = self.make_sea_ice_battle()
        from game.sea_ice import ice_exit_recovery
        with patch.object(view, "get_hex_ezoi_level", return_value="None"):
            self.assertTrue(view.begin_counter_move())
            self.assertTrue(view.move_counter_to(ice))
            self.assertTrue(view.finish_counter_move())
        view.turn_state = advance_turn_state(view.turn_state)
        view.declare_selected_ground_attack(target)
        while current_substep(view.turn_state)["substep_id"] != "combat_resolution":
            view.turn_state = advance_turn_state(view.turn_state)
        attack = pending_ground_attacks(view.turn_state)[0]
        view.complete_manual_ground_combat(attack["attack_id"], "Coastal defenders held.")
        while current_substep(view.turn_state)["substep_id"] != "pursuit_movement":
            view.turn_state = advance_turn_state(view.turn_state)
        with (patch.object(view, "ground_supply_status", return_value="Offensive"),
              patch.object(view, "get_hex_ezoi_level", return_value="None")):
            with self.assertRaisesRegex(ValueError, "legal exit is available"):
                view.advance_turn_phase()
            self.assertTrue(view.begin_counter_move())
            self.assertTrue(view.move_counter_to(origin))
            self.assertTrue(view.finish_counter_move())
            self.assertTrue(ice_exit_recovery(view, attacker))
        self.assertTrue(view.undo_counter_action())
        roll = view.dice_service.roll
        with (patch.object(view, "calculate_movement_routes", return_value={}),
              patch.object(view, "ground_supply_status", return_value="Offensive"),
              patch.object(view.dice_service, "roll", side_effect=lambda kind, **kwargs: roll(kind, **kwargs, manual_faces=[7]))):
            view.advance_turn_phase()
        self.assertEqual(view.action_history["entries"][-2]["kind"], "sea_ice_survival")
        self.assertIn(attacker, view.units)
        record_sea_ice(view, ice, "open", "Reviewed thaw.")
        self.assertNotIn(attacker, view.units)
        self.assertEqual(sea_ice_conditions(view)[ice], "open")
        self.assertEqual(view.action_history["entries"][-1]["kind"], "sea_ice_thaw")
        self.assertTrue(view.undo_counter_action())
        self.assertIn(attacker, view.units)
        self.assertEqual(sea_ice_conditions(view)[ice], "full")
        self.assertTrue(view.redo_counter_action())
        self.assertNotIn(attacker, view.units)
        save = self.root / "sea-ice-thaw.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())  # Thaw
        self.assertTrue(view.undo_counter_action())  # Pursuit phase advance
        self.assertTrue(view.undo_counter_action())  # Original survival roll
        with (patch.object(view, "calculate_movement_routes", return_value={}),
              patch.object(view, "ground_supply_status", return_value="Offensive"),
              patch.object(view.dice_service, "roll", side_effect=lambda kind, **kwargs: roll(kind, **kwargs, manual_faces=[6]))):
            view.advance_turn_phase()
        self.assertNotIn(attacker, view.units)
        self.assertFalse(view.action_history["entries"][-2]["payload"]["checks"][0]["survived"])

    def test_sea_ice_crossing_preserves_exact_legs_and_stays_on_land(self):
        view = self.view
        origin = view.canonical_hex_key(("Map 5", "HP-A", 10, 40))

        def adjacent(key):
            return set(dict(view.movement_neighbors(key, {})))

        first = sorted(adjacent(origin))[0]
        second, shore = next((water, coast) for coast in sorted(adjacent(origin) - {first})
                             for water in sorted(adjacent(first) & adjacent(coast) - adjacent(origin) - {origin}))
        goal = sorted(adjacent(second) - adjacent(origin) - adjacent(first) - adjacent(shore) - {origin, first})[0]
        open_edge = sorted(adjacent(first) - {origin, second, goal, shore})[0]
        shore_edge = dict(view.movement_neighbors(origin, {}))[shore]
        view.map_definitions = {
            origin: {"surface": "Land", "terrain": ["Clear"], "weather_zone": "CC", "review_status": "Verified",
                     "hexsides": {str(shore_edge): {"high_mountain": "Present"}}},
            goal: {"surface": "Land", "terrain": ["Clear"], "weather_zone": "SA", "review_status": "Verified"},
            shore: {"surface": "Land", "terrain": ["Mountain"], "weather_zone": "SA", "review_status": "Verified"},
        }
        for key in (first, second, open_edge):
            view.map_definitions[key] = {"surface": "Water", "terrain": ["Lake/Sea"], "weather_zone": "SA",
                                         "review_status": "Verified"}
        self.prepare_movement_phase()
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        catalog["definitions"]["same-type"]["ground"]["front"]["movement"] = "9"
        catalog["definitions"]["same-type"].update(nationality="Germany", unit_size="Regiment")
        path.write_text(json.dumps(catalog))
        for key in adjacent(first):
            view.map_definitions.setdefault(key, {})["starting_nation"] = "Soviet Union"
        self.assertEqual(view.starting_nationality(first), "Soviet Union")
        self.assertNotIn("starting_nation", view.map_definitions[first])
        view.selected_hex_key = origin
        uid = self.place()
        self.assertEqual(view.assess_hex_occupation(first, moving_unit=view.units[uid]), (None, None))
        self.assertNotIn(goal, view.calculate_movement_routes(view.units[uid]))
        for key in (first, second):
            record_sea_ice(view, key, "full", "Reviewed shore ice and adjacent water.")
        route = view.calculate_movement_routes(view.units[uid])[goal]
        self.assertEqual(route["path"], [origin, first, second, goal])
        self.assertEqual([row["spent"] for row in route["steps"]], ["4", "3", "2"])
        record_sea_ice(view, open_edge, "open", "Open water beside the first ice hex.")
        self.assertNotIn(goal, view.calculate_movement_routes(view.units[uid]))
        self.assertTrue(view.undo_counter_action())
        view.map_definitions[origin]["surface"] = "Mixed land/water"
        record_sea_ice(view, origin, "coastal", "The coast hex itself contains ice.")
        self.assertNotIn(goal, view.calculate_movement_routes(view.units[uid]))
        self.assertTrue(view.undo_counter_action())
        view.map_definitions[origin]["surface"] = "Land"
        good_weather = view.turn_state["weather_state"]
        view.turn_state["weather_state"] = advance_weather_state(good_weather, 6, faces=[5, 0])
        self.assertNotIn(goal, view.calculate_movement_routes(view.units[uid]))
        view.turn_state["weather_state"] = good_weather
        self.assertTrue(view.begin_counter_move())
        self.assertFalse(view.move_counter_to(first))
        self.assertTrue(view.move_counter_to(goal))
        self.assertTrue(view.finish_counter_move())
        self.assertEqual([view.hexes[site]["owner_side"] for site in (first, second)], ["axis", "axis"])
        saved = self.root / "sea-ice-crossing.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertEqual(sea_ice_conditions(view), {first: "full", second: "full"})
        self.assertEqual(view.movement_points_spent(view.units[uid]), 9)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.units[uid]["hex_key"], origin)
        self.assertNotIn("owner_side", view.hexes[first])
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.units[uid]["hex_key"], goal)
        self.assertEqual(view.hexes[first]["owner_side"], "axis")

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

    def test_guided_opening_control_preserves_manual_owners_and_survives_reload(self):
        grajewo = ("Map 8", "FB-PF", 7, 51)
        german_poland = ("Map 8", "FB-OF", 26, 46)
        manual_owner = ("Map 8", "FB-OF", 26, 45)
        contested = ("Map 8", "FB-OF", 26, 47)
        neutral = ("Map 8", "FB-OF", 26, 48)
        open_water = ("Map 8", "FB-OF", 26, 49)
        view = self.view
        view.selected_hex_key = None
        view.map_definitions = {
            grajewo: {"starting_nation": "Poland"},
            german_poland: {"starting_nation": "Poland"},
            manual_owner: {"starting_nation": "Poland"},
            contested: {"starting_nation": "Syria"},
            neutral: {"starting_nation": "Turkey"},
            open_water: {"surface": "Water", "terrain_review_status": "Verified"},
        }
        view.hexes = {manual_owner: {**view.movement_hex_record(manual_owner), "owner_side": "neutral"}}
        scenario = {"opening_control": {"territories": {"axis": ["Poland"], "neutral": ["Turkey"]},
                                        "hex_overrides": [{"hex": list(grajewo), "side": "allied"}]}}
        campaign = OpeningCampaign(scenario, view)
        campaign.start()
        self.assertEqual(campaign.state["opening_control_hexes"], 3)
        self.assertEqual({key: record["owner_side"] for key, record in view.hexes.items()},
                         {grajewo: "allied", german_poland: "axis", manual_owner: "neutral", neutral: "neutral"})

        saved = self.root / "opening-ownership.json"
        view.hexes[grajewo]["owner_side"] = "axis"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", self.load_maps):
            view.load_campaign_save(saved, self.root)
        campaign.start()
        self.assertEqual(view.hexes[grajewo]["owner_side"], "axis")
        self.assertEqual(view.map_definitions[grajewo]["starting_nation"], "Poland")

    def test_guided_opening_bratislava_terminals_stay_off_map(self):
        project = Path(__file__).resolve().parents[1]
        scenario = json.loads((project / "audits/opening_setup/june_ii_1941.json").read_text(encoding="utf-8"))
        rows = [row for row in scenario["placements"] if row["id"].startswith("minor-axis-slovak-bratislava-st-")]
        view = self.view
        view.counter_project_dir = project
        campaign = OpeningCampaign({"placements": rows, "sources": scenario["sources"]}, view)
        campaign.start()
        campaign.state["stage"] = 4
        placed, rolls, pending = campaign.run_stage()
        self.assertEqual(len(placed), 2)
        self.assertEqual((rolls, pending), ([], []))
        self.assertEqual(campaign.run_stage(), ([], [], []))

        saved = self.root / "bratislava.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", self.load_maps):
            view.load_campaign_save(saved, project)
        self.assertEqual(len(view.units), 2)
        for unit in view.units.values():
            self.assertIsNone(unit["hex_key"])
            self.assertEqual(unit["off_map_location"]["id"], "holding:bratislava")
        dialog = SupplyReviewDialog(view)
        self.addCleanup(dialog.close)
        self.assertIn("Bratislava (off map)", dialog.units.currentItem().text())
        self.assertFalse(dialog.status.isEnabled())
        self.assertEqual(view.trace_ground_supply_side("axis", self.key, national_source=True), {})
        view.turn_state = advance_turn_state(view.turn_state)
        logistics = LogisticsDialog(view)
        self.addCleanup(logistics.close)
        logistics.nation.setCurrentIndex(logistics.nation.findData("slovakia"))
        self.assertIn("1/3 LP per month", logistics.report.toPlainText())
        self.assertEqual(view.supply_logistics_targets("slovakia"), {})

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

    def test_ownership_review_requires_uncontested_full_zoi_and_excludes_cities(self):
        view = self.view
        target = self.key
        origin = next(key for key, _ in view.movement_neighbors(target, {}) if key in view.map_definitions)
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        axis = catalog["definitions"]["same-type"]
        axis.update(nationality="Germany", unit_size="Division")
        catalog["definitions"]["enemy"] = {**axis, "nationality": "Soviet Union", "unit_size": "Brigade"}
        path.write_text(json.dumps(catalog))
        self.prepare_movement_phase()
        self.review_attack_fixture(target, origin)
        view.hexes[target]["owner_side"] = "allied"
        view.selected_hex_key = origin
        axis_id = self.place()
        view.set_selected_ground_supply("General")
        review = TerritoryReview(view)
        self.assertEqual(review.zoi_claim(target), "axis")
        view.map_definitions[target]["settlement"] = {"type": "Small City"}
        with self.assertRaisesRegex(ValueError, "city or airbase"):
            review.zoi_claim(target)
        del view.map_definitions[target]["settlement"]
        view.selected_hex_key = target
        view.place_counter({"type_id": "enemy", "name": "Soviet brigade", "image_path": str(self.image)})
        with self.assertRaisesRegex(ValueError, "opposing ground counter"):
            review.zoi_claim(target)
        self.assertTrue(view.undo_counter_action())
        other = next(key for key, _ in view.movement_neighbors(target, {}) if key != origin)
        self.review_attack_fixture(target, other)
        view.selected_hex_key = other
        view.place_counter({"type_id": "enemy", "name": "Projecting brigade", "image_path": str(self.image)})
        view.set_selected_ground_supply("General")
        with self.assertRaisesRegex(ValueError, "projects Reduced ZOI"):
            review.zoi_claim(target)
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(view.undo_counter_action())
        view.selected_hex_key = target
        dialog = TerritoryDialog(view)
        self.addCleanup(dialog.close)
        dialog.zoi.setChecked(True)
        dialog.ruling.setText(f"Reviewed projection of counter {axis_id} and airbase absence.")
        dialog.apply()
        self.assertEqual(view.hexes[target]["owner_side"], "axis")
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.hexes[target]["owner_side"], "allied")
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.hexes[target]["owner_side"], "axis")

    def test_ownership_review_requires_a_loc_and_two_turns_before_surrender_transfer(self):
        view = self.view
        home = self.key
        second, outside, endpoint = (key for key, _ in list(view.movement_neighbors(home, {}))[:3])
        for key in (home, second, outside, endpoint):
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": "allied"}
            view.map_definitions.setdefault(key, {}).update(surface="Land", terrain_review_status="Verified")
        view.hexes[endpoint]["owner_side"] = "axis"
        for key in (home, second):
            view.map_definitions[key]["starting_nation"] = "Soviet Union"
        view.map_definitions[second].update(surface="Water", terrain_review_status="Suggested")
        view.map_definitions[endpoint]["starting_nation"] = "Germany"
        review = TerritoryReview(view)
        with self.assertRaisesRegex(ValueError, "opposing owned hex"):
            review.apply_isolation(home, owner_can_trace=False, claimant_endpoint="", ruling="Neither side can trace.")
        self.assertEqual(view.hexes[home]["owner_side"], "allied")
        with self.assertRaisesRegex(ValueError, "already owned by the claimant"):
            review.apply_isolation(home, owner_can_trace=False, claimant_endpoint=view.mapped_hex_reference(outside),
                                   ruling="Endpoint still belongs to the owner.")
        self.assertEqual(review.apply_isolation(home, owner_can_trace=False, claimant_endpoint=view.mapped_hex_reference(endpoint),
                                                ruling="Confirmed claimant endpoint and no Allied LOC."), 1)
        self.assertTrue(view.undo_counter_action())
        view.hexes.pop(second)
        with self.assertRaisesRegex(ValueError, "Two Game Turns"):
            review.apply_surrender("Soviet Union", "germany", "Exile", (1, 0), ruling="Reviewed all boundaries and last unit.")
        self.assertNotIn(second, view.hexes)
        view.turn_state["game_turn"] = 3
        self.assertEqual(review.apply_surrender("Soviet Union", "germany", "Exile", (1, 0),
                                                ruling="Reviewed all boundaries and last unit."), 2)
        self.assertEqual([view.hexes[key]["owner_side"] for key in (home, second, outside)], ["axis", "axis", "allied"])
        self.assertEqual(view.map_definitions[second]["starting_nation"], "Soviet Union")
        self.assertEqual(view.map_definitions[second]["surface"], "Water")
        self.assertTrue(view.undo_counter_action())
        self.assertNotIn("owner_side", view.hexes[second])
        save = self.root / "ownership-review.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual([view.hexes[key]["owner_side"] for key in (home, second, outside)], ["axis", "axis", "allied"])

    def test_enclosed_water_surrender_and_manual_nationality_take_precedence(self):
        view = self.view
        lake = view.canonical_hex_key(("Map 5", "HP-A", 10, 44))
        ring = [key for key, _ in view.movement_neighbors(lake, {})]
        self.assertEqual(len(ring), 6)
        view.map_definitions[lake] = {"surface": "Water", "terrain": ["Lakes"], "terrain_review_status": "Verified"}
        for key in ring:
            view.map_definitions[key] = {"starting_nation": "Soviet Union"}
        self.assertEqual(view.starting_nationality(lake), "Soviet Union")
        view.map_definitions[lake]["starting_nation"] = "Finland"
        self.assertEqual(view.starting_nationality(lake), "Finland")
        del view.map_definitions[lake]["starting_nation"]
        view.map_definitions[ring[0]]["starting_nation"] = "Finland"
        self.assertIsNone(view.starting_nationality(lake))
        view.map_definitions[ring[0]]["starting_nation"] = "Soviet Union"
        view.turn_state["game_turn"] = 3
        self.assertEqual(TerritoryReview(view).apply_surrender("Soviet Union", "germany", "Surrender", (1, 0),
                                                                ruling="Synthetic surrender."), 7)
        self.assertEqual(view.hexes[lake]["owner_side"], "axis")
        self.assertNotIn("starting_nation", view.map_definitions[lake])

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

    def test_finnish_swedish_supply_requires_confirmation_and_the_tornio_handoff(self):
        view = self.view
        catalog = self.write_definition()
        data = json.loads(catalog.read_text())
        data["definitions"]["same-type"]["nationality"] = "Finland"
        catalog.write_text(json.dumps(data))
        for key, nation, side in ((HAPARANDA, "Sweden", "neutral"), (TORNIO, "Finland", "axis")):
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": side}
            view.map_definitions[key] = {"starting_nation": nation, "surface": "Land", "review_status": "Verified",
                                         "weather_zone": "CC", "terrain": ["Clear"]}
        view.transport_segments = {"transfer": {
            "source_key": HAPARANDA, "target_key": TORNIO, "type": TORNIO_RAIL_TYPE,
        }}
        view.selected_hex_key = TORNIO
        uid = self.place()
        view.turn_state = advance_turn_state(view.turn_state)
        self.assertTrue(view.trace_counter_supply(uid, HAPARANDA, national_source=True).blocked)
        # Exercise the confirmed transfer with the Swedish leg already at the border.
        sources = {HAPARANDA: "Swedish test source"}
        with (patch("maps.map_view.SWEDISH_SOURCES", sources),
              patch("game.supply_review.SWEDISH_SOURCES", sources),
              patch("maps.map_view.national_supply_status", return_value=("eligible", "Reviewed Swedish source.")),
              patch.object(view, "hex_zoi_contest", return_value=("None", False)),
              patch.object(view, "evaluate_hex_weather", return_value={"value": {"temperature": "W"}})):
            dialog = SupplyReviewDialog(view)
            self.addCleanup(dialog.close)
            dialog.source.setCurrentIndex(dialog.source.findData(HAPARANDA))
            self.assertFalse(dialog.trace.isEnabled())
            self.assertTrue(view.trace_counter_supply(uid, HAPARANDA, national_source=True, swedish_access=True).blocked)
            dialog.finland_attack.click()
            self.assertTrue(view.soviet_attack_on_finland_recorded())
            dialog.swedish_access.setChecked(True)
            self.assertTrue(dialog.trace.isEnabled())
            self.assertFalse(dialog.trace_side.isEnabled())
            dialog.trace.click()
            self.assertTrue(dialog.finding.found)
            self.assertIn("Tornio", dialog.finding.report)
            self.assertIsNone(view.ground_supply_status(view.units[uid]))
            dialog.status.setCurrentIndex(dialog.status.findData("Offensive"))
            self.assertFalse(dialog.record.isEnabled())
            dialog.status.setCurrentIndex(dialog.status.findData("General"))
            dialog.route_confirmed.setChecked(True)
            dialog.record.click()
            self.assertEqual(view.ground_supply_status(view.units[uid]), "General")

            view.transport_segments.clear()
            trace = view.trace_counter_supply(uid, HAPARANDA, national_source=True, swedish_access=True)
            self.assertFalse(trace.found)
            self.assertIn("no verified rail LOC reached Tornio", trace.report)
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(view.undo_counter_action())
        self.assertFalse(view.soviet_attack_on_finland_recorded())
        self.assertTrue(view.redo_counter_action())
        self.assertTrue(view.soviet_attack_on_finland_recorded())
        saved = self.root / "finland-attack.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertTrue(view.soviet_attack_on_finland_recorded())
        event = next(row for row in view.action_history["entries"] if row["kind"] == "soviet_attack_on_finland")
        self.assertEqual(event["payload"], {"year": 1941, "month": 6, "half": "II"})

    def test_italian_receipt_can_fill_the_listed_december_extra(self):
        view = self.view
        view.turn_state = advance_turn_state(default_turn_state(year=1942, month=12, half="I"))
        dialog = LogisticsDialog(view)
        self.addCleanup(dialog.close)
        dialog.nation.setCurrentIndex(dialog.nation.findData("italy"))
        dialog.italian_allowance.click()
        self.assertEqual(dialog.lp.text(), "1/3")
        view.turn_state = advance_turn_state(default_turn_state(year=1942, month=12, half="II"))
        dialog.refresh()
        dialog.italian_allowance.click()
        self.assertEqual(dialog.lp.text(), "2/3")
        view.turn_state = advance_turn_state(default_turn_state(year=1943, month=6, half="I"))
        dialog.refresh()
        self.assertTrue(dialog.italian_allowance.isHidden())
        self.assertIn("withdrawal instructions overlap", dialog.report.toPlainText())

    def test_german_swedish_transit_shares_monthly_lp_and_troop_capacity(self):
        view = self.view
        origin = self.key
        for key, nation, side in ((origin, "Norway", "axis"), (HAPARANDA, "Sweden", "neutral"),
                                  (TORNIO, "Finland", "axis")):
            view.hexes[key] = {**view.movement_hex_record(key), "owner_side": side}
            view.map_definitions[key] = {"starting_nation": nation, "surface": "Land"}
        view.transport_segments = {"tornio": {
            "source_key": HAPARANDA, "target_key": TORNIO, "type": TORNIO_RAIL_TYPE,
        }}
        view.turn_state = advance_turn_state(default_turn_state(year=1941, month=6, half="II"))
        with self.assertRaisesRegex(ValueError, "July I 1941"):
            record_german_transit(view, origin, 0, Fraction(1), route_confirmed=True)
        view.turn_state = advance_turn_state(default_turn_state(year=1941, month=7, half="I"))
        view.record_supply_logistics("germany", origin, "receipt", lp_thirds=2)
        with self.assertRaisesRegex(ValueError, "confirmed route"):
            record_german_transit(view, origin, 1, 0, route_confirmed=False)
        record_german_transit(view, origin, 1, 0, route_confirmed=True)
        self.assertEqual(view.supply_stock("germany", origin)[0], 1)
        self.assertEqual(view.supply_stock("germany", TORNIO)[0], 1)
        view.turn_state.update(half="II", game_turn=2)
        record_german_transit(view, origin, 0, 3, route_confirmed=True)
        self.assertEqual(german_transit_remaining(view), Fraction(1, 3))
        with self.assertRaisesRegex(ValueError, "monthly Swedish transit allowance"):
            record_german_transit(view, origin, 0, Fraction(1, 2), route_confirmed=True)
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.supply_stock("germany", TORNIO)[0], 0)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(view.supply_stock("germany", TORNIO)[0], 1)
        saved = self.root / "swedish-transit.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertEqual(view.supply_stock("germany", TORNIO)[0], 1)
        self.assertEqual(german_transit_remaining(view), Fraction(10, 3))
        dialog = SwedishTransitDialog(view)
        self.addCleanup(dialog.close)
        self.assertIn("of 5 SP-equivalent", dialog.balance.text())
        view.turn_state.update(year=1943, month=8, half="I")
        self.assertEqual(german_transit_remaining(view), 5)
        with self.assertRaisesRegex(ValueError, "July II 1943"):
            record_german_transit(view, origin, 0, 1, route_confirmed=True)

    def test_swedish_dominance_cutoff_is_a_saved_political_ruling(self):
        view = self.view
        view.turn_state = default_turn_state(year=1943, month=6, half="II")
        self.assertEqual(current_swedish_dominance(view), "axis")
        with self.assertRaisesRegex(ValueError, "July I 1943"):
            record_swedish_dominance(view, axis_invaded_ussr=True, soviet_surrender_by_deadline=False)
        view.turn_state.update(month=7, half="I")
        self.assertEqual(current_swedish_dominance(view), "review")
        record_swedish_dominance(view, axis_invaded_ussr=True, soviet_surrender_by_deadline=False)
        self.assertEqual(current_swedish_dominance(view), "ended")
        self.assertEqual(german_transit_remaining(view), 5)
        saved = self.root / "swedish-dominance.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertEqual(current_swedish_dominance(view), "ended")
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(current_swedish_dominance(view), "review")

    def test_swedish_one_turn_concession_books_exact_load_and_survives_reload(self):
        view = self.view
        view.turn_state = advance_turn_state(default_turn_state(year=1942, month=6, half="I"))
        dialog = SwedishRailConcessionDialog(view)
        self.addCleanup(dialog.close)
        capacity_note = "Reviewed available capacity for this scenario"
        route = "Confirmed formation and Swedish rail route"
        dialog.capacity.setText("9/2")
        dialog.capacity_evidence.setText(capacity_note)
        dialog.load.setText("3")
        dialog.route_evidence.setText(route)
        dialog.refresh()
        dialog.record.click()
        first, spent = current_swedish_concession(view)
        self.assertEqual((first["capacity"], spent), ("9/2", 3))
        self.assertTrue(dialog.capacity.isReadOnly())
        self.assertIn("1.5 SP remain", dialog.summary.text())
        record_swedish_concession(view, Fraction(9, 2), Fraction(1, 2),
                                  capacity_evidence=capacity_note, route_evidence=route)
        with self.assertRaisesRegex(ValueError, "insufficient capacity"):
            record_swedish_concession(view, Fraction(9, 2), 2,
                                      capacity_evidence=capacity_note, route_evidence=route)
        with self.assertRaisesRegex(ValueError, "original Swedish rail capacity"):
            record_swedish_concession(view, 5, 1, capacity_evidence=capacity_note, route_evidence=route)
        view.turn_state.update(half="II", game_turn=2)
        with self.assertRaisesRegex(ValueError, "another Game Turn"):
            record_swedish_concession(view, Fraction(9, 2), 1,
                                      capacity_evidence=capacity_note, route_evidence=route)
        self.assertEqual(german_transit_remaining(view), 5)

        saved = self.root / "swedish-rail-concession.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", self.load_maps):
            view.load_campaign_save(saved, self.root)
        self.assertEqual(current_swedish_concession(view)[1], Fraction(7, 2))
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(current_swedish_concession(view)[1], 3)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(current_swedish_concession(view)[1], Fraction(7, 2))

    def test_swedish_concession_needs_a_favorable_dominance_ruling_after_the_cutoff(self):
        view = self.view
        view.turn_state = advance_turn_state(default_turn_state(year=1943, month=7, half="I"))
        evidence = {"capacity_evidence": "Reviewed scenario capacity", "route_evidence": "Confirmed Swedish rail movement"}
        with self.assertRaisesRegex(ValueError, "confirmed Axis domination"):
            record_swedish_concession(view, 5, 1, **evidence)
        record_swedish_dominance(view, axis_invaded_ussr=True, soviet_surrender_by_deadline=False)
        with self.assertRaisesRegex(ValueError, "confirmed Axis domination"):
            record_swedish_concession(view, 5, 1, **evidence)
        self.assertTrue(view.undo_counter_action())
        record_swedish_dominance(view, axis_invaded_ussr=True, soviet_surrender_by_deadline=True)
        record_swedish_concession(view, 5, 1, **evidence)
        self.assertEqual(current_swedish_concession(view)[1], 1)

    def test_axis_rail_garrison_checks_boundary_settlement_and_half_sp(self):
        view = self.view
        key = self.key
        view.map_definitions[key].update(starting_nation="Poland", surface="Land", settlement={"type": "Town"})
        view.hexes[key]["owner_side"] = "axis"
        railway = SimpleNamespace(links={key: set()})
        catalog = self.write_definition()
        data = json.loads(catalog.read_text())
        data["definitions"]["same-type"].update(nationality="Germany", unit_size="Company")
        catalog.write_text(json.dumps(data))
        definitions = view.load_unit_definitions_lookup()

        def issue(side="axis"):
            return axis_rail_garrison_check(view, side, definitions, railway)(key)

        self.assertIn("Confirm this Polish rail hex", issue()[0])
        record_axis_rail_boundary(view, key, "east")
        self.assertEqual(issue()[1], True)
        self.assertEqual(issue("allied"), ("", False))
        uid = self.place()
        self.assertEqual(issue()[1], True)
        view.transport_segments = {"test rail": {
            "source_key": key, "target_key": next(iter(view.movement_neighbors(key, {})))[0],
            "type": "High Capacity Railway",
        }}
        with patch.object(view, "hex_zoi_contest", return_value=("None", False)):
            self.assertIn("garrison of at least ½ SP", view.trace_counter_supply(uid, key).report)
            self.place()
            self.assertTrue(view.trace_counter_supply(uid, key).found)
        self.assertEqual(issue(), ("", False))
        view.units.clear()
        record_axis_rail_boundary(view, key, "west")
        self.assertEqual(issue(), ("", False))

    def test_eastern_rail_town_garrison_gates_the_terminal_route(self):
        path, _ = self.setup_rail_corridor()
        view = self.view
        town = path[6]
        view.map_definitions[town].update(starting_nation="Soviet Union", settlement={"type": "Town"})
        blocked = view.verify_continental_terminal("germany", path[-1], path[1])
        self.assertFalse(blocked.operational)
        self.assertIn("garrison of at least ½ SP", blocked.report)
        view.selected_hex_key = town
        self.place()
        self.assertTrue(view.verify_continental_terminal("germany", path[-1], path[1]).operational)

    def test_finnish_terminal_city_on_low_rail_and_large_town_on_high_rail(self):
        route, _ = self.setup_rail_corridor()
        view = self.view
        site, source = route[-1], route[-2]
        catalog_path = self.root / "assets" / "counters" / "unit_definitions.json"
        catalog = json.loads(catalog_path.read_text())
        catalog["definitions"]["terminal"]["nationality"] = "Finland"
        catalog_path.write_text(json.dumps(catalog))
        view.map_definitions[site].update(starting_nation="Finland", settlement={"type": "Small City"})
        link = view.transport_segments[len(route) - 2]
        link["type"] = "Broad Gauge Low Cap RR"
        with patch("maps.map_view.national_supply_status", return_value=("eligible", "Reviewed source fixture")):
            city = view.verify_continental_terminal("finland", site, source)
            self.assertTrue(city.operational, city.report)
            self.assertIn("New Finnish site criterion verified", city.report)
            view.map_definitions[site]["settlement"]["type"] = "Large Town"
            town = view.verify_continental_terminal("finland", site, source)
            self.assertTrue(town.operational, town.report)
            self.assertIn("Existing OP terminals may remain", town.report)
            link["type"] = "Broad Gauge High Cap RR"
            high_town = view.verify_continental_terminal("finland", site, source)
            self.assertIn("New Finnish site criterion verified", high_town.report)

    def test_captured_soviet_rail_capacity_persists_and_soviets_recover(self):
        view = self.view
        route, _ = self.setup_rail_corridor(broad=True)
        yard = route[2]
        view.map_definitions[yard].update(starting_nation="Soviet Union", settlement={"type": "Major City"})
        while view.movement_window()[0] < 2 or view.turn_state["at_game_turn_start"]:
            view.turn_state = advance_turn_state(view.turn_state)
        view.selected_hex_key = yard
        view.select_unit(None)
        dialog = SovietYardCaptureDialog(view)
        dialog.evidence.setText("Axis capture after the yard remained isolated without a rail LOC for Game Turn 1.")
        dialog.record()
        self.assertIn("full Game Turn", dialog.status.text())
        dialog.confirmed.setChecked(True)
        dialog.record()
        self.assertEqual(dialog.result(), 1, dialog.status.text())
        rail = RailWork(view)
        ledger = CapacityLedger(RailNetwork(view).entries)
        self.assertEqual(rail.network_at(ledger, yard, "broad", "axis"), CAPTURED_SOVIET_RAIL)
        self.assertEqual(ledger.limit(2, CAPTURED_SOVIET_RAIL), Fraction(3, 2))
        self.assertEqual(ledger.limit(2, "ussr_on_map"), Fraction(127, 2))
        self.assertEqual(ledger.limit(6, "ussr_on_map"), Fraction(129, 2))  # September I 1941
        self.assertEqual(ledger.limit(8, "ussr_on_map"), 65)  # October I 1941
        with self.assertRaisesRegex(ValueError, "already transferred"):
            rail.record_soviet_yard_capture(isolated_turn=1, capture_turn=2, ruling="Duplicate")
        save = self.root / "soviet-rail-capacity.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(CapacityLedger(RailNetwork(view).entries).limit(2, CAPTURED_SOVIET_RAIL), 0)
        self.assertTrue(view.redo_counter_action())
        self.assertEqual(CapacityLedger(RailNetwork(view).entries).limit(2, CAPTURED_SOVIET_RAIL), Fraction(3, 2))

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

    def test_rail_trip_debits_proportional_operational_movement(self):
        view = self.view
        path, ids = self.setup_rail_corridor()
        mover = ids["mover"]
        view.selected_hex_key = path[0]
        view.select_unit(mover)
        view.movement_mode = "Operational"
        rail = RailWork(view)
        self.assertEqual(rail.counter()[-1], 6)
        with self.assertRaisesRegex(ValueError, "needs Tactical Movement"):
            rail.counter(work=True)
        rail.move(path[1], "standard", "Reviewed test railway.", confirm_start=True)
        self.assertEqual(view.counter_movement_allowance(view.units[mover]), (9, "Operational"))
        self.assertEqual(view.movement_points_spent(view.units[mover]), Fraction(3, 2))
        self.assertEqual(rail.counter()[-1], 5)
        self.assertTrue(view.undo_counter_action())
        self.assertEqual(view.movement_points_spent(view.units[mover]), 0)
        self.assertTrue(view.redo_counter_action())
        save = self.root / "mixed-rail.json"
        view.save_campaign(save)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(save, self.root)
        self.assertEqual(view.movement_points_spent(view.units[mover]), Fraction(3, 2))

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
        view.movement_mode = "Administrative"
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
        self.assertEqual(view.units[mover]["ground_movement"]["spent"], "4")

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
        view.movement_mode = "Administrative"
        available, _, _, reason = FieldWorks(view).builders(key)[first]
        self.assertEqual(available, 0)
        self.assertIn("Construction MPs require Tactical Movement", reason)
        view.movement_mode = "Tactical"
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

    def test_soviet_offensive_supply_limits_each_hq_to_one_adjacent_hex(self):
        view = self.view
        path = self.write_definition()
        catalog = json.loads(path.read_text())
        base = catalog["definitions"]["same-type"]
        base.update(nationality="Soviet Union", unit_size="Division")
        catalog["definitions"]["hq"] = {**base, "unit_type": "Gds Corps HQ"}
        path.write_text(json.dumps(catalog))
        center = self.key
        first, second = [key for key, _ in view.movement_neighbors(center, {})][:2]
        view.campaign_metadata["opening_setup"] = {"stage": "complete", "fortified_regions": {}}
        self.prepare_movement_phase()
        view.turn_state.update(game_turn=33, year=1942, month=10, half="II")

        def place_at(key, type_id="same-type"):
            view.selected_hex_key = key
            view.hexes.setdefault(key, view.movement_hex_record(key))
            return view.place_counter({"type_id": type_id, "name": type_id, "image_path": str(self.image)})

        hq = place_at(center, "hq")
        together = place_at(center)
        one = place_at(first)
        same = place_at(first)
        another = place_at(second)
        view.set_ground_supply(together, "Offensive")
        self.assertEqual(view.units[together]["ground_supply"]["soviet_hq"]["hq_id"], hq)
        with self.assertRaisesRegex(ValueError, "must stack"):
            view.set_ground_supply(one, "Offensive")
        view.turn_state.update(game_turn=34, month=11, half="I")
        view.set_ground_supply(one, "Offensive")
        view.set_ground_supply(same, "Offensive")
        self.assertEqual(view.units[same]["ground_supply"]["soviet_hq"]["site"], list(first))
        with self.assertRaisesRegex(ValueError, "single adjacent"):
            view.set_ground_supply(another, "Offensive")
        saved = self.root / "soviet-offensive-supply.json"
        view.save_campaign(saved)
        with patch.object(view, "load_campaign", side_effect=self.load_maps):
            view.load_campaign_save(saved, self.root)
        with self.assertRaisesRegex(ValueError, "single adjacent"):
            view.set_ground_supply(another, "Offensive")
        self.assertTrue(view.undo_counter_action())
        self.assertTrue(view.undo_counter_action())
        view.set_ground_supply(another, "Offensive")
        self.assertEqual(view.units[another]["ground_supply"]["soviet_hq"]["site"], list(second))
        view.turn_state.update(game_turn=44, year=1943, month=4, half="I")
        view.set_ground_supply(one, "Offensive")
        self.assertNotIn("soviet_hq", view.units[one]["ground_supply"])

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
