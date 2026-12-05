import sys
import json
from pathlib import Path
from datetime import datetime
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZIP_DEFLATED

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QAction, QActionGroup, QColor, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QFileDialog,
    QMessageBox,
    QDockWidget,
    QFrame,
    QInputDialog,
    QScrollArea,
)

from maps.terrain_editor import TerrainEditor
from maps.border_editor import BorderEditor
from maps.map_view import MapView
from maps.campaign_layout import barbarossa_boards
from counters.counter_browser import CounterBrowser
from counters.stack_inspector import StackInspector
from game.history_panel import HistoryPanel
from game.dice_dialog import DiceDialog
from game.player_setup_dialog import PlayerSetupDialog
from game.campaign_identity_dialog import CampaignIdentityDialog
from game.turn_panel import TurnPanel, OptionalRulesDialog
from game.opening_review_dialog import OpeningReviewDialog
from game.national_rules import record_axis_rail_boundary
from game.national_campaign_dialogs import NorwaySSFLossDialog, SovietYardCaptureDialog
from game.soviet_northern_supply_dialog import SovietNorthernSupplyDialog
from game.soviet_rail_dialog import SovietRailDialog
from game.soviet_politics_dialog import SovietPoliticalOrdersDialog
from game.soviet_recovery_dialog import SovietRecoveryDialog
from game.soviet_special_dialog import SovietSpecialDialog
from game.partisan_dialog import PartisanDialog
from game.stack_reveal_dialog import StackRevealDialog
from game.campaign_victory_dialog import CampaignVictoryDialog
from game.national_surrender_dialog import NationalSurrenderDialog
from game.strategic_strike_dialog import StrategicStrikeDialog
from game.engineering_dialog import EngineeringDialog, FormationDialog
from game.fortification_dialog import FortificationDialog
from game.port_capture_dialog import PortCaptureDialog
from game.engineer_support_dialog import EngineerSupportDialog, RiverEngineerHQDialog
from game.river_movement_dialog import RiverFerryDialog, RiverMovementDialog, RiverSupportDialog
from game.river_cargo_dialog import RiverCargoDialog
from game.amphibious_evacuation_dialog import AmphibiousEvacuationDialog
from game.river_battle_dialog import RiverBattleDialog
from game.river_operations_dialog import RiverOperationsDialog
from game.romanian_defection_dialog import RomanianDefectionDialog
from game.soviet_naval_maintenance_dialog import SovietNavalMaintenanceDialog
from game.naval_ice_dialog import NavalIceDialog
from game.submarine_patrol_dialog import SubmarinePatrolDialog
from game.air_asw_dialog import AirASWDialog
from game.arctic_sorties_dialog import ArcticSortiesDialog
from game.national_operations_dialog import NationalOperationsDialog
from game.swedish_transit_dialog import SwedishTransitDialog
from rules.opening_setup import opening_icon_links
from game.window_style import apply_campaign_style

project_dir = Path(__file__).resolve().parent
maps_dir = project_dir / "assets" / "maps"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Campaign Wargame")
        self.resize(1200, 800)

        self.map_view = MapView(self)
        self.setCentralWidget(self.map_view)
        self.map_view.setBackgroundBrush(QColor("#1e242a"))
        self.opening_draft_path = project_dir / "audits" / "opening_setup" / "june_ii_1941.json"
        self.opening_dialog = None
        self.map_view.opening_icon_activated.connect(
            lambda location_id: self.open_opening_review(by_location=True, location_id=location_id)
        )
        self.load_opening_map_icons()

        self.terrain_path = project_dir / "map_terrain.json"

        self.terrain_editor = TerrainEditor(self)

        self.terrain_dock = QDockWidget("Hex Information", self)
        self.terrain_dock.setWidget(self.terrain_editor)
        self.terrain_dock.setMinimumWidth(200)

        self.addDockWidget(
            Qt.DockWidgetArea.RightDockWidgetArea,
            self.terrain_dock,
        )

        self.map_view.hex_selected.connect(
            self.terrain_editor.show_hex
        )

        self.terrain_editor.applied.connect(self.apply_terrain)

        self.terrain_editor.transport_branch_requested.connect(
            self.map_view.start_transport_branch
        )

        self.terrain_editor.transport_mode_changed.connect(
            self.map_view.set_transport_draw_mode
        )

        self.terrain_editor.edge_mode_changed.connect(
            self.map_view.set_edge_pick_mode
        )

        self.map_view.edge_selected.connect(
            self.terrain_editor.focus_hexside
        )

        self.map_view.transport_summary_changed.connect(
            self.terrain_editor.show_transport_connections
        )

        self.map_view.hex_selected.connect(
            self.map_view.refresh_transport_summary
        )

        self.terrain_editor.transport_erase_changed.connect(
            self.map_view.set_transport_erase_mode
        )

        self.terrain_storage_ready = True

        try:
            self.map_view.load_map_definitions(self.terrain_path)
        except (OSError, ValueError) as error:
            self.terrain_storage_ready = False
            QMessageBox.critical(
                self,
                "Terrain loading failed",
                str(error),
            )
        self.board_records = {}

        self.map_view.terrain_brush_path = self.terrain_path
        try:
            self.map_view.load_map_review_flags(self.terrain_path.with_name("map_review_flags.json"))
        except (OSError, ValueError) as error:
            self.statusBar().showMessage(f"Map review flags could not be loaded: {error}")

        self.terrain_editor.terrain_brush_changed.connect(
            self.change_terrain_brush
        )
        self.terrain_editor.terrain_brush_undo_requested.connect(
            self.map_view.undo_terrain_brush
        )

        self.terrain_editor.weather_brush_changed.connect(
            self.change_weather_brush
        )
        self.terrain_editor.weather_brush_undo_requested.connect(
            self.map_view.undo_terrain_brush
        )

        self.terrain_editor.weather_fill_changed.connect(
            self.change_weather_fill
        )

        self.counter_browser = CounterBrowser(project_dir, self, show_review_controls=True)

        self.counter_dock = QDockWidget("Counters", self)
        self.counter_dock.setWidget(self.counter_browser)

        self.addDockWidget(
            Qt.DockWidgetArea.LeftDockWidgetArea,
            self.counter_dock,
        )

        self.counter_browser.place_requested.connect(
            self.place_counter
        )

        try:
            self.counter_browser.load_catalog(
                project_dir
                / "assets"
                / "counters"
                / "counter_catalog.json"
            )
        except (OSError, ValueError, KeyError, TypeError) as error:
            QMessageBox.warning(
                self,
                "Counter Catalog Loading Failed",
                str(error),
            )

        self.counter_browser.reload_reviews()

        self.stack_inspector = StackInspector(self.map_view, self)
        self.stack_dock = QDockWidget("Hex Stack", self)
        self.stack_dock.setWidget(self.stack_inspector)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.stack_dock)
        self.stack_inspector.refresh()

        self.history_panel = HistoryPanel(self.map_view, self)
        self.history_dock = QDockWidget("Action History", self)
        self.history_dock.setWidget(self.history_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.history_dock)

        self.turn_panel = TurnPanel(self.map_view, self)
        self.turn_dock = QDockWidget("Turn Sequence", self)
        turn_scroll = QScrollArea()
        turn_scroll.setFrameShape(QFrame.Shape.NoFrame)
        turn_scroll.setWidgetResizable(True)
        turn_scroll.setWidget(self.turn_panel)
        self.turn_dock.setWidget(turn_scroll)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.turn_dock)
        self.tabifyDockWidget(self.stack_dock, self.turn_dock)
        self.tabifyDockWidget(self.turn_dock, self.history_dock)
        self.stack_dock.raise_()

        self.create_menus()
        apply_campaign_style(self)
        self.terrain_dock.hide()
        self.counter_dock.hide()
        self.resizeDocks([self.stack_dock], [350], Qt.Orientation.Horizontal)
        self.statusBar().setVisible(True)
        self.statusBar().showMessage("Open the campaign or a Kerch scenario from File.")

    def open_border_tool(self, tool, nation=None, border_kind="International Border"):
        if tool and tool != "flag" and not self.terrain_storage_ready:
            self.statusBar().showMessage("Resolve the terrain loading error before editing borders.")
            return
        self.map_view.set_border_tool(tool, nation, border_kind)

    def border_editor_visibility_changed(self, visible):
        if not visible:
            self.map_view.stop_border_tool()

    def change_terrain_brush(self, enabled, properties):
        if enabled and not self.terrain_storage_ready:
            self.terrain_editor.brush_button.setChecked(False)
            QMessageBox.warning(
                self,
                "Terrain brush unavailable",
                "Resolve the terrain loading error before painting.",
            )
            return

        self.map_view.set_terrain_brush(enabled, properties)

    def change_weather_brush(self, enabled, zone_code):
        if enabled and not self.terrain_storage_ready:
            self.terrain_editor.weather_brush_button.setChecked(False)
            QMessageBox.warning(
                self,
                "Weather brush unavailable",
                "Resolve the terrain loading error before painting.",
            )
            return

        self.map_view.set_weather_brush(enabled, zone_code)

    def change_weather_fill(self, enabled, zone_code):
        if enabled and not self.terrain_storage_ready:
            self.terrain_editor.weather_fill_button.setChecked(False)
            QMessageBox.warning(
                self,
                "Weather fill unavailable",
                "Resolve the terrain loading error before editing.",
            )
            return

        self.map_view.set_weather_fill(enabled, zone_code)

        

    def place_counter(self, counter):
        try:
            reinforcement = None
            if self.reinforcement_action.isChecked():
                from game.arrival_supply_dialog import review_arrival
                from rules.turn_sequence import phasing_side

                view = self.map_view
                definition = view.load_unit_definitions_lookup().get(counter["type_id"], {})
                reinforcement = review_arrival(view, view.selected_hex_key, phasing_side(view.turn_state),
                                               definition.get("counter_category"), self, type_id=counter["type_id"])
                if reinforcement is None:
                    return
            self.map_view.place_counter(counter, reinforcement=reinforcement)
            if reinforcement is not None:
                self.reinforcement_action.setChecked(False)
        except (OSError, ValueError, KeyError) as error:
            QMessageBox.warning(
                self,
                "Counter Placement Failed",
                str(error),
            )

    def load_opening_map_icons(self):
        try:
            opening = json.loads(self.opening_draft_path.read_text(encoding="utf-8"))
            self.map_view.opening_map_icons = opening_icon_links(opening)
        except (OSError, ValueError, KeyError, TypeError):
            self.map_view.opening_map_icons = []

    def open_grand_campaign_arrivals(self):
        from game.grand_campaign_arrivals import choose_grand_campaign_arrival

        try:
            choose_grand_campaign_arrival(self.map_view, self)
        except (OSError, ValueError, KeyError) as error:
            QMessageBox.warning(self, "Grand Campaign Arrivals", str(error))

    def open_opening_review(self, *, by_location=False, location_id=None, start=False):
        if self.opening_dialog is not None:
            if by_location:
                self.opening_dialog.browse_locations(location_id=location_id)
            else:
                self.opening_dialog.raise_()
                self.opening_dialog.activateWindow()
            return
        try:
            opening = json.loads(self.opening_draft_path.read_text(encoding="utf-8"))
            records = [{"key": list(key), "properties": props}
                       for key, props in self.map_view.map_definitions.items()]
            dialog = OpeningReviewDialog(opening, records, self.map_view, self, guided=True)
            if start:
                dialog.campaign.start()
            if dialog.campaign.stage is not None:
                dialog.update_stage(dialog.campaign.run_stage())
        except (OSError, ValueError, KeyError) as error:
            QMessageBox.warning(self, "Opening Setup Review", str(error))
            return
        if by_location:
            dialog.browse_locations(location_id=location_id)
            dialog.deleteLater()
        else:
            self.opening_dialog = dialog
            dialog.finished.connect(self.close_opening_review)
            dialog.show()

    def close_opening_review(self, *_):
        if self.opening_dialog is not None:
            dialog, self.opening_dialog = self.opening_dialog, None
            dialog.close()
            dialog.deleteLater()

    def create_menus(self):
        game_menu = self.menuBar().addMenu("Game")
        identity_action = game_menu.addAction("Campaign Identity and Access…")
        identity_action.triggered.connect(self.open_campaign_identity)
        game_menu.addAction("National Supply Sources…", self.open_national_supply_sources)
        game_menu.addAction("Supply System Profiles…", self.open_supply_profiles)
        game_menu.addAction("Resource Ledger…", self.open_resource_ledger)
        game_menu.addAction("Supply Terminal Transport…", self.open_terminal_qm_transport)
        self.reinforcement_action = game_menu.addAction("Place Next Counter as Reinforcement")
        self.reinforcement_action.setCheckable(True)
        self.reinforcement_action.toggled.connect(lambda enabled: self.counter_dock.show() if enabled else None)
        game_menu.addAction("Grand Campaign Arrivals…", self.open_grand_campaign_arrivals)
        setup_action = QAction("Players and Nations...", self)
        setup_action.triggered.connect(self.open_player_setup)
        game_menu.addAction(setup_action)
        opening_action = QAction("Opening Setup Review...", self)
        opening_action.triggered.connect(self.open_opening_review)
        game_menu.addAction(opening_action)
        opening_locations_action = QAction("Opening Bases and Ports...", self)
        opening_locations_action.triggered.connect(lambda: self.open_opening_review(by_location=True))
        game_menu.addAction(opening_locations_action)
        dice_action = QAction("Roll Dice...", self)
        dice_action.triggered.connect(self.open_dice_dialog)
        game_menu.addAction(dice_action)
        optional_rules_action = QAction("Optional Rules...", self)
        optional_rules_action.triggered.connect(self.open_optional_rules)
        game_menu.addAction(optional_rules_action)
        swedish_transit = QAction("German Transit Through Sweden...", self)
        swedish_transit.triggered.connect(self.open_swedish_transit)
        game_menu.addAction(swedish_transit)
        rail_boundary = QAction("Review Inter-Polish Rail Boundary...", self)
        rail_boundary.triggered.connect(self.review_axis_rail_boundary)
        game_menu.addAction(rail_boundary)
        national_operations = QAction("National Operations Review...", self)
        national_operations.triggered.connect(self.open_national_operations)
        game_menu.addAction(national_operations)
        from game.foreign_aid_dialog import ForeignAidDialog

        aid = QAction("Foreign Aid...", self)
        aid.triggered.connect(lambda: self.open_national_campaign_review(ForeignAidDialog))
        game_menu.addAction(aid)
        from game.strategic_map_dialog import StrategicMapDialog

        strategic_map = QAction("Strategic Map...", self)
        strategic_map.triggered.connect(lambda: self.open_national_campaign_review(StrategicMapDialog))
        game_menu.addAction(strategic_map)
        yard_capture = QAction("Captured Soviet Rail Capacity...", self)
        yard_capture.triggered.connect(lambda: self.open_national_campaign_review(SovietYardCaptureDialog))
        game_menu.addAction(yard_capture)
        norway_ssf = QAction("Norway SSF Loss and Return...", self)
        norway_ssf.triggered.connect(lambda: self.open_national_campaign_review(NorwaySSFLossDialog))
        game_menu.addAction(norway_ssf)
        northern_supply = QAction("Northern Soviet Supply...", self)
        northern_supply.triggered.connect(lambda: self.open_national_campaign_review(SovietNorthernSupplyDialog))
        game_menu.addAction(northern_supply)
        soviet_rail = QAction("Soviet Strategic Rail...", self)
        soviet_rail.triggered.connect(lambda: self.open_national_campaign_review(SovietRailDialog))
        game_menu.addAction(soviet_rail)
        soviet_orders = QAction("Soviet Political Orders...", self)
        soviet_orders.triggered.connect(lambda: self.open_national_campaign_review(SovietPoliticalOrdersDialog))
        game_menu.addAction(soviet_orders)
        soviet_recovery = QAction("Soviet Recovery and Manpower...", self)
        soviet_recovery.triggered.connect(lambda: self.open_national_campaign_review(SovietRecoveryDialog))
        game_menu.addAction(soviet_recovery)
        soviet_special = QAction("Soviet Guards and Special Operations...", self)
        soviet_special.triggered.connect(lambda: self.open_national_campaign_review(SovietSpecialDialog))
        game_menu.addAction(soviet_special)
        partisan = QAction("Soviet Partisan Operations...", self)
        partisan.triggered.connect(lambda: self.open_national_campaign_review(PartisanDialog))
        game_menu.addAction(partisan)
        stack_reveal = QAction("Ground Stack Reveals...", self)
        stack_reveal.triggered.connect(lambda: self.open_national_campaign_review(StackRevealDialog))
        game_menu.addAction(stack_reveal)
        victory = QAction("Campaign Victory...", self)
        victory.triggered.connect(lambda: self.open_national_campaign_review(CampaignVictoryDialog))
        national_surrender = QAction("Government and National Surrender...", self)
        national_surrender.triggered.connect(lambda: self.open_national_campaign_review(NationalSurrenderDialog))
        game_menu.addAction(victory)
        game_menu.addAction(national_surrender)
        strategic_strike = QAction("Strategic Bombing and Oil Repairs...", self)
        strategic_strike.triggered.connect(lambda: self.open_national_campaign_review(StrategicStrikeDialog))
        game_menu.addAction(strategic_strike)
        breakdowns = QAction("Unit Breakdowns and Arko Assembly...", self)
        breakdowns.triggered.connect(lambda: self.open_national_campaign_review(FormationDialog))
        game_menu.addAction(breakdowns)
        engineering = QAction("Engineering Projects...", self)
        engineering.triggered.connect(lambda: self.open_national_campaign_review(EngineeringDialog))
        game_menu.addAction(engineering)
        fortifications = QAction("Coastal and Port Fortifications...", self)
        fortifications.triggered.connect(lambda: self.open_national_campaign_review(FortificationDialog))
        game_menu.addAction(fortifications)
        ports = QAction("Captured Port Restoration...", self)
        ports.triggered.connect(lambda: self.open_national_campaign_review(PortCaptureDialog))
        game_menu.addAction(ports)
        engineer_support = QAction("Engineer Support for Bridges and Beaches...", self)
        engineer_support.triggered.connect(lambda: self.open_national_campaign_review(EngineerSupportDialog))
        game_menu.addAction(engineer_support)
        river_engineer_hq = QAction("Scenario River Engineer HQ...", self)
        river_engineer_hq.triggered.connect(lambda: self.open_national_campaign_review(RiverEngineerHQDialog))
        game_menu.addAction(river_engineer_hq)
        romanian_peace = QAction("Romanian Instability and Defection...", self)
        romanian_peace.triggered.connect(lambda: self.open_national_campaign_review(RomanianDefectionDialog))
        game_menu.addAction(romanian_peace)
        river_movement = QAction("River Flotilla and RSP Movement...", self)
        river_movement.triggered.connect(lambda: self.open_national_campaign_review(RiverMovementDialog))
        game_menu.addAction(river_movement)
        river_ferry = QAction("River Flotilla and RSP Ferry Service...", self)
        river_ferry.triggered.connect(lambda: self.open_national_campaign_review(RiverFerryDialog))
        game_menu.addAction(river_ferry)
        river_cargo = QAction("River Cargo and Amphibious Landing...", self)
        river_cargo.triggered.connect(lambda: self.open_national_campaign_review(RiverCargoDialog))
        game_menu.addAction(river_cargo)
        evacuation = QAction("Amphibious Evacuation...", self)
        evacuation.triggered.connect(lambda: self.open_national_campaign_review(AmphibiousEvacuationDialog))
        game_menu.addAction(evacuation)
        river_hull = QAction("River Flotilla Damage and Repair...", self)
        river_hull.triggered.connect(lambda: self.open_national_campaign_review(RiverBattleDialog))
        game_menu.addAction(river_hull)
        river_operations = QAction("River Combat and Shipping...", self)
        river_operations.triggered.connect(lambda: self.open_national_campaign_review(RiverOperationsDialog))
        game_menu.addAction(river_operations)
        river_artillery = QAction("River Flotilla Artillery Support...", self)
        river_artillery.triggered.connect(lambda: self.open_national_campaign_review(RiverSupportDialog))
        game_menu.addAction(river_artillery)
        soviet_navy = QAction("Soviet Naval Maintenance...", self)
        naval_ice = QAction("Naval Sea Ice...", self)
        naval_ice.triggered.connect(lambda: self.open_national_campaign_review(NavalIceDialog))
        game_menu.addAction(naval_ice)
        submarine_patrols = QAction("Submarine Patrols...", self)
        submarine_patrols.triggered.connect(lambda: self.open_national_campaign_review(SubmarinePatrolDialog))
        game_menu.addAction(submarine_patrols)
        air_asw = QAction("Air Anti-Submarine Warfare...", self)
        air_asw.triggered.connect(lambda: self.open_national_campaign_review(AirASWDialog))
        game_menu.addAction(air_asw)
        arctic_sorties = QAction("Arctic Summer Sortie...", self)
        arctic_sorties.triggered.connect(lambda: self.open_national_campaign_review(ArcticSortiesDialog))
        game_menu.addAction(arctic_sorties)
        soviet_navy.triggered.connect(lambda: self.open_national_campaign_review(SovietNavalMaintenanceDialog))
        game_menu.addAction(soviet_navy)
        advance_action = QAction("Advance Substep", self)
        advance_action.setShortcut("F9")
        advance_action.triggered.connect(self.turn_panel.advance_clicked)
        game_menu.addAction(advance_action)

        file_menu = self.menuBar().addMenu("File")
        backup_action = QAction("Export Mapping Backup...", self)
        backup_action.triggered.connect(self.export_mapping_backup)
        file_menu.addAction(backup_action)

        reload_mapping_action = QAction("Reload Map Data", self)
        reload_mapping_action.triggered.connect(self.reload_map_data)
        file_menu.addAction(reload_mapping_action)
        file_menu.addSeparator()

        open_action = QAction("Open Map...", self)
        open_action.setShortcut(QKeySequence.StandardKey.Open)
        open_action.triggered.connect(self.open_map)
        file_menu.addAction(open_action)

        campaign_action = QAction("Open 1941 Eastern Front Campaign", self)
        campaign_action.setShortcut("Ctrl + Shift + O")
        campaign_action.triggered.connect(self.open_campaign)
        file_menu.addAction(campaign_action)

        demo_action = QAction("Open Kerch Movement Demo", self)
        demo_action.triggered.connect(lambda _checked=False: self.open_kerch_demo())
        file_menu.addAction(demo_action)
        walkthrough_action = QAction("Open Kerch Turn Walkthrough", self)
        walkthrough_action.triggered.connect(lambda _checked=False: self.open_kerch_demo(full_turn=True))
        file_menu.addAction(walkthrough_action)

        view_menu = self.menuBar().addMenu("View")
        view_menu.addAction(self.terrain_dock.toggleViewAction())
        view_menu.addAction(self.counter_dock.toggleViewAction())
        view_menu.addAction(self.stack_dock.toggleViewAction())
        view_menu.addAction(self.turn_dock.toggleViewAction())
        view_menu.addAction(self.history_dock.toggleViewAction())
        view_menu.addSeparator()

        borders_menu = self.menuBar().addMenu("Borders")
        self.border_dock = QDockWidget("Border Editor", self)
        self.border_dock.setMinimumWidth(250)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.border_dock)
        self.tabifyDockWidget(self.terrain_dock, self.border_dock)
        self.border_dock.hide()
        borders_menu.addAction(self.border_dock.toggleViewAction())
        view_menu.insertAction(self.terrain_dock.toggleViewAction(), self.border_dock.toggleViewAction())
        borders_menu.addSeparator()
        for label, tool in (("Mark International Border", "mark"), ("Erase International Border", "erase"),
                            ("Fill Starting Nationality", "fill"), ("Exit Border Editing", None)):
            action = borders_menu.addAction(label)
            action.triggered.connect(lambda _checked=False, mode=tool: self.open_border_tool(mode))
        borders_menu.addSeparator()
        borders_menu.addAction("Undo Last Map Edit", self.map_view.undo_terrain_brush)
        borders_overlay = borders_menu.addAction("Show Printed Borders")
        borders_overlay.setCheckable(True)
        borders_overlay.toggled.connect(self.map_view.set_border_overlay)
        self.borders_overlay_action = borders_overlay
        self.nationality_overlay_action = borders_menu.addAction("Show Starting Nationality")
        self.nationality_overlay_action.setCheckable(True)
        self.nationality_overlay_action.toggled.connect(self.map_view.set_starting_nation_overlay)
        self.border_editor = BorderEditor(
            self.map_view, self.open_border_tool, borders_overlay, self.nationality_overlay_action, self,
        )
        border_scroll = QScrollArea(self.border_dock)
        border_scroll.setWidgetResizable(True)
        border_scroll.setWidget(self.border_editor)
        self.border_dock.setWidget(border_scroll)
        self.border_dock.visibilityChanged.connect(self.border_editor_visibility_changed)

        audit_action = QAction("Audit Shared Hexsides...", self)
        audit_action.triggered.connect(
            self.map_view.audit_mapping_edges
        )

        view_menu.addAction(audit_action)
        view_menu.addSeparator()

        fit_action = QAction("Fit Map to Window", self)
        fit_action.setShortcut("F")
        fit_action.triggered.connect(self.map_view.fit_map)
        view_menu.addAction(fit_action)

        jump_action = QAction("Jump to Counter", self)
        jump_action.setShortcut("J")
        jump_action.triggered.connect(self.map_view.jump_to_counter)
        view_menu.addAction(jump_action)

        overlay_group = QActionGroup(self)
        self.map_overlay_group = overlay_group
        overlay_group.setExclusionPolicy(QActionGroup.ExclusionPolicy.ExclusiveOptional)

        review_action = QAction("Terrain Review Overlay", self)
        review_action.setStatusTip("Green marks verified terrain, including hexes with details or transport still pending.")
        review_action.setCheckable(True)
        overlay_group.addAction(review_action)
        review_action.toggled.connect(
            self.map_view.set_review_overlay
        )
        view_menu.addAction(review_action)

        save_action = QAction("Save Campaign...", self)
        save_action.setShortcut(QKeySequence.StandardKey.Save)
        save_action.triggered.connect(self.save_campaign)
        file_menu.addAction(save_action)

        load_save_action = QAction("Open Campaign Save...", self)
        load_save_action.triggered.connect(self.load_campaign_save)
        file_menu.addAction(load_save_action)

        transport_overlay_action = QAction(
            "Transport Review Overlay", self
        )
        transport_overlay_action.setCheckable(True)
        transport_overlay_action.setStatusTip("Distinguish verified hexes with saved routes from verified hexes without them.")
        overlay_group.addAction(transport_overlay_action)
        transport_overlay_action.toggled.connect(
            self.map_view.set_transport_review_overlay
        )
        view_menu.addAction(transport_overlay_action)

        transport_lines_action = QAction("Show Transport Lines", self)
        transport_lines_action.setStatusTip("Draw saved road, rail, and ferry connections.")
        transport_lines_action.setCheckable(True)
        self.transport_lines_action = transport_lines_action
        transport_lines_action.setChecked(True)
        transport_lines_action.toggled.connect(
            self.map_view.set_transport_lines_visible
        )
        view_menu.addAction(transport_lines_action)

        weather_overlay_action = QAction("Weather Zone Overlay", self)
        weather_overlay_action.setCheckable(True)
        overlay_group.addAction(weather_overlay_action)
        weather_overlay_action.toggled.connect(
            self.map_view.set_weather_overlay
        )
        view_menu.addAction(weather_overlay_action)

        ownership_overlay_action = QAction("Hex Ownership Overlay", self)
        ownership_overlay_action.setStatusTip("Show recorded campaign ownership by side.")
        ownership_overlay_action.setCheckable(True)
        overlay_group.addAction(ownership_overlay_action)
        ownership_overlay_action.toggled.connect(self.map_view.set_ownership_overlay)
        view_menu.addAction(ownership_overlay_action)

    def open_dice_dialog(self):
        if not self.map_view.board_records or self.map_view.history_blocked():
            QMessageBox.information(self, "Dice", "Load a campaign and finish movement/mapping first.")
            return
        DiceDialog(self.map_view, self).exec()

    def open_player_setup(self):
        if not self.map_view.board_records or self.map_view.history_blocked():
            QMessageBox.information(self, "Player Setup", "Load a campaign and finish movement/mapping first.")
            return
        PlayerSetupDialog(self.map_view, self).exec()

    def open_campaign_identity(self):
        if not self.map_view.board_records or self.map_view.history_blocked():
            QMessageBox.information(self, "Campaign Identity", "Load a campaign and finish active movement or editing first.")
            return
        CampaignIdentityDialog(self.map_view, self).exec()

    def open_national_supply_sources(self):
        from game.supply_graph_dialog import SupplyRosterDialog

        view = self.map_view
        if not view.board_records or view.history_blocked():
            QMessageBox.information(self, "National Supply Sources", "Load a campaign and finish active movement or editing first.")
            return
        unit = view.units.get(view.selected_unit_id, {})
        definition = view.load_unit_definitions_lookup().get(unit.get("type_id"), {})
        SupplyRosterDialog(view, definition.get("nationality"), self).exec()

    def open_supply_profiles(self):
        from game.supply_graph_dialog import SupplyProfileDialog

        view = self.map_view
        if not view.board_records or view.history_blocked():
            QMessageBox.information(self, "Supply System Profiles", "Load a campaign and finish active movement or editing first.")
            return
        unit = view.units.get(view.selected_unit_id, {})
        definition = view.load_unit_definitions_lookup().get(unit.get("type_id"), {})
        SupplyProfileDialog(view, self, source=view.selected_hex_key, nation=definition.get("nationality")).exec()

    def open_resource_ledger(self):
        from game.resource_logistics_dialog import ResourceLogisticsDialog

        view = self.map_view
        if not view.board_records or view.history_blocked():
            QMessageBox.information(self, "Resource Ledger", "Open a campaign and finish the current map action.")
            return
        ResourceLogisticsDialog(view, self).exec()

    def open_terminal_qm_transport(self):
        from game.terminal_qm_transport_dialog import TerminalQMTransportDialog

        view = self.map_view
        if not view.board_records or view.history_blocked() or view.movement_window()[2] != "movement_ground_and_air":
            QMessageBox.information(self, "Supply Terminal Transport", "Select the terminal's hex during Ground Movement.")
            return
        TerminalQMTransportDialog(view, self).exec()

    def open_swedish_transit(self):
        if not self.map_view.board_records or self.map_view.history_blocked():
            QMessageBox.information(self, "German Transit Through Sweden", "Open the campaign and finish active map tools first.")
            return
        SwedishTransitDialog(self.map_view, self).exec()

    def review_axis_rail_boundary(self):
        view = self.map_view
        key = view.selected_hex_key
        title = "Review Inter-Polish Rail Boundary"
        if key not in view.hexes or view.history_blocked():
            QMessageBox.information(self, title, "Select a playable campaign hex and finish active map tools first.")
            return
        choice, accepted = QInputDialog.getItem(
            self, title, f"Position of {view.mapped_hex_reference(key)} relative to the 1939 occupation boundary",
            ["East", "West"], editable=False,
        )
        if accepted:
            record_axis_rail_boundary(view, key, choice.lower())

    def open_national_operations(self):
        if not self.map_view.board_records or self.map_view.history_blocked():
            QMessageBox.information(self, "National Operations Review", "Open the campaign and finish active map tools first.")
            return
        NationalOperationsDialog(self.map_view, self).exec()

    def open_national_campaign_review(self, dialog):
        if not self.map_view.board_records or self.map_view.history_blocked():
            QMessageBox.information(self, "National Campaign Review", "Open the campaign and finish active map tools first.")
            return
        dialog(self.map_view, self).exec()

    def open_optional_rules(self):
        if not self.map_view.board_records or self.map_view.history_blocked():
            QMessageBox.information(self, "Optional Rules", "Load a campaign and finish movement/mapping first.")
            return
        OptionalRulesDialog(self.map_view, self).exec()

    def reload_map_data(self):
        view = self.map_view
        if view.brush_before is not None or view.transport_anchor is not None or view.moving_unit_id is not None:
            self.statusBar().showMessage("Finish the current map edit or move before reloading.", 5000)
            return

        previous = view.map_definitions, view.excluded_map_definitions, view._terrain_snapshot
        try:
            if not self.terrain_path.is_file():
                raise ValueError("Saved terrain data is missing.")
            view.load_map_definitions(self.terrain_path)
            if view.board_records:
                if not view.transport_path.is_file():
                    raise ValueError("Saved transport data is missing.")
                view.load_transport_connections()
        except (OSError, ValueError) as error:
            view.map_definitions, view.excluded_map_definitions, view._terrain_snapshot = previous
            QMessageBox.critical(self, "Map data reload failed", str(error))
            return

        self.terrain_storage_ready = True
        try:
            view.load_map_review_flags(self.terrain_path.with_name("map_review_flags.json"))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Map review flags reload failed", str(error))
        view.brush_undo = None
        view.brush_undo_stack.clear()
        view.refresh_selected_terrain()
        view.refresh_movement_range()
        view.viewport().update()
        self.statusBar().showMessage("Reloaded saved map data.", 5000)

    def open_map(self):
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Open Campaign Map",
            str(maps_dir),
            "Map images (*.png *.jpg *.jpeg)",
        )

        if not filename:
            return

        self.close_opening_review()
        self.statusBar().showMessage("Loading map...")

        try:
            self.map_view.load_map(filename)
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Map loading failed", str(error))
            self.statusBar().showMessage("Map loading failed")
            return

        self.stack_inspector.set_demo_mode(False)
        size = self.map_view.original_size
        name = Path(filename).name

        self.setWindowTitle(f"Campaign Wargame - {name}")
        self.statusBar().showMessage(
            f"{name} | Original: {size.width()} x {size.height()} pixels"
            " | Scroll to zoom | Drag to pan | f to fit"
        )

    def open_campaign(self):
        self.close_opening_review()
        self.statusBar().showMessage("loading Campaign Maps...")

        try:
            count = self.map_view.load_campaign(maps_dir)
        except (OSError, ValueError, MemoryError) as error:
            QMessageBox.critical(
                self,
                "Campaign loading failed",
                str(error),
            )
            self.statusBar().showMessage("Campaign loading failed")
            return

        self.stack_inspector.set_demo_mode(False)
        self.setWindowTitle("Campaign Wargame -- Campaign")
        self.statusBar().showMessage(
            f"{count} campaign boards loaded"
            " | Scroll to zoom | Drag to pan | f to fit |"
        )
        self.open_opening_review(start=True)

    def open_kerch_demo(self, *, full_turn=False):
        self.close_opening_review()
        path = project_dir / "data" / "kerch_movement_demo.json"
        try:
            self.map_view.load_campaign_save(path, maps_dir)
        except (OSError, ValueError, MemoryError) as error:
            QMessageBox.critical(self, "Kerch demo loading failed", str(error))
            return

        self.terrain_dock.hide()
        self.counter_dock.hide()
        self.map_view.stop_border_tool()
        self.borders_overlay_action.setChecked(False)
        self.nationality_overlay_action.setChecked(False)
        for action in self.map_overlay_group.actions():
            action.setChecked(False)
        self.transport_lines_action.setChecked(True)
        self.stack_inspector.set_demo_mode(True)
        self.stack_dock.show()
        if full_turn:
            self.map_view.turn_state["substep_index"] = 0
            self.map_view.turn_changed.emit()
            self.turn_dock.show()
            self.turn_dock.raise_()
        else:
            self.stack_dock.raise_()
        self.layout().activate()
        _, x, y = self.map_view.hex_key_geometry(self.map_view.selected_hex_key)
        self.map_view.fitInView(QRectF(x - 240, y - 270, 870, 560), Qt.AspectRatioMode.KeepAspectRatio)
        if full_turn:
            self.setWindowTitle("Campaign Wargame - Kerch Turn Walkthrough")
            self.statusBar().showMessage(
                "Kerch walkthrough | Start with Review Supply for Both Sides in Turn Sequence. F9 advances one substep."
            )
        else:
            self.setWindowTitle("Campaign Wargame - Kerch Movement Demo")
            self.statusBar().showMessage(
                "Kerch demo | Move the selected armour from Lenine through QE:1023 to Proyozerne, then choose Done Move (F8)."
            )

    def save_campaign(self):
        if not self.map_view.board_records:
            QMessageBox.information(
                self,
                "Save Campaign",
                "Load the campaign before saving.",
            )
            return

        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Save Campaign",
            str(project_dir / "campaign.json"),
            "Campaign saves (*.json)",
        )

        if not filename:
            return

        path = Path(filename)

        if path.suffix.lower() != ".json":
            path = Path(str(path) + ".json")

        try:
            self.map_view.save_campaign(path)

        except (OSError, ValueError, TypeError) as error:
            QMessageBox.critical(
                self,
                "Campaign saving failed",
                str(error),
            )
            return

        self.statusBar().showMessage(
            f"Saved {len(self.map_view.hexes)} hex records"
            f"to {path.name}"
        )

    def load_campaign_save(self):
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Open Campaign Save",
            str(project_dir),
            "Campaign saves (*.json)",
        )

        if not filename:
            return

        self.close_opening_review()
        self.statusBar().showMessage("Loading campaign save...")

        try:
            count = self.map_view.load_campaign_save(
                filename, maps_dir
            )
        except (OSError, ValueError, MemoryError) as error:
            QMessageBox.critical(
                self,
                "Campaign loading failed",
                str(error),
            )
            self.statusBar().showMessage("Campaign loading failed")
            return

        self.stack_inspector.set_demo_mode(False)
        self.setWindowTitle(f"Campaign Wargame - {Path(filename).name}")
        self.statusBar().showMessage(
            f"Loaded {count} hex records"
            " | J to jump to marker | F to fit map"
        )
        if self.map_view.campaign_metadata.get("opening_setup", {}).get("stage") not in (None, "complete"):
            self.open_opening_review()

    def apply_terrain(self, properties):
        if not self.terrain_storage_ready:
            QMessageBox.warning(
                self,
                "Terrain editing unavailable",
                "The existing terrain file could not be loaded."
                "Resolve that error and restart before saving edits.",
            )
            return

        try:
            self.map_view.save_map_definition(
                self.terrain_path, properties
            )
        except (OSError, ValueError, TypeError) as error:
            QMessageBox.critical(
                self,
                "Terrain saving failed",
                str(error),
            )
            return

        key = self.map_view.selected_hex_key
        reference = self.map_view.hexes[key]["game_reference"]

        self.statusBar().showMessage(
            f"Saved map information for {reference}"
        )

    def export_mapping_backup(self):
        print("Backup export clicked", flush=True)
        if self.map_view.brush_before is not None:
            QMessageBox.information(
                self,
                "Finish Painting",
                "Release the mouse to save the brush stroke "
                "before exporting.",
            )
            return

        source_paths = [
            self.terrain_path,
            self.map_view.transport_path,
            project_dir / "maps" / "campaign_grid_definitions.py",
            project_dir / "maps" / "campaign_layout.py",
        ]
        flags_path = self.terrain_path.with_name("map_review_flags.json")
        if flags_path.is_file():
            source_paths.append(flags_path)

        if not self.terrain_path.is_file():
            QMessageBox.information(
                self,
                "No saved terrain",
                "Save some terrain information before exporting.",
            )
            return

        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-S")

        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Export saved mapping information",
            str(project_dir / f"campaign_mapping_{timestamp}.zip"),
            "Mapping backups (*.zip)",
        )

        if not filename:
            return

        destination = Path(filename)

        if destination.suffix.lower() != ".zip":
            destination = Path(str(destination) + ".zip")

        temporary_path = None

        try:
            contents = {
                path.name: path.read_bytes()
                for path in source_paths
                if path.is_file()
            }

            missing = [
                path.name
                for path in source_paths
                if not path.is_file()
            ]

            notes = (
                "Campaign Wargame mapping backup\n"
                f"Created {datetime.now().astimezone().isoformat()}\n\n"
                "Contains saved mapping data and grid definitions.\n"
                "Map images and campaign game saves are separate.\n\n"
                "Included:\n"
                + "\n".join(contents)
                + "\n\nMissing files:\n"
                + ("\n".join(missing) if missing else "None")
                + "\n"
            )

            with NamedTemporaryFile(
                dir=destination.parent,
                prefix="campaign_backup_",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)

            with ZipFile(
                temporary_path, "w", compression=ZIP_DEFLATED
            ) as archive:
                for name, content in contents.items():
                    archive.writestr(name, content)

                archive.writestr("BACKUP_README.txt", notes)

            with ZipFile(temporary_path, "r") as archive:
                bad_file = archive.testzip()

                if bad_file is not None:
                    raise ValueError(
                        f"Backup verification failed: {bad_file}"
                    )

            temporary_path.replace(destination)

        except (OSError, ValueError) as error:
            QMessageBox.critical(
                self,
                "Backup Export Failed",
                str(error),
            )
            return

        finally:
            if temporary_path is not None:
                if temporary_path.exists():
                    temporary_path.unlink()

        self.statusBar().showMessage(
            f"Mapping backup exported: {destination.name}"
        )


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Campaign Wargame")
    app.setStyle("Fusion")

    window = MainWindow()
    window.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
