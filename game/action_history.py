"""Versioned counter actions with complete instance snapshots and a replay cursor."""
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
from fractions import Fraction
from uuid import uuid4
from counters.counter_faces import validate_assignment
from counters.counter_state import restore_units, valid_setup_location
from rules import to_fraction, validate_roll, validate_attack_result, validate_turn_state
from rules.grand_campaign_arrivals import (LENINGRAD_COMMISSIONS, LENINGRAD_PORT, LENIN_BATTALION, LENIN_LINK, LENIN_REFERENCE, LENIN_SITE,
                                          OB_NAVAL_READINESS, READINESS_ORDERS, SOVIET_JUNE_II,
                                          apply_naval_readiness_order, require_lenin_at_liepaja)
from rules.naval_air_spotting import AIR_SPOTTING, validate_air_spotting
from rules.air_engagement import formation_loss_disposition, night_formation, replay_engagement
from rules.carrier_air import cap_orders
from rules.antiaircraft import (HEAVY_AA_MODE, ORGANIC_AA_DESTROYED, bombing_aa_payload, organic_aa, organic_ground_strength,
                                replenish_naval_aa, validate_aa_fire)
from rules.naval_air_strike import (
    NAVAL_AIR_STRIKE, aerial_torpedo_points, carrier_strike_loss_disposition, naval_bombing_points, naval_deck_launches, naval_flights,
    recorded_air_supply, require_attempt_slot,
    rolled_aerial_torpedoes, rolled_naval_bombing,
    validate_attack as validate_naval_air_result, validate_naval_flight,
)
from rules.combat_sequence import (CARPET, CARPET_REVIEW, COMBAT_ORDER, DECLARE, SUPPORT, carpet_factors,
                                   carpet_incidents, combat_orders, validate_carpet_review,
                                   isolation_findings, validate_combat_history, validate_combat_order)
from rules.movement_sequence import NAVAL_ORDER_WINDOWS, ORDER, PURSUIT, RAIDS, validate_movement_history, validate_order
from rules.turn_handoff import (AIR_LOSS_SOURCES, AIR_RECOVERY, AIR_RETURN, END_TURN, HANDOFF_OPENED, TURN_END_REVIEW,
                                validate_end_review, validate_handoff_history, validate_opened, validate_recovery, validate_roster)
from rules.foundations import OPTIONAL_RULES_CHANGE, OPTIONAL_RULES_REGISTRY, change_optional_rules, effective_option
from rules.initial_phase import (INITIAL_ADMIN, INITIAL_OFFENSIVE_PURPOSES, INITIAL_SUPPLY, INITIAL_TASKS, NAVAL_AIR_ASSIGNMENT,
                                 validate_initial_review, validate_naval_air_assignment)
from rules.campaign_identity import IDENTITY_REVIEW, validate_identity_review
from rules.combat_odds import (
    DECISIVE_GROUND_RESULTS, GROUND_CRT_COLUMNS, decisive_loss_side, exchange_loss,
    ground_combat_losses, ground_combat_odds, ground_combat_result, ground_combat_row,
)
from rules.combat_modifiers import interdicted_combat_supply
from rules.hex_control import SIDES
from rules.field_fortifications import FIELD_EVENT, FIELD_PHASE, FieldFortificationLedger, field_contribution
from rules.factory_supply import charge_isolated_factory, factory_supply_scale, validate_factory_supply_history
from rules.port_capture import (PORT_RESTORATION, PORT_SHIPPING, TRANSPORT_TYPES, captured_port_delivery, demolition_result, port_capture,
                                released_shipping, shipping_outcomes)
from rules.fortification_state import FORT_STATUS, FortificationLedger, bombing_hits, legacy_bombing_suppression
from rules.airborne_plans import (active_breakdown, active_plans, assigned_drop_sites, formation_identity,
                                 reinforcement_options, validate_airborne_batches)
from rules.engineer_support import (CONSTRUCTION, RIVER_HQ_OPERATIONS, SUPPORT_OPERATIONS, active_engineer_support, beach_delivery_limit,
                                    support_points)
from rules.engineering import (BRIDGE_OPERATIONS, BRIDGE_SABOTAGE, ENGINEERING_EVENT, FACILITY_WORK, FORMATION_EVENT, FORMATION_PHASES,
                               GROUND_WORK, INDUSTRIAL_WORK, MP_CONSTRUCTION_OPERATIONS, NAVAL_ENGINEERING_FACILITIES, ROAD_STAGES, WORK_OPERATIONS,
                               bridge_bombing_damage, engineering_bai_cost, facility_bombing_hits, production_hits,
                               slave_labour_allowance, validate_project_history)
from rules.logistics import air_supply_available, infantry_air_stock, logistics_delta, supply_balances
from rules.supply_profiles import (SUPPLY_AQM, SUPPLY_FUND, SUPPLY_PROFILE, SUPPLY_RAIL, SUPPLY_USE, SupplyProfileLedger,
                                   air_dropped_general, continues_air_qm_drop, validate_air_service_qm_leg, validate_mixed_service_qm_route,
                                   validate_system_event)
from rules.terminal_supply import (LOGISTICS_REPLACEMENTS, QM_EMPLACEMENT, QM_REPLACEMENT, QM_RETREAT_UNEMPLACEMENT,
                                   QM_WEATHER_LOSSES, QM_WEATHER_PHASE, TERMINAL_REPLACEMENT, motorised_qm_replacement_cost,
                                   TERMINAL_EMPLACEMENT, TERMINAL_QM_CARRIAGE, TERMINAL_QM_RIVER, TERMINAL_TRANSIT, quartermaster_work,
                                   river_qm_damage, river_qm_port_allowed, terminal_carrier_load, terminal_work)
from rules.resources import RESOURCE_EVENT, ownership_changes, validate_capture_stamp, validate_port_delivery, validate_resource_event
from rules.river_qm_interdiction import RIVER_QM_INTERDICTION, river_qm_fire_assignments, river_qm_fire_plan
from rules.positional_aa import POSITIONAL_AA_TRANSFER, positional_aa_transfer_compatible
from rules.amphibious_evacuation import (EVACUATION, EVACUATION_INITIAL, abandoned_equipment, capture_equipment,
                                          evacuation_beach_key, evacuation_booking, evacuation_equipment, evacuation_freight,
                                          evacuation_lift_factor)
from rules.national_operations import (
    active_operations_srp,
    LENINGRAD_CORE, check_dkm_departure, record_dkm_departure, validate_dkm_departure,
    validate_national_operation, validate_national_operation_history,
)
from rules.soviet_northern_supply import (
    ORANIENBAUM, ORANIENBAUM_SUPPLY, ROAD_OF_LIFE_REVIEW, northern_supply_history, validate_road_of_life_review,
)
from rules.soviet_rail import (
    FACTORY_COMMISSION_PHASE, SOVIET_FACTORY_COMMISSION, SOVIET_FACTORY_TYPES, SOVIET_RAIL_MOVEMENT,
    commission_finish_result, commission_start_result, factory_capture_result, factory_work_result, interrupt_commission_result,
    transfer_counter_result, transfer_rail_quote,
)
from rules.soviet_politics import (
    OPENING_AIR_REVIEW, ORDER_227, ORDER_270, SOVIET_POCKET_SURRENDER, STAVKA_WITHDRAWAL, validate_soviet_order_event,
    validate_soviet_order_history,
)
from rules.soviet_fuel import BAKU_EVENTS, BAKU_LOSS, validate_baku_event, validate_baku_history
from rules.soviet_campaign import CAPITAL_DEADLINE, SOVIET_CAMPAIGN_REVIEW, SovietCampaignLedger, calendar_key, campaign_ledger
from rules.soviet_guards import (
    GUARDS_AIR, GUARDS_AIR_COSTS, GUARDS_CONVERSION, GUARDS_FIXED_RIFLE, GUARDS_FORMATION, GUARDS_JANUARY,
    GUARDS_PHASES, GUARDS_RIFLE, MOSKVA_GUARDS, SOVIET_FORMATIONS, formation_source_matches, formation_target, guards_due,
)
from rules.ground_reconnaissance import GROUND_RECCE, recce_outcome
from rules.partisans import PARTISAN_ACTION, PARTISAN_ALLOCATION, SOVIET_PARTISAN_IDS, partisan_shipping_damage, raid_outcome
from rules.national_surrender import (FINNISH_TERRITORIAL_DECISIONS, NATIONAL_SURRENDER, SURRENDER_RESULTS, closed_replacement_nation, finnish_internment,
                                      national_terms, naval_disposition, validate_government_history)
from rules.strategic_strike import (OTHER_ENGINEERING_EVENTS, STRATEGIC_STRIKE, flight_factors, oil_damage,
                                    oil_strike_hits, strategic_after_defense, targeted_factors, validate_strategic_history)
from rules.national_defection import (DEFECTION_NAMES, FINNISH_DECISION, FINNISH_RETREAT, finnish_rejection_result, replacement_barred,
                                       validate_finnish_decision_history)
from rules.romanian_defection import (ROMANIAN_DEFECTION,
                                      romanian_campaign_state, romanian_conditions, romanian_result, romanian_roll)
from rules.ground_intelligence import GROUND_NIM, GROUND_NIM_CONTACT, GROUND_NIM_ROWS, NIM_PHASE as GROUND_NIM_PHASE, ground_nim_allowance
from game.defection_prizes import DEFECTION_PRIZE, validate_defection_prize, validate_prize_source
from game.defection_escape import DEFECTION_ESCAPE, pending_defection_escapes, validate_defection_escape
from game.defection_transport import (DEFECTION_TRANSPORT_RELEASE, validate_defection_transport_release,
                                     validate_defection_transport_source)
from rules.defection_transport import defection_transport_allocation
from rules.campaign_victory import (AGREED_WINNERS, REVIEWED_CAPTURE_BONUSES, SUPPLY_TERMINAL_CAPTURE, VICTORY_EVENT,
                                     VICTORY_FIRST, VICTORY_LAST,
                                     victory_award, victory_date, victory_level)
from rules.stack_reveals import STACK_REVEAL
from rules.soviet_special_units import (SKI_CONVERSION_CITIES, SKI_CONVERSION_PAIRS, SOVIET_SKI_CONVERSION,
                                       SPECIAL_FORCES_STRANDED, SOVIET_SPECIAL_ACTION)
from rules.soviet_recovery import FoodEffects, SOVIET_MANPOWER, SOVIET_RECOVERY, WEATHER_STAGES, SovietRecoveryLedger, manpower_credit
from rules.soviet_hq import hq_supply_lanes
from rules.soviet_factory_reconstruction import FACTORY_RECONSTRUCTION, FactoryReconstructionLedger, factory_duration
from rules.soviet_naval_maintenance import (
    FLEET_ROUTES, MAINTENANCE_ACTIVITY, SOVIET_NAVAL_MAINTENANCE, SovietNavalMaintenanceLedger, naval_refit_duration,
    naval_wear_limit,
)
from rules.norway_ssf import NORWAY_SSF_LOSS, norway_ssf_pending, norway_ssf_replacement
from rules.submarine_patrol import (PATROL_MODES, SUBMARINE_PATROL, coverage as submarine_coverage,
                                    range_limit as submarine_range_limit, refit_release, shadow_contacts, validate_encounter_result,
                                    contact_legs, coordination_candidate, coordination_open, patrol_group_leg,
                                    patrol_members, patrol_updates, survivor_patrol, update_pair)
from rules.naval_dispersal import NAVAL_DISPERSAL, choose_excluded, combat_manifests, dispersed_arms, reserve_evasion
from rules.naval_divisions import DIVISION_ROUND, DIVISION_SPLIT, after_division_split, divisions_for_round, run_division_round
from rules.carrier_air import (
    CARRIER_AIR, carrier_air_outcome, deck_fuel, deck_load, eligible_deck_aircraft, operating_deck_capacity, require_ready_deck,
)
from rules.air_asw import AIR_ASW, validate_air_asw_dice
from rules.national_politics import (
    SWEDISH_RAIL_CONCESSION, campaign_month, swedish_concession_state, swedish_transit_charge,
    validate_swedish_concession,
)
from game.swedish_supply_data import TORNIO
from rules.air_supply import air_supply_capacity, drop_groups
from rules.air_replacements import (AIR_DEAD_TRANSFER, ARP_INFANTRY_CONVERSION, SOVIET_AIR_PRODUCTION, arp_spend, loss_credit,
                                    soviet_air_factory_credit, transfer_wing_steps, valid_arp_payment)
from rules.close_air_support import CAS_PHASE, JU88C6_CONFIGURABLE_T, cas_after_defense, cas_ceiling, cas_factors
from rules.airbase_strike import AIRBASE_ATTACK_PHASE, strike_factors, strike_hits
from rules.airborne import (AIRBORNE_PLANNING, AIRBORNE_WINDOW, CRASH_WINDOWS, airborne_crash_capture, disruption_result, landing_disrupted,
                            glider_capacity, glider_recovery_slots, occupied_airborne_site, parachute_capacity,
                            AMPHIBIOUS_SURPRISE, glider_tug_gsp_capacity)
from rules.airborne import surprise_combat_drm, surprise_modifier
from rules.tactical_surprise import commando_modifier, ground_surprise_drm
from rules.infrastructure_strike import (
    INFRASTRUCTURE_PHASES, RIVER_BOMBING_WATERS, PortDamage, infrastructure_hits, port_hit_total, port_repair_rate,
)
from rules.interdiction import BAI_KINDS, BAI_MOVE_COST, BAI_RAIL_COST, bai_ceiling, bai_delivery
from rules.air_weather import reviewed_ground_bombing_scale, reviewed_sea_bombing_scale
from rules.rail_marshalling import YARD_CITY_LIMITS, yard_hits_remaining, yard_impact, yard_repair_cost
from rules.naval_task_groups import (ESCORT_GROUP, TASK_GROUP_WINDOWS, apply_sea_route_review, escort_group_formation, naval_segment,
                                     naval_zone_cost, require_barge_range, require_barge_route, require_reviewed_route,
                                     cruising_allowance, finish_cruising_leg, group_idle_fuel, group_station_cost, hold_station, reorganized_groups, require_depleted_return,
                                     fuel_available, search_sailing, sea_time_available, surface_group_type,
                                     surface_ship_depleted, surface_tactical_speed, with_fuel,
                                     joint_contact_stop, sailing_loss_survivors, validate_joint_sailing_row, validate_joint_sailings)
from rules.naval_ras import capital_ras_transfer, oiler_stock, replenish_receiver, replenish_torpedoes
from rules.naval_night import contingent_day_torpedoes, night_effects, night_opening, polar_night_check
from rules.naval_gunfire import (BOMBARDMENT_TARGETS, allocate_bombardment, bombardment_hits, gunfire_targets,
                                recorded_bombardments, support_factors, support_position, support_strength)
from rules.coastal_defence import (
    COASTAL_SUPPLY_OPERATIONS, COASTAL_SUPPLY_STATES, CoastalSupplyLedger, coastal_fire_result, coastal_gunnery_drms,
    coastal_range_exception, coastal_target_drms, coastal_torpedo_result, validate_coastal_torpedo_orders,
)
from rules.coastal_artillery import COASTAL_EMPLACEMENT_PHASE, emplacement_transition
from rules.naval_cargo import (barge_beach_booking, barge_load, barge_shipment, barge_transhipment, convoy_booking, convoy_load,
                               lc_beach_booking,
                               embarked_points, lost_barge_passengers, surviving_srp)
from rules.convoy_scatter import (escort_evasion, scatter_gunnery, scatter_losses, scatter_manifest, scattered_group_fuel,
                                  scattering_light, validate_convoy_lift_losses)
from rules.naval_spotting import (CoastalWatchContacts, coastal_watcher_result, floatplane_coverage, floatplane_drm,
                                 floatplane_leg, spotting_chart_modifiers, surface_spotting)
from rules.naval_intelligence import NIM_KINDS, NIM_PHASE, NavalIntelligenceContacts, nim_kind, nim_result, nim_submarine_allowance
from rules.naval_ice import NAVAL_ICE_REVIEW, icebreaker_review, icebreaker_use, winter_route_zones
from rules.arctic_sorties import ARCTIC_TURNAROUND, cleared_turnarounds, guided_aircraft_used, interception_count, turnaround_debit
from rules.naval_combat import (
    valid_hull_hits, fall_of_shot_orders, fall_of_shot_drm, fall_of_shot_fuel,
    HIT_POINTS, RANGE_BANDS, SEA_EFFECTS_DRM, SURFACE_SHIPS, change_range, critical_hits, evaded_attack_pairs, gunnery_columns, gunnery_critical_required,
    gunnery_range, gunnery_result, maneuver_efficiencies, maneuver_efficiency_drm,
    naval_success, planned_group_salvos, planned_surface_salvos, surface_gunnery_drms, torpedo_allocation,
    torpedo_damage, torpedo_ship_orders, transit_round_status,
    transit_weather_effects,
)
from rules.naval_service import (CAPITAL_SHIPS, MAJOR_COMBATANTS, DOCKYARD_INITIAL, EMERGENCY_SUPPORT, GAME_TURN_SERVICE, MAGAZINE_CHARGES,
                                 MAJOR_DOCKYARD_OWNERS, NRP_EVENT, REPAIR_FACILITIES, SERVICE_FACILITIES, SERVICE_KINDS, complete_service,
                                 dockyard_capacity_check, dockyard_repair_hits, emergency_capability, emergency_return_due,
                                 facility_repair_bookings, repair_ship_bombing_result, repair_ship_group_losses,
                                   fuel_damage_duration, naval_repair_accounts, refuel_duration, valid_dockyard_date,
                                 needs_emergency_service, ordnance_ships, port_fuel_limit, service_mature, service_port_allowed,
                                   prepare_cruising_leg, require_full_departure_ammunition, service_ready, transit_counter_result)
from rules.movement import MOVEMENT_MODE_MULTIPLIERS
from rules.sea_ice import FULL_ICE, ICE_CONDITIONS, ICE_MOVEMENT_PHASES, ice_survives
from rules.air_operations import AIR_TRANSFER_PHASE, WING_SIZES, airbase_loss_disposition, operational_air_capacity, u3_atac_modifier
from rules.air_defense import air_to_air_result, antiaircraft_result
from rules.air_transport import airlift_group_cost
from rules.airlift_aa import airlift_loss_disposition, validate_airlift_route
from rules.airlift_interception import airlift_atac_disposition, validate_airlift_atac
from rules.opening_setup import PORT_BASING_CAPACITY, on_map_location_id, validate_fortified_region_event
from rules.overrun import OVERRUN_WINDOWS, july_shock_review, opening_shock_odds, opening_shock_usage, overrun_loss, overrun_odds
from rules.rail import BRIDGE_RULINGS, GAUGES, RAIL_EVENTS, RAIL_POINTS, RAIL_TYPES, rail_trip_cost
from rules.strategic_map import (BASE_TYPES, STRATEGIC_EVENTS, STRATEGIC_RAIL_MOVE, STRATEGIC_REVIEW, STRATEGIC_SWITCH,
                                 docked_switch_survivors, port_anchor, port_approach_result, port_approach_shipping_losses, rail_spending,
                                 rail_transfer_result, strategic_rate,
                                 validate_omsk_engine_link,
                                 validate_history as validate_strategic_map_history)
from rules.river_movement import (FERRY_COSTS, RIVER_ALLOWANCE, RIVER_FERRY, RIVER_MOVE, RIVER_MOVEMENT_PHASE,
                                  RIVER_SUPPORT, RIVER_SUPPORT_PHASE, RIVER_SUPPORT_FACTORS, WATER_REACHES,
                                  river_edge_cost, river_movement_history, river_support_history)
from rules.river_cargo import (ASSAULT_HANDLING_MP, RIVER_ASSAULT_RESULT, RIVER_CARGO, cargo_manifest, cargo_weight,
                               river_landing, shipment_id)
from rules.river_battle import (RIVER_DAMAGE, RIVER_GROUND_HITS, RIVER_REPAIR, RIVER_REPAIR_PHASE,
                                flotilla_after_hits, flotilla_capacity)
from rules.river_operations import (RIVER_OPERATION, RSP_POOL, remaining_river_craft, river_gunnery,
                                   surface_after_river_fire)
from rules.rail_capacity import (CAPACITY_EVENT, CAPTURED_SOVIET_RAIL, CHART_NETWORKS, INVADED_RAIL_NETWORK, INVADED_RAIL_YARD,
                                 SOVIET_FACTORY_EVACUATION, SOVIET_RAIL_CAPTURE, invaded_yard_capacity,
                                 SOVIET_FACTORY_CAPTURE, SOVIET_RAIL_TRANSFER, CapacityLedger, compact_networks,
                                 extend_journey, valid_network)
from rules.foreign_aid import AID_PHASES, AID_RATES, FOREIGN_AID, aid_air_scope, aid_quantity, aid_scope, apply_aid
from rules.replacements import (BRANCHES, CARRIED_REDUCED, DEAD_PILE_TRANSFER, FACTORY_SRP_PRODUCTION, LOSS_ACTIONS, NATIONAL_SRP_POOL,
                                FINNISH_EQUIPMENT, FINNISH_EQUIPMENT_CAPTURE, finnish_equipment_source,
                                OB_CAVALRY_DISBAND, OB_ENGINEER_CONVERSION, OB_MECH_CONVERSION, OB_NOVEMBER_WITHDRAWAL,
                                ob_counter_type, ob_retirement_type,
                                REPLACEMENT_ACTIONS, REPLACEMENT_GROUP, SCHEDULED_SRP_RECEIPT, SRP_SHIPMENT,
                                combat_loss_posts, receipt_date, reinforcement_date,
                                cargo_replacement_losses, casualty_window, combat_credit, donation_amounts, ground_factory_credits,
                                loss_disposition, rebuild_cost,
                                soviet_factory_credit)
from rules.replacements import amounts as replacement_amounts
from rules.water_transport import (OPEN_WATER, RAIL_FERRIES, WATERWAYS, WATER_EVENTS, WATER_SERVICE, WATER_DAMAGE, WATER_MOVE,
                                   WATER_CARGO, WATER_KINDS, WaterLedger, ferry_hex_path, ferry_load, river_mp)
from rules.supply import collapse_modifiers, pending_collapse, supply_marker_status, validate_collapse_check, validate_supply_marker
from rules.national_supply import SOURCE_ROSTER, validate_source_roster
from rules.air_quartermaster import (AA_INTERRUPTED_SUPPLY, AIR_QM_ASSIGNMENT, AIR_QM_ATTACK_WINDOW, AIR_QM_COMBAT,
                                     AIR_QM_FIGHTERS, AIR_QM_INTERDICTION, area_aa_blocks, area_aa_losses,
                                     current_supply_matches, fighter_interdiction_hits, held_by, offensive_supply_snapshots,
                                     remaining_interdiction, same_air_qm_flight)
from rules.turn_progress import TURN_REMINDER, reminder_window, validate_reminder
from rules.turn_sequence import (
    PHASE_END_STACKING_SUBSTEPS, advance_turn_state, apply_initiative_check, can_choose_fog, current_substep, initiative_required,
    initiative_rule, non_phasing_side, pending_ground_attacks, phasing_side, record_cleared_overrun, record_ground_combat_complete,
)

COUNTER_ACTIONS = ("place", "flip", "move", "ground_supply", "detrain", "movement_profile")
GROUND_MOVEMENT_EVENTS = ("stack_move", "motor_breakdown")
AIR_MOVEMENT_EVENTS = ("air_transfer", "air_transport", "air_supply")
FACILITY_COUNTER_EVENTS = (SUPPLY_USE, TERMINAL_EMPLACEMENT, *LOGISTICS_REPLACEMENTS, TERMINAL_TRANSIT, PORT_RESTORATION, PORT_SHIPPING, ARCTIC_TURNAROUND, SUBMARINE_PATROL, AIR_ASW, "airbase_operation", CARRIER_AIR, "naval_task_group", "naval_transit", DIVISION_ROUND, DIVISION_SPLIT, "naval_port_service", "naval_refuel", OB_NAVAL_READINESS,
                           "reinforcement_arrival", AIR_QM_ASSIGNMENT, *AIR_QM_COMBAT,
                           "air_rebuild", "glider_arp_replace", "close_air_support", CARPET, NAVAL_AIR_STRIKE, AIR_RECOVERY, "naval_reorganize", "naval_ras", "naval_cargo",
                           "airbase_strike", "convoy_engagement", "infrastructure_strike", "airborne_plan", "airborne_drop",
                           "naval_gunfire", "yard_repair", "port_repair", "coastal_fire", "coastal_emplacement", "coastal_supply", FORT_STATUS,
                           "airborne_assault_result", "airborne_surprise", "ground_surprise", "sea_ice_survival", "sea_ice_thaw",
                           NORWAY_SSF_LOSS, SOVIET_FACTORY_COMMISSION, SOVIET_FACTORY_CAPTURE, SOVIET_POCKET_SURRENDER,
                           FACTORY_RECONSTRUCTION, SOVIET_MANPOWER, GUARDS_CONVERSION, SOVIET_SPECIAL_ACTION,
                           SOVIET_SKI_CONVERSION, GROUND_RECCE, GUARDS_FORMATION, PARTISAN_ACTION, PARTISAN_ALLOCATION, STACK_REVEAL,
                           NATIONAL_SURRENDER, STRATEGIC_STRIKE, *STRATEGIC_EVENTS, *DEFECTION_NAMES, FINNISH_RETREAT, RIVER_MOVE, RIVER_SUPPORT, RIVER_FERRY,
                           RIVER_CARGO, RIVER_ASSAULT_RESULT, RIVER_DAMAGE, RIVER_REPAIR, RIVER_OPERATION, EVACUATION,
                           POSITIONAL_AA_TRANSFER, SPECIAL_FORCES_STRANDED, QM_WEATHER_LOSSES, QM_EMPLACEMENT,
                           TERMINAL_QM_CARRIAGE, RIVER_QM_INTERDICTION, SUPPLY_TERMINAL_CAPTURE,
                           DEFECTION_PRIZE, DEFECTION_ESCAPE, DEFECTION_TRANSPORT_RELEASE)
AIR_REPLACEMENT_EVENTS = ("air_arp_post", "air_arp_receipt", "air_rebuild", "glider_arp_replace", "air_arp_schedule", "air_wing_allowance",
                          "air_arp_transfer", AIR_DEAD_TRANSFER, ARP_INFANTRY_CONVERSION, SOVIET_AIR_PRODUCTION)
COMBAT_TURN_ACTIONS = ("combat_declaration", "combat_completion")
EVENT_ACTIONS = (
    RESOURCE_EVENT,
    ORDER, AIR_SPOTTING, NAVAL_DISPERSAL, COMBAT_ORDER, CARPET_REVIEW, TURN_END_REVIEW, HANDOFF_OPENED, TURN_REMINDER, SOURCE_ROSTER,
    SUPPLY_PROFILE, SUPPLY_FUND, SUPPLY_RAIL, SUPPLY_AQM,
    "dice_roll", "attack_result", "turn_advance", "weather_roll", "subzone_weather", "regional_ice_roll", "regional_ice_apply",
    "initiative_check", OPTIONAL_RULES_CHANGE,
    NAVAL_AIR_ASSIGNMENT,
    "hex_ownership", "combat_losses", "combat_retreat", "supply_collapse", "supply_batch", IDENTITY_REVIEW,
    "supply_logistics", "soviet_attack_on_finland", "swedish_transit", "swedish_dominance", "national_operation", SWEDISH_RAIL_CONCESSION,
    ORANIENBAUM_SUPPLY, ROAD_OF_LIFE_REVIEW,
    OPENING_AIR_REVIEW, ORDER_227, ORDER_270, STAVKA_WITHDRAWAL, *BAKU_EVENTS, SOVIET_NAVAL_MAINTENANCE,
    SOVIET_CAMPAIGN_REVIEW, SOVIET_RECOVERY,
    "axis_rail_boundary", "combat_advance", "opening_ur", *COMBAT_TURN_ACTIONS,
    "reaction_overrun", "combat_decisive", "combat_stavka", "ground_overrun", FIELD_EVENT, *REPLACEMENT_ACTIONS, *RAIL_EVENTS, *WATER_EVENTS,
    *GROUND_MOVEMENT_EVENTS, *AIR_MOVEMENT_EVENTS, FORMATION_EVENT, ENGINEERING_EVENT, "ownership_ruling", "sea_ice_review", "air_readiness",
    "air_aa_review", "air_atac_review", HEAVY_AA_MODE, ORGANIC_AA_DESTROYED, "infantry_air_stock", "air_arp_post", "air_arp_receipt",
    "air_arp_schedule", "air_wing_allowance", "air_arp_transfer", AIR_DEAD_TRANSFER, ARP_INFANTRY_CONVERSION,
    SOVIET_AIR_PRODUCTION, FOREIGN_AID,
    NRP_EVENT, "sea_route_review", NAVAL_ICE_REVIEW, "naval_spotting", "coastal_watch", "naval_nim", "nim_contact",
    GROUND_NIM, GROUND_NIM_CONTACT, VICTORY_EVENT, *FACILITY_COUNTER_EVENTS,
)


def validate_ownership_changes(changes, canonical_key=tuple, hexes=None, *, allow_neutral=False):
    if not isinstance(changes, list) or not changes:
        raise ValueError("Invalid hex ownership changes.")
    seen = set()
    for change in changes:
        if not isinstance(change, dict):
            raise ValueError("Invalid hex ownership change.")
        key = change.get("key")
        if (not isinstance(key, (tuple, list)) or len(key) != 4
                or not all(isinstance(part, str) for part in key[:2])
                or any(type(part) is not int for part in key[2:])):
            raise ValueError("Invalid hex ownership key.")
        key = canonical_key(key)
        if key in seen or (hexes is not None and key not in hexes):
            raise ValueError("Duplicate or missing hex ownership key.")
        seen.add(key)
        sides = (*SIDES, None, "neutral") if allow_neutral else (*SIDES, None)
        if (any(field not in change or change[field] not in sides
                for field in ("before", "after")) or change["before"] == change["after"]):
            raise ValueError("Invalid hex ownership transition.")
        validate_capture_stamp(change)
        change["key"] = list(key)
    return changes


def validate_ownership_ruling(row, canonical_key=tuple, hexes=None):
    def has_text(field):
        return isinstance(row.get(field), str) and bool(row[field].strip())

    if not isinstance(row, dict) or row.get("claimant") not in ("axis", "allied") or not has_text("ruling"):
        raise ValueError("Ownership review needs a recorded claimant and evidence.")
    turn = row.get("player_turn")
    validate_collapse_check({"player_turn": turn, "u3_rolls": 0})
    changes = validate_ownership_changes(deepcopy(row.get("ownership_changes")), canonical_key, hexes)
    if any(change["after"] != row["claimant"] for change in changes):
        raise ValueError("Every reviewed hex must transfer to the same claimant.")
    method = row.get("method")
    if method in ("zoi", "isolation"):
        if len(changes) != 1 or changes[0]["before"] not in ("axis", "allied"):
            raise ValueError("ZOI and LOC reviews apply to one known opposing hex.")
        if method == "isolation":
            if not has_text("claimant_endpoint"):
                raise ValueError("Record the claimant's qualifying LOC endpoint.")
            site = field_site(row.get("claimant_site"), canonical_key, hexes)
            if site == tuple(changes[0]["key"]):
                raise ValueError("The claimant's LOC must lead to a different owned hex.")
            row = {**row, "claimant_site": list(site)}
    elif method == "surrender":
        if row.get("outcome") not in ("Surrender", "Exile") or not all(has_text(field) for field in ("territory", "conqueror")):
            raise ValueError("Record surrender or exile, the territory, and the conquering nation.")
        last = row.get("last_loyal_turn")
        validate_collapse_check({"player_turn": last, "u3_rolls": 0})
        if tuple(turn) < (last[0] + 2, last[1]):
            raise ValueError("Two Game Turns must elapse after the last loyal regular ground unit departs or is removed.")
    else:
        raise ValueError("Unknown ownership review method.")
    return {**row, "ownership_changes": changes}


def field_fortifications(entries):
    return FieldFortificationLedger(entries, ownership_changes)


def validate_ground_movement_event(kind, row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict):
        raise ValueError("Invalid ground-movement event.")
    window = row.get("window")
    valid_windows = ("movement_ground_and_air", "pursuit_movement")
    if kind == "motor_breakdown":
        valid_windows += ("reaction_movement",)
    if (not isinstance(window, list) or len(window) != 3
            or window[2] not in valid_windows
            or row.get("side") not in SIDES):
        raise ValueError("Invalid ground-movement event window.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    origin = field_site(row.get("origin"), canonical_key, hexes)
    changes = row.get("counter_changes")
    if not isinstance(changes, list) or len(changes) < (2 if kind == "stack_move" else 1):
        raise ValueError("Ground movement needs the acting counter snapshots.")
    checked = []
    seen = set()
    if kind == "stack_move":
        destination = field_site(row.get("destination"), canonical_key, hexes)
        if destination == origin:
            raise ValueError("A stack step needs a different destination.")
        modes = MOVEMENT_MODE_MULTIPLIERS if window[2] == "movement_ground_and_air" else ("Pursuit", "Road Pursuit")
    else:
        destination = origin
        roll = validate_roll(row.get("roll"))
        if len(changes) != 1 or roll["roll_type"] != "1D10" or row["side"] != "axis":
            raise ValueError("Motor breakdown requires one Axis counter and a recorded 1D10 roll.")
    for change in changes:
        if not isinstance(change, dict):
            raise ValueError("Invalid ground-movement counter snapshot.")
        uid, before, after = (change.get(field) for field in ("unit_id", "before", "after"))
        if (not isinstance(uid, str) or uid in seen or not isinstance(before, dict) or not isinstance(after, dict)
                or before.get("unit_id") != uid or after.get("unit_id") != uid):
            raise ValueError("Ground movement snapshots must refer to distinct counters.")
        seen.add(uid)
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[uid]
            after = restore_units([after], canonical_key, hexes)[uid]
        if before.get("hex_key") not in (origin, list(origin)) or after.get("hex_key") not in (destination, list(destination)):
            raise ValueError("Ground movement snapshots do not match the recorded hexes.")
        expected = {**before}
        if kind == "stack_move":
            movement = after.get("ground_movement")
            if not isinstance(movement, dict):
                raise ValueError("A stack move needs a movement ledger for each counter.")
            prior = before.get("ground_movement", {})
            if prior.get("window") != window:
                prior = {}
            charge = to_fraction(change.get("mp"))
            minimum = "terrain_mp" in change
            if (charge < 0 or not minimum and charge == 0
                    or minimum and (prior or to_fraction(change["terrain_mp"]) <= charge)
                    or movement.get("mode") not in modes
                    or prior and prior["mode"] != movement["mode"]):
                raise ValueError("Invalid mode or MP charge for a stack step.")
            expected.update(hex_key=after["hex_key"], stack_order=after["stack_order"],
                            ground_movement={**prior, "window": window, "mode": movement["mode"],
                                             "spent": str(to_fraction(prior.get("spent", 0)) + charge)})
        else:
            if "demotorised" in before or not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
                raise ValueError("The motor breakdown needs an eligible counter and a recorded location ruling.")
            expected["motor_breakdown_check"] = {"window": window, "hex": list(origin), "value": roll["value"]}
            if roll["value"] >= 6:
                allowance = to_fraction(row.get("infantry_ma"))
                if allowance <= 0:
                    raise ValueError("A breakdown needs a positive adjudicated infantry movement allowance.")
                expected["demotorised"] = {"infantry_ma": str(allowance)}
        if after != expected:
            raise ValueError("The ground-movement event changed unrelated counter state.")
        checked.append({**change, "before": before, "after": after})
    result = {**row, "origin": list(origin), "counter_changes": checked}
    if kind == "stack_move":
        result["destination"] = list(destination)
        if "ground_transport" in row:
            manifest = row["ground_transport"]
            if (window[2] != "movement_ground_and_air" or not isinstance(manifest, dict)
                    or manifest.get("unit_id") not in seen or type(manifest.get("capacity")) is not int
                    or manifest["capacity"] <= 0 or not isinstance(manifest.get("passengers"), dict)
                    or manifest["passengers"].keys() != seen - {manifest["unit_id"]}
                    or any(to_fraction(load) <= 0 for load in manifest["passengers"].values())
                    or sum(map(to_fraction, manifest["passengers"].values())) > manifest["capacity"]):
                raise ValueError("Record the participating ground transport and its exact passenger load.")
        for field in ("quartermaster_losses", "transport_losses"):
            if field in row:
                result[field] = validate_ground_entry_losses(row[field], [destination], seen, canonical_key, hexes)
                seen.update(change["unit_id"] for change in result[field])
        if row.get("ownership_changes"):
            result["ownership_changes"] = validate_ownership_changes(row["ownership_changes"], canonical_key, hexes)
            if any(tuple(change["key"]) != destination for change in result["ownership_changes"]):
                raise ValueError("A stack step can only change ownership of its destination.")
    else:
        result["roll"] = roll
    return result


def validate_ground_entry_losses(losses, destinations, movers, canonical_key=tuple, hexes=None):
    checked = validate_facility_snapshots(losses, canonical_key, hexes)
    destinations = {tuple(site) for site in destinations}
    if not checked or any(change["unit_id"] in movers or change["after"] is not None or not change["before"]
                          or field_site(change["before"].get("hex_key"), canonical_key, hexes) not in destinations
                          for change in checked):
        raise ValueError("Ground entry losses must remove distinct enemy counters at a hex on the recorded route.")
    return checked


def field_site(raw, canonical_key=tuple, hexes=None):
    if (not isinstance(raw, (list, tuple)) or len(raw) != 4
            or not all(isinstance(part, str) for part in raw[:2])
            or not all(type(part) is int for part in raw[2:])):
        raise ValueError("Invalid field fortification hex.")
    key = canonical_key(raw)
    if hexes is not None and key not in hexes:
        raise ValueError("Field fortification hex is missing from the campaign.")
    return key


def validate_campaign_identity_event(row, canonical_key):
    row = validate_identity_review(row)
    if row["operation"] == "access":
        row["key"] = list(field_site(row["key"], canonical_key))
    return row


def validate_sea_ice_review(row, canonical_key=tuple, hexes=None):
    if (not isinstance(row, dict) or type(row.get("game_turn")) is not int or row["game_turn"] < 1
            or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()
            or row.get("condition") not in ICE_CONDITIONS.get(row.get("surface"), {})):
        raise ValueError("Record the sea ice condition and its evidence for this Game Turn.")
    return {**row, "site": list(field_site(row.get("site"), canonical_key, hexes))}


def validate_air_readiness(row, canonical_key=tuple, hexes=None):
    if (not isinstance(row, dict) or row.get("side") not in ("axis", "allied")
            or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()
            or not isinstance(row.get("aircraft"), list)):
        raise ValueError("Record the airbase, side and availability evidence.")
    validate_collapse_check({"player_turn": row.get("player_turn"), "u3_rolls": 0})
    water_only = row.get("water_only", False)
    capacity = operational_air_capacity(row.get("capacity"), row.get("hits"), row.get("supply_status"), water_only=water_only)
    selected, total, water_total = set(), to_fraction(0), to_fraction(0)
    for aircraft in row["aircraft"]:
        if not isinstance(aircraft, dict) or not isinstance(uid := aircraft.get("unit_id"), str) or not uid or uid in selected:
            raise ValueError("Availability must refer to distinct aircraft counters.")
        wings = to_fraction(aircraft.get("wings"))
        if (wings not in WING_SIZES.values() or type(aircraft.get("towed", False)) is not bool
                or type(aircraft.get("port_floatplane", False)) is not bool
                or water_only and not aircraft.get("port_floatplane")
                or aircraft.get("towed") and aircraft.get("port_floatplane")):
            raise ValueError("Record a reviewed Wing or Squadron for each available aircraft counter.")
        selected.add(uid)
        if not aircraft.get("towed") and not aircraft.get("port_floatplane"):
            total += wings
        if aircraft.get("port_floatplane"):
            water_total += wings
    if total > capacity:
        raise ValueError("The aircraft exceed the airbase's launch capacity.")
    if "water_capacity" in row:
        supported = to_fraction(row["water_capacity"])
        if not water_only or supported < 0 or (2 * supported).denominator != 1 or water_total > supported:
            raise ValueError("Record at most one ready squadron per reviewed DAV.")
    site = list(field_site(row.get("site"), canonical_key, hexes))
    if "rail_supply" in row:
        supply = row["rail_supply"]
        if (row.get("supply_status") != "in_supply" or not isinstance(supply, dict)
                or not isinstance(supply.get("network"), str) or not supply["network"]
                or "nation" in supply and (not isinstance(supply["nation"], str) or not supply["nation"].strip())
                or not isinstance(supply.get("path"), list) or not supply["path"]):
            raise ValueError("Record an in-supply airbase and its committed Overseas railway.")
        source = list(field_site(supply.get("source"), canonical_key, hexes))
        path = [list(field_site(key, canonical_key, hexes)) for key in supply["path"]]
        if path[0] != source or path[-1] != site:
            raise ValueError("The Overseas railway must connect the supplying terminal to the reviewed airbase.")
        row = {**row, "rail_supply": {**supply, "source": source, "path": path}}
    if "qm_supply" in row:
        supply = row["qm_supply"]
        if (row.get("supply_status") != "in_supply" or "rail_supply" in row or not isinstance(supply, dict)
                or not isinstance(supply.get("nation"), str) or not supply["nation"].strip()
                or not isinstance(supply.get("qm_id"), str) or not supply["qm_id"]):
            raise ValueError("Record the in-supply airbase and its reviewed Overseas Quartermaster.")
        source = list(field_site(supply.get("source"), canonical_key, hexes))
        if "mixed_qm_legs" in supply or "qm_hq" in supply:
            legs = validate_mixed_service_qm_route(supply, source, site, lambda key: field_site(key, canonical_key))
            route = {**supply, "source": source, "mixed_qm_legs": legs}
        elif "rvsr_edges" in supply:
            edges = supply["rvsr_edges"]
            if (not isinstance(edges, list) or not 1 <= len(edges) <= 120 or "qmsr_path" in supply
                    or any(not isinstance(edge, list) or len(edge) != 2 for edge in edges)):
                raise ValueError("Record a reviewed navigable river route to the airbase.")
            edges = [[list(field_site(key, canonical_key, None)) for key in edge] for edge in edges]
            if (source not in edges[0] or site not in edges[-1] or any(a == b for a, b in edges)
                    or any(not any(key in right for key in left) for left, right in zip(edges, edges[1:]))):
                raise ValueError("The navigable river must connect the terminal to the airbase's bank.")
            route = {**supply, "source": source, "rvsr_edges": edges}
        elif "asr_path" in supply:
            path = supply["asr_path"]
            if not isinstance(path, list) or len(path) != 2 or {"qmsr_path", "qm_chain"} & supply.keys():
                raise ValueError("Record the terminal and receiving airbase on the reviewed Air Quartermaster route.")
            path = [list(field_site(key, canonical_key, hexes)) for key in path]
            if path != [source, site]:
                raise ValueError("The Air Quartermaster route must reach the reviewed airbase from its terminal.")
            route = {**supply, "source": source, "asr_path": path, **validate_air_service_qm_leg(supply)}
        else:
            path, chain = supply.get("qmsr_path"), supply.get("qm_chain")
            if (not isinstance(path, list) or not path or not isinstance(chain, list) or not chain
                    or any(not isinstance(uid, str) or not uid for uid in chain) or len(set(chain)) != len(chain)
                    or chain[0] != supply["qm_id"]):
                raise ValueError("Record the airbase's motorised Quartermaster route.")
            path = [list(field_site(key, canonical_key, hexes)) for key in path]
            if path[0] != source or path[-1] != site:
                raise ValueError("The Quartermaster supply route must connect the terminal to the reviewed airbase.")
            route = {**supply, "source": source, "qmsr_path": path}
        row = {**row, "qm_supply": route}
    if "continental_supply" in row:
        supply = row["continental_supply"]
        if (row.get("supply_status") != "in_supply" or {"rail_supply", "qm_supply"} & row.keys()
                or not isinstance(supply, dict) or not isinstance(supply.get("nation"), str) or not supply["nation"].strip()
                or any(not isinstance(supply.get(key), list) or not supply[key] for key in ("loc", "msr"))
                or not 0 <= to_fraction(supply.get("cost")) <= 6):
            raise ValueError("Record the National Supply Source, Continental LOC and six-point MSR to the airbase.")
        source = list(field_site(supply.get("source"), canonical_key, hexes))
        loc, msr = ([list(field_site(key, canonical_key, hexes)) for key in supply[part]] for part in ("loc", "msr"))
        if loc[0] != source or loc[-1] != msr[0] or msr[-1] != site:
            raise ValueError("The Continental LOC and MSR must connect the national source to the airbase.")
        row = {**row, "continental_supply": {**supply, "source": source, "loc": loc, "msr": msr}}
    return {**row, "site": site}


def validate_air_transfer(row, canonical_key=tuple, hexes=None):
    if (not isinstance(row, dict) or row.get("side") not in ("axis", "allied")
            or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()):
        raise ValueError("Record the transfer side and operating evidence.")
    window = row.get("window")
    if not isinstance(window, list) or len(window) != 3 or window[2] != AIR_TRANSFER_PHASE:
        raise ValueError("Invalid air transfer phase.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    distance = row.get("distance")
    tow = row.get("tow")
    if "tow" in row and (not isinstance(tow, dict) or tow.get("tug_type") != "T" or tow.get("glider_type") != "G"
                         or to_fraction(tow.get("wings")) not in (Fraction(1, 2), 1)):
        raise ValueError("Record an equal-sized Type T tug and Type G glider.")
    maximum = to_fraction(row.get("printed_range")) * (Fraction(3, 2) if tow else 6)
    if type(distance) is not int or not 0 < distance <= maximum:
        raise ValueError("The transfer distance exceeds the recorded aircraft range.")
    change = validate_transfer_counter(row.get("counter_change"), window, canonical_key, hexes)
    if tow:
        glider = validate_transfer_counter(tow.get("glider"), window, canonical_key, hexes)
        if (glider["unit_id"] == change["unit_id"] or any(
                tuple(glider[field]["hex_key"]) != tuple(change[field]["hex_key"])
                for field in ("before", "after"))
                or glider["after"]["air_base"] != change["after"]["air_base"]
                or glider["after"]["stack_order"] != change["after"]["stack_order"] + 1
                or glider["before"].get("glider_recovery_turn", 0) > window[0]):
            raise ValueError("The ready glider must transfer with its tug between the same two bases.")
        row = {**row, "tow": {**tow, "glider": glider}}
    return {**row, "counter_change": change}


def validate_transfer_counter(change, window, canonical_key, hexes):
    if not isinstance(change, dict) or not isinstance(uid := change.get("unit_id"), str):
        raise ValueError("An air transfer needs the aircraft's counter snapshots.")
    before, after = change.get("before"), change.get("after")
    if any(not isinstance(unit, dict) or unit.get("unit_id") != uid for unit in (before, after)):
        raise ValueError("Air transfer snapshots must reference the same aircraft counter.")
    sites = []
    for unit in (before, after):
        site = field_site(unit.get("hex_key"), canonical_key, hexes)
        base = unit.get("air_base")
        if (not valid_setup_location(base) or base["kind"] != "airbase"
                or field_site(base.get("hex_key"), canonical_key, hexes) != site):
            raise ValueError("The transfer must start and end at ordinary airbases.")
        sites.append(site)
    expected = {**before, "hex_key": after["hex_key"], "air_base": after["air_base"],
                "stack_order": after.get("stack_order"),
                "last_air_mission": {"kind": "transfer", "player_turn": window[:2]}}
    prior = before.get("last_air_mission") or {}
    if (sites[0] == sites[1] or before.get("mission") or not isinstance(prior, dict)
            or prior.get("player_turn") == window[:2] or after != expected
            or type(after.get("stack_order")) is not int or after["stack_order"] < 0):
        raise ValueError("An air transfer changes only basing, stack order and the current mission record.")
    if hexes is not None:
        before = restore_units([before], canonical_key, hexes)[uid]
        after = restore_units([after], canonical_key, hexes)[uid]
    return {**change, "before": before, "after": after}


def validate_air_transport(row, canonical_key=tuple, hexes=None):
    if (not isinstance(row, dict) or row.get("side") not in ("axis", "allied")
            or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()):
        raise ValueError("Record the airlift side and operating evidence.")
    window = row.get("window")
    if not isinstance(window, list) or len(window) != 3 or window[2] != AIR_TRANSFER_PHASE:
        raise ValueError("Invalid airlift phase.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    loads = row.get("aircraft_loads", [{"printed_range": row.get("printed_range"),
                                       "printed_capacity": row.get("printed_capacity")}])
    band, capacity, tactical_mp = airlift_group_cost(row.get("distance"), loads, row.get("freezing"))
    mode = row.get("mode")
    load = to_fraction(row.get("load"))
    if (mode not in MOVEMENT_MODE_MULTIPLIERS or not 0 < load <= capacity or band != row.get("band")
            or capacity != to_fraction(row.get("capacity")) or tactical_mp != row.get("tactical_mp")):
        raise ValueError("The airlift record needs valid load, range band, capacity and movement costs.")
    mode_mp = tactical_mp * MOVEMENT_MODE_MULTIPLIERS[mode]
    if mode_mp != to_fraction(row.get("mode_mp")):
        raise ValueError("The airlift charge does not match the ground movement mode.")
    changes = row.get("counter_changes")
    if (not isinstance(changes, list) or len(changes) < len(loads) + 1
            or "outbound_atac" not in row and len(changes) != len(loads) + 1):
        raise ValueError("An airlift must record the cargo counter and each participating aircraft.")
    checked = []
    for index, change in enumerate(changes):
        if not isinstance(change, dict) or not isinstance(uid := change.get("unit_id"), str):
            raise ValueError("Invalid airlift counter record.")
        before, after = change.get("before"), change.get("after")
        snapshots = (before,) if index and ("outbound_aa" in row or "outbound_atac" in row) and after is None else (before, after)
        if any(not isinstance(unit, dict) or unit.get("unit_id") != uid for unit in snapshots):
            raise ValueError("Airlift snapshots must reference matching counters.")
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[uid]
            after = restore_units([after], canonical_key, hexes)[uid] if after is not None else None
        checked.append({**change, "before": before, "after": after})
    cargo, *aircraft = checked
    ids = [change["unit_id"] for change in checked]
    transports = ids[1:1 + len(loads)]
    if len(set(ids)) != len(ids) or ("aircraft_loads" in row and [load.get("unit_id") for load in loads] != transports):
        raise ValueError("An airlift must record distinct aircraft and their individual loads.")
    before, after = cargo["before"], cargo["after"]
    origin = field_site(before.get("hex_key"), canonical_key, hexes)
    route, fighter_route, losses, kinds = None, None, {}, {}
    destination = field_site(row.get("destination", after.get("hex_key")), canonical_key, hexes)
    if "outbound_aa" in row:
        route, losses = validate_airlift_route(
            row["outbound_aa"], transports, origin, destination, row["distance"], row["side"],
            lambda site: field_site(site, canonical_key))
    if "outbound_atac" in row:
        fighter_route, kinds, combat_losses = validate_airlift_atac(
            row["outbound_atac"], transports, origin, destination, row["distance"], row["side"],
            lambda site: field_site(site, canonical_key))
        if set(ids[1 + len(loads):]) != set(kinds):
            raise ValueError("Record all escort and reached interceptor snapshots.")
        if route and (route["path"] != fighter_route["path"]
                      or fighter_route["stopped"] and any(contact["index"] >= fighter_route["stopped"] for contact in route["contacts"])
                      or not route["arrived"] and any(contact["index"] > route["contacts"][-1]["index"]
                                                       for contact in fighter_route["contacts"])):
            raise ValueError("Resolve ATAC before AA at each waypoint and stop after the first disruption.")
        losses.update(combat_losses)
    arrived = (route is None or route["arrived"]) and (fighter_route is None or fighter_route["stopped"] is None)
    if origin == destination or type(after.get("stack_order")) is not int or after["stack_order"] < 0:
        raise ValueError("The airlift must land the cargo at a different base.")
    owners = row.get("ownership_changes", [])
    if ("water_landing" in row and (row["water_landing"] is not True or owners
                                    or not all(load.get("floatplane") is True for load in loads))):
        raise ValueError("A water airlift requires Code F on every transport and a destination already friendly owned.")
    if owners != []:
        owners = validate_ownership_changes(owners, canonical_key, hexes)
    if owners and (not arrived or len(owners) != 1 or tuple(owners[0]["key"]) != destination
                   or owners[0]["after"] != row["side"] or owners[0]["before"] not in ("axis", "allied")):
        raise ValueError("An airlift can transfer only its destination to the delivering side.")
    prior = before.get("ground_movement", {})
    if not isinstance(prior, dict):
        raise ValueError("The airlift cargo has an invalid movement ledger.")
    if prior.get("window") != window:
        prior = {}
    if prior and prior.get("mode") != mode:
        raise ValueError("The cargo must retain its committed movement mode.")
    movement = {**prior, "window": window, "mode": mode, "spent": str(to_fraction(prior.get("spent", 0)) + mode_mp)}
    expected = ({**before, "hex_key": after["hex_key"], "stack_order": after["stack_order"], "ground_movement": movement}
                if arrived else before)
    if (before.get("entrained") or after != expected
            or arrived and field_site(after["hex_key"], canonical_key, hexes) != destination):
        raise ValueError("Only a completed airlift changes the cargo's position and MP spending.")
    for change in aircraft:
        plane = change["before"]
        kind = kinds.get(change["unit_id"], "airlift")
        base = plane.get("air_base")
        prior_flight = plane.get("last_air_mission") or {}
        launch = field_site(plane.get("hex_key"), canonical_key, hexes)
        if (kind != "interception" and launch != origin or not valid_setup_location(base)
                or base["kind"] != "airbase" or field_site(base.get("hex_key"), canonical_key, hexes) != launch
                or plane.get("mission") or not isinstance(prior_flight, dict) or prior_flight.get("player_turn") == window[:2]):
            raise ValueError("Each aircraft must depart and return to the cargo's original base and spend its mission.")
        loss, steps = losses.get(change["unit_id"], (0, 1))
        expected = None if loss >= steps else {**plane, "last_air_mission": {"kind": kind, "player_turn": window[:2]}}
        if loss and expected is not None:
            reduced = change["after"]
            if (not reduced or reduced.get("active_face") not in ("front", "back")
                    or reduced.get("active_face") == plane.get("active_face")
                    or not isinstance(reduced.get("face_assignment"), dict)
                    or not isinstance(reduced.get("image_path"), str)):
                raise ValueError("An outbound AA step loss needs the aircraft's reduced face.")
            expected.update({key: reduced[key] for key in ("active_face", "image_path", "face_assignment")})
        if change["after"] != expected:
            raise ValueError("Airlift aircraft snapshots must match the AA losses and the spent mission at their base.")
    return {**row, "counter_changes": checked, **({"ownership_changes": owners} if "ownership_changes" in row else {}),
            **({"destination": list(destination)} if route or fighter_route else {}),
            **({"outbound_aa": route} if route else {}), **({"outbound_atac": fighter_route} if fighter_route else {})}


def validate_contact_route(route, transport, origin, destination, canonical_key, hexes):
    if (not isinstance(route, dict) or not isinstance(route.get("contacts"), list) or not route["contacts"]
            or to_fraction(route.get("return_distance")) <= 0):
        raise ValueError("Record the reached air contacts and return distance.")
    escort = route.get("escort")
    if escort is not None and (not isinstance(escort, str) or not escort or escort == transport):
        raise ValueError("Record a separate escort instance.")
    kinds, losses = {transport: "airdrop"}, {}
    if escort:
        kinds[escort] = "escort"
    rank, escort_engagements, escort_home = 0, 0, False
    stopped = False
    for contact in route["contacts"]:
        if not isinstance(contact, dict) or not isinstance(contact.get("shots"), list) or stopped:
            raise ValueError("Air contact history must end when the supply flight is stopped.")
        stages = ("outbound", "target", "return")
        side = contact.get("leg")
        if side not in stages or stages.index(side) < rank:
            raise ValueError("Air route contacts must follow outbound, target, and return order.")
        rank = stages.index(side)
        site = field_site(contact.get("site"), canonical_key, hexes)
        if (side == "target" and site != destination) or (side != "target" and site in (origin, destination)):
            raise ValueError("Air contacts must match their route hexes.")
        paired, pending_reply, overflight, aa_done = False, None, None, False
        dtm = contact.get("determined")
        if dtm is not None and (side != "target" or not isinstance(dtm, dict)
                or any(type(dtm.get(field)) is not int for field in ("base", "adjacent", "drm"))
                or min(dtm["base"], dtm["adjacent"]) < 0 or type(dtm.get("automatic_loss")) is not bool
                or dtm["automatic_loss"] != (max(dtm["base"], dtm["adjacent"]) >= 10)):
            raise ValueError("Determined transport needs a reviewed target and adjacent AA threshold.")
        for index, shot in enumerate(contact["shots"]):
            if not isinstance(shot, dict) or stopped:
                raise ValueError("Invalid air contact shot.")
            kind = shot.get("kind")
            roll = validate_roll(shot.get("roll"))
            if roll["roll_type"] != "1D10":
                raise ValueError("Air contacts use 1D10 defense rolls.")
            if kind == "overflight":
                strength = shot.get("strength")
                if side == "target" or overflight is not None or type(strength) is not int or strength <= 0:
                    raise ValueError("Overflight needs a reviewed mid-course AA strength.")
                face = roll["value"]
                overflight = 0 if face <= 5 else (strength + 1) // 2 if face <= 8 else strength
                if overflight != shot.get("engaging_aa"):
                    raise ValueError("Mid-course AA strength must match the overflight roll.")
                continue
            target, source = shot.get("target"), shot.get("source")
            stop_after_reply = False
            if kind == "interception":
                if (not isinstance(source, str) or not source or source in kinds or target not in kinds
                        or target not in (transport, escort) or overflight is not None or aa_done
                        or target == escort and (paired or escort_home or escort_engagements >= 2)):
                    raise ValueError("Each eligible interceptor may engage once, before AA.")
                kinds[source] = "interception"
                pending_reply = target, source
                if target == escort:
                    paired = True
                    escort_engagements += 1
            elif kind == "return fire":
                if (source, target) != pending_reply or overflight is not None or aa_done:
                    raise ValueError("Return fire must match the paired interceptor.")
                preceding = contact["shots"][index - 1]
                stop_after_reply = source == transport and preceding["result"] in ("R", "R*", "2", "2R")
                pending_reply = None
            elif kind == "aa":
                if target != transport or source is not None or aa_done or side != "target" and (
                        not overflight or overflight != shot.get("strength")):
                    raise ValueError("AA must match the recorded overflight engagement and supply aircraft.")
                if dtm and (shot.get("strength") != 2 * dtm["base"]
                            or shot.get("modifier") != dtm["drm"] + 3 * dtm["automatic_loss"]):
                    raise ValueError("Double target AA and apply the reviewed mandatory-hit DRM for a determined drop.")
                aa_done = True
            else:
                raise ValueError("Unknown air route result.")
            evaluator = antiaircraft_result if kind == "aa" else air_to_air_result
            result = evaluator(shot.get("strength"), roll["value"], shot.get("modifier"))["result"]
            if result != shot.get("result"):
                raise ValueError("Air route result must match the recorded combat roll.")
            if result[0].isdigit():
                losses[target] = losses.get(target, 0) + int(result[0])
            if target == transport and result in ("R", "R*", "2", "2R"):
                stopped = True
                # A simultaneous reply from the supply aircraft is still permitted.
                next_shot = contact["shots"][index + 1] if index + 1 < len(contact["shots"]) else None
                if kind == "interception" and isinstance(next_shot, dict) and next_shot.get("kind") == "return fire":
                    stopped = False
            stopped |= stop_after_reply
        if dtm:
            if bool(dtm["base"]) != aa_done:
                raise ValueError("Record the target AA shot for the determined transport if the hex has AA.")
            losses[transport] = losses.get(transport, 0) + dtm["automatic_loss"]
        if overflight and not aa_done or contact.get("escort_engagements") != escort_engagements or type(contact.get("escort_home")) is not bool:
            raise ValueError("Air route AA or escort state does not match the engagement sequence.")
        if escort_home and not contact["escort_home"] or escort_engagements >= 2 and not contact["escort_home"]:
            raise ValueError("An escort must return after its second engagement.")
        escort_home = contact["escort_home"]
    return kinds, losses


def validate_air_supply(row, canonical_key=tuple, hexes=None):
    if (not isinstance(row, dict) or row.get("side") not in ("axis", "allied")
            or not isinstance(row.get("nation"), str) or not row["nation"].strip()
            or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()
            or type(row.get("aqm_assignment", False)) is not bool
            or (row.get("resource") == "infantry" and (not isinstance(row.get("service"), str) or not row["service"].strip()))):
        raise ValueError("Record the air supply owner, cargo and reviewed route.")
    window = row.get("window")
    if not isinstance(window, list) or len(window) != 3 or window[2] != AIR_TRANSFER_PHASE:
        raise ValueError("Invalid supply flight phase.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    origin = field_site(row.get("origin"), canonical_key, hexes)
    destination = field_site(row.get("destination"), canonical_key, hexes)
    if origin == destination:
        raise ValueError("Supply flights require a different destination.")
    operation, resource = row.get("operation"), row.get("resource")
    loads = row.get("aircraft_loads")
    _, capacity = air_supply_capacity(row.get("distance"), loads, row.get("freezing"), operation, resource)
    sent, delivered = (to_fraction(row.get(field)) for field in ("amount", "delivered"))
    if (resource == "lp" and (sent.denominator != 1 or delivered.denominator != 1 or type(row.get("delay_lp")) is not bool)
            or resource != "lp" and "delay_lp" in row):
        raise ValueError("Record LP airlift in thirds and whether it transferred between terminals.")
    defense = row.get("defense")
    contact_route = row.get("contact_route")
    planned = to_fraction(row.get("requested_amount", sent))
    attempted = to_fraction(row.get("attempted", sent))
    modifier, rolls = row.get("modifier"), row.get("rolls")
    if (not 0 < planned <= capacity or not 0 <= attempted <= sent <= planned or capacity != to_fraction(row.get("capacity"))
            or type(modifier) is not int or not isinstance(rolls, list)
            or defense is None and contact_route is None and not (sent == planned == attempted)):
        raise ValueError("Air supply load or recorded capacity does not match the flight.")
    expected = sent
    if operation == "airdrop":
        groups = drop_groups(int(attempted)) if attempted and attempted.denominator == 1 else []
        if attempted.denominator != 1 or len(groups) != len(rolls):
            raise ValueError("Airdrop disruption needs one roll for each group of up to three GSPs.")
        rolls = [validate_roll(roll) for roll in rolls]
        if any(roll["roll_type"] != "1D10" for roll in rolls):
            raise ValueError("Airdrop disruption uses 1D10 rolls.")
        expected = sum(group for group, roll in zip(groups, rolls) if roll["value"] + modifier >= 2)
    elif rolls or modifier:
        raise ValueError("Airlift does not use an airdrop disruption roll or modifier.")
    if delivered != expected:
        raise ValueError("Delivered cargo does not match the disruption results.")
    changes = row.get("counter_changes")
    route_kinds, route_losses = {}, {}
    if contact_route is not None:
        if defense is not None or operation != "airdrop" or len(loads) != 1:
            raise ValueError("An ordered defense route requires one GSP-drop aircraft.")
        route_kinds, route_losses = validate_contact_route(contact_route, loads[0]["unit_id"], origin, destination, canonical_key, hexes)
    fighter = defense.get("fighter") if isinstance(defense, dict) else None
    escort = defense.get("escort") if isinstance(defense, dict) else None
    required = len(route_kinds) if contact_route is not None else len(loads) + bool(fighter) + bool(escort)
    if not isinstance(changes, list) or len(changes) != required:
        raise ValueError("Record all aircraft that flew the supply mission.")
    hit = dict.fromkeys(("interception", "return fire", "overflight", "aa"), "-")
    if defense is not None:
        if (not isinstance(defense, dict) or operation != "airdrop" or len(loads) != 1
                or type(defense.get("returned")) is not bool or not isinstance(defense.get("shots"), list)
                or not defense["shots"] and not escort):
            raise ValueError("Live supply defense requires one GSP-drop aircraft.")
        waypoint = defense.get("waypoint")
        if waypoint is not None and field_site(waypoint, canonical_key, hexes) in (origin, destination):
            raise ValueError("Invalid mid-course contact hex.")
        seen_modes = []
        engaging_aa = None
        for shot in defense["shots"]:
            if not isinstance(shot, dict):
                raise ValueError("Invalid supply flight engagement.")
            kind = shot.get("kind")
            if (kind not in hit or kind in seen_modes
                    or kind in ("interception", "return fire") and not fighter):
                raise ValueError("Invalid supply flight engagement order.")
            seen_modes.append(kind)
            roll = validate_roll(shot.get("roll"))
            if roll["roll_type"] != "1D10":
                raise ValueError("Supply defense uses 1D10 rolls.")
            if kind == "overflight":
                strength = shot.get("strength")
                if waypoint is None or type(strength) is not int or strength <= 0:
                    raise ValueError("Overflight AA needs a waypoint and confirmed AA strength.")
                face = roll["value"]
                engaging_aa = 0 if face <= 5 else (strength + 1) // 2 if face <= 8 else strength
                if shot.get("engaging_aa") != engaging_aa:
                    raise ValueError("Engaging AA strength must match the overflight roll.")
                continue
            if kind == "aa" and waypoint is not None and (not engaging_aa or shot.get("strength") != engaging_aa):
                raise ValueError("Mid-course AA must use the strength determined by overflight.")
            evaluator = antiaircraft_result if kind == "aa" else air_to_air_result
            result = evaluator(shot.get("strength"), roll["value"], shot.get("modifier"))["result"]
            if result != shot.get("result"):
                raise ValueError("The air defense result must match the recorded combat roll.")
            hit[kind] = result
        transport_stopped = not escort and hit["interception"] in ("R", "R*", "2", "2R")
        returned = hit["aa"] in ("R", "R*") or not escort and hit["interception"] in ("R", "R*")
        if (seen_modes != [mode for mode in hit if mode in seen_modes] or bool(fighter) != ("interception" in seen_modes)
                or fighter and escort and "return fire" not in seen_modes
                or transport_stopped and ("aa" in seen_modes or "overflight" in seen_modes)
                or engaging_aa and "aa" not in seen_modes or defense["returned"] != returned):
            raise ValueError("Invalid interception and AA sequence.")
    checked, seen = [], set()
    for index, change in enumerate(changes):
        if contact_route is not None:
            expected_uid, kind = list(route_kinds.items())[index]
            interceptor, escort_change = kind == "interception", kind == "escort"
        else:
            interceptor = bool(fighter) and index == len(loads)
            escort_change = bool(escort) and index == len(loads) + bool(fighter)
            expected_uid = fighter if interceptor else escort if escort_change else loads[index].get("unit_id")
            kind = "interception" if interceptor else "escort" if escort_change else operation
        if not isinstance(change, dict) or not isinstance(uid := change.get("unit_id"), str) or uid in seen or expected_uid != uid:
            raise ValueError("Supply flights require distinct aircraft and reviewed ratings.")
        seen.add(uid)
        before, after = change.get("before"), change.get("after")
        if not isinstance(before, dict) or before.get("unit_id") != uid:
            raise ValueError("Invalid aircraft snapshot for supply flight.")
        base = before.get("air_base")
        prior = before.get("last_air_mission") or {}
        mission = {"kind": kind, "player_turn": window[:2]}
        base_site = field_site(before.get("hex_key"), canonical_key, hexes)
        if (not valid_setup_location(base) or base["kind"] != "airbase"
                or not interceptor and base_site != origin or field_site(base.get("hex_key"), canonical_key, hexes) != base_site
                or before.get("mission") or not isinstance(prior, dict) or prior.get("player_turn") == window[:2]):
            raise ValueError("Supply aircraft must return to their departure base and spend their mission.")
        if interceptor:
            outcomes = [hit["return fire"]]
        elif escort_change:
            outcomes = [hit["interception"]]
        else:
            outcomes = [hit["aa"]] if escort else [hit["interception"], hit["aa"]]
        steps = route_losses.get(uid, 0) if contact_route is not None else sum(int(result[0]) for result in outcomes if result[0].isdigit())
        permitted = {"active_face", "face_assignment", "image_path"} if steps == 1 else set()
        expected = {**before, "last_air_mission": mission}
        if (after is None and steps == 0 or after is not None and (
                not isinstance(after, dict) or steps >= 2 or steps == 1 and after.get("active_face") == before.get("active_face")
                or any(after.get(key) != expected.get(key) for key in after.keys() | expected.keys() if key not in permitted))):
            raise ValueError("Aircraft losses and mission snapshots must match the rolled defense results.")
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[uid]
            after = restore_units([after], canonical_key, hexes)[uid] if after is not None else None
        checked.append({**change, "before": before, "after": after})
    if defense is not None:
        survived = checked[0]["after"] is not None
        if ((not survived or defense["returned"]) and attempted
                or survived and sent != attempted or not survived and sent != planned):
            raise ValueError("Supply cargo must reflect the aircraft's return, reduction, or destruction.")
    if contact_route is not None and (checked[0]["after"] is not None or attempted) and sent != attempted:
        raise ValueError("Return-leg damage must preserve the cargo already dropped.")
    return {**row, "origin": list(origin), "destination": list(destination), "rolls": rolls, "counter_changes": checked}


def validate_infantry_air_stock(row, canonical_key=tuple, hexes=None):
    if (not isinstance(row, dict) or row.get("side") not in ("axis", "allied")
            or row.get("operation") not in ("stage", "release")
            or any(not isinstance(row.get(field), str) or not row[field].strip()
                   for field in ("nation", "service", "theatre", "ruling")) or to_fraction(row.get("amount")) <= 0):
        raise ValueError("Record the Infantry SRP theatre, amount and location evidence.")
    validate_collapse_check({"player_turn": row.get("player_turn"), "u3_rolls": 0})
    return {**row, "site": list(field_site(row.get("site"), canonical_key, hexes))}


def validate_facility_snapshots(changes, canonical_key, hexes, *, allow_unchanged=False, allow_arrival=False):
    if not isinstance(changes, list):
        raise ValueError("Expected reviewed counter changes.")
    result, seen = [], set()
    for change in changes:
        if not isinstance(change, dict) or not isinstance(uid := change.get("unit_id"), str) or uid in seen:
            raise ValueError("Facility actions must affect distinct counters.")
        seen.add(uid)
        before, after = change.get("before"), change.get("after")
        if ((before is not None or not allow_arrival or after is None)
                and (not isinstance(before, dict) or before.get("unit_id") != uid)
                or before == after and not allow_unchanged
                or after is not None and (not isinstance(after, dict) or after.get("unit_id") != uid)):
            raise ValueError("Invalid facility counter snapshots.")
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[uid] if before is not None else None
            after = restore_units([after], canonical_key, hexes)[uid] if after is not None else None
        result.append({**change, "before": before, "after": after})
    return result


def validate_facility_review(row, canonical_key=tuple, hexes=None, *, allow_unchanged=False, allow_arrival=False):
    if not isinstance(row, dict) or not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
        raise ValueError("Record facility or route evidence.")
    window = row.get("window")
    if not isinstance(window, list) or len(window) != 3 or not isinstance(window[2], str):
        raise ValueError("Invalid facility action phase.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    return window, validate_facility_snapshots(row.get("counter_changes"), canonical_key, hexes,
                                               allow_unchanged=allow_unchanged, allow_arrival=allow_arrival)


def validate_air_qm_assignment(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes, allow_unchanged=True)
    site = tuple(field_site(row.get("site"), canonical_key, hexes))
    marker, lift = row.get("marker"), row.get("lift")
    operation = row.get("operation")
    displaced = row.get("displaced", {})
    if (window[2] != AIR_RETURN or row.get("side") not in SIDES or operation not in ("form", "release")
            or not isinstance(marker, str) or not changes or changes[0]["unit_id"] != marker
            or not isinstance(lift, dict) or operation == "form" and not lift
            or not isinstance(displaced, dict) or operation == "release" and displaced
            or set(lift) & displaced.keys() or marker in displaced
            or set(lift) | displaced.keys() != {change["unit_id"] for change in changes[1:]}
            or any(to_fraction(amount) <= 0 for amount in lift.values())):
        raise ValueError("Invalid Air Quartermaster assignment roster.")
    if "river_access" in row:
        access = row["river_access"]
        if (operation != "form" or not isinstance(access, dict)
                or not isinstance(access.get("nation"), str) or not access["nation"].strip()
                or not isinstance(feeders := access.get("feeders"), list) or not feeders
                or any(not isinstance(uid, str) or not uid or uid == marker or uid in lift for uid in feeders)
                or len(set(feeders)) != len(feeders) or access.get("water_qm") not in feeders
                or not isinstance(water := access.get("water_link"), list) or not 1 <= len(water) <= 7):
            raise ValueError("Record the supplying terminal, feeder chain and reviewed non-river stretch for formation.")
        source = list(field_site(access.get("source"), canonical_key, hexes))
        water = [list(field_site(key, canonical_key, hexes)) for key in water]
        if len(set(map(tuple, water))) != len(water):
            raise ValueError("Use distinct hexes in the reviewed non-river stretch.")
        row = {**row, "river_access": {**access, "source": source, "water_link": water}}
    if "regional_rail_access" in row:
        from rules.supply_profiles import validate_regional_rail_approach

        rail = validate_regional_rail_approach(row["regional_rail_access"],
                                               lambda key: field_site(key, canonical_key, hexes))
        feeders = rail.get("feeders")
        if (operation != "form" or not isinstance(rail.get("nation"), str) or not rail["nation"].strip()
                or not isinstance(feeders, list) or not feeders
                or any(not isinstance(uid, str) or not uid or uid == marker or uid in lift for uid in feeders)
                or len(set(feeders)) != len(feeders)):
            raise ValueError("Record the upstream Quartermaster chain for formation by regional railway.")
        source = list(field_site(rail["source"], canonical_key, hexes)) if "source" in rail else rail["path"][0]
        handoffs = rail.get("handoffs", [])
        if not isinstance(handoffs, list):
            raise ValueError("Record the railway handoffs used to reach the supplying airbase.")
        normalized_handoffs, receivers = [], []
        for handoff in handoffs:
            step = validate_regional_rail_approach(handoff, lambda key: field_site(key, canonical_key, hexes))
            receiver = step.get("receiver")
            if (receiver not in feeders[1:] or receiver in receivers
                    or (step["network"], step["gauge"]) != (rail["network"], rail["gauge"])):
                raise ValueError("Use distinct receiving Quartermasters on the formation route's committed railway.")
            receivers.append(receiver)
            normalized_handoffs.append(step)
        if (receivers != [uid for uid in feeders if uid in receivers]
                or source != rail["path"][0] and (not normalized_handoffs or normalized_handoffs[0]["path"] != rail["path"])):
            raise ValueError("Record the order and supplying terminal of the formation railway handoffs.")
        if (river := row.get("river_access")) and (river["source"] != source or river["feeders"] != feeders
                                                or river["nation"] != rail["nation"]):
            raise ValueError("Use the same supplying terminal and feeder chain for the railway and river crossing.")
        if "source" in rail:
            rail["source"] = source
        if "handoffs" in rail:
            rail["handoffs"] = normalized_handoffs
        row = {**row, "regional_rail_access": rail}
    normalized = {}
    for index, change in enumerate(changes):
        based, held = change["before"], change["after"]
        if (uid := change["unit_id"]) in displaced:
            review = displaced[uid]
            if (not isinstance(review, dict) or tuple(based.get("hex_key") or ()) != site
                    or tuple((based.get("air_base") or {}).get("hex_key") or ()) != site or based.get("mission")):
                raise ValueError("Only based aircraft may be displaced during Air Quartermaster emplacement.")
            if held is None:
                if review != {"disposition": "EFT", "combat_credit": False}:
                    raise ValueError("Aircraft unable to transfer enter EFT with zero combat credit.")
                normalized[uid] = review
                continue
            destination = tuple(field_site(review.get("site"), canonical_key, hexes))
            distance = review.get("distance")
            if (destination == site or tuple(held.get("hex_key") or ()) != destination
                    or tuple((held.get("air_base") or {}).get("hex_key") or ()) != destination
                    or type(distance) is not int or not 0 < distance <= to_fraction(review.get("range"))
                    or held.get("last_air_mission") != {"kind": "transfer", "player_turn": window[:2]}
                    or any(value != held.get(key) for key, value in based.items()
                           if key not in {"hex_key", "air_base", "stack_order", "last_air_mission"})):
                raise ValueError("Displacement must preserve the aircraft and record a legal transfer within range.")
            normalized[uid] = {**review, "site": list(destination)}
            continue
        if operation == "release" and index:
            based, held = held, based
        if (not based or not held or based.get("type_id") != held.get("type_id")
                or not (tuple(based.get("hex_key") or ()) == site
                        or index == 0 and operation == "form" and held_by(based, marker))):
            raise ValueError("Air Quartermaster assignments must preserve counter identities at the recorded base.")
        fields = {"hex_key", "off_map_location", "air_base", "stack_order"}
        if any(based.get(key) != held.get(key) for key in (based.keys() | held.keys()) - fields):
            raise ValueError("Air Quartermaster assignments cannot modify a counter's other ratings or state.")
        if index and (tuple((based.get("air_base") or {}).get("hex_key") or ()) != site
                      or not held_by(held, marker) or held.get("air_base") or based.get("mission")):
            raise ValueError("Assign landed aircraft to the recorded Air Quartermaster holding box.")
        if index == 0 and (operation == "form" and tuple(held.get("hex_key") or ()) != site
                           or operation == "release" and not held_by(held, marker)):
            raise ValueError("The Air Quartermaster must remain at the base or enter its holding box on release.")
    return {**row, "site": list(site), "counter_changes": changes,
            **({"displaced": normalized} if displaced else {})}


def validate_air_qm_interdiction(row, canonical_key=tuple, hexes=None, *, fighters=False):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = tuple(field_site(row.get("site"), canonical_key, hexes))
    marker, recipients, losses = row.get("marker"), row.get("recipients"), row.get("losses")
    sources, rolls, aircraft = row.get("sources", {}), row.get("rolls"), row.get("aircraft")
    flights = row.get("flights", {}) if fighters else {}
    if (row.get("side") not in SIDES or not all(isinstance(row.get(field), str) and row[field] for field in ("marker", "delivery_id"))
            or not all(isinstance(value, dict) for value in (recipients, losses, sources))
            or not all(isinstance(uid, str) for uid in (*recipients, *losses, *sources))
            or not isinstance(aircraft, list) or not aircraft or not all(isinstance(uid, str) for uid in aircraft)
            or len(set(aircraft)) != len(aircraft) or not set(losses) <= set(aircraft)
            or not isinstance(flights, dict) or flights.keys() & (set(aircraft) | recipients.keys())
            or set(recipients) & losses.keys()
            or set(recipients) | losses.keys() | flights.keys() != {change["unit_id"] for change in changes}):
        raise ValueError("Record the affected Air Quartermaster supply and transport manifests.")
    normalized = {}
    for uid, evidence in sources.items():
        if not isinstance(evidence, dict):
            raise ValueError("Record the light and heavy points from each firing AA counter.")
        light, heavy = map(to_fraction, (evidence.get("light"), evidence.get("heavy")))
        if min(light, heavy) < 0 or light + heavy <= 0:
            raise ValueError("Interdiction AA points must be positive.")
        normalized[uid] = {"site": list(field_site(evidence.get("site"), canonical_key, hexes)),
                           "light": str(light), "heavy": str(heavy)}
    if fighters:
        hits, details = validate_air_qm_flights(row, changes, canonical_key, hexes)
        total_steps = hits
    else:
        hits = area_aa_blocks(normalized)
        if (not hits or not isinstance(rolls, list) or len(rolls) != hits
                or any(validate_roll(roll)["roll_type"] != "1D10" for roll in rolls)):
            raise ValueError("Roll one D10 for each ten adjusted points of interdiction AA.")
        total_steps = area_aa_losses(rolls, len(aircraft), hits)
        details = {"sources": normalized}
    unavailable = row.get("unapplied_steps")
    if type(unavailable) is not int or unavailable < 0:
        raise ValueError("Invalid excess Air Quartermaster transport losses.")
    affected_sp = 0
    used_steps = 0
    for change in changes:
        uid, before, after = change["unit_id"], change["before"], change["after"]
        if uid in flights:
            continue
        if uid in recipients:
            outcome = recipients[uid]
            if not isinstance(outcome, dict) or not isinstance(outcome.get("id"), str):
                raise ValueError("Link each affected ground unit to its original supply delivery.")
            amount = to_fraction(outcome.get("sp"))
            before_status = outcome.get("before")
            offensive_id = outcome.get("offensive_id")
            if "offensive_id" in outcome and (before_status != "Offensive" or not isinstance(offensive_id, str) or not offensive_id):
                raise ValueError("Link the Offensive Supply expenditure that depends on the affected delivery.")
            if before_status == "Offensive":
                status = "U1" if offensive_id else outcome.get("after")
                if not offensive_id and status not in ("General", "E1"):
                    raise ValueError("Restore General Supply or E1 when only the Offensive allocation was interdicted.")
            else:
                status = AA_INTERRUPTED_SUPPLY.get(before_status)
            if (amount <= 0 or not status or outcome.get("after") != status or after is None
                    or tuple(before.get("hex_key") or ()) != site
                    or before.get("ground_supply", {}).get("status") != outcome["before"]
                    or after.get("ground_supply", {}).get("status") != status
                    or after["ground_supply"].get("player_turn") != window[:2]
                    or ("supply_marker" in after if status == "General"
                        else supply_marker_status(validate_supply_marker(after.get("supply_marker"))) != status)
                    or any(before.get(key) != after.get(key) for key in before.keys() | after.keys()
                           if key not in ("ground_supply", "supply_marker", "collapse_check"))):
                raise ValueError("Air Quartermaster interdiction can only change the recorded ground supply status.")
            affected_sp += amount
        else:
            outcome = losses[uid]
            if not isinstance(outcome, dict):
                raise ValueError("Record the transport step loss and surviving lift.")
            steps, lift = outcome.get("steps"), to_fraction(outcome.get("lift"))
            if (type(steps) is not int or not 1 <= steps <= 2 or not held_by(before, marker)
                    or after is None and lift != 0
                    or after is not None and (steps != 1 or lift <= 0 or not held_by(after, marker)
                        or after.get("active_face") == before.get("active_face")
                        or any(before.get(key) != after.get(key) for key in before.keys() | after.keys()
                               if key not in ("active_face", "face_assignment", "image_path")))):
                raise ValueError("Air Quartermaster losses must reduce or remove aircraft in the holding box.")
            used_steps += steps
    if type(row.get("hits")) is not int or row["hits"] != hits or affected_sp > hits or used_steps + unavailable != total_steps:
        raise ValueError("Air Quartermaster interdiction totals must match the attacking strength and rolls.")
    return {**row, **details, "site": list(site), "counter_changes": changes}


def validate_air_qm_flights(row, changes, canonical_key, hexes):
    attacks, escorts = row.get("attackers"), row.get("escorts")
    parts, flights, profiles = row.get("leg_distances"), row["flights"], row.get("profiles")
    contact = field_site(row.get("contact"), canonical_key, hexes)
    if (row["window"][2] != AIR_QM_ATTACK_WINDOW or not isinstance(attacks, list) or not attacks
            or not isinstance(escorts, list) or not all(isinstance(uid, str) for uid in (*attacks, *escorts))
            or len(set(attacks + escorts)) != len(attacks) + len(escorts)
            or not isinstance(profiles, dict) or set(attacks + escorts) != flights.keys() or flights.keys() != profiles.keys()
            or not isinstance(parts, list) or len(parts) != 2 or any(type(distance) is not int or distance <= 0 for distance in parts)):
        raise ValueError("Record distinct fighters at an interior Air Quartermaster contact.")
    formation = row.get("formation")
    if escorts:
        if (not isinstance(formation, dict) or formation.get("profiles") != profiles
                or formation.get("plan") != {"superiority": attacks, "escorts": escorts, "ordered": True}
                or formation.get("fire") != {"return_fire": False, "attack_drm": 0, "reply_drm": 0}):
            raise ValueError("Replay the recorded Air Quartermaster escort engagement.")
        outcomes = replay_engagement(formation, [])
    else:
        if formation is not None:
            raise ValueError("An unescorted Air Quartermaster has no escort engagement.")
        outcomes = {uid: {"steps": profile["steps"], "return": None} for uid, profile in profiles.items()}
    normalized, losses = {}, {}
    for change in changes:
        uid, before, after = change["unit_id"], change["before"], change["after"]
        if uid not in flights:
            continue
        flight = flights[uid]
        origin = field_site(flight.get("origin"), canonical_key, hexes)
        distance, reach = flight.get("distance"), to_fraction(flight.get("range"))
        outcome = outcomes[uid]
        loss = profiles[uid]["steps"] - outcome["steps"]
        role = "interception" if uid in attacks else "escort"
        if (flight.get("side") not in SIDES or (flight["side"] == row["side"]) != (uid in escorts)
                or type(distance) is not int or not 0 <= distance <= reach or (distance == 0) != (origin == contact)
                or profiles[uid].get("distance") != distance or profiles[uid]["steps"] not in (1, 2)
                or tuple(before.get("hex_key") or ()) != tuple(origin)
                or tuple((before.get("air_base") or {}).get("hex_key") or ()) != tuple(origin)
                or (after is None) != (outcome["steps"] == 0)
                or after is not None and (
                    after.get("last_air_mission") != {"kind": role, "player_turn": row["window"][:2]}
                    or (before.get("active_face") != after.get("active_face")) != bool(loss)
                    or any(before.get(key) != after.get(key) for key in before.keys() | after.keys()
                           if key not in ("active_face", "face_assignment", "image_path", "last_air_mission")))):
            raise ValueError("The fighters must match their recorded routes, sorties and escort results.")
        if loss:
            losses[uid] = {"steps": loss, "disposition": "EFT" if row.get("controller") == flight["side"] else "EHT"}
        normalized[uid] = {**flight, "origin": list(origin)}
    strike = {uid: str(to_fraction(profiles[uid]["face" if outcomes[uid]["steps"] == profiles[uid]["steps"] else "reduced"]["attack"]))
              for uid in attacks if outcomes[uid]["steps"] and not outcomes[uid]["return"]}
    lift, roll = to_fraction(row.get("lift")), row.get("strike_roll")
    if (row.get("fighter_losses") != losses or row.get("strike") != strike or lift <= 0
            or (roll is not None) != bool(strike) or roll is not None and validate_roll(roll)["roll_type"] != "1D10"):
        raise ValueError("Only surviving interceptors can roll against the Air Quartermaster.")
    hits = fighter_interdiction_hits(sum(map(to_fraction, strike.values())), lift, roll) if strike else 0
    return hits, {"contact": list(contact), "flights": normalized}


def validate_terminal_qm_carriage(row, canonical_key=tuple, hexes=None):
    river = row.get("river", False) if isinstance(row, dict) else False
    window, changes = validate_facility_review(row, canonical_key, hexes, allow_unchanged=river is True)
    operation = row.get("operation")
    site = field_site(row.get("site"), canonical_key, hexes)
    destination = field_site(row.get("destination"), canonical_key, hexes)
    expected_count = len(changes) == 1 if operation == "release" else len(changes) >= (2 if river else 3)
    if (type(river) is not bool or not expected_count or operation not in ("load", "move", "unload", "release")
            or window[2] != GROUND_WORK
            or row.get("side") not in SIDES or (destination != site) != (operation == "move")):
        raise ValueError("Load, move or unload a Supply Terminal with its carriers during Ground Movement.")
    if any(not change["before"] or not change["after"] or change["before"].get("hex_key") not in (site, list(site))
           or change["after"].get("hex_key") not in (destination, list(destination)) for change in changes):
        raise ValueError("The Supply Terminal and its carriers must move together between the recorded hexes.")
    *carriers, terminal = changes
    before, after = terminal["before"], terminal["after"]
    loaded = after if operation == "load" else before
    manifest = loaded.get(TERMINAL_QM_CARRIAGE)
    if loaded.get(TERMINAL_QM_RIVER, False) != river or terminal_carrier_load(manifest, river=river) < 1:
        raise ValueError("The recorded Quartermasters must provide enough capacity for the terminal.")
    path = row.get("river_path")
    water = row.get("water_link")
    if river and operation == "move":
        if (not isinstance(path, list)
                or any(not isinstance(edge, list) or len(edge) != 2 for edge in path)):
            raise ValueError("Record the reviewed river hexsides used by the carrier group.")
        edges = [tuple(field_site(bank, canonical_key, hexes) for bank in edge) for edge in path]
        if any(a == b for a, b in edges) or len(set(map(frozenset, edges))) != len(edges):
            raise ValueError("Each navigated river hexside must appear once in the route.")

        def connected(leg, start, end):
            if not leg:
                return start == end
            return (start in leg[0] and end in leg[-1]
                    and all(set(a).intersection(b) for a, b in zip(leg, leg[1:])))

        if water is not None:
            split = row.get("river_before")
            if (not isinstance(water, list) or not 1 <= len(water) <= 7
                    or type(split) is not int or not 0 <= split <= len(edges)):
                raise ValueError("Review the non-river stretch and the river legs that meet it.")
            water = [field_site(site, canonical_key, hexes) for site in water]
            valid = (len(set(water)) == len(water) and connected(edges[:split], site, water[0])
                     and connected(edges[split:], water[-1], destination))
        else:
            valid = "river_before" not in row and connected(edges, site, destination)
        if not valid or not 1 <= len(edges) + 2 * len(water or ()) <= 120:
            raise ValueError("River terminal transport needs a continuous route from origin to destination.")
        path = [[list(bank) for bank in edge] for edge in edges]
    elif path is not None or water is not None or "river_before" in row:
        raise ValueError("Only a River Quartermaster move records a river journey.")
    if operation == "release":
        interrupted = row.get("interrupted")
        if (not isinstance(interrupted, list) or not interrupted
                or any(not isinstance(uid, str) or uid not in manifest for uid in interrupted)
                or len(set(interrupted)) != len(interrupted)
                or after != {key: value for key, value in before.items()
                             if key not in (TERMINAL_QM_CARRIAGE, TERMINAL_QM_RIVER)}):
            raise ValueError("Release the packed terminal in place after a recorded carrier interruption.")
        return {**row, "site": list(site), "destination": list(destination), "counter_changes": changes}
    if set(manifest) != {carrier["unit_id"] for carrier in carriers}:
        raise ValueError("The recorded Quartermasters must provide enough capacity for the terminal.")
    expected = dict(before)
    if operation == "load":
        if TERMINAL_QM_CARRIAGE in before:
            raise ValueError("The terminal is already loaded.")
        expected[TERMINAL_QM_CARRIAGE] = manifest
        if river:
            expected[TERMINAL_QM_RIVER] = True
    elif operation == "unload":
        expected.pop(TERMINAL_QM_CARRIAGE)
        expected.pop(TERMINAL_QM_RIVER, None)
    else:
        expected.update(hex_key=after["hex_key"], stack_order=after["stack_order"])
    if after != expected:
        raise ValueError("This transport action changed unrelated Supply Terminal state.")
    for carrier in carriers:
        before, after = carrier["before"], carrier["after"]
        prior = before.get("ground_movement", {})
        prior = prior if prior.get("window") == window else {}
        charge = to_fraction(carrier.get("mp"))
        if river and charge != 0:
            raise ValueError("Record River Quartermaster transport by river hexsides.")
        if not river and (charge <= 0 or operation != "move" and charge != 5
                          or prior and prior.get("mode") != "Tactical"):
            raise ValueError("Each carrier uses its Tactical MPs, spending five to load or unload.")
        expected = dict(before)
        if not river:
            expected["ground_movement"] = {**prior, "window": window, "mode": "Tactical",
                                           "spent": str(to_fraction(prior.get("spent", 0)) + charge)}
        if operation == "move":
            expected.update(hex_key=after["hex_key"], stack_order=after["stack_order"])
        if after != expected:
            raise ValueError("Record each carrier's position and applicable movement expenditure.")
    return {**row, "site": list(site), "destination": list(destination), "counter_changes": changes,
            **({"river_path": path} if path is not None else {}),
            **({"water_link": [list(site) for site in water]} if water is not None else {})}


def validate_fortification_status(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    operation, uid = row.get("operation"), row.get("battery_id")
    if row.get("side") not in SIDES or not isinstance(uid, str) or not uid:
        raise ValueError("A fortification action requires a battery and side.")
    if operation != "capture" and "ownership_changes" in row:
        raise ValueError("Only a captured battery can record an ownership change.")
    if operation == "naval_hits":
        if type(row.get("hits")) is not int or row["hits"] < 1 or changes:
            raise ValueError("Record a positive number of resolved naval bombardment hits.")
    elif operation == "bombing":
        if changes or window[2] != GROUND_WORK:
            raise ValueError("Record coastal-defense bombing during Non-CAS Air Missions.")
        mission, delivered = row.get("mission"), row.get("delivered")
        if "bombing_hits" in row:
            hits = row["bombing_hits"]
            if ({"basis", "levels", "duration"} & row.keys() or type(hits) is not int
                    or hits != bombing_hits(mission, delivered)):
                raise ValueError("Recorded bombing hits must match the mission and delivered points.")
        elif (row.get("levels"), row.get("duration")) != legacy_bombing_suppression(mission, delivered, row.get("basis")):
            raise ValueError("Saved bombing suppression must match its recorded basis and delivered points.")
    elif operation == "repair":
        if (window[2] != GROUND_WORK or len(changes) != 1 or row.get("weather") not in ("G", "P", "S")
                or type(row.get("mud")) is not bool):
            raise ValueError("Repair a battery with one engineer during Ground Movement.")
        cost = Fraction(1, 2) * (2 if row["weather"] == "S" else 1) * (2 if row["mud"] else 1)
        before, after = changes[0]["before"], changes[0]["after"]
        prior = (before or {}).get("ground_movement", {})
        prior = prior if prior.get("window") == window else {}
        movement = {**prior, "window": window, "mode": "Tactical", "spent": str(to_fraction(prior.get("spent", 0)) + cost)}
        if (not before or tuple(before["hex_key"]) != site or after != {**before, "ground_movement": movement}
                or to_fraction(row.get("mp")) != cost):
            raise ValueError("Rail-equivalent repair spends the reviewed engineer's MPs in place.")
    elif operation == "port_supply":
        isolated, start, allocations = row.get("isolated"), row.get("isolated_since"), row.get("allocations")
        if (window[2] not in ("initial_supply_and_events", "initial_administration") or type(isolated) is not bool
                or (type(start) is not int or not 1 <= start <= window[0] if isolated else start is not None)
                or not isinstance(allocations, dict) or any(not isinstance(member, str) or not member for member in allocations)):
            raise ValueError("Record the port fort's isolation and any General Supply allocations.")
        grace = row.get("special_supply", isolated and window[0] < start + 6)
        if type(grace) is not bool or grace and (not isolated or window[0] >= start + 6):
            raise ValueError("Special General Supply is available during the first six isolated turns.")
        if grace:
            supplied = {member: to_fraction(points) for member, points in allocations.items()}
            if (supplied.pop(uid, None) != 0 or sum(supplied.values()) > 2
                    or any(points <= 0 for points in supplied.values())):
                raise ValueError("During the six-turn allowance a port fort supplies itself plus at most 2 SP.")
        elif allocations:
            raise ValueError("The fort's special supply allowance is unavailable.")
        if isolated and not grace:
            roll = validate_roll(row.get("roll"))
            flags = [row.get(key) for key in ("all_full", "code_b", "adverse", "surrender")]
            if roll["roll_type"] != "1D10" or any(type(flag) is not bool for flag in flags):
                raise ValueError("Record the surround, bomber, weather or enemy division findings and Success roll.")
            surrounded, bombed, adverse, result = flags
            if result != (surrounded and roll["value"] + int(bombed) + int(adverse) >= 7):
                raise ValueError("The port fort surrender must match the reviewed Success Table result.")
        elif any(key in row for key in ("roll", "surrender")):
            raise ValueError("A fort with General Supply does not roll for surrender.")
        if changes and (not row.get("surrender") or any(
                not change["before"] or tuple(change["before"]["hex_key"]) != site or change["after"] is not None
                for change in changes)) or row.get("surrender") and uid not in {change["unit_id"] for change in changes}:
            raise ValueError("A surrendered port fort and garrison are removed together.")
    elif operation == "capture":
        occupier = row.get("occupier")
        if (not isinstance(occupier, str) or not occupier or occupier == uid or len(changes) != 1
                or changes[0]["unit_id"] != uid or not changes[0]["before"] or changes[0]["after"] is not None
                or tuple(changes[0]["before"]["hex_key"]) != site):
            raise ValueError("Record the opposing occupier and remove only the battery at this site.")
        if "ownership_changes" in row:
            owners = validate_ownership_changes(row["ownership_changes"], canonical_key, hexes)
            if (len(owners) != 1 or tuple(owners[0]["key"]) != site or owners[0]["after"] not in SIDES
                    or owners[0]["after"] == row["side"]):
                raise ValueError("Battery capture may transfer only its hex to the opposing side.")
            row = {**row, "ownership_changes": owners}
    else:
        raise ValueError("Unknown fortification operation.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_formation_change(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict):
        raise ValueError("Invalid formation change.")
    site = field_site(row.get("site"), canonical_key, hexes)
    operation, window, formation = row.get("operation"), row.get("window"), row.get("formation")
    if (not isinstance(window, list) or len(window) != 3 or window[2] not in FORMATION_PHASES.get(operation, ())
            or row.get("side") not in ("axis", "allied") or not str(row.get("ruling") or "").strip()):
        raise ValueError("Review the formation's authority and timing.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    raw = row.get("counter_changes")
    if (not isinstance(raw, list) or len(raw) < 3 or any(not isinstance(item, dict) for item in raw)
            or raw[0].get("unit_id") != formation):
        raise ValueError("A formation event needs the parent and all participating counters.")
    changes, seen = [], set()
    shapes = {"split": ((True, False), (False, True)), "reassemble": ((False, True), (True, False)),
              "assemble_arko": ((True, True), (True, False)), "disassemble_arko": ((True, True), (False, True))}
    for index, item in enumerate(raw):
        uid = item.get("unit_id")
        if not isinstance(uid, str) or not uid or uid in seen:
            raise ValueError("Formation counter identities must be distinct.")
        seen.add(uid)
        snapshots = [item.get("before"), item.get("after")]
        if tuple(snapshot is not None for snapshot in snapshots) != shapes[operation][int(index != 0)]:
            raise ValueError("Formation snapshots do not match the operation.")
        for i, snapshot in enumerate(snapshots):
            if snapshot is None:
                continue
            if not isinstance(snapshot, dict) or snapshot.get("unit_id") != uid or tuple(snapshot.get("hex_key") or ()) != site:
                raise ValueError("All formation counter snapshots must match the selected hex.")
            if hexes is not None:
                snapshots[i] = restore_units([snapshot], canonical_key, hexes)[uid]
        changes.append({**item, "before": snapshots[0], "after": snapshots[1]})
    if operation in ("split", "reassemble"):
        field = "after" if operation == "split" else "before"
        children = [change[field] for change in changes[1:]]
        if (type(row.get("fixed")) is not bool or row.get("component_types") != [child["type_id"] for child in children]
                or any(child.get("breakdown_parent") != formation for child in children)):
            raise ValueError("Division components must match the recorded breakdown box.")
    elif len(changes) != 3 or changes[0]["before"]["type_id"] != changes[0]["after"]["type_id"]:
        raise ValueError("Arko assembly changes the face on one of three battalions.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_formation_history(entries):
    active, fixed = {}, {}
    for entry in entries:
        if entry["kind"] != FORMATION_EVENT:
            if active:
                for change in counter_changes(entry):
                    uid = change["unit_id"]
                    if active.get(uid, (None,))[0] == "assemble_arko" and change["before"] and change["after"] is None:
                        del active[uid]
            continue
        row = entry["payload"]
        uid, operation = row["formation"], row["operation"]
        participants = [change["unit_id"] for change in row["counter_changes"]]
        types = row.get("component_types")
        if operation in ("split", "assemble_arko"):
            if uid in active:
                raise ValueError("Finish the existing breakdown or Arko assembly before opening another box.")
            if operation == "split":
                if uid in fixed and (not row["fixed"] or sorted(types) != fixed[uid]):
                    raise ValueError("Use the division's fixed OB breakdown components.")
                if row["fixed"]:
                    fixed[uid] = sorted(types)
            active[uid] = operation, participants
        elif active.pop(uid, None) != ({"reassemble": "split", "disassemble_arko": "assemble_arko"}[operation], participants):
            raise ValueError("Only the corresponding held formation and original components can close the box.")


def validate_engineering_work(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    operation = row.get("operation")
    if operation not in WORK_OPERATIONS or row.get("side") not in ("axis", "allied"):
        raise ValueError("Invalid engineering operation or side.")
    if "construction_freezing_turns" in row and (operation not in MP_CONSTRUCTION_OPERATIONS
            or type(row["construction_freezing_turns"]) is not int or row["construction_freezing_turns"] < 0):
        raise ValueError("Record the consecutive Freezing turns for MP-funded construction only.")
    bai_cost = engineering_bai_cost(row.get("bai_level", 0))
    if operation in RIVER_HQ_OPERATIONS:
        if row["side"] != "axis" or not isinstance(row.get("river"), str) or not row["river"].strip():
            raise ValueError("Identify the Axis scenario's supported river.")
        if operation == "review_river_hq":
            reaches = row.get("reaches")
            if changes or not isinstance(reaches, list) or not reaches or any(
                    not isinstance(edge, list) or len(edge) != 2 for edge in reaches):
                raise ValueError("Confirm the river's reviewed navigation reaches.")
            reaches = [[list(field_site(key, canonical_key, hexes)) for key in edge] for edge in reaches]
            if any(a == b for a, b in reaches) or list(site) not in reaches[0]:
                raise ValueError("A reviewed reach must start at the designated port.")
            return {**row, "site": list(site), "reaches": reaches, "counter_changes": []}
        uid = row.get("hq")
        if window[2] != "initial_administration" or not isinstance(uid, str) or not uid:
            raise ValueError("Emplace or pack the reviewed HQ during Initial Administration.")
        flip = operation == "complete_river_hq" or operation == "pack_river_hq" and changes
        if flip:
            if len(changes) != 1 or changes[0]["unit_id"] != uid:
                raise ValueError("Change only the recorded HQ's face.")
            before, after = changes[0]["before"], changes[0]["after"]
            face = "back" if operation == "complete_river_hq" else "front"
            if (not after or tuple(after["hex_key"]) != site or before.get("active_face") == face or after.get("active_face") != face
                    or any(before.get(field) != after.get(field) for field in before.keys() | after.keys()
                           if field not in ("active_face", "image_path", "face_assignment"))):
                raise ValueError("Emplacement must use the reviewed operational face in the selected port.")
        elif changes:
            raise ValueError("Starting a project records the HQ in place.")
        return {**row, "site": list(site), "counter_changes": changes}
    if operation in SUPPORT_OPERATIONS:
        if changes:
            raise ValueError("An engineer commitment records the assigned counters without moving them.")
        if operation == "release_engineer_support":
            if not isinstance(row.get("support_id"), str) or not row["support_id"]:
                raise ValueError("Choose a previous engineer assignment to release.")
            return {**row, "site": list(site), "counter_changes": []}
        end = field_site(row.get("end"), canonical_key, hexes) if operation == "support_bridge_loc" else None
        from rules.engineer_support import MUD_AIRBASE_PHASES, MUD_AIRBASE_SUPPORT

        phases = MUD_AIRBASE_PHASES if operation == MUD_AIRBASE_SUPPORT else ("initial_supply_and_events", "initial_administration")
        if (end == site or end is None and window[2] not in phases
                or not isinstance(row.get("engineers"), list) or not row["engineers"]):
            raise ValueError("Record the working bridge banks or the owning Initial Phase assignment.")
        members, seen = [], set()
        for member in row["engineers"]:
            if (not isinstance(member, dict) or not isinstance(uid := member.get("unit_id"), str) or not uid
                    or uid in seen or member.get("kind") not in (*CONSTRUCTION, "Port Engineer")
                    or to_fraction(member.get("sp")) <= 0):
                raise ValueError("Each commitment needs a distinct reviewed engineer with positive SP.")
            key = field_site(member.get("site"), canonical_key, hexes)
            if key not in (site, end):
                raise ValueError("An assigned engineer must occupy a working hex.")
            seen.add(uid)
            members.append({**member, "site": list(key)})
        if type(row.get("capacity")) is not int or row["capacity"] != support_points(operation, members):
            raise ValueError("The reviewed allowance must match the assigned engineers.")
        return {**row, "site": list(site), "engineers": members, "counter_changes": [],
                **({"end": list(end)} if end else {})}
    if row.get("labour") not in (None, "civilian", "slave") or row.get("labour") == "slave" and operation not in (
            "build_airfield", "build_airstrip", "upgrade_road"):
        raise ValueError("Invalid reviewed labour assistance.")
    review = operation in ("review_bridge", "register_road", "rebuild_bridge", "review_naval_facility", "record_factory_hits",
                           "record_naval_facility_hits", "record_port_hits",
                           BRIDGE_SABOTAGE)
    demolition = operation == "demolish_bridge"
    phases = (GROUND_WORK, "pursuit_movement", "reaction_movement") if demolition else (GROUND_WORK,)
    if review and changes or not review and (window[2] not in phases or not changes):
        raise ValueError("Only working engineers spend MPs during Ground Movement.")
    ship_repair = None
    if operation == "repair_river_qm":
        if len(changes) < 2 or row.get("labour"):
            raise ValueError("River Quartermaster repairs require construction engineers and one damaged counter.")
        *changes, ship_repair = changes
        before = ship_repair["before"]
        if (tuple(before["hex_key"]) != site or not ship_repair["after"]
                or river_qm_damage(before, to_fraction(row.get("rqm_capacity")), -1) != ship_repair["after"]):
            raise ValueError("Repair exactly one hit on the River Quartermaster at the project site.")
    if "glider_landing" in row and (operation != "build_airstrip" or "end" in row or len(changes) != 1
                                    or not isinstance(row["glider_landing"], str) or not row["glider_landing"]):
        raise ValueError("An immediate airstrip must name its glider landing and one engineer at the site.")
    end = None
    if operation in ("register_road", "upgrade_road", *BRIDGE_OPERATIONS) or operation == "build_airstrip" and "end" in row:
        end = field_site(row.get("end"), canonical_key, hexes)
        if end == site:
            raise ValueError("An engineering edge needs two different hexes.")
    progress = Fraction(0)
    for change in changes:
        before, after = change["before"], change["after"]
        amount, rate = to_fraction(change.get("mp")), to_fraction(change.get("rate"))
        if ship_repair and rate != 6 + bai_cost:
            raise ValueError("River Quartermaster repairs cost six Tactical MPs per hit, plus interdiction.")
        prior = before.get("ground_movement", {})
        prior = prior if prior.get("window") == window else {}
        spent = to_fraction(prior.get("spent", 0))
        movement = after.get("ground_movement", {}) if after else {}
        modes = {GROUND_WORK: ("Tactical",), "pursuit_movement": ("Pursuit", "Road Pursuit"),
                 "reaction_movement": ("Reaction",)}
        mode = movement.get("mode")
        if (tuple(before["hex_key"]) not in (site, end) or amount < 1 or rate <= 0
                or mode not in modes.get(window[2], ()) or prior and mode != prior["mode"]
                or after != {**before, "ground_movement": {**prior, "window": window, "mode": mode, "spent": str(spent + amount)}}):
            raise ValueError("Engineering must spend at least one Tactical MP per contributing counter in place.")
        progress += amount / rate
    projects = row.get("repair_hits", 1) if operation == "repair_airbase" else 1
    if not review and (type(projects) is not int or projects < 1 or progress != projects):
        raise ValueError("Fund the recorded number of complete engineering jobs.")
    if operation in ("register_road", "upgrade_road") and row.get("stage") not in ROAD_STAGES:
        raise ValueError("Select a recognized road stage.")
    if operation in BRIDGE_OPERATIONS:
        if (row.get("bridge_class") not in ("minor", "major", "soviet_major")
                or type(row.get("hits")) is not int or not 0 <= row["hits"] <= (1 if row["bridge_class"] == "minor" else 3)
                or type(row.get("connected")) is not bool or not isinstance(row.get("rail_lines"), list)
                or any(line not in RAIL_TYPES for line in row["rail_lines"])
                or operation not in ("review_bridge", "demolish_bridge")
                and (type(row.get("prior_hits")) is not int or type(row.get("prior_connected")) is not bool)
                or "available_hits" in row and (type(row["available_hits"]) is not int or not 0 <= row["available_hits"] <= 3
                                                 or type(row.get("available_connected")) is not bool)):
            raise ValueError("Review the bridge class, hits and rail connection.")
        if demolition and (len(changes) != 1 or changes[0]["mp"] != 1 or row["connected"]
                           or row["hits"] != (1 if row["bridge_class"] == "minor" else 3)):
            raise ValueError("A ground counter spends 1 MP to destroy its bridge.")
        if operation == BRIDGE_SABOTAGE:
            roll = validate_roll(row.get("roll"))
            dmg_limit = 1 if row["bridge_class"] == "minor" else 3
            if (window[2] not in ("combat_declare_all_attacks", "combat_cas_and_carpet_bombing",
                                  "combat_isolation_check", "combat_resolution")
                    or not isinstance(row.get("unit_id"), str) or not row["unit_id"]
                    or roll["roll_type"] != "1D10" or type(row.get("drm")) is not int
                    or type(row.get("success")) is not bool
                    or row["success"] != (roll["value"] + row["drm"] >= 7)
                    or not 0 <= row["prior_hits"] < dmg_limit
                    or row["hits"] != (dmg_limit if row["success"] else row["prior_hits"])
                    or row["connected"] != (not row["success"] and row["prior_connected"])):
                raise ValueError("Bridge sabotage must match the recorded Combat Phase Success Table result.")
        if operation == "rebuild_bridge":
            if (window[2] != "initial_administration" or row.get("duration") not in (6, 40)
                    or type(row.get("elapsed")) is not int or not 0 <= row["elapsed"] <= row["duration"]
                    or not isinstance(row.get("engineers"), list) or not row["engineers"]
                    or any(not isinstance(uid, str) for uid in row["engineers"])):
                raise ValueError("Record a timed rebuild and engineer assignment in Initial Administration.")
        if operation == "reconnect_bridge" and "roll" in row:
            roll = validate_roll(row["roll"])
            if roll["roll_type"] != "1D10" or row["connected"] != (roll["value"] >= 7):
                raise ValueError("A construction engineer's reconnection must follow the Success Table roll.")
    if operation in ("build_airfield", "build_airstrip"):
        before, after = row.get("before_base"), row.get("after_base")
        delta = (2 if (before or {}).get("strip") else 3) if operation == "build_airfield" else 1
        intrinsic = row.get("starting_airport_capacity", 0)
        if (type(intrinsic) is not int or intrinsic not in (0, 1, 3, 6)
                or intrinsic and (before is not None or operation != "build_airfield")
                or not isinstance(after, dict) or after.get("side") != row["side"]
                or "glider_landing" in row and after.get("strip") is not True
                or after.get("capacity") != (before or {}).get("capacity", 0) + delta + intrinsic
                or after.get("hits") != (before or {}).get("hits", 0)):
            raise ValueError("Record the capacity and condition of the new air works.")
    if operation == "repair_airbase":
        before, after = row.get("before_base"), row.get("after_base")
        if (not isinstance(before, dict) or not isinstance(after, dict)
                or before["side"] != row["side"] or before["hits"] < projects
                or after != {**before, "base": after.get("base"), "hits": before["hits"] - projects,
                             "engineering_repairs": [*before.get("engineering_repairs", []),
                                                     *({"window": window[:2], "side": row["side"]} for _ in range(projects))]}):
            raise ValueError("Airbase repairs become available the following owning Player Turn.")
    if "after_base" in row:
        base = row["after_base"]
        descriptor = base.get("base")
        if not valid_setup_location(descriptor) or field_site(descriptor.get("hex_key"), canonical_key, hexes) != site:
            raise ValueError("Engineering needs the matching on-map airbase descriptor.")
        operational_air_capacity(base["capacity"], base["hits"])
    if operation in FACILITY_WORK:
        facility = row.get("facility")
        if facility not in NAVAL_ENGINEERING_FACILITIES:
            raise ValueError("Review the correct separate naval engineering target.")
        if operation == "review_naval_facility":
            capacity = row.get("capacity")
            printed = {"Shipbuilding centre": [(24, 24)], "Shipyard": [(12, 12), (6, 6), (6, 1)],
                       "Naval dockyard": [(6, 0)], "Naval base": [(12, 0)], "Magazine": [(0, 0)]}
            if (not isinstance(capacity, list) or len(capacity) != 2 or tuple(capacity) not in printed[facility]
                    or type(row.get("facility_hits")) is not int or row["facility_hits"] < 0):
                raise ValueError("Check the printed facility's repair/build capacity and starting damage against C16 p10.")
        if operation == "record_naval_facility_hits" and (type(row.get("facility_hits")) is not int or row["facility_hits"] < 1):
            raise ValueError("Record positive resolved hits against this naval facility alone.")
        if "damage_type" in row and (operation != "repair_naval_facility" or row["damage_type"] not in ("ordinary", "bombing")):
            raise ValueError("Choose the type of damage removed by an eligible naval facility repair.")
    if operation == "record_port_hits" and (type(row.get("port_hits")) is not int or row["port_hits"] < 1):
        raise ValueError("Record positive resolved hits against the port alone.")
    if operation in INDUSTRIAL_WORK:
        ids = row.get("factory_ids")
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 2 or any(not isinstance(uid, str) or not uid for uid in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError("Record distinct, identified factories.")
        if operation == "record_factory_hits" and (len(ids) != 1 or type(row.get("factory_hits")) is not int
                                                    or row["factory_hits"] < 1):
            raise ValueError("Record positive production hits against one reviewed factory.")
        if operation == "repair_factory" and (not isinstance(row.get("factory_work"), list)
                                               or len(row["factory_work"]) != len(ids) or len(changes) != 1
                                               or any(type(work) is not int or work not in (1, 2) for work in row["factory_work"])):
            raise ValueError("Factory repair must record the completed work of one full engineer allowance.")
    if ship_repair:
        changes.append(ship_repair)
    return {**row, "site": list(site), **({"end": list(end)} if end else {}), "counter_changes": changes}


def validate_river_move(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes, allow_unchanged=True)
    origin = field_site(row.get("origin"), canonical_key, hexes)
    if (window[2] != RIVER_MOVEMENT_PHASE or len(changes) != 1 or changes[0]["after"] is None
            or changes[0]["unit_id"] != row.get("unit_id")):
        raise ValueError("A river journey must move one counter during Ground Movement.")

    def edge(raw):
        if not isinstance(raw, list) or len(raw) != 2:
            raise ValueError("A river edge needs two different bank hexes.")
        sites = sorted(field_site(site, canonical_key, hexes) for site in raw)
        if sites[0] == sites[1]:
            raise ValueError("A river edge needs two different bank hexes.")
        return sites

    start = edge(row["start_edge"]) if row.get("start_edge") is not None else None
    if start is not None and origin not in start:
        raise ValueError("The starting river edge must border the counter's bank.")
    steps = row.get("steps")
    if not isinstance(steps, list) or not steps or type(row.get("navigation_review")) is not bool:
        raise ValueError("Record the river route and its navigation review.")
    spent = previous_spent = to_fraction(row.get("spent_before"))
    if not 0 <= spent < RIVER_ALLOWANCE:
        raise ValueError("Invalid starting river movement allowance.")
    bank, previous, checked = origin, start, []
    coast_entry = None
    for step in steps:
        if not isinstance(step, dict) or step.get("waterway") not in (*WATERWAYS, *WATER_REACHES):
            raise ValueError("The route must follow river edges or reviewed water reaches.")
        banks = edge(step.get("banks"))
        end = field_site(step.get("bank"), canonical_key, hexes)
        kind = step["waterway"]
        water = kind in WATER_REACHES
        if water:
            if not row["navigation_review"] or bank == end or set(banks) != {bank, end}:
                raise ValueError("Record both ends of an adjacent reviewed water leg.")
            if kind == "Partial Sea" and coast_entry is None:
                if previous is None:
                    raise ValueError("A coastal reach must begin at a navigable river.")
                coast_entry = previous
            elif coast_entry is not None and kind != "Partial Sea":
                raise ValueError("A coastal reach must exit into a navigable river.")
        elif (end not in banks or (previous is None and bank not in banks)
              or (previous is not None and len(set(previous) & set(banks)) != 1)):
            raise ValueError("Consecutive river edges must share a corner and the bank must touch the chosen edge.")
        if not water and coast_entry is not None:
            if coast_entry == banks or end == bank:
                raise ValueError("A coastal reach must exit onto the bank of a different river.")
            coast_entry = None
        levels = step.get("ezoi")
        if not isinstance(levels, list):
            raise ValueError("Record the bank's enemy zone of influence.")
        bai = step.get("bai_level", 0)
        if type(bai) is not int or not 0 <= bai <= 4 or bai and bank == end:
            raise ValueError("BAI river movement charges apply when entering an interdicted hex.")
        cost = river_edge_cost(bank, end, levels, water=water) + BAI_MOVE_COST[bai]
        if cost != to_fraction(step.get("cost")):
            raise ValueError("River movement cost does not match its recorded route.")
        spent += cost
        bank, previous = end, None if water else banks
        checked.append({**step, "banks": [list(site) for site in banks], "bank": list(bank), "cost": str(cost)})
    before, after = changes[0]["before"], changes[0]["after"]
    if (coast_entry is not None or checked[-1]["waterway"] in ("Full Lake", "Partial Sea")
            or spent > RIVER_ALLOWANCE or spent != to_fraction(row.get("spent_after"))
            or field_site(before.get("hex_key"), canonical_key, hexes) != origin
            or field_site(after.get("hex_key"), canonical_key, hexes) != bank
            or {**before, "hex_key": after["hex_key"]} != after):
        raise ValueError("River movement must honor the allowance and preserve the counter's other state.")
    return {**row, "origin": list(origin), "start_edge": [list(site) for site in start] if start else None,
            "steps": checked, "spent_before": str(previous_spent), "spent_after": str(spent), "counter_changes": changes}


def validate_river_ferry(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    station, origin, dest = (field_site(row.get(field), canonical_key, hexes)
                             for field in ("station", "origin", "destination"))
    kind = row.get("kind")
    if (window[2] != RIVER_MOVEMENT_PHASE or kind not in FERRY_COSTS or len(changes) != 1
            or origin == dest or station not in (origin, dest)
            or not isinstance(row.get("unit_id"), str) or not row["unit_id"]
            or changes[0]["unit_id"] == row["unit_id"] or not changes[0]["after"]):
        raise ValueError("A river ferry must move a ground counter across its station's crossing.")
    surcharge, service = FERRY_COSTS[kind]
    spent = to_fraction(row.get("spent_before"))
    base = to_fraction(row.get("base_cost"))
    if (base < 0 or not 0 <= spent <= spent + service <= RIVER_ALLOWANCE
            or to_fraction(row.get("ground_cost")) != base + surcharge
            or to_fraction(row.get("spent_after")) != spent + service):
        raise ValueError("Invalid river ferry movement costs.")
    before, after = changes[0]["before"], changes[0]["after"]
    movement = before.get("ground_movement", {})
    previous = to_fraction(movement["spent"]) if movement.get("window") == window else 0
    final = after.get("ground_movement", {})
    if (field_site(before.get("hex_key"), canonical_key, hexes) != origin
            or field_site(after.get("hex_key"), canonical_key, hexes) != dest
            or final.get("window") != window or final.get("mode") not in MOVEMENT_MODE_MULTIPLIERS
            or movement.get("window") == window and movement["mode"] != final["mode"]
            or to_fraction(final.get("spent")) != previous + base + surcharge
            or {**before, "hex_key": after["hex_key"], "ground_movement": final} != after):
        raise ValueError("The ground counter must retain its other state and spend the crossing's MPs.")
    return {**row, "station": list(station), "origin": list(origin), "destination": list(dest), "counter_changes": changes}


def validate_river_support(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    origin = field_site(row.get("origin"), canonical_key, hexes)
    target = field_site(row.get("target"), canonical_key, hexes)
    ids = row.get("support_ids")
    if (window[2] != RIVER_SUPPORT_PHASE or changes or origin == target or row.get("side") not in ("axis", "allied")
            or not isinstance(row.get("attack_id"), str) or not row["attack_id"]
            or not isinstance(row.get("unit_id"), str) or not row["unit_id"]
            or not isinstance(ids, list) or not ids or any(not isinstance(uid, str) or not uid for uid in ids)
            or len(set(ids)) != len(ids) or row["unit_id"] in ids or row.get("waterway") not in WATERWAYS
            or row.get("factors") != RIVER_SUPPORT_FACTORS or type(row.get("navigation_review")) is not bool):
        raise ValueError("Record two river artillery factors for one eligible flotilla and declared attack.")
    return {**row, "origin": list(origin), "target": list(target), "counter_changes": []}


def validate_river_cargo(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site, station = (field_site(row.get(field), canonical_key, hexes) for field in ("site", "station"))
    operation, carrier, capacity, cargo = (row.get(field) for field in ("operation", "carrier", "capacity", "cargo"))
    if isinstance(cargo, dict) and cargo.get("kind") == "stock":
        validate_port_delivery(row, cargo, unloading=operation == "unload")
        if (window[2] != RIVER_MOVEMENT_PHASE or row.get("side") not in SIDES or operation not in ("load", "unload")
                or not isinstance(carrier, str) or not carrier or type(capacity) is not int or not 0 <= capacity <= 5
                or not isinstance(row.get("stock_id"), str) or not row["stock_id"] or site != station or changes
                or row.get("ownership_changes") or not isinstance(cargo.get("nation"), str) or not cargo["nation"].strip()
                or operation == "load" and cargo_weight(cargo) > capacity):
            raise ValueError("Record one valid RSP supply consignment at the carrier's bank.")
        cargo_weight(cargo)
        return {**row, "station": list(station), "site": list(site), "counter_changes": []}
    if (window[2] != ("combat_resolution" if operation == "withdraw" else RIVER_MOVEMENT_PHASE)
            or row.get("side") not in SIDES or operation not in ("load", "unload", "land", "withdraw")
            or not isinstance(carrier, str) or not carrier or type(capacity) is not int or not 0 <= capacity <= 5
            or len(changes) != 1 or changes[0]["after"] is None or changes[0]["unit_id"] == carrier
            or not isinstance(cargo, dict) or any(type(cargo.get(field)) is not bool for field in ("heavy", "trained", "bonus"))):
        raise ValueError("Record one ground counter on a reviewed river cargo operation.")
    weight = cargo_weight(cargo)
    plan = cargo.get("plan")
    follow = None
    if plan is not None:
        if not isinstance(plan, dict) or not plan.get("follow_through") and weight < to_fraction("1/2"):
            raise ValueError("Invalid amphibious plan.")
        target = field_site(plan.get("target"), canonical_key, hexes)
        turn = plan.get("planned_turn")
        day = plan.get("d_day")
        validate_collapse_check({"player_turn": day, "u3_rolls": 0})
        if plan.get("follow_through") is not None:
            follow = field_site(plan["follow_through"], canonical_key, hexes)
            if follow == target or "planned_turn" in plan:
                raise ValueError("A tactical landing needs a distinct supporting attack and no advance plan.")
        elif not cargo["trained"] and (type(turn) is not int or not 1 <= turn <= day[0] - 6):
            raise ValueError("River assault cargo needs a timely plan or amphibious training.")
        cargo = {**cargo, "plan": {**plan, "target": list(target)}}
        if follow:
            cargo["plan"]["follow_through"] = list(follow)
    before, after = changes[0]["before"], changes[0]["after"]
    embarked, ashore = (after, before) if operation in ("load", "withdraw") else (before, after)
    if (embarked.get("hex_key") is not None or embarked.get("naval_cargo") != shipment_id(carrier)
            or ashore.get("naval_cargo") is not None or field_site(ashore.get("hex_key"), canonical_key, hexes) != site
            or {k:v for k,v in before.items() if k not in ("hex_key", "naval_cargo", "ground_movement", "stack_order", "river_landing")}
            != {k:v for k,v in after.items() if k not in ("hex_key", "naval_cargo", "ground_movement", "stack_order", "river_landing")}):
        raise ValueError("River embarkation must preserve the original counter and unrelated state.")
    owners = row.get("ownership_changes", [])
    if owners:
        owners = validate_ownership_changes(owners, canonical_key, hexes)
    if operation == "withdraw":
        landing = river_landing(before, window)
        if (plan or owners or weight > capacity or not landing.get("follow_through")
                or landing.get("carrier") != carrier or landing.get("station") != list(station)
                or landing.get("target") != list(site) or landing.get("settled")
                or after.get("river_landing") != {**landing, "settled": True}
                or before.get("ground_movement") != after.get("ground_movement")):
            raise ValueError("Tactical withdrawal must return the landed counter to its original carrier.")
    elif operation == "land":
        landing = river_landing(after, window)
        if (not plan or day != window[:2] or target != site or station == site or weight > capacity
                or landing.get("target") != list(site) or landing.get("bonus") != cargo["bonus"]
                or landing.get("follow_through") != (list(follow) if follow else None)
                or follow and (landing.get("carrier") != carrier or landing.get("station") != list(station))
                or type(landing.get("occupied")) is not bool or type(landing.get("no_pursuit")) is not bool
                or after.get("ground_movement", {}).get("window") != window or landing.get("settled")
                or owners and (landing["occupied"] or len(owners) != 1 or tuple(owners[0]["key"]) != site
                               or owners[0]["after"] != row["side"])):
            raise ValueError("The landing must match its combat load, phase, target and capacity.")
    elif (site != station or owners or after.get("river_landing") != before.get("river_landing")
          or (operation == "load" and (weight > capacity or plan and day != window[:2]))
          or ((operation == "unload" or plan is None) and before.get("ground_movement") != after.get("ground_movement"))):
        raise ValueError("Ordinary cargo handling must use the carrier's bank and preserve movement state.")
    if operation == "land" or operation == "load" and plan:
        initial = before.get("ground_movement", {})
        movement = after.get("ground_movement", {})
        mode = movement.get("mode")
        if (movement.get("window") != window or mode not in MOVEMENT_MODE_MULTIPLIERS
                or initial.get("window") == window and initial.get("mode") != mode):
            raise ValueError("Combat loading and landing must use the counter's Ground Movement allowance.")
        spent_before = to_fraction(initial["spent"]) if initial.get("window") == window else 0
        delta = to_fraction(movement.get("spent")) - spent_before
        charge = ASSAULT_HANDLING_MP * MOVEMENT_MODE_MULTIPLIERS[mode]
        short = operation == "land" and landing["no_pursuit"]
        if (short and not 0 <= delta < charge) or (not short and delta != charge):
            raise ValueError("The movement debit must agree with the assault handling cost.")
    return {**row, "station": list(station), "site": list(site), "cargo": cargo,
            "ownership_changes": owners, "counter_changes": changes}


def validate_river_assault_result(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    controlled = row.get("controlled")
    if window[2] != "combat_resolution" or row.get("side") not in SIDES or type(controlled) is not bool or len(changes) != 1:
        raise ValueError("Resolve the river assault's exclusive control at the end of Ground Combat.")
    before, after = changes[0]["before"], changes[0]["after"]
    landing = river_landing(before, window)
    if (not landing or landing.get("settled") or field_site(landing.get("target"), canonical_key, hexes) != site
            or after != ({**before, "river_landing": {**landing, "settled": True}} if controlled else None)):
        raise ValueError("Only the surviving assault counter keeps its settled landing state.")
    owners = row.get("ownership_changes", [])
    if owners:
        owners = validate_ownership_changes(owners, canonical_key, hexes)
    if owners and (not controlled or len(owners) != 1 or tuple(owners[0]["key"]) != site or owners[0]["after"] != row["side"]):
        raise ValueError("Only a successful assault can claim the target hex.")
    return {**row, "site": list(site), "counter_changes": changes, "ownership_changes": owners}


def validate_river_hull(row, canonical_key=tuple, hexes=None, *, damage=False):
    window, changes = validate_facility_review(row, canonical_key, hexes, allow_unchanged=not damage)
    site = field_site(row.get("site"), canonical_key, hexes)
    if (not changes or changes[0]["unit_id"] != row.get("unit_id") or row.get("side") not in SIDES
            or field_site(changes[0]["before"].get("hex_key"), canonical_key, hexes) != site):
        raise ValueError("Record the selected flotilla at its current bank.")
    before, after = changes[0]["before"], changes[0]["after"]
    hits = before.get("naval_hits", 0)
    if type(hits) is not int or not 0 <= hits <= 3:
        raise ValueError("Invalid flotilla hull damage.")
    if damage:
        result = row.get("result")
        if (window[2] != "combat_resolution" or result not in RIVER_GROUND_HITS
                or not isinstance(row.get("attack_id"), str) or not row["attack_id"]):
            raise ValueError("Choose a declared ground battle and its reviewed flotilla damage result.")
        total = hits + RIVER_GROUND_HITS[result]
        if (after != flotilla_after_hits(before, total) or row.get("capacity") != flotilla_capacity(total)
                or any(change["after"] is not None or change["before"].get("hex_key") is not None
                       or change["before"].get("naval_cargo") != shipment_id(row["unit_id"])
                       for change in changes[1:])):
            raise ValueError("Flotilla damage and cargo losses must match the reviewed hull result.")
    else:
        work = row.get("operation")
        if (window[2] != RIVER_REPAIR_PHASE or work not in ("start", "finish") or not hits or len(changes) != 1
                or after != (before if work == "start" else flotilla_after_hits(before, hits - 1))):
            raise ValueError("A flotilla repair removes one hit after a full idle turn.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_river_hull_effect(affected, effect, by_id, *, from_air=False):
    change = by_id.get(affected)
    code, printed, hits = effect.get("code"), effect.get("printed"), effect.get("hits")
    if (not change or not change["before"] or code not in ("RF", "RSP")
            or type(printed) is not int or not 1 <= printed <= 5 or type(hits) is not int or hits < 1):
        raise ValueError("Invalid river hull, shipping capacity or damage.")
    original, after = change["before"], change["after"]
    capacity = printed - original.get("nsp_losses", 0) if code == "RSP" else flotilla_capacity(original.get("naval_hits", 0))
    remaining = max(0, capacity - hits)
    rolls = [validate_roll(roll) for roll in effect.get("cargo_rolls", ())]
    losses = effect.get("cargo_losses")
    if (after != remaining_river_craft(original, code, printed, hits, from_air=from_air)
            or effect.get("before_capacity") != capacity or effect.get("after_capacity") != remaining
            or any(roll["roll_type"] != "1D10" for roll in rolls)
            or not isinstance(losses, list) or any(not isinstance(uid, str) for uid in losses)
            or len(set(losses)) != len(losses)):
        raise ValueError("The river hull and cargo effects do not match the lost lift.")
    for passenger in losses:
        removal = by_id.get(passenger)
        if (not removal or removal["after"] is not None or not removal["before"]
                or removal["before"].get("naval_cargo") != shipment_id(affected) or passenger == affected):
            raise ValueError("A river cargo loss must remove the affected embarked counter once.")
    return {affected, *losses}


def validate_river_operation(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    by_id = {change["unit_id"]: change for change in changes}
    operation, uid = row.get("operation"), row.get("unit_id")
    main = by_id.get(uid, {})
    if (row.get("side") not in SIDES or not isinstance(uid, str) or not uid
            or operation not in ("retreat", "forced_entry", "rsp_damage", "rebuild", "engage", "coastal")):
        raise ValueError("Invalid reviewed river operation.")
    if operation == "retreat":
        path = [field_site(site, canonical_key, hexes) for site in row.get("path", ())]
        if (window[2] != "combat_resolution" or len(path) < 2 or len(set(path)) != len(path)
                or not main.get("after") or len(changes) != 1
                or field_site(main["before"]["hex_key"], canonical_key, hexes) != path[0]
                or field_site(main["after"]["hex_key"], canonical_key, hexes) != path[-1]
                or main["after"] != {**main["before"], "hex_key": main["after"]["hex_key"],
                                     "stack_order": main["after"]["stack_order"]}):
            raise ValueError("A river retreat must preserve the craft and follow its reviewed path.")
        return {**row, "path": [list(site) for site in path], "counter_changes": changes}
    if operation == "rebuild":
        before, after = main.get("before"), main.get("after")
        points, printed, authority = row.get("points"), row.get("printed"), row.get("authority")
        if (window[2] != RIVER_REPAIR_PHASE or len(changes) != 1 or not before or not after or not after["hex_key"]
                or type(points) is not int or type(printed) is not int or not 1 <= points <= before.get("nsp_losses", 0) <= printed <= 5
                or not isinstance(authority, str) or not authority.strip()
                or before["hex_key"] is None and (before.get("off_map_location", {}).get("id") != RSP_POOL
                                                   or before.get("nsp_losses") != printed)
                or before["hex_key"] is not None and before["hex_key"] != after["hex_key"]):
            raise ValueError("New-build RSP lift needs a valid previous loss and arrival authority.")
        expected = {**before, "hex_key": after["hex_key"], "stack_order": after["stack_order"]}
        expected.pop("off_map_location", None)
        expected["nsp_losses"] -= points
        if not expected["nsp_losses"]:
            expected.pop("nsp_losses")
        if before["hex_key"] is None and "ground_supply" in after:
            expected["ground_supply"] = {"status": "General", "player_turn": window[:2]}
        if expected != after:
            raise ValueError("New-build lift must preserve the counter and restore only the authorized capacity.")
        return {**row, "counter_changes": changes}
    hulls = row.get("hulls", {})
    if not isinstance(hulls, dict):
        raise ValueError("Record the checked river hull effects.")
    touched = set()
    for affected, effect in hulls.items():
        affected_ids = validate_river_hull_effect(affected, effect, by_id)
        if touched & affected_ids:
            raise ValueError("Each river counter can take hull or cargo damage once in this event.")
        touched.update(affected_ids)
    if operation in ("rsp_damage", "forced_entry"):
        if set(hulls) != {uid} or set(by_id) != touched:
            raise ValueError("Apply the reviewed damage only to the selected craft and its cargo.")
        effect = hulls[uid]
        if operation == "rsp_damage":
            result = row.get("result")
            if (window[2] != "combat_resolution" or effect["code"] != "RSP" or result not in RIVER_GROUND_HITS
                    or effect["hits"] != (effect["printed"] if result == "DE" else RIVER_GROUND_HITS[result])):
                raise ValueError("Apply the declared ground result to the RSP's shipping capacity.")
        else:
            if (window[2] not in (RIVER_MOVEMENT_PHASE, "combat_resolution") or effect["after_capacity"]
                    or main["after"] is not None and main["after"]["hex_key"] is not None
                    or field_site(row.get("target"), canonical_key, hexes) == tuple(main["before"]["hex_key"])):
                raise ValueError("Forced entry eliminates the river craft at its blocked destination.")
    else:
        participants, profiles, volleys = (row.get(field) for field in ("participants", "profiles", "volleys"))
        modifiers, critical_drms = row.get("modifiers"), row.get("critical_drms")
        if (window[2] != RIVER_MOVEMENT_PHASE or any(not isinstance(x, list) or len(x) != 2
                for x in (participants, profiles, volleys, modifiers, critical_drms)) or participants[0] != uid
                or len(set(participants)) != 2 or any(type(value) is not int for value in [*modifiers, *critical_drms])):
            raise ValueError("Record the participants and reviewed short-range gunnery modifiers.")
        coastal = operation == "coastal"
        for i, salvo in enumerate(volleys):
            shots = salvo.get("shots", ())
            rolls = iter(validate_roll(shot[field]) for shot in shots for field in ("roll", "critical") if shot.get(field))
            try:
                calculated = river_gunnery(profiles[i], profiles[1 - i], coastal and i == 1,
                                           modifiers[i], critical_drms[i], lambda purpose: next(rolls))
            except StopIteration as error:
                raise ValueError("A river salvo needs its recorded gunnery and critical rolls.") from error
            if calculated != salvo or next(rolls, None) is not None:
                raise ValueError("The recorded river salvo does not match its gunnery, dice and protection.")
        expected = {participants[i]: volleys[1 - i]["hits"] for i in range(1 if coastal else 2) if volleys[1 - i]["hits"]}
        if {key: effect["hits"] for key, effect in hulls.items()} != expected:
            raise ValueError("Apply both sides' river gunnery simultaneously.")
        if coastal:
            target = participants[1]
            surface = by_id.get(target)
            previous, group = row.get("before_group"), row.get("after_group")
            if (not surface or not previous or target not in previous.get("members", ()) or previous.get("port")
                    or fuel_available(previous) < 1 or surface["before"].get("naval_ammo_spent", 0) >= MAGAZINE_CHARGES
                    or surface["before"].get("naval_task_group") != row.get("group_id")):
                raise ValueError("Coastal interception needs a ready surface combatant and its group.")
            after = surface_after_river_fire(surface["before"], profiles[1]["protection"], volleys[0]["hits"], True)
            expected_group = with_fuel(previous, fuel_available(previous) - 1)
            if after is None:
                expected_group["members"] = [member for member in previous["members"] if member != target]
            if after != surface["after"] or expected_group != group:
                raise ValueError("Record coastal ammunition, fuel and damage together.")
            touched.add(target)
        if set(by_id) != touched:
            raise ValueError("River gunnery only changes participant hulls, ammunition and affected cargo.")
    return {**row, "counter_changes": changes}


def validate_factory_commission(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    kind, operation, payment = row.get("factory_type"), row.get("operation"), row.get("lp_thirds")
    if (window[2] != FACTORY_COMMISSION_PHASE or row.get("side") != "allied" or len(changes) != 1
            or not changes[0]["after"] or kind not in SOVIET_FACTORY_TYPES or type(payment) is not int):
        raise ValueError("Record Soviet factory commissioning in Initial Phase administration.")
    before, after = changes[0]["before"], changes[0]["after"]
    if field_site(before.get("hex_key"), canonical_key, hexes) != site:
        raise ValueError("Factory commissioning must take place at the factory's recorded city.")
    if operation == "start":
        host, engineers = row.get("host"), row.get("engineers")
        if (host is not None and (not isinstance(host, str) or not host or host == before["unit_id"])
                or not isinstance(engineers, list) or any(not isinstance(uid, str) or not uid for uid in engineers)
                or len(set(engineers)) != len(engineers) or payment != (3 if host else 0)
                or (host is None and engineers) or (host and (not engineers or to_fraction(row.get("engineer_sp")) < 2))):
            raise ValueError("Combining factories requires a distinct host, one Soviet LP, and two construction engineer SP.")
        expected = commission_start_result(before, factory_type=kind, host=host, engineers=engineers, turn=window[0])
    elif operation == "finish" and payment == 0:
        expected = commission_finish_result(before, factory_type=kind, turn=window[0], reduced_sp=row.get("reduced_sp"))
        if kind == "Aircraft Factory" and not expected["soviet_factory_evacuation"]["host"]:
            face, assignment = after.get("active_face"), after.get("face_assignment")
            validate_assignment(assignment)
            if face not in ("front", "back") or face == "back" and assignment["back_appearance"] != "Printed image":
                raise ValueError("A standalone aircraft factory uses its reviewed reduced capacity artwork.")
            expected.update(active_face=face, face_assignment=assignment, image_path=assignment[f"{face}_image"])
    elif operation == "interrupt" and payment == 0:
        expected = interrupt_commission_result(before)
    else:
        raise ValueError("Invalid factory commissioning operation.")
    if expected != after:
        raise ValueError("The recorded factory commissioning snapshot differs from its timing or capacity effect.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_factory_capture(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    if len(changes) != 1 or row.get("factory_type") not in (*SOVIET_FACTORY_TYPES, "Artillery Arsenal"):
        raise ValueError("Record the capture of a Soviet factory or arsenal.")
    before, after = changes[0]["before"], changes[0]["after"]
    site = field_site(before.get("hex_key"), canonical_key, hexes)
    if site != field_site(row.get("site"), canonical_key, hexes):
        raise ValueError("A factory capture must occur at the recorded map location.")
    expected = factory_capture_result(before, owner=row.get("side"), turn=window[0], isolated=row.get("isolated"))
    if after != expected:
        raise ValueError("Factory capture snapshots must match its entrainment and isolation at capture.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_factory_reconstruction(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
        raise ValueError("Record the reviewed Soviet reconstruction evidence.")
    window, changes = row.get("window"), row.get("counter_changes")
    if (not isinstance(window, list) or len(window) != 3 or window[2] != FACTORY_COMMISSION_PHASE
            or not isinstance(changes, list) or len(changes) > 1):
        raise ValueError("Record reconstruction during Soviet Initial Administration.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    operation = row.get("operation")
    if operation == "credit":
        gcp, gulag = to_fraction(row.get("gcp")), to_fraction(row.get("gulag"))
        if changes or min(gcp, gulag) < 0 or not (gcp or gulag):
            raise ValueError("Enter reviewed positive reconstruction resources.")
        return row
    if not isinstance(row.get("loss_id"), str) or not row["loss_id"]:
        raise ValueError("Reconstruction needs a recorded factory loss.")
    if operation == "plan":
        roll = validate_roll(row.get("roll"))
        factory_duration(row.get("capacity"))
        if changes or roll["roll_type"] != "1D10" or type(row.get("ready")) is not int:
            raise ValueError("Record a reconstruction lead-time result and destination.")
        if row.get("site") is not None and "off_map_location" not in row:
            return {**row, "site": list(field_site(row["site"], canonical_key, hexes)), "roll": roll}
        location = row.get("off_map_location")
        if row.get("site") is not None or not valid_setup_location(location) or location["kind"] != "holding" or location["hex_key"] is not None:
            raise ValueError("Use a reviewed on-map city or one named Soviet interior reconstruction location.")
        return {**row, "roll": roll}
    labour, engineers, sp = row.get("labour"), row.get("engineers"), to_fraction(row.get("engineer_sp"))
    if (operation != "work" or labour not in ("engineers", "gulag") or not isinstance(engineers, list)
            or any(not isinstance(uid, str) or not uid for uid in engineers) or engineers != sorted(set(engineers))
            or (labour == "engineers" and (not engineers or sp < 4))
            or (labour == "gulag" and (engineers or sp))):
        raise ValueError("Construction needs two worker points or four co-located engineer SP.")
    if changes:
        change = changes[0]
        if (not isinstance(change, dict) or not isinstance(change.get("after"), dict) or "before" not in change
                or change["before"] is not None or not isinstance(change.get("unit_id"), str)
                or change["after"].get("unit_id") != change["unit_id"]):
            raise ValueError("A completed project emplaces exactly one new factory counter.")
        after = change["after"]
        if hexes is not None:
            after = restore_units([after], canonical_key, hexes)[change["unit_id"]]
        return {**row, "counter_changes": [{**change, "after": after}]}
    return row


def validate_soviet_naval_maintenance(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
        raise ValueError("Record the reviewed Soviet naval route or ship maintenance evidence.")
    operation, fleet, window = row.get("operation"), row.get("fleet"), row.get("window")
    if (operation not in ("access", "assign", "start", "finish") or fleet not in FLEET_ROUTES
            or not isinstance(window, list) or len(window) != 3 or not isinstance(window[2], str) or not window[2]):
        raise ValueError("Record a valid fleet and campaign window.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    if operation == "access":
        if type(row.get("linked")) is not bool:
            raise ValueError("Review whether the route to Leningrad is open.")
        if "arsenal" in row:
            arsenal = row["arsenal"]
            if (not row["linked"] or not isinstance(arsenal, dict) or not isinstance(arsenal.get("unit_id"), str)
                    or not arsenal["unit_id"] or field_site(arsenal.get("site"), canonical_key, None) not in LENINGRAD_CORE):
                raise ValueError("Record the reviewed Leningrad naval-gun arsenal for an open route.")
        return row
    code, uid = row.get("code"), row.get("unit_id")
    if not isinstance(code, str) or not naval_wear_limit(code) or not isinstance(uid, str) or not uid:
        raise ValueError("Choose a Soviet capital ship or major combatant.")
    if operation == "assign":
        if type(row.get("used")) is not int or not 0 <= row["used"] <= naval_wear_limit(code):
            raise ValueError("Enter the ship's reviewed prior restricted operations within its allowance.")
        return row
    if window[2] != "initial_administration" or not isinstance(row.get("port"), str):
        raise ValueError("A Soviet gun-lining refit belongs to Initial Administration at a listed port.")
    naval_refit_duration(fleet, code, row["port"])
    return {**row, "site": list(field_site(row.get("site"), canonical_key, hexes))}


def validate_opening_pocket_surrender(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    origin = field_site(row.get("origin"), canonical_key, hexes)
    raw_group, raw_boundary = row.get("group"), row.get("boundary")
    trigger = row.get("trigger", "opening")
    if (trigger not in ("opening", "governmental_chaos") or trigger == "opening" and window[0] != 1
            or not changes or not isinstance(raw_group, list) or not isinstance(raw_boundary, list)
            or not raw_boundary):
        raise ValueError("Record an eligible isolated Soviet pocket and its Axis perimeter.")
    group = [field_site(site, canonical_key, hexes) for site in raw_group]
    boundary = [field_site(site, canonical_key, None) for site in raw_boundary]
    if (origin not in group or set(group).intersection(boundary) or len(group) != len(set(group))
            or len(boundary) != len(set(boundary))):
        raise ValueError("The Soviet pocket and its perimeter must be disjoint campaign hexes.")
    for change in changes:
        before = change["before"]
        status = before.get("ground_supply") or {}
        marker = before.get("supply_marker")
        effective = status.get("status") if status.get("player_turn") == window[:2] else supply_marker_status(marker) if marker else None
        if (change["after"] is not None or effective not in ("U1", "U2", "U3")
                or field_site(before.get("hex_key"), canonical_key, hexes) not in group):
            raise ValueError("Only recorded isolated counters within the Soviet pocket may surrender.")
    return {**row, "origin": list(origin), "group": [list(site) for site in group],
            "boundary": [list(site) for site in boundary], "counter_changes": changes}


def validate_soviet_campaign_review(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
        raise ValueError("Record the Soviet campaign ruling.")
    window, date = row.get("window"), row.get("date")
    if not isinstance(window, list) or len(window) != 3 or not isinstance(window[2], str) or not window[2]:
        raise ValueError("Record the current Soviet campaign window.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    if (not isinstance(date, list) or len(date) != 3 or type(date[0]) is not int or date[0] < 1941
            or type(date[1]) is not int or not 1 <= date[1] <= 12 or date[2] not in ("I", "II")):
        raise ValueError("Record the current campaign calendar date.")
    operation = row.get("operation")
    if operation in ("capture", "relocate"):
        if calendar_key(date) > CAPITAL_DEADLINE:
            raise ValueError("Governmental Chaos can trigger through June II 1942.")
        site = field_site(row.get("site"), canonical_key, hexes)
        row = {**row, "site": list(site)}
        if operation == "relocate":
            destination = field_site(row.get("destination"), canonical_key, hexes)
            if site == destination:
                raise ValueError("Select a different hex for the new Soviet capital.")
            row["destination"] = list(destination)
    elif operation == "losses":
        if (type(row.get("loss_turn")) is not int or not 1 <= row["loss_turn"] == window[0] - 1
                or to_fraction(row.get("srp")) < 0):
            raise ValueError("Enter the previous Game Turn's reviewed isolated or overextended Soviet SRP losses.")
    elif operation == "don_control":
        if type(row.get("axis_held")) is not bool:
            raise ValueError("Confirm whether the defined Don Basin is enemy-owned.")
    elif operation == "delivery":
        amounts = [to_fraction(row.get(key)) for key in ("external_sp", "lend_lease_nsp")]
        if (not isinstance(row.get("receipt"), str) or not row["receipt"].strip()
                or min(amounts) < 0 or not any(amounts)):
            raise ValueError("Enter a unique shipment reference and positive reviewed capacity.")
    else:
        raise ValueError("Unknown Soviet campaign review.")
    return row


def validate_soviet_production_context(row, ledger):
    shortfall = ledger.don_shortfall(row["date"])
    if row.get("don_shortfall", False) is not shortfall:
        raise ValueError("Factory production must use the recorded Don Basin and Lend-Lease status.")
    capital = ledger.capital
    if capital and capital["operation"] == "relocate" and row.get("site") == capital["site"]:
        raise ValueError("Moscow production was lost upon relocation of the capital.")
    return shortfall


def validate_soviet_recovery(row, canonical_key=tuple, hexes=None):
    window, date = row.get("window"), row.get("date")
    if (not isinstance(row.get("ruling"), str) or not row["ruling"].strip()
            or not isinstance(window, list) or len(window) != 3 or not isinstance(window[2], str)
            or not isinstance(date, list) or len(date) != 3 or type(date[0]) is not int or date[0] < 1941
            or type(date[1]) is not int or not 1 <= date[1] <= 12 or date[2] not in ("I", "II")):
        raise ValueError("Record the Soviet recovery Game Turn and evidence.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    operation = row.get("operation")
    if operation == "food_control" and type(row.get("enemy_held")) is bool:
        return row
    if operation == "food_import" and isinstance(row.get("receipt"), str) and row["receipt"].strip() and to_fraction(row.get("nsp")) > 0:
        return row
    if operation not in WEATHER_STAGES or type(row.get("distance")) is not int or not 0 <= row["distance"] <= 15:
        raise ValueError("Record a qualifying weather milestone, food-area ruling or positive dated shipment.")
    if operation == "second_snow" and type(row.get("soviet_initiative")) is not bool:
        raise ValueError("Review Soviet initiative on the second snow Game Turn.")
    if operation == "winter_restore" and (type(row.get("july_hqs")) is not int or row["july_hqs"] < 2):
        raise ValueError("Confirm at least two Soviet Army Group HQs in play in July I 1941.")
    return {**row, "site": list(field_site(row.get("site"), canonical_key, None))}


def validate_soviet_manpower(row, canonical_key=tuple, hexes=None):
    _, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    if not all(isinstance(row.get(field), str) and row[field].strip() for field in ("service", "theatre")):
        raise ValueError("Record the receiving Soviet service and theatre.")
    kind = row.get("kind")
    roll = validate_roll(row["roll"]) if "roll" in row else None
    if roll and roll["roll_type"] != "1D10":
        raise ValueError("Liberation manpower uses a D10.")
    if to_fraction(row.get("credit")) != manpower_credit(kind, roll["value"] if roll else None):
        raise ValueError("The Infantry SRP credit must match the habitation, die result or partisan band.")
    if kind == "Partisan":
        if (len(changes) != 1 or changes[0]["after"] is not None
                or field_site(changes[0]["before"].get("hex_key"), canonical_key, hexes) != site):
            raise ValueError("Disband one partisan band at the selected location.")
    elif changes or not isinstance(row.get("source_id"), str) or not row["source_id"]:
        raise ValueError("Link liberation manpower to a recorded ownership change.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_guards_conversion(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    kind, target, date = row.get("kind"), row.get("target"), row.get("date")
    if (kind not in GUARDS_PHASES or window[2] != GUARDS_PHASES[kind] or type(row.get("historical")) is not bool
            or not isinstance(date, list) or len(date) != 3 or type(date[0]) is not int or type(date[1]) is not int
            or not 1 <= date[1] <= 12 or date[2] not in ("I", "II") or calendar_key(date) < guards_due(kind, target)
            or len(changes) != 1 or not changes[0]["after"]):
        raise ValueError("Record a dated Guards conversion in the applicable Initial Phase.")
    site = field_site(row.get("site"), canonical_key, hexes)
    before, after = changes[0]["before"], changes[0]["after"]
    if (before["type_id"] == after["type_id"] or any(field_site(unit.get("hex_key"), canonical_key, hexes) != site
                                                     for unit in (before, after))):
        raise ValueError("A Guards conversion replaces the counter in its current hex.")
    debits = row.get("debits")
    if kind == "ground":
        targets = GUARDS_RIFLE
        if target == "1M":
            status = row.get("source_status")
            if ((before["type_id"], after["type_id"]) != MOSKVA_GUARDS or after.get("active_face") != "front"
                    or status not in ("Reduced", "Full strength") or row.get("armour") != (1 if status == "Reduced" else 2)
                    or not isinstance(row.get("theatre"), str) or not row["theatre"] or debits != []):
                raise ValueError("1 Moskva converts in place and credits the printed Armour SRPs.")
        elif target in GUARDS_FIXED_RIFLE:
            expected = GUARDS_FIXED_RIFLE[target][:3]
            if ((before["type_id"], after["type_id"], after.get("active_face")) != expected or debits != []
                    or target not in GUARDS_JANUARY and before.get("active_face") != "back"):
                raise ValueError("Use the reviewed source and Guards replacement faces.")
        elif (target not in targets or after["type_id"] != targets[target][0] or after.get("active_face") != "back"
              or debits != []):
            raise ValueError("Use the printed reduced Guards rifle replacement.")
    else:
        if (target not in GUARDS_AIR or (before["type_id"], after["type_id"]) != GUARDS_AIR[target][:2]
                or after.get("active_face") != "front" or before.get("air_base") != after.get("air_base")
                or not isinstance(debits, list) or not debits):
            raise ValueError("Use the full Guards aircraft at the same base and spend two matching ARPs.")
        seen, total = set(), to_fraction(0)
        for item in debits:
            key = item.get("pool") if isinstance(item, dict) else None
            if (not isinstance(key, list) or len(key) != 5 or key[:2] != ["allied", "soviet union"]
                    or not all(isinstance(part, str) and part for part in key) or tuple(key) in seen
                    or to_fraction(item.get("amount")) <= 0):
                raise ValueError("Review each ARP debit and its Soviet model pool.")
            seen.add(tuple(key))
            total += to_fraction(item["amount"])
        if total != GUARDS_AIR_COSTS.get(target, 2) or len({pool[3] for pool in seen}) != 1:
            raise ValueError("The upgrade must spend the printed matching ARPs from one theatre.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_guards_formation(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    recipe = row.get("recipe")
    spec = SOVIET_FORMATIONS.get(recipe) if isinstance(recipe, str) else None
    date = row.get("date")
    if (not spec or window[2] != GUARDS_PHASES["ground"] or not isinstance(row.get("theatre"), str)
            or not row["theatre"].strip() or not isinstance(date, list) or len(date) != 3
            or type(date[0]) is not int or type(date[1]) is not int or not 1 <= date[1] <= 12
            or date[2] not in ("I", "II") or calendar_key(date) < spec["date"]
            or len(changes) != len(spec["sources"]) + spec["extra_cavalry"]):
        raise ValueError("Record the dated Guards formation and its printed set of source counters.")
    sites = set()
    for index, change in enumerate(changes):
        before, after = change["before"], change["after"]
        site = field_site(before.get("hex_key"), canonical_key, hexes)
        sites.add(site)
        if index < len(spec["sources"]) and not formation_source_matches(spec, index, before):
            raise ValueError("The formation needs its named source counter on the required face.")
        if index < len(spec["targets"]):
            target, face = formation_target(spec, index, before)
            if (not after or after.get("type_id") != target
                    or field_site(after.get("hex_key"), canonical_key, hexes) != site
                    or after.get("active_face") != face):
                raise ValueError("The new formation enters on the printed face at the source hex.")
            if spec.get("rocket_faces") and any(
                    before.get(field) != after.get(field) for field in before.keys() | after.keys()
                    if field not in ("active_face", "name", "image_path", "face_assignment")):
                raise ValueError("The printed rocket upgrade preserves the campaign counter and its state.")
        elif after is not None:
            raise ValueError("A source absorbed into the Guards formation must leave play.")
    if spec["extra_cavalry"] and (len(sites) != 1 or next(iter(sites))[1] not in ("FB-QF", "FB-RF")):
        raise ValueError("Form the corps where its source units assemble on QF or RF.")
    if "site" in spec and sites != {spec["site"]}:
        raise ValueError("Assemble the named tank brigades at the printed formation hex.")
    if spec.get("city_sheet") and (len(sites) != 1 or next(iter(sites))[1] != spec["city_sheet"]):
        raise ValueError("Assemble the named tank brigades in the same verified Soviet city on QF.")
    return {**row, "counter_changes": changes}


def validate_partisan_action(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or not isinstance(row.get("counter_changes"), list):
        raise ValueError("Record the partisan operation and its counter changes.")
    raw_changes = row["counter_changes"]
    if any(not isinstance(change, dict) for change in raw_changes):
        raise ValueError("Invalid partisan counter change.")
    retained = [change for change in raw_changes if change.get("before") is not None]
    created = [change for change in raw_changes if change.get("before") is None]
    window, changes = validate_facility_review({**row, "counter_changes": retained}, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    pool = row.get("pool")
    if (not isinstance(pool, list) or any(not isinstance(key, str) or key not in SOVIET_PARTISAN_IDS for key in pool)
            or len(set(pool)) != len(pool) or len(created) > 1):
        raise ValueError("Record a distinct set of available verified partisan counters.")
    operation = row.get("operation")
    if operation == "recruit":
        if (window[2] not in ("initial_supply_and_events", "initial_administration") or retained or len(created) != 1
                or not isinstance(row.get("reference"), str) or not row["reference"].strip()
                or type(row.get("limit")) is not int or row["limit"] < 1
                or type(row.get("random")) is not bool or type(row.get("friendly_exception")) is not bool):
            raise ValueError("Record the approved recruitment allowance during Soviet Initial Phase.")
        spawn = site
    elif operation == "raid":
        origin = field_site(row.get("origin"), canonical_key, hexes)
        affected = row.get("affected_ids")
        raw_rolls = row.get("rolls")
        if (window[2] != "movement_ground_and_air" or not changes or changes[0]["unit_id"] != row.get("raider")
                or field_site(changes[0]["before"].get("hex_key"), canonical_key, hexes) != origin
                or not isinstance(affected, list) or any(not isinstance(uid, str) or not uid for uid in affected)
                or len(set(affected)) != len(affected) or not isinstance(raw_rolls, list) or not raw_rolls):
            raise ValueError("Record the raider, target and reviewed supply assignments during Tactical Movement.")
        rolls = [validate_roll(item) for item in raw_rolls]
        if any(roll["roll_type"] != "1D10" for roll in rolls):
            raise ValueError("A raid uses D10 rolls.")
        extra = row.get("outcome") in ("shipping_hits", "defection")
        base_rolls = rolls[:-1] if extra else rolls
        outcomes = [raid_outcome(row.get("target_kind"), roll["value"], pool_available=bool(pool),
                                modifier=row.get("modifier")) for roll in base_rolls]
        if (not outcomes or outcomes[:-1] != ["reroll"] * (len(outcomes) - 1)
                or outcomes[-1] in ("reroll",) or outcomes[-1] != row.get("outcome")):
            raise ValueError("The raid outcome must match the recorded chart rolls.")
        outcome = outcomes[-1]
        raider = changes[0]["after"]
        if (raider is None) != (outcome == "rout") or len(created) != int(outcome == "recruit"):
            raise ValueError("The raider and any new band must match the raid result.")
        if raider is not None:
            movement = raider.get("ground_movement") or {}
            prior = (changes[0]["before"].get("ground_movement") or {})
            spent = to_fraction(prior["spent"]) if prior.get("window") == window else 0
            if (raider.get("type_id") != changes[0]["before"]["type_id"] or movement.get("window") != window
                    or movement.get("mode") != "Tactical" or to_fraction(movement.get("spent")) != spent + 1):
                raise ValueError("A successful or failed raid costs one Tactical MP.")
        if outcome == "shipping_hits" and to_fraction(row.get("quantity")) != to_fraction(rolls[-1]["value"]) / 2:
            raise ValueError("Shipping hits must match the supplemental D10 divided by two.")
        if outcome == "defection" and row.get("quantity") != (rolls[-1]["value"] + 2) // 3:
            raise ValueError("Defection losses must match the supplemental D10 divided by three, rounded up.")
        if len(changes) > 2 or len(changes) == 2 and (
                outcome not in ("air_loss", "qm_destroyed") or changes[1]["unit_id"] != row.get("target_id")
                or field_site(changes[1]["before"].get("hex_key"), canonical_key, hexes) != site
                or outcome == "qm_destroyed" and changes[1]["after"] is not None):
            raise ValueError("Only the recorded aircraft or QM may be damaged by this raid.")
        if outcome == "qm_destroyed" and len(changes) != 2:
            raise ValueError("A destroyed quartermaster must be removed in the raid action.")
        row = {**row, "origin": list(origin), "rolls": rolls}
        spawn = origin
    else:
        raise ValueError("Unknown partisan operation.")
    if created:
        change = created[0]
        unit = change.get("after")
        if (not isinstance(unit, dict) or not isinstance(change.get("unit_id"), str)
                or change["unit_id"] != unit.get("unit_id") or unit.get("type_id") not in pool
                or field_site(unit.get("hex_key"), canonical_key, hexes) != spawn or unit.get("active_face") != "front"):
            raise ValueError("Recruit a verified available partisan at the recorded hex.")
        unit = restore_units([unit], canonical_key, hexes)[change["unit_id"]] if hexes is not None else unit
        changes.append({**change, "after": unit})
    return {**row, "site": list(site), "counter_changes": changes}


def validate_partisan_history(entries):
    recruitments, raids, allocations = {}, {}, set()
    for index, entry in enumerate(entries):
        if entry["kind"] == PARTISAN_ALLOCATION:
            row = entry["payload"]
            source = row["source_id"]
            prior = raids.get(source)
            if (source in allocations or not prior or row["operation"] != prior["outcome"]
                    or row["site"] != prior["site"] or to_fraction(row["quantity"]) != to_fraction(prior["quantity"])):
                raise ValueError("A partisan loss allocation must match one pending raid result.")
            allocations.add(source)
            continue
        if entry["kind"] != PARTISAN_ACTION:
            continue
        row = entry["payload"]
        if row["operation"] == "raid":
            if row["outcome"] in ("shipping_hits", "defection"):
                raids[entry["action_id"]] = row
            continue
        key = row["reference"].strip().casefold()
        if row.get("slave_labour"):
            turn = row["window"][0]
            if (row["reference"] != f"R16a 14.B.3.l · Game Turn {turn}"
                    or row["limit"] != slave_labour_allowance(entries[:index], turn, "axis")):
                raise ValueError("The slave-labour recruitment bonus requires Axis use of that labour in this Game Turn.")
        limit, count = recruitments.get(key, (row["limit"], 0))
        if row["limit"] != limit or count >= limit:
            raise ValueError("This partisan recruitment allowance is already used or its limit changed.")
        recruitments[key] = limit, count + 1


def validate_srp_cargo(cargo):
    if (not isinstance(cargo, dict) or cargo.get("kind") != "srp"
            or any(not isinstance(cargo.get(key), str) or not cargo[key].strip() for key in ("nation", "service"))
            or type(cargo.get("heavy")) is not bool):
        raise ValueError("Identify the surviving SRPs and their national service.")
    shares = replacement_amounts(cargo.get("shares"))
    if sum(shares.values()) != 1:
        raise ValueError("The surviving SRP branch shares must add up to one.")
    convoy_load(cargo)
    return shares


def validate_strategic_strike(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review({**row, "counter_changes": row.get("counter_changes", [])}, canonical_key, hexes)
    operation, side = row.get("operation"), row.get("side")
    if ("loads" in row) != bool(changes) or changes and operation != "oil":
        raise ValueError("Only an on-map strategic sortie can record flight and casualty snapshots.")
    if side not in SIDES or not VICTORY_FIRST <= victory_date(row.get("date")) <= VICTORY_LAST:
        raise ValueError("Strategic results must belong to an eligible standalone campaign turn.")
    if operation in ("oil", "berlin"):
        if (window[2] != "movement_ground_and_air" or not isinstance(row.get("reference"), str)
                or not row["reference"].strip() or type(row.get("hits")) is not int or row["hits"] < 0):
            raise ValueError("Record the strategic mission, its phase and its confirmed hits.")
    if operation == "berlin":
        if side != "allied" or row["hits"] < 1:
            raise ValueError("Record at least one independently confirmed Allied hit on Berlin.")
        return row
    if not isinstance(row.get("facility"), str) or not row["facility"].strip():
        raise ValueError("Identify the reviewed oil facility.")
    site = field_site(row.get("site"), canonical_key, hexes)
    if operation == "repair":
        engineers = row.get("engineers")
        if (window[2] != "initial_administration" or not isinstance(engineers, dict)
                or any(to_fraction(points) <= 0 for points in engineers.values())
                or sum(to_fraction(points) for points in engineers.values()) < 2):
            raise ValueError("Oil repair requires 2 SP of construction engineers in Initial Administration.")
    elif operation == "oil":
        if changes:
            row = validate_cas(row, canonical_key, hexes, bombing=True, strategic=True)
            loads = row["loads"]
            factors = flight_factors([(load["delivered"], load["bomber_group"]) for load in loads], row["date"][0], row["weather"])
            dispersed = flight_factors([(load["dispersed"], load["bomber_group"]) for load in loads], row["date"][0], row["weather"])
            if dispersed != row.get("dispersed_factors") or to_fraction(row["targeted"]) != sum(to_fraction(load["delivered"]) for load in loads):
                raise ValueError("Strategic totals must use only the factors that survived the flight defenses.")
        else:
            factors = targeted_factors(row.get("targeted"), row["date"][0], row.get("weather"), row.get("bomber_group"))
        roll = validate_roll(row["roll"]) if row.get("roll") else None
        hits = oil_strike_hits(row.get("kind"), factors, roll["value"] if roll else None)
        damage = oil_damage(row["kind"], hits, row.get("previous_damage"), row.get("success"), row.get("duration"))
        if (row.get("factors") != factors or row["hits"] != hits or (roll and roll["roll_type"] != "percentile")
                or damage != (row.get("new_damage"), row.get("added_turns"))):
            raise ValueError("Oil damage must match the strategic accuracy and recorded dice.")
    else:
        raise ValueError("Choose a supported strategic mission or repair.")
    return {**row, "site": list(site)}


def validate_minor_peace(row, canonical_key=tuple, hexes=None, *, finnish=False):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    if not finnish:
        romanian_conditions(row)
    ownership = row.get("ownership_changes")
    if not isinstance(ownership, list):
        raise ValueError("Record the political ownership changes.")
    if row["operation"] == "instability":
        if changes or ownership:
            raise ValueError("Instability has no immediate disposition or ownership effect.")
        return row
    outcome = finnish_rejection_result(row) if finnish else romanian_result(row.get("decision"), row.get("roll"))
    if row.get("result") != outcome:
        raise ValueError("The peace outcome must match the recorded decision.")
    if ownership:
        ownership = validate_ownership_changes(ownership, canonical_key, hexes)
        if any(change["before"] != "axis" or change["after"] != "allied" for change in ownership):
            raise ValueError("The peace decision can transfer only Axis-owned territory to the Allies.")
    for field in ("sites", "pending_sites"):
        sites = row.get(field)
        if not isinstance(sites, list):
            raise ValueError("Identify the reviewed and pending national territory.")
        keys = [field_site(site, canonical_key, None) for site in sites]
        if len(set(keys)) != len(keys):
            raise ValueError("List each reviewed hex once.")
        row[field] = [list(site) for site in keys]
    dispositions, port_rolls = row.get("dispositions"), row.get("port_rolls")
    before, after, sides = (row.get(field) for field in ("before_groups", "after_groups", "group_sides"))
    pending = row.get("pending_separation")
    if (not all(isinstance(item, dict) for item in (dispositions, before, after, sides, pending))
            or not isinstance(port_rolls, list) or set(after) != set(sides)
            or any(result not in ("retreat", "air_escape", "naval_escape") for result in pending.values())):
        raise ValueError("Record the national counter and group dispositions and pending separation.")
    if finnish:
        origins = row.get("separation_origins")
        if not isinstance(origins, dict) or origins.keys() != pending.keys():
            raise ValueError("Record the original hex of each Finnish separation order.")
        row["separation_origins"] = {uid: list(field_site(site, canonical_key, hexes)) for uid, site in origins.items()}
    if outcome == "stays_axis":
        if any((changes, ownership, dispositions, port_rolls, before, after, pending, row["pending_sites"])):
            raise ValueError("A rejection that leaves the nation in the Axis has no immediate changes.")
        return row
    shipping, captured_points, partial, prize_ids = {}, {}, {}, set()
    for port in port_rolls:
        site = field_site(port.get("site"), canonical_key, None)
        units = port.get("units")
        if (port.get("code") not in ("NSP", "LC") or not isinstance(units, list) or not units
                or len(set(units)) != len(units) or shipping.keys() & set(units)):
            raise ValueError("Roll once per port and category for national shipping.")
        if "capacities" not in port:
            count = len(units) * romanian_roll(port.get("roll")) // 10
            shipping.update((uid, "captured" if index < count else "escape") for index, uid in enumerate(units))
            continue
        seized = defection_transport_allocation(port)
        ids = port.get("prize_ids")
        if (not isinstance(ids, dict) or set(ids) != {uid for uid, value in seized.items() if value}
                or any(not isinstance(uid, str) or not uid or uid in prize_ids or uid in dispositions for uid in ids.values())
                or len(set(ids.values())) != len(ids) or port.get("recipient") not in (None, "axis")
                or port.get("recipient") and any(tuple(change["key"]) == site for change in ownership)):
            raise ValueError("Record distinct transport prizes and leave a change of port ownership for review.")
        prize_ids.update(ids.values())
        captured_points.update(seized)
        shipping.update((uid, "captured" if value == port["capacities"][uid] else "escape") for uid, value in seized.items())
        partial.update((uid, value) for uid, value in seized.items() if value and shipping[uid] == "escape")
        port["site"] = list(site)
    gone = set()
    for uid, order in dispositions.items():
        mode = order.get("mode")
        if outcome == "surrendered":
            expected = "removed"
        elif mode == "sea":
            expected = "defects"
        elif mode == "shipping":
            expected = shipping.pop(uid, None)
        elif mode == "port":
            die = romanian_roll(order.get("roll"))
            expected = "escape" if die <= 5 else "captured" if die == 6 else "scuttled"
        elif mode == "field" and order.get("modifier") in (0, 2):
            expected = "removed" if romanian_roll(order.get("roll")) + order["modifier"] >= 6 else "defects"
        else:
            raise ValueError("Review the unit's applicable disposition procedure.")
        if (not expected or order.get("result") != expected
                or uid in captured_points and order.get("captured_points") != captured_points[uid]
                or mode == "shipping" and (expected == "captured" or captured_points.get(uid))
                and order.get("available_turn") != window[0] + 6):
            raise ValueError("A unit's disposition must match the recorded roll and capture delay.")
        if expected in ("removed", "captured", "scuttled"):
            gone.add(uid)
    if shipping or gone != {change["unit_id"] for change in changes if change["after"] is None} or gone & pending.keys():
        raise ValueError("Remove exactly the units lost or captured and preserve pending survivors.")
    members = {}
    for group, state in before.items():
        for uid in state.get("members", ()):
            if uid in members:
                raise ValueError("A fleet member cannot start in two groups.")
            members[uid] = group
    for group, state in after.items():
        for uid in state.get("members", ()):
            previous = members.pop(uid, None)
            expected = "allied" if uid in dispositions and outcome == "defected" else "axis"
            if previous is None or uid in gone or sides[group] != expected or state.get("site") != before[previous].get("site"):
                raise ValueError("Keep surviving ships at their anchor and in groups of the correct allegiance.")
            change = next((item for item in changes if item["unit_id"] == uid), None)
            expected_change = {**change["before"], "naval_task_group": group} if change else None
            if expected_change and uid in partial:
                expected_change["nsp_losses"] = change["before"].get("nsp_losses", 0) + partial[uid]
            if group != previous and (not change or change["after"] != expected_change):
                raise ValueError("A split group must update its counter snapshots.")
    partial_changes = {change["unit_id"]: change for change in changes if change["unit_id"] in partial}
    if partial_changes.keys() != partial.keys():
        raise ValueError("Record the surviving transport counters with reduced lift.")
    for uid, change in partial_changes.items():
        original, survivor = change["before"], change["after"]
        expected = {**original, "nsp_losses": original.get("nsp_losses", 0) + partial[uid]}
        group = survivor.get("naval_task_group")
        if group in after and uid in after[group]["members"]:
            expected["naval_task_group"] = group
        if survivor != expected:
            raise ValueError("A surviving transport loses only the captured points and retains its recorded group.")
    if set(members) - gone or any(change["after"] is not None and (change["unit_id"] not in dispositions
            or change["after"].get("naval_task_group") not in after and change["unit_id"] not in partial) for change in changes):
        raise ValueError("The peace order must preserve every unaffected member and record any group split.")
    return {**row, "counter_changes": changes, "ownership_changes": ownership}


def validate_finnish_retreat(row, canonical_key=tuple, hexes=None):
    _, changes = validate_facility_review(row, canonical_key, hexes)
    path, effects = row.get("path"), row.get("effects")
    if (len(changes) != 1 or not isinstance(row.get("source_id"), str) or not row["source_id"]
            or not isinstance(path, list) or not path or not isinstance(effects, list) or not effects
            or any(effect not in ("retreat", "commando retreat", "stacking reduction", "enemy ZOI reduction",
                                  "enemy ZOI elimination", "no legal retreat") for effect in effects)):
        raise ValueError("Record the linked counter, route and ground retreat effects.")
    path = [field_site(site, canonical_key, hexes) for site in path]
    before, after = changes[0]["before"], changes[0]["after"]
    eliminated = effects[-1] in ("no legal retreat", "enemy ZOI elimination")
    if (not before or before["hex_key"] != path[0] or len(set(path)) != len(path)
            or (after is None) != eliminated or after and after["hex_key"] != path[-1]
            or len(path) != 1 + len(effects) - (effects[-1] == "no legal retreat")):
        raise ValueError("Retreat counter snapshots must match the recorded route and disposition.")
    ownership = row.get("ownership_changes", [])
    if ownership != []:
        ownership = validate_ownership_changes(ownership, canonical_key, hexes)
        if ownership != [{"key": list(path[0]), "before": "axis", "after": "allied"}]:
            raise ValueError("Transfer only the cleared homeland hex after the recorded retreat.")
    return {**row, "path": [list(site) for site in path], "counter_changes": changes, "ownership_changes": ownership}


def validate_srp_split(item, result, retained=0):
    validate_srp_cargo(result)
    if surviving_srp(item, result["nation"], result["service"], result["shares"], retained) != result:
        raise ValueError("A split embarked unit loses one SP and retains the exact surviving SRPs.")


def validate_partisan_allocation(row, canonical_key=tuple, hexes=None):
    from rules.convoy_scatter import lose_lift_step

    _, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    if not isinstance(row.get("source_id"), str) or not row["source_id"]:
        raise ValueError("Link the allocation to its pending raid.")
    quantity, remaining = to_fraction(row.get("quantity")), to_fraction(row.get("remaining"))
    before_groups, after_groups = row.get("before_groups"), row.get("after_groups")
    allocations = row.get("allocations")
    cargo_results = row.get("cargo_results", {})
    if (not 0 <= remaining <= quantity or quantity <= 0 or not isinstance(allocations, list)
            or not isinstance(before_groups, dict) or not isinstance(after_groups, dict)
            or not isinstance(cargo_results, dict) or cargo_results.keys() - before_groups.keys()):
        raise ValueError("Invalid partisan allocation balance.")
    if row.get("operation") == "defection":
        if (allocations or before_groups or after_groups or cargo_results or quantity.denominator != 1
                or remaining.denominator != 1 or quantity - remaining != len(changes)
                or any(change["after"] is not None for change in changes)):
            raise ValueError("Remove the reviewed number of defecting partisan bands.")
    elif row.get("operation") == "shipping_hits":
        snapshots = {change["unit_id"]: change for change in changes}
        states = {}
        hits = 0
        profiles = {}
        for item in allocations:
            uid = item.get("unit_id") if isinstance(item, dict) else None
            if uid in snapshots and uid not in states:
                states[uid] = snapshots[uid]["before"]
            if uid not in states or states[uid] is None or field_site(states[uid].get("hex_key"), canonical_key, hexes) != site:
                raise ValueError("Each shipping hit targets a surviving ship at the raided port.")
            profile = profiles.setdefault(uid, (item.get("code"), item.get("rating")))
            amount = to_fraction(item.get("hits"))
            if profile != (item.get("code"), item.get("rating")) or amount not in (1, to_fraction("1/2")):
                raise ValueError("Shipping profiles must stay fixed and hits are whole or half steps.")
            states[uid] = partisan_shipping_damage(states[uid], item, amount)
            hits += amount
        if hits + remaining != quantity:
            raise ValueError("Shipping hits must match the recorded ship damage and remaining amount.")
        sunk = {uid for uid, after in states.items() if after is None}
        whole = {uid: after.get("nsp_losses", 0) - snapshots[uid]["before"].get("nsp_losses", 0)
                 for uid, after in states.items() if after is not None}
        expected_groups = {}
        for key, state in before_groups.items():
            if (not isinstance(state, dict) or not state.get("port")
                    or field_site(state.get("site"), canonical_key, hexes) != site
                    or not isinstance(state.get("members"), list)
                    or not (sunk.intersection(state["members"]) or key in cargo_results)):
                raise ValueError("Only docked groups with shipping losses can change their manifest.")
            members = [uid for uid in state["members"] if uid not in sunk]
            cargo = dict(state.get("cargo", {}))
            if key in cargo_results:
                evidence = cargo_results[key]
                lift = evidence.get("lift", {})
                if (not cargo or not isinstance(lift, dict) or not lift or lift.keys() - set(state["members"])
                        or any(type(points) is not int or points <= 0 for points in lift.values())):
                    raise ValueError("Cargo losses require the affected convoy's pre-raid lift.")
                for uid in lift.keys() & profiles.keys():
                    code, rating = profiles[uid]
                    if code != "NSP" or lift[uid] != rating - snapshots[uid]["before"].get("nsp_losses", 0):
                        raise ValueError("Embarked losses must use the shipping capacity before the raid.")
                count = sum(points if uid in sunk else whole.get(uid, 0) for uid, points in lift.items())
                if not count or any(profiles[uid][0] == "NSP" and uid not in lift for uid in profiles.keys() & set(state["members"])):
                    raise ValueError("Cargo allocation requires actual lost NSP lift.")
                dice, ground = iter(evidence.get("rolls", ())), iter(evidence.get("ground", ()))

                def digit():
                    roll = validate_roll(next(dice, None))
                    if roll["roll_type"] != "1D10":
                        raise ValueError("Cargo allocation uses D10 digits.")
                    return roll["faces"][0]

                def ground_loss(item):
                    uid = item["unit_id"]
                    loss = next(ground, {})
                    prior = states.get(uid, snapshots.get(uid, {}).get("before"))
                    after, result = loss.get("counter"), loss.get("cargo")
                    split = isinstance(result, dict) and result.get("kind") == "srp"
                    companion = result.get("companion_srp") if isinstance(result, dict) else None
                    if (loss.get("unit_id") != uid or not prior or prior.get("naval_cargo") != key
                            or prior.get("hex_key") is not None or (after is None) != (result is None or split)):
                        raise ValueError("Apply the loss to the drawn embarked counter.")
                    if after is not None and (
                            count == sum(lift.values()) or after.get("active_face") not in ("front", "back")
                            or after.get("active_face") == prior.get("active_face")
                            or any(prior.get(field) != after.get(field) for field in prior.keys() | after.keys()
                                   if field not in ("active_face", "face_assignment", "image_path"))
                            or {**item, "sp": result.get("sp")} != {key: value for key, value in result.items() if key != "companion_srp"}
                            or not 0 < to_fraction(result["sp"]) < to_fraction(item["sp"])):
                        raise ValueError("A surviving embarked unit must retain its identity and have a smaller load.")
                    if split:
                        if count == sum(lift.values()):
                            raise ValueError("No SRP cargo survives the loss of all lift.")
                        validate_srp_split(item, result)
                    if companion is not None:
                        if after is None:
                            raise ValueError("Companion SRPs require a surviving reduced counter.")
                        validate_srp_split(item, companion, result["sp"])
                    if to_fraction(loss.get("sp")) != to_fraction(item["sp"]) - embarked_points(result):
                        raise ValueError("Record the actual stacking points lost.")
                    states[uid] = after
                    return result

                for capacity in range(sum(lift.values()), sum(lift.values()) - count, -1):
                    lose_lift_step(cargo, capacity, digit, ground_loss)
                if next(dice, None) is not None or next(ground, None) is not None:
                    raise ValueError("Cargo loss records must match the random allocation.")
            elif cargo and any(profiles[uid][0] == "NSP" and (uid in sunk or whole.get(uid, 0))
                               for uid in profiles.keys() & set(state["members"])):
                raise ValueError("Resolve cargo when a docked convoy loses NSP lift.")
            if members:
                expected_groups[key] = {**state, "members": members}
                if "cargo" in state:
                    expected_groups[key]["cargo"] = cargo
            elif cargo:
                raise ValueError("A convoy without ships cannot retain cargo.")
        if states != {uid: item["after"] for uid, item in snapshots.items()}:
            raise ValueError("The ship and cargo damage must match the loss snapshots.")
        if after_groups != expected_groups:
            raise ValueError("Remove only sunk members from the affected docked group manifests.")
    else:
        raise ValueError("Select shipping damage or partisan defection.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_ground_nim(row):
    window, _ = validate_facility_review({**row, "counter_changes": []})
    if window[2] != GROUND_NIM_PHASE or not isinstance(row.get("rolls"), list):
        raise ValueError("Ground NIM takes place during Initial Administration.")
    rolls = [validate_roll(roll) for roll in row["rolls"]]
    rounding = validate_roll(row["rounding"]) if row.get("rounding") is not None else None
    if any(roll["roll_type"] != "1D10" for roll in rolls) or rounding and rounding["roll_type"] != "percentile":
        raise ValueError("Ground NIM uses D10s and percentile rounding when required.")
    allowance = ground_nim_allowance(row.get("agency"), row.get("side"), row.get("year"), [r["value"] for r in rolls],
                                    rounding["value"] if rounding else None)
    if type(row.get("allowance")) is not int or row["allowance"] != allowance:
        raise ValueError("The stack allowance must match the selected Ground NIM row.")
    return {**row, "rolls": rolls, "rounding": rounding}


def validate_ground_nim_contact(row, canonical_key=tuple, hexes=None):
    window, _ = validate_facility_review({**row, "counter_changes": []})
    site = field_site(row.get("marker_site"), canonical_key, hexes)
    signature = row.get("signature")
    if (window[2] != GROUND_NIM_PHASE or not isinstance(row.get("search_id"), str) or not row["search_id"]
            or row.get("owner") not in SIDES or row.get("marker_face") != "R" or row.get("report") is not None
            or not isinstance(signature, str) or len(signature) != 64 or any(c not in "0123456789abcdef" for c in signature)):
        raise ValueError("Record only the opposing marker transition for the Ground NIM contact.")
    return {**row, "marker_site": list(site)}


def validate_ground_nim_history(entries):
    searches, used, seen = {}, {}, set()
    for entry in entries:
        if entry["kind"] == GROUND_NIM:
            row = entry["payload"]
            stamp = tuple(row["window"][:2]), row["agency"]
            if stamp in seen:
                raise ValueError("A Ground NIM row can be used once per Player Turn.")
            seen.add(stamp)
            searches[entry["action_id"]] = row
        elif entry["kind"] == GROUND_NIM_CONTACT:
            row = entry["payload"]
            source = row["search_id"]
            search = searches.get(source)
            sites = used.setdefault(source, set())
            site = tuple(row["marker_site"])
            if (not search or search["side"] == row["owner"] or row["window"] != search["window"]
                    or len(sites) >= search["allowance"] or site in sites):
                raise ValueError("Ground NIM must use one available allowance in the same Initial Phase.")
            sites.add(site)


def validate_victory_event(row, canonical_key=tuple, hexes=None):
    _, _ = validate_facility_review({**row, "counter_changes": []})
    date = victory_date(row.get("date"))
    operation = row.get("operation")
    if operation == "objective":
        if (not isinstance(row.get("name"), str) or not row["name"].strip()
                or row.get("class") not in ("named", "city_port", "capture")
                or row["class"] == "capture" and row["name"].casefold() not in REVIEWED_CAPTURE_BONUSES
                or not isinstance(row.get("sites"), list) or not row["sites"]):
            raise ValueError("Record a named city or reviewed major city or qualifying port.")
        sites = [field_site(site, canonical_key, None) for site in row["sites"]]
        if len(set(sites)) != len(sites):
            raise ValueError("A victory objective must use distinct city or port hexes.")
        return {**row, "sites": [list(site) for site in sites]}
    if operation == "objective_roster":
        objects = row.get("objectives")
        if not isinstance(objects, list) or not objects or any(not isinstance(item, dict) for item in objects):
            raise ValueError("Register at least one reviewed scoring location.")
        reviewed = [validate_victory_event({**row, **item, "operation": "objective", "class": "city_port"},
                                            canonical_key, hexes) for item in objects]
        names = [item["name"].casefold() for item in reviewed]
        sites = [tuple(site) for item in reviewed for site in item["sites"]]
        if len(names) != len(set(names)) or len(sites) != len(set(sites)):
            raise ValueError("Score each reviewed city or port footprint only once.")
        return {**row, "objectives": [{"name": item["name"], "sites": item["sites"]} for item in reviewed]}
    if operation in ("review_volga", "cut_volga"):
        from game.volga_victory import validate_volga_review

        return validate_volga_review(row, lambda site: field_site(site, canonical_key, hexes))
    if operation in ("isolate_city", "reopen_city"):
        if (not VICTORY_FIRST <= date <= VICTORY_LAST or row.get("side") != "allied"
                or not isinstance(row.get("name"), str) or not row["name"].strip()
                or not isinstance(row.get("sites"), list) or not row["sites"]):
            raise ValueError("Review a named Allied Great City during the standalone campaign.")
        sites = [field_site(site, canonical_key, None) for site in row["sites"]]
        site = field_site(row.get("site"), canonical_key, None)
        if len(set(sites)) != len(sites) or site not in sites:
            raise ValueError("The selected Great City hex must belong to its reviewed footprint.")
        result = {**row, "sites": [list(key) for key in sites], "site": list(site)}
        if operation == "isolate_city":
            if {"isolation_id", "supply", "points"} & row.keys():
                raise ValueError("An isolation review does not award victory points.")
            return result
        supply = row.get("supply")
        if (not isinstance(row.get("isolation_id"), str) or not row["isolation_id"]
                or not isinstance(supply, dict) or not isinstance(supply.get("nation"), str) or not supply["nation"]
                or any(not isinstance(supply.get(key), list) or not supply[key] for key in ("loc", "msr"))
                or not 0 <= to_fraction(supply.get("cost")) <= 6
                or to_fraction(row.get("points")) != victory_award("reopen_great_city", "allied", row["date"], 1)):
            raise ValueError("Award 100 VP for a reviewed reopened line from an Allied National Supply Source.")
        source = list(field_site(supply.get("source"), canonical_key, None))
        loc, msr = ([list(field_site(key, canonical_key, None)) for key in supply[field]] for field in ("loc", "msr"))
        if source != loc[0] or loc[-1] != msr[0] or msr[-1] != list(site):
            raise ValueError("The recorded LOC and MSR must connect the national source to the Great City.")
        return {**result, "supply": {**supply, "source": source, "loc": loc, "msr": msr}}
    if operation == "award":
        if not isinstance(row.get("reference"), str) or not row["reference"].strip() or row.get("category") == "government_move":
            raise ValueError("Record a unique source for the reviewed VP award.")
        expected = victory_award(row.get("category"), row.get("side"), row["date"], row.get("quantity"))
        if expected != to_fraction(row.get("points")):
            raise ValueError("The VP award must match the printed side and date.")
    elif operation == "final":
        axis, allied = to_fraction(row.get("axis")), to_fraction(row.get("allied"))
        method = row.get("method", "chart")
        if min(axis, allied) < 0 or method not in ("chart", "agreed"):
            raise ValueError("Record valid totals and the governing victory method.")
        if method == "chart" and (date <= VICTORY_LAST or victory_level(axis, allied)[0] != row.get("result")):
            raise ValueError("Only a completed campaign can record its matching final victory level.")
        if method == "agreed" and (not isinstance(row.get("agreed_winner"), str)
                                   or row["agreed_winner"] not in AGREED_WINNERS
                                   or AGREED_WINNERS[row["agreed_winner"]] != row.get("result")
                                   or row.get("axis_accept") is not True or row.get("allied_accept") is not True
                                   or not isinstance(row.get("terms"), str) or not row["terms"].strip()
                                   or "lines" not in row):
            raise ValueError("Record agreed victory conditions and both players' acceptance.")
        if "lines" in row:
            lines = row["lines"]
            unresolved = row.get("unresolved")
            if (not isinstance(lines, list) or not isinstance(unresolved, list)
                    or any(not isinstance(name, str) for name in unresolved) or method == "chart" and unresolved
                    or any(not isinstance(line, list) or len(line) != 3
                           or any(not isinstance(value, str) for value in line[:2])
                           or to_fraction(line[2]) < 0
                           or line[1] not in ("Axis", "Allied") and to_fraction(line[2]) != 0 for line in lines)):
                raise ValueError("Record the reviewed final scoring rows and outstanding objectives.")
            if any(sum(to_fraction(line[2]) for line in lines if line[1] == side) != total
                   for side, total in (("Axis", axis), ("Allied", allied))):
                raise ValueError("The final score breakdown must match the recorded totals.")
    else:
        raise ValueError("Unknown Barbarossa victory event.")
    return row


def validate_supply_terminal_capture(row, canonical_key=tuple, hexes=None):
    _, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    terminal = row.get("terminal")
    if (not isinstance(terminal, dict) or terminal.get("hex_key") not in (site, list(site))
            or not isinstance(terminal.get("unit_id"), str) or not terminal["unit_id"]
            or terminal.get("entrained") or terminal.get("terminal_transit") or terminal.get(TERMINAL_QM_CARRIAGE)
            or row.get("operation") != "capture_terminal" or not isinstance(row.get("capture_id"), str)
            or not row["capture_id"]
            or victory_award("capture_st_qm", row.get("side"), row.get("date"), 1) != to_fraction(row.get("points"))):
        raise ValueError("Record the captured Supply Terminal, durable occupation and printed 20 VP.")
    if hexes is not None:
        terminal = restore_units([terminal], canonical_key, hexes)[terminal["unit_id"]]
    if changes and (len(changes) != 1 or changes[0]["before"] != terminal or changes[0]["after"] is not None):
        raise ValueError("Remove only the specified captured terminal if it is still on the map.")
    return {**row, "site": list(site), "terminal": terminal, "counter_changes": changes}


def terminal_capture_available(entries, uid, occupation_id):
    """Allow one capture until replacement, then require a new occupation (C16 p35)."""
    found_occupation = False
    for entry in reversed(entries):
        if entry["action_id"] == occupation_id:
            found_occupation = True
        kind = entry["kind"]
        if kind == TERMINAL_REPLACEMENT and entry["payload"]["counter_changes"][0]["unit_id"] == uid:
            break
        if kind == SUPPLY_TERMINAL_CAPTURE and entry["payload"]["terminal"]["unit_id"] == uid:
            return False
    return found_occupation


def validate_victory_history(entries):
    used, final = set(), False
    for index, entry in enumerate(entries):
        if entry["kind"] not in (VICTORY_EVENT, SUPPLY_TERMINAL_CAPTURE):
            continue
        row = entry["payload"]
        if final:
            raise ValueError("The final score is the last victory ledger entry.")
        if entry["kind"] == SUPPLY_TERMINAL_CAPTURE:
            uid = row["terminal"]["unit_id"]
            capture = port_capture(entries[:index], tuple(row["site"]))
            if (not capture or capture[:2] != (row["capture_id"], row["side"])
                    or capture[2] > tuple(row["window"][:2])
                    or not terminal_capture_available(entries[:index], uid, capture[0])):
                raise ValueError("A terminal capture needs a new durable occupation and can score once before replacement.")
            if not row["counter_changes"]:
                source = next(prior for prior in entries[:index] if prior["action_id"] == capture[0])
                if not any(change.get("before") == row["terminal"] and change.get("after") is None
                           for change in counter_changes(source)):
                    raise ValueError("The occupation must have removed the terminal if it is already off the map.")
        elif row["operation"] == "final":
            final = True
        elif row["operation"] in ("review_volga", "cut_volga"):
            from game.volga_victory import current_volga_occupation, pending_volga_review

            pending = pending_volga_review(entries[:index], row["traffic_side"])
            if row["operation"] == "review_volga" and pending:
                raise ValueError("A side can have only one active Volga corridor review.")
            if row["operation"] == "cut_volga":
                capture = current_volga_occupation(entries[:index], pending, tuple(row["site"])) if pending else None
                if (not capture or capture[:2] != (row["capture_id"], row["side"])
                        or capture[2] > tuple(row["window"][:2]) or pending["action_id"] != row["review_id"]
                        or not any(row["site"] in edge for edge in pending["payload"]["route"])):
                    raise ValueError("A Volga award must follow capture of a bank of the currently reviewed corridor.")
        elif row["operation"] in ("isolate_city", "reopen_city"):
            from game.great_city_supply import pending_city_isolation

            pending = pending_city_isolation(entries[:index], row["name"], row["sites"])
            if row["operation"] == "isolate_city" and pending:
                raise ValueError("A Great City can have only one active isolation finding.")
            if row["operation"] == "reopen_city" and (not pending or pending["action_id"] != row["isolation_id"]
                    or victory_date(pending["payload"]["date"]) > victory_date(row["date"])):
                raise ValueError("Reopening supply must follow the Great City's current isolation finding.")
        elif row["operation"] == "award":
            key = row["reference"].strip().casefold().removeprefix("source:"), row["category"], row["side"]
            if key in used:
                raise ValueError("This source and VP category already posted for that side.")
            used.add(key)


def validate_national_surrender(row, canonical_key=tuple, hexes=None):
    _, changes = validate_facility_review(row, canonical_key, hexes)
    operation, side = row.get("operation"), row.get("side")
    if (operation not in {"seat", "evade", "transfer", "fleet_arrival", "finnish_internment", *SURRENDER_RESULTS, *FINNISH_TERRITORIAL_DECISIONS}
            or side not in ("axis", "allied")
            or not isinstance(row.get("nation"), str) or not row["nation"].strip()):
        raise ValueError("Identify the government, side and national decision.")
    if row.get("cause") is not None and (not isinstance(row["cause"], str) or not row["cause"].strip()):
        raise ValueError("Identify the recorded attack or surrender source.")
    for field in ("origin", "destination"):
        row[field] = list(field_site(row[field], canonical_key, hexes)) if row.get(field) is not None else None
    if operation in ("seat", "evade", "exile"):
        if row.get("destination") is None or row["destination"] == row.get("origin"):
            raise ValueError("Choose a distinct government destination.")
    elif operation != "fleet_arrival" and row.get("destination") is not None:
        raise ValueError("Only a seat, evasion or exile has a government destination.")
    if operation not in ("seat", "transfer", "armistice", "national_terms", "finnish_internment",
                         *FINNISH_TERRITORIAL_DECISIONS) and row.get("origin") is None:
        raise ValueError("Register the government's current seat first.")
    ownership = row.get("ownership_changes")
    if not isinstance(ownership, list):
        raise ValueError("Invalid national territorial consequences.")
    if operation == "transfer":
        ownership = validate_ownership_changes(ownership, canonical_key, hexes, allow_neutral=True)
        if not ownership or not row.get("cause") or any(item["after"] != side for item in ownership):
            raise ValueError("Transfer eligible homeland hexes to the recorded victor.")
    elif operation in FINNISH_TERRITORIAL_DECISIONS:
        territory = row.get("territory")
        if row["nation"] != "finland" or side != "allied" or not row.get("cause") or not isinstance(territory, list) or not territory:
            raise ValueError("Record a reviewed Finnish territorial action linked to the mutual armistice.")
        territory = [field_site(site, canonical_key, hexes) for site in territory]
        if type(row.get("at_game_turn_start")) is not bool:
            raise ValueError("Record when the Finnish territorial action took effect.")
        if ownership != []:
            ownership = validate_ownership_changes(ownership, canonical_key, hexes, allow_neutral=True)
        recipient = "allied" if operation == "petsamo" else "neutral"
        if len(set(territory)) != len(territory) or any(
                tuple(change["key"]) not in territory or change["after"] != recipient for change in ownership):
            raise ValueError("Apply only the reviewed Finnish territory to the proper recipient.")
        row["territory"] = [list(site) for site in territory]
    elif ownership:
        raise ValueError("Territory transfer is recorded separately on the following Game Turn.")
    if (operation not in (*SURRENDER_RESULTS, "fleet_arrival", "finnish_internment") and changes
            or any(item["before"] is None or operation != "fleet_arrival" and item["after"] is not None for item in changes)):
        raise ValueError("Only surrender or exile can remove reviewed national forces.")
    orders = row.get("naval_orders")
    if not isinstance(orders, dict) or (operation != "unconditional" and orders):
        raise ValueError("Only unconditional surrender requires individual naval orders.")
    for uid, order in orders.items():
        if (not isinstance(uid, str) or not uid or not isinstance(order, dict)
                or naval_disposition(order.get("roll"), order.get("friendly_neutral")) != order.get("result")):
            raise ValueError("Naval orders must match the recorded surrender roll.")
    if operation == "fleet_arrival":
        uid, result = row.get("fleet_unit"), row.get("fleet_result")
        before, after = row.get("before_groups"), row.get("after_groups")
        if (not isinstance(uid, str) or not uid or row.get("destination") is None
                or result not in ("capture", "scuttle_at_nearest_neutral", "extended_to_friendly_neutral")
                or not isinstance(before, dict) or not isinstance(after, dict)
                or [change["unit_id"] for change in changes] != ([uid] if result != "extended_to_friendly_neutral" else [])):
            raise ValueError("The arriving ship and its disposition must match the surrender order.")
        expected = {}
        if changes:
            unit = changes[0]["before"]
            new = changes[0]["after"]
            if "nearest_port" in row:
                if row["nearest_port"] is not True:
                    raise ValueError("Confirm the nearest eligible port before capture or scuttling.")
                expected_ship = None
                if result == "capture":
                    expected_ship = {**unit, "naval_owner": side}
                    for field in ("naval_task_group", "naval_readiness", "naval_port_work", "naval_start_location"):
                        expected_ship.pop(field, None)
                if new != expected_ship:
                    raise ValueError("Transfer a captured hull to its new side and preserve its damage.")
            elif new is not None:
                raise ValueError("A legacy naval surrender record removes its original counter.")
            if list(unit["hex_key"] or ()) != row["destination"] or set(before) != ({unit["naval_task_group"]} if unit.get("naval_task_group") else set()):
                raise ValueError("Apply the surrender order at the arrived ship's recorded port.")
            for key, group in before.items():
                if (not group.get("port") or group.get("cargo") or group.get("site") != row["destination"]
                        or uid not in group.get("members", ())):
                    raise ValueError("The surrendering ship must be in its recorded docked group.")
                members = [member for member in group["members"] if member != uid]
                if members:
                    expected[key] = {**group, "members": members}
        if after != expected or (not changes and before):
            raise ValueError("Detach only the captured or scuttled ship from its former fleet.")
    if operation == "national_terms":
        evidence, date = row.get("terms"), row.get("date")
        if not isinstance(evidence, dict) or not isinstance(row.get("nation_name"), str) or side != "allied":
            raise ValueError("Identify the Axis nation, the printed provision and its reviewed evidence.")
        national_terms(row["nation_name"].casefold(), evidence, date)
        sites = [field_site(site, canonical_key, hexes) for site in evidence["sites"]]
        if len(sites) != len(set(sites)):
            raise ValueError("National surrender objectives must be distinct.")
        row["terms"] = {**evidence, "sites": [list(site) for site in sites]}
        if "withdrawal_sites" in evidence:
            if evidence["policy"] != "finnish_armistice" or not isinstance(evidence["withdrawal_sites"], list):
                raise ValueError("The German and Soviet withdrawal area belongs to the mutual Finnish armistice.")
            area = [field_site(site, canonical_key, None) for site in evidence["withdrawal_sites"]]
            if not area or len(set(area)) != len(area):
                raise ValueError("Record distinct hexes in the reviewed withdrawal area.")
            row["terms"]["withdrawal_sites"] = [list(site) for site in area]
    if operation == "finnish_internment" and (row["nation"] != "finland" or side != "allied" or not row["cause"]
                                              or row["window"][2] != "end_player_turn"):
        raise ValueError("Record Finnish internment during the German end of turn.")
    if operation in ("national_terms", "finnish_internment"):
        before, after = row.get("before_groups"), row.get("after_groups")
        removed = {item["unit_id"] for item in changes}
        removed_by_group = defaultdict(set)
        for item in changes:
            if group := item["before"].get("naval_task_group"):
                removed_by_group[group].add(item["unit_id"])
        if not isinstance(before, dict) or not isinstance(after, dict) or set(before) != set(removed_by_group):
            raise ValueError("List every affected naval manifest in the national withdrawal.")
        revised = {}
        for group, manifest in before.items():
            if manifest.get("cargo") or not removed_by_group[group] <= set(manifest["members"]):
                raise ValueError("Withdraw only the national ships from their original unloaded manifests.")
            remaining = [uid for uid in manifest["members"] if uid not in removed]
            if remaining:
                revised[group] = {**manifest, "members": remaining}
        if revised != after:
            raise ValueError("Retain the allied fleet members unaffected by this national withdrawal.")
    if "sponsor" in row:
        sponsor = row["sponsor"]
        if (operation != "exile" or not isinstance(sponsor, dict)
                or any(not isinstance(sponsor.get(key), str) or not sponsor[key] for key in ("name", "nation_id"))
                or not isinstance(sponsor.get("units"), list) or not sponsor["units"]
                or any(not isinstance(uid, str) or not uid for uid in sponsor["units"])
                or len(set(sponsor["units"])) != len(sponsor["units"])
                or set(sponsor["units"]) & {item["unit_id"] for item in changes}):
            raise ValueError("Only surviving, distinct exile counters can have a reviewed sponsor.")
    return {**row, "counter_changes": changes, "ownership_changes": ownership}


def validate_stranded_special_forces(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    contacts = row.get("contacts")
    affected = {change["unit_id"] for change in changes}
    if (window[2] not in ("movement_ground_and_air", PURSUIT) or row.get("side") not in SIDES
            or not changes or not isinstance(contacts, dict) or contacts.keys() != affected
            or any(change["after"] is not None or change["before"].get("hex_key") is None for change in changes)
            or any(not isinstance(ids, list) or not ids or any(not isinstance(uid, str) or not uid for uid in ids)
                   or len(set(ids)) != len(ids) or affected.intersection(ids) for ids in contacts.values())):
        raise ValueError("A stranded Special Forces loss requires verified opponents and the end of Movement or Pursuit.")
    return {**row, "counter_changes": changes}


def validate_qm_weather(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    checks = row.get("checks")
    if window[2] != QM_WEATHER_PHASE or row.get("side") != "axis" or not isinstance(checks, list) or not checks:
        raise ValueError("Record German Quartermaster weather checks during Axis Initial Supply and Events.")
    units, lost, verified = set(), {}, []
    for check in checks:
        if not isinstance(check, dict):
            raise ValueError("Invalid Quartermaster weather check.")
        uid = check.get("unit_id")
        if not isinstance(uid, str) or not uid or uid in units or check.get("weather") not in ("P", "S"):
            raise ValueError("Record one Poor or Severe weather check per Quartermaster.")
        site = field_site(check.get("site"), canonical_key, hexes)
        roll = validate_roll(check.get("roll"))
        if roll["roll_type"] != "1D10":
            raise ValueError("A Quartermaster weather check uses one D10.")
        verified.append({**check, "site": site, "roll": roll})
        units.add(uid)
        if roll["value"] >= 4:
            lost[uid] = tuple(site)
    if any(change["after"] is not None for change in changes) or lost != {
            change["unit_id"]: tuple(change["before"].get("hex_key") or ()) for change in changes}:
        raise ValueError("Remove exactly the Quartermasters that rolled 4 or higher at their recorded hexes.")
    return {**row, "checks": verified, "counter_changes": changes}


def validate_soviet_special_action(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    destination = field_site(row.get("destination"), canonical_key, None)
    uid, operation = row.get("unit_id"), row.get("operation")
    if not isinstance(uid, str) or not uid or site == destination:
        raise ValueError("Record the special unit and its adjacent destination.")
    if operation == "recon":
        if window[2] != "movement_ground_and_air" or changes or row.get("attack_id"):
            raise ValueError("Ground reconnaissance takes place during Ground Movement.")
        if "marker_face" in row:
            row = validate_stack_marker(row, canonical_key, hexes)
            if tuple(row["marker_site"]) != destination or row["spotters"] != [uid]:
                raise ValueError("Dovator must reveal the recorded adjacent stack.")
    elif operation in ("dovator_retreat", "omsbon_retreat"):
        if (window[2] != "combat_resolution" or not isinstance(row.get("attack_id"), str) or not row["attack_id"]
                or type(row.get("success")) is not bool or len(changes) != int(row["success"])):
            raise ValueError("Record the pre-combat attempt and corresponding retreat.")
        if operation == "omsbon_retreat":
            roll = validate_roll(row.get("roll"))
            if (type(row.get("base_drm")) is not int or row.get("modifier") != row["base_drm"] + 1
                    or roll["roll_type"] != "1D10" or row["success"] != (roll["value"] + row["modifier"] >= 7)):
                raise ValueError("OMSBON adds +1 DRM to the Success Table retreat check.")
        elif not row["success"] or "roll" in row:
            raise ValueError("Dovator can withdraw before combat without an OMSBON roll.")
        if changes:
            before, after = changes[0]["before"], changes[0]["after"]
            if (changes[0]["unit_id"] != uid or after is None or before["type_id"] != after["type_id"]
                    or field_site(before.get("hex_key"), canonical_key, hexes) != site
                    or field_site(after.get("hex_key"), canonical_key, hexes) != destination):
                raise ValueError("The successful pre-combat retreat must move the same counter to its destination.")
    else:
        raise ValueError("Unknown Soviet special action.")
    return {**row, "site": list(site), "destination": list(destination), "counter_changes": changes}


def validate_stack_marker(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    marker = field_site(row.get("marker_site"), canonical_key, hexes)
    signature = row.get("signature")
    if (changes or row.get("owner") not in ("allied", "axis") or row.get("marker_face") not in ("H", "R")
            or not isinstance(signature, str) or len(signature) != 64
            or any(value not in "0123456789abcdef" for value in signature)):
        raise ValueError("Record one ground stack marker and its verified stack identity.")
    report = row.get("report")
    if row["marker_face"] == "H":
        if site != marker or report is not None or row.get("spotters") or row.get("roll"):
            raise ValueError("A hidden marker contains no opposing-stack disclosure.")
    else:
        spotters = row.get("spotters")
        if (site == marker or window[2] != "movement_ground_and_air" or not isinstance(spotters, list)
                or len(spotters) not in (1, 3) or any(not isinstance(uid, str) or not uid for uid in spotters)
                or len(set(spotters)) != len(spotters)
                or not isinstance(report, dict) or set(report) != {"strength", "points_kind", "points", "motorised", "fortifications"}
                or report.get("points_kind") not in ("ASE", "ATE")):
            raise ValueError("Record only the permitted disclosures for an adjacent ground stack.")
        for key in ("strength", "points"):
            if report[key] is not None and to_fraction(report[key]) < 0:
                raise ValueError("A reported combat value cannot be negative.")
        count = report["motorised"]
        if count is not None and (type(count) is not int or count < 0):
            raise ValueError("Report the count of motorised units.")
        roll = validate_roll(row.get("roll"))
        fort = report["fortifications"]
        if roll["roll_type"] != "1D10":
            raise ValueError("Fortification disclosure uses a D10.")
        if roll["value"] <= 3:
            valid = fort is None
        elif roll["value"] <= 8:
            valid = isinstance(fort, dict) and set(fort) == {"field_works"} and type(fort["field_works"]) is bool
        else:
            valid = (isinstance(fort, dict) and set(fort) == {"types"} and isinstance(fort["types"], list)
                     and all(isinstance(kind, str) and kind for kind in fort["types"]))
        if not valid:
            raise ValueError("Reveal only the fortification information allowed by the roll.")
        row = {**row, "roll": roll}
    return {**row, "site": list(site), "marker_site": list(marker), "counter_changes": []}


def validate_stack_marker_history(entries):
    used = set()
    for entry in entries:
        if entry["kind"] not in (STACK_REVEAL, SOVIET_SPECIAL_ACTION):
            continue
        row = entry["payload"]
        for uid in row.get("spotters", ()):
            key = (*row["window"][:2], uid)
            if key in used:
                raise ValueError("A recce unit can spot only one stack this Player Turn.")
            used.add(key)


def validate_soviet_special_history(entries):
    used, ski_counts = set(), {}
    for entry in entries:
        if entry["kind"] == SOVIET_SPECIAL_ACTION:
            row = entry["payload"]
            key = (row["unit_id"], row.get("attack_id") or tuple(row["window"][:2]))
            if key in used:
                raise ValueError("The Soviet special action was already recorded for this counter.")
            used.add(key)
        elif entry["kind"] == SOVIET_SKI_CONVERSION:
            row = entry["payload"]
            key = row["pair"], row["year"]
            ski_counts[key] = ski_counts.get(key, 0) + 1
            if ski_counts[key] > 2:
                raise ValueError("This ski and light infantry formation has already converted twice this calendar year.")


def validate_ski_conversion(row, canonical_key=tuple, hexes=None):
    _, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    if (type(row.get("year")) is not int or row["year"] < 1941 or row.get("city") not in SKI_CONVERSION_CITIES
            or len(changes) != 1 or not changes[0]["after"]):
        raise ValueError("Record a dated ski and light infantry conversion in a Major or Great City.")
    before, after = changes[0]["before"], changes[0]["after"]
    pair = SKI_CONVERSION_PAIRS.get(before["type_id"])
    from_face = row.get("from_face")
    if (not pair or row.get("pair") != pair or before["type_id"] != after["type_id"]
            or from_face not in ("front", "back") or before.get("active_face") not in (None, "unassigned", from_face)
            or {from_face, after.get("active_face")} != {"front", "back"}
            or any(field_site(unit.get("hex_key"), canonical_key, hexes) != site for unit in (before, after))):
        raise ValueError("The same verified ski formation must switch to its alternate face in place.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_ground_recce(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    turn = validate_turn_state(row.get("before_turn"))
    site = field_site(row.get("site"), canonical_key, hexes)
    attack_id = row.get("attack_id")
    attack = next((item for item in pending_ground_attacks(turn) if item["attack_id"] == attack_id), None)
    groups = row.get("groups")
    if (not attack or tuple(attack["target_hex"]) != site
            or window != [turn["game_turn"], turn["player_turn_index"], "combat_resolution"]
            or current_substep(turn)["substep_id"] != "combat_resolution"
            or effective_option(turn["rules_profile"]["options"], "fog_of_war") == "off"
            or not isinstance(groups, list) or len(groups) != 2):
        raise ValueError("Record reconnaissance for a pending combat using Fog of War.")
    members, counts, standalone = set(), [], set()
    attack_members = set(attack["attacker_ids"])
    for index, group in enumerate(groups):
        if not isinstance(group, dict) or any(not isinstance(group.get(key), list) for key in ("standalone", "organic", "partisans")):
            raise ValueError("Record standalone and organic recce equivalents for both forces.")
        organic = group["organic"]
        if any(not isinstance(trio, list) or len(trio) != 3 for trio in organic):
            raise ValueError("Every organic recce equivalent requires three divisions.")
        ids = group["standalone"] + [uid for trio in organic for uid in trio]
        if (any(not isinstance(uid, str) or not uid for uid in ids + group["partisans"])
                or len(ids) != len(set(ids)) or members.intersection(ids)
                or (index == 0 and set(ids) - attack_members) or (index == 1 and attack_members.intersection(ids))
                or not set(group["partisans"]).issubset(group["standalone"])):
            raise ValueError("Reconnaissance equivalents require distinct formation instances.")
        members.update(ids)
        standalone.update(group["standalone"])
        counts.append(len(group["standalone"]) + len(organic))
    roll = validate_roll(row.get("roll"))
    if row.get("counts") != counts or roll["roll_type"] != "1D10" or row.get("outcome") != recce_outcome(*counts, roll["value"]):
        raise ValueError("The reconnaissance result must match the participating forces and D10.")
    lost = standalone if row["outcome"] == "losses" else set()
    if {change["unit_id"] for change in changes} != lost or any(change["after"] is not None for change in changes):
        raise ValueError("A recce loss removes each standalone recce counter.")
    return {**row, "site": list(site), "roll": roll, "before_turn": turn, "counter_changes": changes}


def validate_ground_recce_history(entries):
    declared, lost_attackers = set(), {}
    for entry in entries:
        if entry["kind"] == GROUND_RECCE:
            row = entry["payload"]
            attack_id = row["attack_id"]
            if attack_id in declared:
                raise ValueError("This attack already has a recorded reconnaissance result.")
            declared.add(attack_id)
            if row["outcome"] == "losses":
                lost_attackers[attack_id] = set(row["groups"][0]["standalone"])
        elif entry["kind"] in ("combat_decisive", "combat_stavka"):
            row = entry["payload"]
            decisive = row.get("decisive") or {}
            if set(decisive.get("recce_removed", ())) != lost_attackers.get(row.get("attack_id"), set()) and decisive:
                raise ValueError("The decisive combat participants must match the preceding recce losses.")


def validate_opening_air_review(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
        raise ValueError("Record the opening airbase or interception evidence.")
    window = row.get("window")
    if not isinstance(window, list) or len(window) != 3 or window[0] != 1 or not isinstance(window[2], str):
        raise ValueError("Soviet frontline air review applies on the first Game Turn.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    site = field_site(row.get("site"), canonical_key, hexes)
    if row.get("operation") == "front":
        if type(row.get("distance")) is not int or row["distance"] < 0:
            raise ValueError("Review the hex distance to the nearest Axis frontline.")
        # A printed front hex can be a map key without a saved occupied stack or ownership entry.
        front = field_site(row.get("front"), canonical_key, None)
        return {**row, "site": list(site), "front": list(front)}
    if (row.get("operation") != "interception" or not isinstance(row.get("unit_id"), str) or not row["unit_id"]
            or type(row.get("modifier")) is not int):
        raise ValueError("Select a Soviet fighter and a whole-number Success Table modifier.")
    roll = validate_roll(row.get("roll"))
    if roll["roll_type"] != "1D10":
        raise ValueError("Opening interception needs one D10.")
    return {**row, "site": list(site), "roll": roll}


def validate_norway_ssf_loss(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    replacement = row.get("replacement")
    if (row.get("side") not in ("axis", "allied") or len(changes) != 1 or changes[0]["after"] is not None
            or type(row.get("due")) is not int or row["due"] != window[0] + 4 or not isinstance(replacement, dict)):
        raise ValueError("A Norway SSF loss must schedule one flotilla four Game Turns later.")
    before = changes[0]["before"]
    assignment, face = replacement.get("face_assignment"), replacement.get("active_face")
    validate_assignment(assignment)
    if (face not in ("front", "back") or face == "back" and assignment["back_appearance"] != "Printed image"
            or any(before.get(field) for field in ("naval_task_group", "naval_cargo", "naval_port_work"))
            or replacement != norway_ssf_replacement(before, face, assignment)):
        raise ValueError("The free replacement must restore the same flotilla at full strength in the Norway Holding Box.")
    return {**row, "counter_changes": changes}


def validate_ice_exposure(row, canonical_key=tuple, hexes=None, *, thaw=False):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    if any(change["after"] is not None for change in changes):
        raise ValueError("Ice exposure records only eliminated counters.")
    if thaw:
        checked = validate_sea_ice_review(row, canonical_key, hexes)
        site = tuple(checked["site"])
        if (row["surface"] != "Water" or row["condition"] != "open" or row["game_turn"] != window[0]
                or not changes or any(change["before"]["hex_key"] != site for change in changes)):
            raise ValueError("Thaw casualties must have been on the full-water hex that opened.")
        return {**row, "site": list(site), "counter_changes": changes}
    checks = row.get("checks")
    if window[2] not in ICE_MOVEMENT_PHASES or not isinstance(checks, list) or not checks:
        raise ValueError("Check the counters remaining on sea ice at the end of Ground Movement or Pursuit.")
    sites, failed, checked = {}, {}, []
    for check in checks:
        if not isinstance(check, dict) or not isinstance(uid := check.get("unit_id"), str) or not uid or uid in sites:
            raise ValueError("Each stranded counter needs a distinct survival roll.")
        site = field_site(check.get("site"), canonical_key, hexes)
        sites[uid] = site
        roll = validate_roll(check.get("roll"))
        if roll["roll_type"] != "1D10" or check.get("survived") is not ice_survives(roll["value"]):
            raise ValueError("Survival must match the recorded Success Table roll.")
        if not check["survived"]:
            failed[uid] = site
        checked.append({**check, "site": list(site), "roll": roll})
    if failed != {change["unit_id"]: tuple(change["before"]["hex_key"]) for change in changes}:
        raise ValueError("Only counters failing the sea-ice survival roll are removed.")
    return {**row, "checks": checked, "counter_changes": changes}


def validate_port_restoration(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    if (window[2] != "initial_administration" or changes or row.get("side") not in SIDES
            or not isinstance(row.get("capture_id"), str) or not row["capture_id"]):
        raise ValueError("Review captured-port restoration in the new owner's Initial Administration.")
    if row.get("operation") == "repair_roll":
        if validate_roll(row.get("roll"))["roll_type"] != "1D10":
            raise ValueError("Captured ports need one D10 for repair restoration.")
    elif row.get("operation") == "demolition":
        roll = validate_roll(row.get("roll"))
        damage_roll = validate_roll(row["damage_roll"]) if row.get("damage_roll") is not None else None
        if (roll["roll_type"] != "1D10" or damage_roll and damage_roll["roll_type"] != "1D10"
                or row.get("port_type") not in PORT_BASING_CAPACITY
                or row.get("approach_drm") and row.get("approach_eligible") is not True
                or demolition_result(roll["value"], row.get("national_drm"), row.get("approach_drm"),
                                     (damage_roll or {}).get("value")) != (row.get("outcome"), row.get("hits"))):
            raise ValueError("Port demolition damage must match C16 p15 and the reviewed dice.")
        if "commando_support" in row:
            commandos = row["commando_support"]
            if (not row["approach_drm"] or not isinstance(commandos, list) or not commandos
                    or any(not isinstance(uid, str) or not uid for uid in commandos) or len(set(commandos)) != len(commandos)):
                raise ValueError("Identify the recorded commandos supporting the demolition adjustment.")
    elif row.get("operation") == "allocate_demolition":
        allocation = row.get("allocations")
        if (not isinstance(allocation, dict) or not allocation or any(
                key not in ("Port", *NAVAL_ENGINEERING_FACILITIES) or type(value) is not int or value < 1
                for key, value in allocation.items()) or row.get("reviewed_destroyed", False) not in (True, False)):
            raise ValueError("Record whole hits against the port and its distinct reviewed facilities.")
    elif row.get("operation") != "supply" or row.get("method") not in (None, "high_capacity_rail", "delivered_gsp", "delivered_fp"):
        raise ValueError("Review a qualifying supply route or the interruption of supply.")
    if "rail_path" in row:
        raw = row["rail_path"]
        if (row["operation"] != "supply" or row.get("method") != "high_capacity_rail"
                or not isinstance(raw, list) or len(raw) < 2):
            raise ValueError("Record the high-capacity railway from the supply source to the captured port.")
        path = [field_site(key, canonical_key, hexes) for key in raw]
        if path[-1] != site or len(set(path)) != len(path):
            raise ValueError("The captured-port supply railway must end at the port without repeating hexes.")
        row = {**row, "rail_path": [list(key) for key in path]}
    if "delivery_id" in row and (row["operation"] != "supply" or row.get("method") not in ("delivered_gsp", "delivered_fp")
                                  or not isinstance(row["delivery_id"], str) or not row["delivery_id"]):
        raise ValueError("Identify the recorded GSP or Fuel Point delivery to this port.")
    return {**row, "site": list(site), "counter_changes": []}


def validate_port_shipping(row, canonical_key=tuple, hexes=None):
    site = field_site(row.get("site"), canonical_key, hexes)
    if row.get("side") not in SIDES or not isinstance(row.get("capture_id"), str) or not row["capture_id"]:
        raise ValueError("Captured shipping needs a recorded port capture and recipient side.")
    if row.get("operation") == "release":
        destination = field_site(row.get("destination"), canonical_key, hexes)
        changes = row.get("counter_changes")
        if (not isinstance(changes, list) or not changes or any(not isinstance(change, dict) or change.get("before") is not None
                for change in changes) or not isinstance(row.get("source_id"), str)):
            raise ValueError("Release only shipping held outside play by a recorded capture.")
        inverse = [{**change, "before": change.get("after"), "after": None} for change in changes]
        window, normalized = validate_facility_review({**row, "counter_changes": inverse}, canonical_key, hexes)
        if window[2] != "initial_administration" or any(tuple(change["before"]["hex_key"]) != destination
                                                       for change in normalized):
            raise ValueError("Release shipping at the reviewed port in its owning Initial Administration.")
        return {**row, "site": list(site), "destination": list(destination), "counter_changes": [
            {**change, "before": None, "after": change["before"]} for change in normalized]}

    window, changes = validate_facility_review(row, canonical_key, hexes, allow_unchanged=True)
    anchor = field_site(row.get("anchor"), canonical_key, hexes)
    if (row.get("operation") != "resolve" or anchor == site or not isinstance(row.get("zone"), str) or not row["zone"]
            or any(type(row.get(key)) is not int or row[key] < 0 for key in ("escape_order", "escape_fuel"))
            or not isinstance(row.get("transport_rolls"), dict) or not isinstance(row.get("before_groups"), dict)
            or not isinstance(row.get("fleet"), list) or not row["fleet"]):
        raise ValueError("Review the fleet roster and its escape anchorage.")
    roster = {change["unit_id"]: change["before"] for change in changes}
    cargo_passengers = row.get("cargo_passengers", {})
    if (not isinstance(cargo_passengers, dict) or any(
            uid not in roster or unit != roster[uid] for uid, unit in cargo_passengers.items())):
        raise ValueError("Record the actual embarked passengers among the capture snapshots.")
    ids, prize_ids, escape_ids, types, manifests = set(), set(), set(), set(), set()
    fleet = []
    for ship in row["fleet"]:
        if not isinstance(ship, dict) or not isinstance(ship.get("unit"), dict) or not isinstance(ship.get("code"), str):
            raise ValueError("Record each reviewed ship and its printed type.")
        original = ship["unit"]
        uid, code = original.get("unit_id"), ship["code"]
        if (uid not in roster or uid in ids or tuple(original.get("hex_key") or ()) != site
                or {**original, "hex_key": site} != {**roster[uid], "hex_key": site}):
            raise ValueError("Each capture roll must match a distinct ship at the captured port.")
        ids.add(uid)
        fleet.append({**ship, "unit": roster[uid]})
        if gid := original.get("naval_task_group"):
            manifests.add(gid)
            group = row["before_groups"].get(gid, {})
            if not group.get("port") or group.get("site") != list(site) or uid not in group["members"]:
                raise ValueError("Resolve only the reviewed docked task groups.")
        if code in TRANSPORT_TYPES:
            prize = ship.get("prize_id")
            if (not isinstance(prize, str) or not prize or prize in prize_ids or prize in roster
                    or type(ship.get("capacity")) is not int or ship["capacity"] < 1 or code == "LC" and ship["capacity"] != 1):
                raise ValueError("Record the whole LC or NSP capacity and a distinct prize identifier.")
            types.add(code)
            prize_ids.add(prize)
        elif (type(ship.get("protection")) is not int or not 1 <= ship["protection"] <= len(HIT_POINTS)
              or validate_roll(ship.get("roll"))["roll_type"] != "1D10"):
            raise ValueError("Record one D10 and the reviewed hull protection per combatant.")
        if gid := ship.get("escape_group"):
            if not isinstance(gid, str) or gid in escape_ids or gid in row["before_groups"]:
                raise ValueError("Each new escape group needs a distinct identifier.")
            escape_ids.add(gid)
    if (ids & cargo_passengers.keys() or ids | cargo_passengers.keys() != roster.keys()
            or manifests != row["before_groups"].keys() or types != row["transport_rolls"].keys()
            or any(validate_roll(roll)["roll_type"] != "1D10" for roll in row["transport_rolls"].values())):
        raise ValueError("Supply one D10 per transport type and every affected manifest.")
    interrupted = sorted(gid for gid, group in row["before_groups"].items() if group.get("refueling"))
    if row.get("interrupted_refueling", []) != interrupted:
        raise ValueError("Record each unfinished docked refueling job interrupted by capture.")
    if ("barge_sea" in row and (row["barge_sea"] not in ("Calm", "Rough", "Stormy")
                               or not any(ship["code"] == "LB" for ship in fleet))
            or "barge_sea" not in row and any(ship["unit"].get("landing_barge_cargo") for ship in fleet)):
        raise ValueError("Record the reviewed sea conditions for landing barge escape.")
    checked = {**row, "site": list(site), "anchor": list(anchor), "fleet": fleet, "counter_changes": changes}
    expected, groups, _, results, losses = shipping_outcomes(checked)
    if (expected != changes or groups != row.get("after_groups") or results != row.get("results")
            or losses != row.get("captured_cargo", {})):
        raise ValueError("Shipping dispositions must match Rule 4.C.7.c–e and the recorded rolls.")
    from rules.captured_convoy_cargo import captured_cargo_quantities

    recovery = row.get("cargo_recovery")
    quantities = captured_cargo_quantities(losses)
    if quantities["lp_thirds"] or to_fraction(quantities["gsp"]) or to_fraction(quantities["fuel_points"]):
        if (not isinstance(recovery, dict) or not isinstance(recovery.get("nation"), str) or not recovery["nation"]
                or type(recovery.get("ready_turn")) is not int or recovery["ready_turn"] not in (window[0], window[0] + 1)
                or any(recovery.get(key) != value for key, value in quantities.items())):
            raise ValueError("Record the exact recovered fuel and supply stock for the captor's next Initial Phase.")
    elif recovery is not None:
        raise ValueError("Only captured supply and fuel cargo posts a stock recovery.")
    return checked


def validate_airbase_operation(row, canonical_key=tuple, hexes=None):
    from rules.air_operations import airbase_escape_modifier, basing_facilities, remove_airbase_capacity

    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    before, after = row.get("before_base"), row.get("after_base")
    operation, amount = row.get("operation"), row.get("amount")
    escapes = row.get("escape_reviews", {})
    if (not isinstance(escapes, dict) or escapes and (operation != "capture" or type(row.get("escape_year")) is not int
            or row["escape_year"] < 1939 or set(escapes) - {change["unit_id"] for change in changes})):
        raise ValueError("Air escape attempts belong to the affected aircraft at a captured airbase.")
    if (not isinstance(after, dict) or after.get("side") not in ("axis", "allied")
            or not valid_setup_location(base := after.get("base")) or base["kind"] != "airbase"
            or field_site(base.get("hex_key"), canonical_key, hexes) != site or type(amount) is not int or amount < 0):
        raise ValueError("Invalid airbase operation.")
    if after.get("removed"):
        if after.get("capacity") != 0 or after.get("hits") != 0 or operation not in ("capture", "expire_strip", "remove_airfields"):
            raise ValueError("A removed airbase has zero capacity and no damage.")
    else:
        operational_air_capacity(after.get("capacity"), after.get("hits"), water_only=after.get("water_only", False))
    if after.get("water_only") and operation not in ("register", "capture"):
        raise ValueError("A port-only floatplane base has no runway operation.")
    if "water_tender" in after and (after["water_tender"] is not True or after.get("water_only") is not True):
        raise ValueError("A DAV supports water operations without a runway.")
    if operation == "register":
        if before is not None or after["hits"] != amount or changes:
            raise ValueError("Initial registration records a base and its starting damage.")
    elif not isinstance(before, dict) or before.get("side") not in ("axis", "allied"):
        raise ValueError("Review the airbase's prior condition.")
    elif operation == "commando_capture":
        seizure = after.get("commando_seizure")
        if (not isinstance(seizure, dict) or window[2] != "movement_ground_and_air" or seizure.get("window") != window
                or after["side"] == before["side"] or seizure.get("side") != after["side"]
                or any(not isinstance(seizure.get(field), str) or not seizure[field] for field in ("unit_id", "movement_action"))
                or before.get("strip") or before.get("water_only") or before.get("removed") or amount or changes
                or after != {**before, "side": seizure["side"], "capture_turn": window[:2],
                             "commando_seizure": seizure, "base": base}):
            raise ValueError("A recorded commando seizure changes control of a permanent airbase during Movement.")
    elif operation == "commando_sabotage":
        commando, target = row.get("commando"), row.get("target_id")
        roll = validate_roll(row.get("roll"))
        drm, success = row.get("drm"), row.get("success")
        if (not isinstance(commando, dict) or commando.get("window") != window or commando.get("side") not in SIDES
                or commando["side"] == before["side"] or any(not isinstance(commando.get(field), str)
                or not commando[field] for field in ("unit_id", "movement_action"))
                or not isinstance(target, str) or not target or target == commando["unit_id"]
                or window[2] not in ("movement_ground_and_air", "pursuit_movement")
                or amount != 2 or after != before or roll["roll_type"] != "1D10" or type(drm) is not int
                or success is not (roll["value"] + drm >= 7) or row.get("loss_disposition") != "EFT"
                or [change["unit_id"] for change in changes] != [commando["unit_id"], *([target] if success else [])]):
            raise ValueError("Record the commando, reviewed target, movement cost and Success Table result.")
        agent, survivor = changes[0]["before"], changes[0]["after"]
        movement = agent.get("ground_movement", {})
        mode = movement.get("mode")
        if (mode not in ("Tactical", "Pursuit", "Road Pursuit") or movement.get("window") != window
                or survivor != ({**agent, "ground_movement": {**movement, "spent": str(to_fraction(movement["spent"]) + 2)}}
                                if success else None)):
            raise ValueError("The sabotage attempt spends 2 MPs on success or eliminates the commando on failure.")
        if success:
            original, damaged = changes[1]["before"], changes[1]["after"]
            basing = original.get("air_base") or {}
            face_fields = {"active_face", "image_path", "face_assignment"}
            if (basing.get("kind") != "airbase" or tuple(basing.get("hex_key") or ()) != site
                    or damaged is not None and (damaged["active_face"] == original["active_face"]
                        or any(damaged.get(key) != original.get(key) for key in (damaged.keys() | original.keys()) - face_fields))):
                raise ValueError("Success eliminates a based squadron or reduces the selected based wing in place.")
    elif operation == "review_mud":
        geography = after.get("mud_geography")
        sizes = after.get("mud_field_sizes", [])
        if not isinstance(sizes, list) or any(type(size) is not int or size <= 0 for size in sizes):
            raise ValueError("Review positive individual airfield capacities.")
        expected = {**before, "base": base, "mud_geography": geography}
        if "mud_field_sizes" in after:
            field_capacity = sum(sizes)
            if (field_capacity != before.get("field_capacity", field_capacity)
                    or field_capacity + int(bool(before.get("strip"))) > before["capacity"]):
                raise ValueError("Individual airfield capacities must match the reviewed runway total.")
            expected.update(mud_field_sizes=sizes, field_capacity=field_capacity)
        if amount or changes or geography not in ("developed", "outside") or after != expected:
            raise ValueError("Review the mud geography and individual airfield capacities matching the recorded total.")
    elif operation == "review_basing":
        facilities = basing_facilities(before)
        if (len(facilities) < 2 or not changes or amount != 0 or after != {**before, "base": base}):
            raise ValueError("Basing review assigns aircraft within a mixed airbase.")
        for change in changes:
            original, assigned = change["before"], change["after"]
            old_base, new_base = original.get("air_base") or {}, (assigned or {}).get("air_base") or {}
            facility = new_base.get("facility")
            if (old_base.get("kind") != "airbase" or tuple(old_base.get("hex_key") or ()) != site
                    or facility not in facilities or assigned != {**original, "air_base": {**old_base, "facility": facility}}):
                raise ValueError("Assign grounded aircraft to a reviewed facility at their existing base.")
    elif operation in ("expire_strip", "remove_airfields") or (
            operation == "capture" and before.get("strip") and row.get("loss_disposition") == "EHT"):
        strip = operation != "remove_airfields"
        expected = {**remove_airbase_capacity(before, field_capacity=amount, strip=strip), "base": base}
        if operation == "capture" and not expected.get("removed"):
            expected.update(side=after["side"], capture_turn=window[:2])
        phase_ok = (operation == "capture" or operation == "expire_strip" and window[2] == "initial_supply_and_events"
                    or not strip and window[2] in ("initial_supply_and_events", "initial_administration",
                                                   "initial_air_and_naval_coop", "pursuit_movement"))
        if (not phase_ok or expected != after or not strip and changes
                or any(not change["before"].get("air_base") for change in changes)
                or operation == "expire_strip" and not after.get("removed") and any(
                    change["before"]["air_base"].get("facility") != "airstrip" for change in changes)
                or strip and row.get("loss_disposition") != ("EHT" if operation == "capture" else "EFT")):
            raise ValueError("Review the removal phase, facility capacity and affected aircraft.")
    elif operation in ("repair", "damage"):
        delta = amount * (-1 if operation == "repair" else 1)
        if amount <= 0 or after != {**before, "hits": before["hits"] + delta, "base": base}:
            raise ValueError("Damage and repairs must change the recorded hits by the reviewed amount.")
        if operation == "repair" and (window[2] not in ("initial_administration", "movement_ground_and_air")
                or len(changes) != 1 or changes[0]["after"] is None):
            raise ValueError("An airbase repair needs a construction engineer's movement record.")
        if operation == "damage" and changes:
            raise ValueError("Record airbase damage after resolving the aircrew casualties separately.")
    elif operation == "capture":
        if (row.get("loss_disposition", "EFT") != "EFT" or after["side"] == before["side"]
                or after != {**before, "side": after["side"], "capture_turn": window[:2], "base": base}
                or any(not change["before"].get("air_base") for change in changes)):
            raise ValueError("Capture transfers the base and removes reviewed opposing aircraft.")
    else:
        raise ValueError("Unknown airbase operation.")
    if any(tuple(change["before"].get("hex_key") or ()) != site for change in changes):
        raise ValueError("The affected counters must be at the airbase.")
    if "aircraft_dispositions" in row:
        expected = {change["unit_id"]: ("EHT" if before and before.get("strip") and
                    (after.get("removed") or change["before"]["air_base"].get("facility") == "airstrip") else "EFT")
                    for change in changes}
        if operation != "capture" or row["aircraft_dispositions"] != expected:
            raise ValueError("Match each aircraft's capture disposition to its reviewed facility.")
    if operation in ("capture", "expire_strip"):
        for change in changes:
            review, escaped = escapes.get(change["unit_id"]), change["after"]
            if review is None:
                if escaped is not None:
                    raise ValueError("A surviving based aircraft needs a reviewed air escape.")
                continue
            if not isinstance(review, dict) or not isinstance(review.get("nation"), str):
                raise ValueError("Identify the nation and its escape modifier.")
            modifier = airbase_escape_modifier(review["nation"], row["escape_year"])
            roll = validate_roll(review.get("roll"))
            destination = field_site(review.get("destination"), canonical_key, hexes)
            if (modifier is None or review.get("modifier") != modifier or roll["roll_type"] != "1D10"
                    or destination == site or type(review.get("distance")) is not int
                    or not 0 < review["distance"] <= to_fraction(review.get("range"))
                    or bool(escaped) != (roll["value"] + modifier >= 7)):
                raise ValueError("An air escape must match the reviewed range and Success Table roll.")
            if escaped:
                destination_base = escaped.get("air_base")
                if (not valid_setup_location(destination_base) or destination_base["kind"] != "airbase"
                        or field_site(destination_base["hex_key"], canonical_key, hexes) != destination
                        or escaped != {**change["before"], "hex_key": escaped["hex_key"], "air_base": destination_base,
                                       "air_escape_until": window[0] + 1, "stack_order": escaped["stack_order"]}
                        or tuple(escaped["hex_key"]) != destination):
                    raise ValueError("An escaped aircraft moves to its reviewed base and records its inactivity.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_naval_task_group(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    if "strategic_approach" in row or "unreviewed_strategic_approach" in row:
        if (not isinstance(row.get("before_group"), dict) or row.get("hold") or not row.get("zones")
                or not isinstance(row.get("after_group"), dict) or not row["after_group"].get("port")):
            raise ValueError("A strategic approach must be part of a sailing leg arriving in port.")
    if "unreviewed_strategic_approach" in row:
        base_id = row["unreviewed_strategic_approach"]
        if not isinstance(base_id, str) or not base_id:
            raise ValueError("Identify the strategic port approach requiring review.")
    if "strategic_approach" in row:
        approach = row["strategic_approach"]
        if (not isinstance(approach, dict) or not isinstance(approach.get("base_id"), str)
                or not approach["base_id"] or not isinstance(approach.get("before_damage"), dict)
                or not isinstance(approach.get("arrivals"), list)
                or "storm_barges" in row or "unreviewed_strategic_approach" in row):
            raise ValueError("Record the intact arrival and its strategic port approach checks.")
        baseline = {key: value for key, value in row.items() if key != "strategic_approach"}
        baseline.update(after_group=approach["before_damage"], counter_changes=approach["arrivals"])
        baseline = validate_naval_task_group(baseline, canonical_key, hexes)
        arrival = baseline["after_group"]
        arrivals = baseline["counter_changes"]
        after, expected = port_approach_result(arrival, arrivals, approach.get("checks"),
                                               unreviewed=approach.get("unreviewed"))
        capacity, lost = port_approach_shipping_losses(approach["checks"], expected)
        cargo = arrival.get("cargo", {})
        if ("cargo_loss" in approach) != bool(cargo and lost):
            raise ValueError("Record cargo loss whenever a navigation hazard removes loaded shipping capacity.")
        if cargo and lost:
            loss = approach["cargo_loss"]
            if (not isinstance(loss, dict) or not isinstance(loss.get("rolls"), list)
                    or not isinstance(loss.get("ground_losses"), list)):
                raise ValueError("Review the cargo loss allocation after navigation damage.")
            embarked = validate_facility_snapshots(loss.get("counter_changes"), canonical_key, hexes)
            if {change["unit_id"] for change in embarked} & set(arrival["members"]):
                raise ValueError("Navigation cargo losses must identify distinct embarked counters.")
            remaining = validate_convoy_lift_losses(row["group_id"], cargo, capacity, lost, loss["rolls"],
                                                    loss["ground_losses"], embarked, loss.get("remaining"), validate_srp_split)
            after = {**after, "cargo": remaining}
            approach = {**approach, "cargo_loss": {**loss, "counter_changes": embarked}}
        if after != row["after_group"] or expected != changes:
            raise ValueError("Strategic port damage must match the sailing leg's recorded dice.")
        return {**baseline, "after_group": after, "counter_changes": changes,
                "strategic_approach": {**approach, "before_damage": arrival, "arrivals": arrivals}}
    segment = naval_segment(window)
    group_id = row.get("group_id")
    before, after = row.get("before_group"), row.get("after_group")
    if "joint_sailing" in row:
        validate_joint_sailing_row(row)
        field_site(row["joint_sailing"]["destination"], canonical_key, None)
    if "landing_barges" in row:
        barges = row["landing_barges"]
        if (not isinstance(before, dict) or row.get("hold") or not isinstance(barges, list) or not barges
                or any(not isinstance(uid, str) or uid not in before.get("members", ()) for uid in barges)
                or len(set(barges)) != len(barges) or "Convoy" not in before.get("kind", "")):
            raise ValueError("Record the verified landing barges belonging to the sailing convoy.")
    if "barge_ports" in row:
        ports = row["barge_ports"]
        if (not row.get("landing_barges") or not isinstance(ports, list) or not ports
                or any(not isinstance(port, dict) or not isinstance(port.get("zone"), str) or not port["zone"] for port in ports)):
            raise ValueError("Record the friendly ports supporting the landing-barge route.")
        sites = [field_site(port.get("site"), canonical_key, hexes) for port in ports]
        if len(sites) != len(set(sites)):
            raise ValueError("Record each supporting friendly port once.")
        row = {**row, "barge_ports": [{**port, "site": list(site)} for port, site in zip(ports, sites)]}
    unknown = row.get("unreviewed_barge_weather")
    if unknown is not None and (not isinstance(before, dict) or not isinstance(unknown, list) or not unknown
                                or any(zone not in row.get("zones", ()) for zone in unknown)):
        raise ValueError("Record the route zones with unreviewed landing barge weather.")
    storm = row.get("storm_barges")
    lost = []
    if storm is not None:
        if not isinstance(storm, dict) or not isinstance(before, dict):
            raise ValueError("Record storm losses on a sailing or station action.")
        lost, sailed = storm.get("members"), storm.get("before_losses")
        if (not isinstance(lost, list) or not lost or not isinstance(sailed, dict)
                or lost != [change["unit_id"] for change in changes if change["after"] is None]
                or storm.get("zone") not in row.get("zones", ())
                or any(uid not in before.get("members", ()) for uid in lost)
                or "Convoy" not in before.get("kind", "")
                or "landing_barges" in row and lost != row["landing_barges"]
                or after != sailing_loss_survivors(sailed, lost)):
            raise ValueError("Storm losses must match the eliminated barges and surviving convoy.")
        checked = validate_storm_passengers(storm, changes, canonical_key, hexes)
        if any(cost["side"] != row["side"] for cost in checked.get("civilian_barges", {}).values()):
            raise ValueError("Civilian replacement belongs to the sailing convoy's side.")
        row = {**row, "storm_barges": checked}
        after = sailed
    ice = row.get("naval_ice", {})
    if "naval_ice" in row and (not isinstance(ice, dict) or before is None or row.get("hold")
            or not isinstance(ice.get("winter_zones"), list) or not ice["winter_zones"]
            or ice["winter_zones"] != winter_route_zones(row["zones"], not before["port"], ice["winter_zones"])):
        raise ValueError("Record the entered W-line zones for the sailing leg.")
    if ice.get("icebreaker") and (not isinstance(ice["icebreaker"], str) or type(ice.get("distance")) is not int
                                   or not 0 <= ice["distance"] <= 4):
        raise ValueError("An icebreaker needs a reviewed W-line no more than four hexes from port.")
    if "sea_variations" in row:
        from rules.weather import parse_climate_zone_parts, subzone_sea_variation

        zones = row.get("zones") or ()
        pairs = set(zip(zones, zones[1:]))
        seen = set()
        if before is None or row.get("hold") or not isinstance(row["sea_variations"], list):
            raise ValueError("Sea condition variation is recorded only on a sailing leg.")
        for change in row["sea_variations"]:
            roll = validate_roll(change.get("roll"))
            parent, subzone = parse_climate_zone_parts(change.get("subzone"))
            prior, origin = parse_climate_zone_parts(change.get("from_subzone"))
            if (not subzone or not origin or parent != prior or subzone == origin or subzone in seen
                    or roll["roll_type"] != "1D10" or (change.get("entry_from"), change.get("zone")) not in pairs
                    or change.get("sea") != subzone_sea_variation(change.get("base_sea"), roll["faces"][0])):
                raise ValueError("Sea variation must match a same-climate subzone entry and its die roll.")
            seen.add(subzone)
    if "offshore_storms" in row:
        offshore = validate_offshore_storms(row["offshore_storms"], canonical_key, hexes)
        storm_zones = {item["zone"].casefold() for item in row.get("sea_variations", ()) if item["sea"] == "Stormy"}
        sailing_groups = row.get("joint_sailing", {}).get("groups", (group_id,))
        if any(uid in sailing_groups or storm["before_group"]["zone"].casefold() not in storm_zones
               for uid, storm in offshore.items()):
            raise ValueError("Offshore storm losses require a newly rolled storm in that convoy's zone.")
        row = {**row, "offshore_storms": offshore}
    search = row.get("search")
    floats = row.get("floatplane_search")
    emergency = row.get("fuel_emergency")
    if emergency is not None and (before is None or row.get("hold") or not isinstance(emergency, dict)):
        raise ValueError("Record fuel emergency rolls on a sailing leg to port.")
    full_supply, extended_codes = row.get("full_supply", False), row.get("extended_codes")
    long_sea_time = row.get("long_sea_time", False)
    cruise_fields = ("departure_fuel", "extended_supply", "recovery_until", "depleted_refuel_segments", "fuel_fraction",
                     "long_sea_time", "ship_departure_fuel")
    repair_turns = 0
    if (type(full_supply) is not bool or type(long_sea_time) is not bool
            or (full_supply or extended_codes is not None or long_sea_time) and (before is None or row.get("hold"))):
        raise ValueError("Review Extended Supply when sailing a formed task group.")
    if (search is not None or floats is not None) and (before is None or row.get("hold")):
        raise ValueError("Search Mode and floatplane scouting require sailing into a sea zone.")
    if "dkm" in row:
        if not isinstance(before, dict) or before.get("port") is not True or row.get("hold") or row.get("side") != "axis":
            raise ValueError("Record the DKM fuel restriction on an Axis departure from port.")
        validate_dkm_departure(row["dkm"], before.get("members", ()))
    if row.get("hold") is True:
        if (not isinstance(group_id, str) or not group_id or row.get("side") not in ("axis", "allied")
                or not isinstance(before, dict) or before.get("port") or before.get("segment") == segment):
            raise ValueError("Holding station requires a task group at sea in a fresh segment.")
        site = field_site(before.get("site"), canonical_key, hexes)
        if changes and (not lost or len(lost) != len(changes)
                        or any(tuple(change["before"]["hex_key"] or ()) != site
                               or change["before"].get("naval_task_group") != group_id for change in changes)):
            raise ValueError("Only storm losses may remove a member of the offshore group holding station.")
        if "beach_base" in row:
            if (not isinstance(row["beach_base"], str) or not row["beach_base"] or row.get("cost") != 0
                    or row.get("idle_fuel", 0) or after != hold_station(before, segment, 0, 0, beach=True)):
                raise ValueError("A supported beach station restarts only the landing craft's sea-time allowance.")
            return {**row, "counter_changes": changes}
        cost = group_station_cost(before)
        idle_fuel = group_idle_fuel(before, segment)
        if (before["fuel"] < cost + idle_fuel or not sea_time_available(before, segment) or row.get("cost") != cost
                or before.get("long_sea_time") and segment - before["at_sea_since"] == 7
                or row.get("idle_fuel", 0) != idle_fuel or after != hold_station(before, segment, cost, idle_fuel)):
            raise ValueError("Holding station exceeds the task group's sea time or fuel.")
        return {**row, "counter_changes": changes}
    if (not isinstance(group_id, str) or not group_id or row.get("side") not in ("axis", "allied")
            or not isinstance(after, dict) or not changes or any(change["after"] is None and change["unit_id"] not in lost for change in changes)
            or after.get("members") != [change["unit_id"] for change in changes] or type(after.get("fuel")) is not int
            or after["fuel"] < 0 or type(after.get("port")) is not bool):
        raise ValueError("Invalid task-group state or manifest.")
    site = field_site(after.get("site"), canonical_key, hexes)
    if before is None:
        ratings = row.get("ratings")
        if not isinstance(ratings, list) or len(ratings) != len(changes):
            raise ValueError("The formation needs each ship's reviewed tactical rating.")
        if any("fast_cruising" in rating and rating["fast_cruising"] is not True for rating in ratings):
            raise ValueError("A fast cruising exception requires an explicit chart confirmation.")
        fast = {index for index, rating in enumerate(ratings) if rating.get("fast_cruising")}
        kind, allowance = surface_group_type([(rating["code"], to_fraction(rating["speed"])) for rating in ratings],
                                             fast_exceptions=fast)
        escort_reviews = row.get("escort_reviews")
        expected_escorts = {}
        if escort_reviews is not None:
            if (not isinstance(escort_reviews, dict) or set(escort_reviews) != set(after["members"]) or fast
                    or any(not isinstance(escort_reviews[uid], dict) or escort_reviews[uid].get("code") != rating["code"]
                           for uid, rating in zip(after["members"], ratings))):
                raise ValueError("Escort/Support Group reviews must match all ships in the formation.")
            expected_escorts = escort_group_formation(group_id, after["name"], escort_reviews)
            kind, allowance = ESCORT_GROUP, 14
        if after.get("escort_groups", {}) != expected_escorts:
            raise ValueError("Record the original Escort/Support Group within its formation.")
        if ((after.get("kind"), after.get("allowance")) != (kind, allowance) or not after["port"]
                or any(field in after for field in cruise_fields)
                or after.get("fast_cruising_ships", []) != [uid for i, uid in enumerate(after["members"]) if i in fast]
                or row.get("cost") != 0 or row.get("zones") != [] or after.get("spent") != 0 or after.get("at_sea_since") is not None):
            raise ValueError("Invalid task-group formation or cruising class.")
        surplus = after.get("ship_fuel_surplus", {})
        if (not isinstance(surplus, dict) or surplus.keys() - set(after["members"])
                or len(surplus) == len(after["members"]) or any(to_fraction(value) <= 0 for value in surplus.values())):
            raise ValueError("Ship fuel reviews must retain a limiting balance and name only ships in the group.")
    else:
        if not isinstance(before, dict) or any(before.get(field) != after.get(field)
                                               for field in ("members", "kind", "allowance", "name", "cargo", "fast_cruising_ships", "escort_groups")):
            raise ValueError("A sailing leg preserves the task-group manifest and cruising class.")
        prior_site = field_site(before.get("site"), canonical_key, hexes)
        entered = naval_zone_cost(row.get("zones"), not before["port"], before["zone"])
        cost = entered + len(ice.get("winter_zones", ()))
        float_fuel = 0
        if floats is not None:
            if (not isinstance(floats, dict) or after["port"] or emergency is not None
                    or not any(label in before["kind"] for label in ("Task Force", "Battle Group"))
                    or floats != floatplane_leg(floats.get("ships"), entered, floats.get("previous_entries"))
                    or not set(floats["ships"]) <= set(before["members"])):
                raise ValueError("Record the reviewed floatplane ships, sailing leg and additional SMA.")
            float_fuel = floats["fuel"]
        spent = cost + float_fuel + (before["spent"] if before["segment"] == segment else 0)
        if full_supply:
            require_full_departure_ammunition(change["before"] for change in changes)
        cruising = prepare_cruising_leg(before, segment, full_supply=full_supply, extended_codes=extended_codes,
                                        long_sea_time=long_sea_time)
        idle_fuel = group_idle_fuel(before, segment)
        search_fuel = 0
        if search is not None:
            if (not isinstance(search, dict) or not isinstance(search.get("codes"), list)
                    or len(search["codes"]) != len(changes)
                    or search != search_sailing(before["kind"], search["codes"], row["zones"], not before["port"])):
                raise ValueError("Search Mode must match the destroyer manifest, entered zones, and fuel cost.")
            search_fuel = search["fuel"]
        fuel_spent = cost + idle_fuel + search_fuel + float_fuel
        if emergency is not None:
            require_depleted_return(before, arrive=after["port"], confirmed=row.get("emergency_port_confirmed"),
                                    spent=spent, search=search is not None)
            damage = emergency.get("damage")
            if bool(cost) != (damage is not None):
                raise ValueError("Roll for fuel damage only when entering a new sea zone.")
            if damage is not None:
                repair_turns = fuel_damage_duration(cost, naval_combat_die(damage)["value"])
            fuel_spent = idle_fuel = 0
        expected_cruise = finish_cruising_leg(cruising, segment, after["port"], fuel_spent)
        if emergency is not None:
            expected_cruise["depleted_refuel_segments"] = naval_combat_die(emergency.get("refuel"))["value"]
            expected_cruise.pop("fuel_fraction", None)
        if (site == prior_site or before.get("held_segment") == segment or row.get("cost") != cost
                or before.get("refueling") or before.get("depleted_refuel_segments") or after.get("refueling")
                or any(after.get(field) != expected_cruise.get(field) for field in (*cruise_fields, "ship_fuel_surplus",
                       "ship_sea_start", "ship_movement_credit", "ship_held"))
                or row.get("idle_fuel", 0) != idle_fuel or fuel_spent > cruising["fuel"] or after.get("fuel") != expected_cruise["fuel"]
                or after.get("spent") != spent
                or emergency is None and spent > cruising_allowance(cruising) * min(
                    emergency_capability(change["before"]) for change in changes)
                or after.get("segment") != segment
                or after.get("at_sea_since") != (None if after["port"] else cruising["at_sea_since"])
                or after.get("zone") != ("" if after["port"] else row["zones"][-1])
                or not after["port"] and cost < 1
                or (not after["port"] or cruising.get("long_sea_time")) and not sea_time_available(cruising, segment)):
            raise ValueError("The task-group leg disagrees with movement, fuel, or sea time.")
    for change in changes:
        old, new = change["before"], change["after"]
        origin = site if before is None else prior_site
        if change["unit_id"] in lost:
            if tuple(old["hex_key"] or ()) != origin or old.get("naval_task_group") != group_id or old.get("naval_port_work"):
                raise ValueError("Only sailing members of this convoy can be lost in the storm.")
            continue
        if (tuple(old["hex_key"]) != origin or tuple(new["hex_key"]) != site or new.get("naval_task_group") != group_id
                or old.get("naval_task_group") != (None if before is None else group_id)
                or new.get("naval_fuel_repair_turns", 0) != old.get("naval_fuel_repair_turns", 0) + repair_turns
                or any(old.get(key) != new.get(key) for key in old.keys() | new.keys()
                       if key not in ("hex_key", "stack_order", "naval_task_group", "naval_home_port", "naval_fuel_repair_turns"))):
            raise ValueError("Task-group actions preserve every member except location and naval assignment.")
        if old.get("naval_port_work"):
            raise ValueError("Ships undergoing port work are unavailable for task-group movement.")
        if (before is not None and before["port"] and old.get("naval_fuel_repair_turns")
                and (not after["port"] or row.get("emergency_port_confirmed") is not True or search is not None)):
            raise ValueError("A ship awaiting fuel damage repairs may only transfer directly to a confirmed repair port.")
        if before is not None and old.get("naval_emergency_required") and (
                before["port"] or not after["port"] or row.get("emergency_port_confirmed") is not True):
            raise ValueError("A ship awaiting emergency work can sail only to a confirmed suitable port.")
        if before is not None and emergency_return_due(old, window[0]) and (
                not after["port"] or row.get("emergency_port_confirmed") is not True or search is not None):
            raise ValueError("An emergency-repaired ship due back must sail directly to a confirmed Naval Dockyard.")
    return {**row, "after_group": {**row["after_group"], "site": list(site)}, "counter_changes": changes}


def validate_patrol_partner(row):
    partner = row.get("partner")
    if partner is not None and (not isinstance(partner, dict) or not isinstance(partner.get("uid"), str)
            or not partner["uid"] or partner["uid"] == row["uid"] or not isinstance(partner.get("before"), dict)
            or "after" not in partner or not coordination_candidate(row["before_patrol"], partner["before"])):
        raise ValueError("Record two different reduced flotillas on the same side and in the same patrol zone.")
    return partner


def validate_air_asw(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes, allow_unchanged=True)
    naval_segment(window)
    before, after = row.get("before_patrol"), row.get("after_patrol")
    if (row.get("operation") != AIR_ASW or row.get("side") not in SIDES or row.get("mover") not in SIDES
            or not isinstance(before, dict) or not before.get("active") or before.get("side") == row["side"]
            or type(before.get("reduced")) is not bool
            or any(not isinstance(row.get(key), str) or not row[key] for key in ("uid", "aircraft", "zone"))
            or row["uid"] == row["aircraft"] or row.get("group_id") is not None and (
                not isinstance(row.get("group_id"), str) or not isinstance(row.get("leg"), str))):
        raise ValueError("Record an eligible Code A sortie against an opposing active submarine.")
    site = field_site(row.get("site"), canonical_key, hexes)
    partner = validate_patrol_partner(row)
    effect = validate_air_asw_dice(row)
    expected = None if effect["destroyed"] else {**before, "reduced": effect["reduced"]}
    damaged = effect["destroyed"] or effect["reduced"] != before["reduced"]
    relocated = row.get("reduced_station")
    losses = set()
    if partner:
        loss = row.get("loss_uid")
        if effect["destroyed"]:
            losses = patrol_members(row)
        elif effect["reduced"] and loss in patrol_members(row):
            losses = {loss}
        if (relocated is not None or (loss is not None) != (effect["reduced"] and not effect["destroyed"])
                or effect["reduced"] and not losses
                or partner["after"] != (None if partner["uid"] in losses else partner["before"])):
            raise ValueError("Apply Air ASW to the paired flotillas using the owner's single-loss choice.")
        expected = None if row["uid"] in losses else before
        damaged = False
    elif "loss_uid" in row:
        raise ValueError("An individual patrol cannot nominate a paired loss.")
    if relocated is not None:
        if (not isinstance(relocated, dict) or not damaged or effect["destroyed"] or before["mode"] == "forward"
                or not isinstance(relocated.get("zone"), str) or not relocated["zone"]):
            raise ValueError("Choose a new station only for a surviving flotilla just reduced in open water.")
        station = field_site(relocated.get("site"), canonical_key, hexes)
        if station == tuple(before["site"]):
            raise ValueError("Keep the original station without recording a relocation.")
        expected.update(site=list(station), zone=relocated["zone"])
        row = {**row, "reduced_station": {"site": list(station), "zone": relocated["zone"]}}
    if before == {} or after != expected or len(changes) != 1 + int(damaged) + len(losses):
        raise ValueError("Record the air sortie and any submarine reduction or loss.")
    aircraft = changes[0]
    if (aircraft["unit_id"] != row["aircraft"] or aircraft["after"] != {**aircraft["before"], "last_air_mission": {
            "kind": AIR_ASW, "player_turn": window[:2]}}):
        raise ValueError("An air ASW sortie must preserve its aircraft and record the mission.")
    if deck := row.get("carrier"):
        if (not isinstance(deck, dict) or not isinstance(deck.get("before_group"), dict)
                or not isinstance(deck.get("group_id"), str) or not isinstance(deck.get("ship"), str)
                or not isinstance(deck.get("codes"), str) or "A" not in deck["codes"] or deck["codes"] == "N/A"
                or not eligible_deck_aircraft(deck.get("deck_type"), deck.get("printed_type"), deck["codes"])
                or "I" in deck["codes"]):
            raise ValueError("Carrier ASW needs a reviewed Code A aircraft on an operating deck.")
        mapped = {key: list(field_site(deck.get(key), canonical_key, hexes)) for key in ("origin", "launch", "station")}
        cost = deck.get("launch_cost", 1)
        if (type(cost) is not int or cost not in (0, 1) or mapped["origin"] != deck["before_group"].get("site")
                or type(deck.get("leg_distance")) is not int or not 0 <= deck["leg_distance"] <= row["distance"]
                or deck.get("after_group") != deck_fuel(deck["before_group"], deck["ship"], cost)):
            raise ValueError("Record the carrier's live position, ASW flight distance and launch SMA.")
        require_ready_deck(deck, aircraft["before"], window, row["wings"], repeat=not cost)
        row = {**row, "carrier": {**deck, **mapped}}
    elif (aircraft["before"] or {}).get("naval_air_home"):
        raise ValueError("Record the ASW aircraft's operating carrier.")
    if partner:
        stations = {row["uid"]: before["site"], partner["uid"]: partner["before"]["site"]}
        if {change["unit_id"] for change in changes[1:]} != losses or any(
                change["after"] is not None or not change["before"]
                or change["before"]["hex_key"] != tuple(stations[change["unit_id"]]) for change in changes[1:]):
            raise ValueError("Remove only the paired flotillas lost to the air sortie.")
    if damaged:
        submarine = changes[1]
        old, new = submarine["before"], submarine["after"]
        allowed = {"face_assignment", "active_face", "image_path"}
        if relocated is not None:
            allowed.update(("hex_key", "stack_order"))
        if (submarine["unit_id"] != row["uid"] or tuple(before["site"]) != old["hex_key"]
                or (new is None) != effect["destroyed"] or new and (
                    new["hex_key"] != tuple(after["site"]) or old["active_face"] == new["active_face"]
                    or any(old.get(key) != new.get(key) for key in old.keys() | new.keys() if key not in allowed))):
            raise ValueError("Apply the recorded ASW hit to the flotilla's reviewed combat face.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_submarine_patrol(row, canonical_key=tuple, hexes=None):
    arrival = isinstance(row, dict) and row.get("operation") == "consolidate"
    window, changes = validate_facility_review(row, canonical_key, hexes, allow_unchanged=True, allow_arrival=arrival)
    operation, before, after = (row.get(key) for key in ("operation", "before_patrol", "after_patrol"))
    if (not isinstance(row.get("uid"), str) or not row["uid"] or operation not in
            ("deploy", "return", "recover_escape", "spot", "detect", "evade", "shadow", "asw", "attack",
             "consolidate", "replenish", "coordinate")):
        raise ValueError("Choose a submarine patrol operation.")
    partner = validate_patrol_partner(row)
    if partner and operation in ("deploy", "return", "recover_escape", "replenish", "consolidate"):
        raise ValueError("Resolve deployment, support and port movement for each flotilla separately.")
    if operation == "coordinate":
        if not partner or changes or before != after or partner["before"] != partner["after"]:
            raise ValueError("A coordination order joins the two patrols while preserving both counters.")
        naval_segment(window)
        return {**row, "counter_changes": changes}
    if operation == "consolidate":
        lost = row.get("lost")
        if (window[2] != "initial_administration" or not isinstance(lost, list) or len(lost) != 3
                or type(lost[0]) is not int or window[0] < lost[0] + 3 or row.get("side") not in SIDES
                or before is not None or after is not None or len(changes) != 1 or changes[0]["unit_id"] != row["uid"]
                or changes[0]["before"] is not None or not changes[0]["after"] or changes[0]["after"]["hex_key"] is None):
            raise ValueError("Record one consolidated submarine reinforcement due three Game Turns after its loss.")
        return {**row, "counter_changes": changes}
    segment = naval_segment(window)
    for patrol in (before, after):
        if patrol is None:
            continue
        if (not isinstance(patrol, dict) or patrol.get("side") not in SIDES or patrol.get("mode") not in PATROL_MODES
                or type(patrol.get("active")) is not bool or type(patrol.get("reduced")) is not bool
                or any(not isinstance(patrol.get(key), str) or not patrol[key] for key in ("zone", "home_zone"))
                or type(patrol.get("attacks")) is not int or patrol["attacks"] < 0):
            raise ValueError("Review the submarine patrol position and strength.")
        for key in ("site", "home"):
            field_site(patrol.get(key), canonical_key, hexes)
        submarine_range_limit(patrol.get("range"), patrol["mode"])
    if operation == "recover_escape":
        from rules.submarine_patrol import recovered_escape_patrol

        route, distance, escape = (row.get(field) for field in ("return_route", "escape_range", "escape_id"))
        if (len(changes) != 1 or changes[0]["unit_id"] != row["uid"] or not isinstance(escape, str) or not escape
                or row.get("side") not in SIDES or type(distance) is not int or distance < 1
                or not isinstance(route, list) or not route or len(route) - 1 > distance
                or any(not isinstance(zone, str) or not zone for zone in route) or len(set(route)) != len(route)):
            raise ValueError("Record the captured-port escape, flotilla and reviewed recovery route.")
        old, new = changes[0]["before"], changes[0]["after"]
        if (not old or not new or not old["hex_key"] or not new["hex_key"] or old["hex_key"] == new["hex_key"]
                or after != recovered_escape_patrol(before, window, new["hex_key"], route[-1])
                or any(old.get(key) != new.get(key) for key in old.keys() | new.keys() if key not in ("hex_key", "stack_order"))):
            raise ValueError("The recovery moves the original escaped flotilla to port.")
    elif operation in ("deploy", "return"):
        if not after or len(changes) != 1 or changes[0]["unit_id"] != row["uid"]:
            raise ValueError("A submarine patrol movement requires one flotilla snapshot.")
        old, new = changes[0]["before"], changes[0]["after"]
        if (not old or not new or tuple(after["site"]) != new["hex_key"]
                or any(old.get(key) != new.get(key) for key in old.keys() | new.keys() if key not in ("hex_key", "stack_order"))):
            raise ValueError("The submarine patrol must preserve the repositioned flotilla.")
        if operation == "deploy":
            route = after.get("route")
            if (not after["active"] or after.get("deployed") != window or after["attacks"] != 0
                    or old["hex_key"] != tuple(after["home"]) or not isinstance(route, list) or not route
                    or any(not isinstance(zone, str) or not zone for zone in route) or len(set(route)) != len(route)
                    or route[0] != after["home_zone"] or route[-1] != after["zone"]
                    or len(route) - 1 > submarine_range_limit(after["range"], after["mode"])):
                raise ValueError("The patrol route must match the flotilla's home and deployment range.")
        else:
            route = row.get("return_route")
            if (not before or not before["active"] or after["active"] or old["hex_key"] != tuple(before["site"])
                    or after != {**before, "active": False, "site": after["site"], "zone": after["zone"],
                                 "refit_release": refit_release(window, before["mode"])}
                    or not isinstance(route, list) or not route or route[0] != before["zone"] or route[-1] != after["zone"]):
                raise ValueError("Return the active flotilla and record its two following Game Turns of refit.")
    else:
        group = row.get("before_group")
        if (not before or not before["active"] or not isinstance(group, dict) or group.get("port")
                or row.get("zone") != group.get("zone") or not group.get("members") or row.get("mover") not in SIDES
                or not isinstance(row.get("group_id"), str)):
            raise ValueError("Select an active submarine patrol and a surface group at sea.")
        if operation == "replenish":
            spent = (group["spent"] if group["segment"] == segment else 0) + 6
            if (changes or before.get("replenished") or before["mode"] not in ("extended_range", "extended_supply")
                    or row.get("support") not in group["members"] or group["zone"] != before["zone"]
                    or spent > cruising_allowance(group) or row["after_group"] != {**group, "spent": spent, "segment": segment}
                    or after != {**before, "replenished": True, "supply_attacks": 4}):
                raise ValueError("Replenishment must use a support vessel and six SMPs once per extended patrol.")
        else:
            validate_encounter_result(row, changes, validate_srp_split)
    return {**row, "counter_changes": changes}


def validate_arctic_turnaround(row, canonical_key=tuple, hexes=None):
    _, changes = validate_facility_review(row, canonical_key, hexes, allow_unchanged=True)
    site = field_site(row.get("site"), canonical_key, hexes)
    loads = row.get("loads")
    if (row.get("side") not in SIDES or not isinstance(row.get("nation"), str) or not row["nation"]
            or not isinstance(loads, list) or not changes or len(loads) != len(changes)
            or any(not isinstance(load, dict) for load in loads)):
        raise ValueError("Record the side, national stockpile and confirmed charges for the additional sortie.")
    turnaround_debit(row)
    for change in changes:
        before, after = change["before"], change["after"]
        base = (before or {}).get("air_base") or {}
        if (not before or tuple(before["hex_key"] or ()) != site or base.get("kind") != "airbase"
                or tuple(base.get("hex_key") or ()) != site
                or before.get("mission") or after != {key: value for key, value in before.items() if key != "last_air_mission"}):
            raise ValueError("The summer turnaround preserves the aircraft and its based location.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_naval_ice_review(row, canonical_key=tuple, hexes=None):
    window, _ = validate_facility_review({**row, "counter_changes": []})
    site = field_site(row.get("site"), canonical_key, hexes)
    if row.get("operation") == "winter_line":
        if not isinstance(row.get("zone"), str) or not row["zone"].strip():
            raise ValueError("Record a reviewed W-line sea zone.")
    elif (row.get("operation") not in ("station", "replenish") or row.get("side") not in SIDES
          or not isinstance(row.get("marker"), str) or not row["marker"].strip() or row.get("supplied") is not True):
        raise ValueError("Record an identified and replenished icebreaker at a friendly port.")
    if row["operation"] == "replenish":
        naval_segment(window)
    return {**row, "site": list(site)}


def validate_sea_route(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
        raise ValueError("Record the printed sea-route evidence.")
    if row.get("operation") == "anchor":
        if not isinstance(row.get("zone"), str) or not row["zone"].strip():
            raise ValueError("Enter the printed sea-zone identifier.")
        if "water" in row and row["water"] not in ("Coastal", "All sea"):
            raise ValueError("Review the sea zone as coastal or all sea.")
    elif row.get("operation") == "edge":
        zones = row.get("zones")
        if (not isinstance(zones, list) or len(zones) != 2 or any(not isinstance(zone, str) or not zone.strip() for zone in zones)
                or zones[0] == zones[1] or type(row.get("open")) is not bool):
            raise ValueError("Review a connection between two distinct printed sea zones.")
    else:
        raise ValueError("Unknown sea-route review operation.")
    return {**row, "site": list(field_site(row.get("site"), canonical_key, hexes))}


def validate_naval_dispersal(row):
    window, _ = validate_facility_review({**row, "counter_changes": []})
    naval_segment(window)
    groups, members, allocations = (row.get(field) for field in ("groups", "members", "allocations"))
    if (not all(isinstance(value, list) and len(value) == 2 for value in (groups, members, allocations))
            or any(not isinstance(uid, str) or not uid for uid in groups) or groups[0] == groups[1]
            or all(item is None for item in allocations)):
        raise ValueError("Record opposing groups and their reviewed dispersed search formations.")
    for manifest, allocation in zip(members, allocations):
        if (not isinstance(manifest, list) or not manifest or any(not isinstance(ship, str) for ship in manifest)
                or len(set(manifest)) != len(manifest)):
            raise ValueError("Record the original task-group manifests.")
        if allocation is None:
            continue
        if not isinstance(allocation, dict) or not isinstance(allocation.get("rolls"), list):
            raise ValueError("Record the dice that randomly selected the excluded ships.")
        dice = iter(allocation["rolls"])

        def roll():
            die = validate_roll(next(dice, None))
            if die["roll_type"] != "percentile":
                raise ValueError("The excluded division uses uniform percentile draws.")
            return die

        selected, used = choose_excluded(manifest, allocation.get("count"), roll)
        if allocation.get("excluded") != selected or used != allocation["rolls"]:
            raise ValueError("The excluded division must match its recorded random draw.")
    return row


def validate_division_split(row, canonical_key=tuple, hexes=None):
    checked = validate_naval_reorganize(row, canonical_key, hexes)
    naval_segment(checked["window"])
    source, new = checked.get("primary"), checked.get("division")
    if (not isinstance(checked.get("engagement"), str) or not checked["engagement"]
            or type(checked.get("round")) is not int or checked["round"] < 1
            or not isinstance(new, str) or not new or new == source
            or set(checked["before_groups"]) != {source} or set(checked["after_groups"]) != {source, new}
            or checked["before_groups"][source]["port"] or checked["before_groups"][source].get("cargo")
            or checked.get("cargo_destinations") != {} or "escort_refit_due" in checked):
        raise ValueError("Record the just-completed combat round and two independent divisions at sea.")
    return checked


def validate_division_round(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    naval_segment(window)
    before, ratings, counters = (row.get(field) for field in ("before_groups", "ratings", "counters"))
    lineup, bands, date = (row.get(field) for field in ("lineup", "bands", "date"))
    if (not isinstance(row.get("engagement"), str) or not row["engagement"]
            or type(row.get("round")) is not int or row["round"] < 1
            or not isinstance(before, dict) or not isinstance(ratings, dict) or ratings.keys() != before.keys()
            or not isinstance(counters, dict) or not isinstance(lineup, list) or len(lineup) != 2
            or any(not isinstance(side, list) or not side for side in lineup)
            or not isinstance(bands, dict) or bands.keys() != before.keys() or any(band not in RANGE_BANDS for band in bands.values())
            or not isinstance(date, list) or len(date) != 3 or type(date[0]) is not int or type(date[1]) is not int
            or not 1 <= date[1] <= 12 or date[2] not in ("I", "II")
            or type(row.get("soviet_famine")) is not bool or type(row.get("full_secondary")) is not bool
            or type(row.get("augmented_screen")) is not bool
            or not isinstance(row.get("prior_fired"), list) or not isinstance(row.get("prior_screens"), dict)
            or not isinstance(row.get("orders"), dict) or any(not isinstance(item, dict) for item in row["orders"].values())
            or not isinstance(row.get("gunnery"), list) or any(not isinstance(item, dict) for item in row["gunnery"])
            or not isinstance(row.get("winter"), list) or set(row["winter"]) - set(lineup[1])):
        raise ValueError("Record the divisional forces, orders and combat conditions.")
    links = row.get("escort_links", {})
    if (not isinstance(links, dict) or any(not isinstance(escort, str) or not isinstance(capitals, list)
            or not capitals or any(not isinstance(uid, str) or uid == escort for uid in capitals)
            or len(set(capitals)) != len(capitals) for escort, capitals in links.items())):
        raise ValueError("Record the original capital ships associated with a split division's escorts.")
    if {uid for side in lineup for uid in side} != before.keys():
        raise ValueError("The tactical lineups must match both manifests.")
    efficiencies = list(maneuver_efficiencies(date[0], row.get("maneuver_navies"), soviet_famine=row["soviet_famine"]))
    if efficiencies != row.get("efficiencies"):
        raise ValueError("Divisional maneuvers must use the reviewed naval efficiency table.")
    restored, members = {}, set()
    for gid, group in before.items():
        site = field_site(group.get("site"), canonical_key, hexes)
        manifest = ratings[gid]
        if (not group.get("members") or group.get("port") or members.intersection(group["members"])
                or not isinstance(manifest, dict) or set(group["members"]) != manifest.keys()):
            raise ValueError("Each ship must belong to one reviewed division at sea.")
        members.update(manifest)
        for uid, ship in manifest.items():
            unit = counters.get(uid)
            if (not isinstance(unit, dict) or unit.get("unit_id") != uid or unit.get("naval_task_group") != gid
                    or tuple(unit.get("hex_key", ())) != site or not isinstance(ship, dict)
                    or ship.get("code") not in SURFACE_SHIPS or type(ship.get("protection")) is not int
                    or not 1 <= ship["protection"] <= len(HIT_POINTS)
                    or ship.get("fuel_speed_by_ship", True) is not True
                    or to_fraction(ship.get("speed")) < 0
                    or not valid_hull_hits(ship.get("hull_hits")) or ship["hull_hits"] >= HIT_POINTS[ship["protection"] - 1]
                    or ship["hull_hits"] != unit.get("naval_hits", 0) or ship.get("ammo") != unit.get("naval_ammo_spent", 0)
                    or ship.get("torpedo_spent") != unit.get("naval_torpedo_spent", 0)
                    or not isinstance(ship.get("nation"), str)
                    or ship.get("torpedo") is not None and (type(ship["torpedo"]) is not int or ship["torpedo"] < 0)):
                raise ValueError("Divisional ordnance must describe each recorded counter and its hull and ammunition.")
            restored[uid] = restore_units([unit], canonical_key, hexes)[uid] if hexes is not None else unit
    if counters.keys() != members:
        raise ValueError("Review only the counters belonging to the current divisions.")
    guns = row.get("guns")
    if (not isinstance(guns, dict) or guns.keys() - members or any(
            not isinstance(profile, dict) or uid != profile.get("source")
            or profile.get("hull_hits") != counters[uid].get("naval_hits", 0)
            or profile.get("ngs_spent") is not bool(counters[uid].get("naval_ngs_spent"))
            for uid, profile in guns.items())
            or any(order.get("source") not in guns for order in row["gunnery"])):
        raise ValueError("Gunnery needs a reviewed firing profile for each allocated ship.")
    checked = {**row, "window": window, "counter_changes": changes, "counters": restored}
    if not isinstance(row.get("rolls"), list):
        raise ValueError("Record the ordered die results for the divisions.")
    dice = iter(row["rolls"])

    def roll(purpose):
        die = naval_combat_die(next(dice, None))
        if die.get("purpose") != purpose:
            raise ValueError("Replay the naval division dice in the order they were used.")
        return die

    conditions = row.get("conditions")
    if (not isinstance(conditions, dict) or conditions.get("sea") != row.get("sea")
            or row.get("opening") not in ("Long", "Short")):
        raise ValueError("Review the engagement's opening range and sea conditions.")
    if "gunnery_sea" in row and (row["gunnery_sea"] not in ("Rough", "Stormy") or row["gunnery_sea"] != row["sea"]):
        raise ValueError("The divisional gunnery reduction must match the recorded sea conditions.")
    if "torpedo_sea" in row and (row["torpedo_sea"] != "Stormy" or row["torpedo_sea"] != row["sea"]):
        raise ValueError("The divisional torpedo reduction must match the recorded sea conditions.")
    opening = transit_weather_effects(conditions.get("weather"), row["sea"])[0]
    if opening and opening != row["opening"]:
        raise ValueError("The daytime opening range must follow the recorded weather.")
    if row["round"] == 1:
        order = row.get("night_order")
        night = night_opening(order, date[1], row.get("weather_zone"), row["opening"], roll) if order else None
        if night != row.get("night") or not order and polar_night_check(date[1], row.get("weather_zone")):
            raise ValueError("Reproduce the opening night combat check.")
    screen = row.get("scattering")
    if screen is not None:
        if (not isinstance(screen, dict) or not isinstance(screen.get("convoy"), str)
                or screen["convoy"] in before or type(screen.get("exempt")) is not bool
                or type(screen.get("prior_rounds")) is not int or not 0 <= screen["prior_rounds"] <= 4
                or not isinstance(screen.get("profiles"), dict)
                or to_fraction(screen.get("gunnery")) != sum(scatter_gunnery(screen["profiles"]).values())):
            raise ValueError("Record the screen's convoy and its opening attacking strength.")
        if row["round"] == 1:
            source = ratings[row["anchors"][0]]
            if (screen["prior_rounds"] != 0 or set(screen["profiles"]) != {
                    uid for uid, ship in source.items() if ship["ammo"] < MAGAZINE_CHARGES}
                    or any(profile["protection"] != source[uid]["protection"]
                           or profile["hull_hits"] != source[uid]["hull_hits"]
                           or profile["ngs_spent"] != bool(counters[uid].get("naval_ngs_spent"))
                           for uid, profile in screen["profiles"].items())):
                raise ValueError("Use the ships armed when the convoy's screen opens.")
    expected = run_division_round(checked, roll)
    if row.get("floatplane_paid", []) != expected.get("floatplane_paid", []):
        raise ValueError("Keep a record of each divisional Code F launch.")
    if any(value != checked.get(field) for field, value in expected.items()) or next(dice, None) is not None:
        raise ValueError("Division results, reinforcement disposition and losses must match the recorded orders and dice.")
    return checked


def validate_naval_transit(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    naval_segment(window)
    groups, before, after = (row.get(field) for field in ("groups", "before_groups", "after_groups"))
    number, withdrawals, shots = (row.get(field) for field in ("round", "withdrawals", "shots"))
    calculated = "calculated_fire" in row
    pooled = "group_fire" in row
    gunnery_rules = row.get("gunnery_rules")
    if (pooled and (calculated or gunnery_rules is None)
            or gunnery_rules is not None and (not (calculated or pooled) or not isinstance(gunnery_rules, dict)
                                     or type(gunnery_rules.get("full_secondary")) is not bool)):
        raise ValueError("Invalid calculated gunnery rules.")
    if (not all(isinstance(part, list) and len(part) == 2 for part in (groups, before, after))
            or any(not isinstance(uid, str) or not uid for uid in groups) or groups[0] == groups[1]
            or type(number) is not int or number < 1 or row.get("range") not in RANGE_BANDS
            or not isinstance(withdrawals, list) or len(withdrawals) > 2 or not isinstance(shots, list)
            or (gunnery_rules is None and len(shots) > 2)):
        raise ValueError("Invalid naval transit round.")
    if (any(not isinstance(group, dict) or group.get("port") or not group.get("members")
            or not isinstance(group.get("zone"), str) or type(group.get("fuel")) is not int for group in before)
            or before[0]["zone"].upper() != before[1]["zone"].upper()):
        raise ValueError("Transit combat requires two groups at sea in the same zone.")
    for part in (withdrawals, shots):
        if any(not isinstance(item, dict) or type(item.get("group")) is not int or item["group"] not in (0, 1) for item in part):
            raise ValueError("Invalid group in naval combat result.")
        if (part is withdrawals or gunnery_rules is None) and len({item["group"] for item in part}) != len(part):
            raise ValueError("Each side can withdraw or fire once in this round.")
    conditions = row.get("conditions", {})
    if "torpedo_sea" in row and (row["torpedo_sea"] != "Stormy" or row["torpedo_sea"] != conditions.get("sea")):
        raise ValueError("The torpedo reduction must match the recorded sea conditions.")
    if not isinstance(conditions, dict):
        raise ValueError("Invalid recorded transit conditions.")
    environments = row.get("gunnery_environment")
    date = row.get("date")
    navies = row.get("maneuver_navies")
    famine = row.get("soviet_famine", False)
    if type(famine) is not bool:
        raise ValueError("Invalid Soviet famine status for the naval chart.")
    if navies is not None and (not isinstance(date, list) or len(date) != 3 or type(date[0]) is not int):
        raise ValueError("Record the campaign date for the maneuver chart.")
    efficiencies = maneuver_efficiencies(date[0] if navies is not None else None, navies, soviet_famine=famine)
    if environments is not None:
        if not isinstance(environments, list) or len(environments) != 2 or not isinstance(date, list) or len(date) != 3:
            raise ValueError("Record both gunnery chart selections and the campaign date.")
        for profile in environments:
            surface_gunnery_drms(date[0], conditions.get("sea"), profile, soviet_famine=famine)
    opening, weather_bonus = transit_weather_effects(conditions.get("weather"), conditions.get("sea"))
    night = row.get("night_combat")
    if night is not None:
        if not isinstance(night, dict) or not isinstance(date, list) or len(date) != 3:
            raise ValueError("Record the conditions and date of the night engagement.")
        expected_night = night_opening(night.get("order"), date[1], night.get("zone"), night.get("day_range"),
                                      lambda _: naval_combat_die(night.get("roll")))
        if night != expected_night or row["range"] != night["range"] or opening and opening != night["day_range"]:
            raise ValueError("The night check and opening range must match the recorded conditions.")
        if (number == 1 and efficiencies[0] is not None and polar_night_check(date[1], night.get("zone"))
                and abs(night["order"]["polar_modifier"]) != abs(efficiencies[0])):
            raise ValueError("Use either sign of the initiating navy's Arctic night efficiency modifier.")
    elif row["range"] == "Torpedo" or opening is not None and row["range"] != opening:
        raise ValueError("Opening range must match the recorded weather.")
    night_by_side = [night_effects(night, index) for index in (0, 1)]
    dispersal = row.get("dispersal")
    raw_ordnance = row.get("ordnance")
    excluded, escaped, reserve = [[], []], [[], []], [None, None]
    if dispersal is not None:
        if not isinstance(dispersal, dict):
            raise ValueError("Record both divisions' dispersal and reserve decisions.")
        excluded, escaped, reserve = (dispersal.get(field) for field in ("excluded", "escaped", "reserve"))
        if (not all(isinstance(value, list) and len(value) == 2 for value in (excluded, escaped, reserve, raw_ordnance))
                or number > 1 and (any(excluded) or any(item is not None for item in reserve))):
            raise ValueError("Only the opening round excludes reserves and checks their evasion.")
        for group, held, gone, evasion in zip(before, excluded, escaped, reserve):
            if (not isinstance(held, list) or not isinstance(gone, list)
                    or any(not isinstance(uid, str) or uid not in group["members"] for uid in held + gone)
                    or len(set(held)) != len(held) or len(set(gone)) != len(gone)
                    or not set(group["members"]) - (set(held) | set(gone))
                    or evasion is not None and (not held or not isinstance(evasion, dict))
                    or number == 1 and gone != (held if evasion and evasion.get("result") == "S" else [])):
                raise ValueError("The reserve division must be a reviewed subset of its original group.")
    unavailable = [set(held) | set(gone) for held, gone in zip(excluded, escaped)]
    if raw_ordnance is not None:
        if (not isinstance(raw_ordnance, list) or len(raw_ordnance) != 2
                or any(not isinstance(manifest, dict) or set(manifest) != set(group["members"])
                       for manifest, group in zip(raw_ordnance, before))):
            raise ValueError("The engagement needs both complete recorded ship manifests.")
        fighting, ordnance = combat_manifests(before, raw_ordnance, unavailable)
    else:
        fighting, ordnance = before, None
    floatplane_ships, prior_spotters = (row.get(field, []) for field in ("floatplane_ships", "prior_floatplanes"))
    if (floatplane_ships or prior_spotters) and (ordnance is None or not (calculated or pooled)):
        raise ValueError("Code F fall-of-shot spotting requires recorded calculated gunnery.")
    spotting = fall_of_shot_orders(floatplane_ships, prior_spotters, ordnance or [], bool(night and night["active"]))
    spotted_firing = set()
    for index, evasion in enumerate(reserve):
        if evasion is None:
            continue
        opponent = 1 - index
        modifiers = {"weather": weather_bonus, "efficiency": efficiencies[index] or 0,
                     "night": night_by_side[index]["evasion"], "winter": row.get("winter_line") is True and index == 1}
        result = reserve_evasion(before[index], before[opponent], raw_ordnance[index], raw_ordnance[opponent],
                                 excluded[index], fighting[opponent]["members"], evasion.get("modifier"), modifiers,
                                 lambda: naval_combat_die(evasion.get("roll")))
        if evasion != result:
            raise ValueError("The reserve evasion roll must apply its recorded +2 modifier.")
    for attempt in withdrawals:
        if len(withdrawals) == 2:
            success = "S"
            if attempt.get("roll") is not None or "efficiency_drm" in attempt or "night_drm" in attempt:
                raise ValueError("Mutual withdrawal succeeds without a roll.")
        else:
            roll = validate_roll(attempt.get("roll"))
            if roll["roll_type"] != "1D10" or type(attempt.get("modifier")) is not int:
                raise ValueError("Invalid naval withdrawal roll.")
            efficiency = maneuver_efficiency_drm(efficiencies, attempt["group"], relative=number > 1)
            if attempt.get("efficiency_drm") != efficiency:
                raise ValueError("Withdrawal must use the recorded naval efficiency modifier.")
            night_drm = night_by_side[attempt["group"]]["evasion"] if number == 1 else 0
            if attempt.get("night_drm", 0) != night_drm:
                raise ValueError("Apply the correct night evasion bonus.")
            winter_defender = row.get("winter_line") is True and attempt["group"] == 1
            success = ("S" if winter_defender and roll["value"] == 10 else
                       naval_success(roll["value"], attempt["modifier"] + to_fraction(attempt.get("speed_drm"))
                                     + weather_bonus + (efficiency or 0) + night_drm - (2 if winter_defender else 0)
                                     - (2 if excluded[attempt["group"]] else 0)))
        if attempt.get("result") != success:
            raise ValueError("Withdrawal must match the Naval Success Table.")
    initial = transit_round_status(number, withdrawals, [], before)
    entitled = {0, 1} if initial == "engaged" else {1 - withdrawals[0]["group"]} if (
        number > 1 and len(withdrawals) == 1 and withdrawals[0]["result"] == "F*") else set()
    armed = row.get("armed")
    firing = entitled
    expending = set()
    if ordnance is not None:
        if (not isinstance(ordnance, list) or len(ordnance) != 2 or not isinstance(armed, list) or len(armed) != 2):
            raise ValueError("Record both groups' available surface ammunition.")
        for group, manifest, active in zip(fighting, ordnance, armed):
            if (not isinstance(manifest, dict) or set(manifest) != set(group["members"])
                    or not isinstance(active, list) or any(not isinstance(uid, str) or uid not in manifest for uid in active)
                    or len(set(active)) != len(active)):
                raise ValueError("Ammunition records must match surviving task-group members.")
            for ship in manifest.values():
                if (not isinstance(ship, dict) or ship.get("code") not in SURFACE_SHIPS
                        or type(ship.get("protection")) is not int or not 1 <= ship["protection"] <= len(HIT_POINTS)
                        or type(ship.get("ammo")) is not int or not 0 <= ship["ammo"] <= MAGAZINE_CHARGES
                        or ship.get("fuel_speed_by_ship", True) is not True
                        or to_fraction(ship.get("speed")) < 0):
                    raise ValueError("Invalid reviewed surface ammunition or ship ratings.")
        if len(withdrawals) == 1:
            speeds = [surface_tactical_speed(group, manifest) for group, manifest in zip(fighting, ordnance)]
            index = withdrawals[0]["group"]
            if to_fraction(withdrawals[0]["speed_drm"]) != speeds[index] - speeds[1 - index]:
                raise ValueError("Withdrawal must use the task groups' slowest effective tactical speeds.")
        firing = {index for index in entitled if armed[index]}
        if number == 1:
            expending = {uid for index in firing for uid in armed[index]}
    bands = row.get("bands", [row["range"]] * 2)
    detailed = "bands" in row
    if (not isinstance(bands, list) or len(bands) != 2 or any(band not in RANGE_BANDS for band in bands)
            or number == 1 and bands != [row["range"]] * 2):
        raise ValueError("The engagement must open at its reviewed gunnery range.")
    if number > 1 and any(bands[attempt["group"]] == "Torpedo" for attempt in withdrawals):
        raise ValueError("A division must open out of Torpedo range before disengaging.")
    shot_range = gunnery_range(bands, initial == "engaged")
    gunnery_sea = row.get("gunnery_sea")
    if gunnery_sea is not None and (gunnery_sea not in ("Rough", "Stormy") or gunnery_sea != conditions.get("sea")
                                   or not (calculated or pooled)):
        raise ValueError("The naval gunnery reduction must match the recorded sea conditions.")
    fired = set()
    if calculated:
        fire_plan = row["calculated_fire"]
        salvos = planned_surface_salvos(fire_plan, ordnance, armed, shot_range,
                                       full_secondary=bool(gunnery_rules and gunnery_rules["full_secondary"]), sea=gunnery_sea)
        firing = entitled.intersection(salvos)
        if gunnery_rules:
            for index in firing:
                target = ordnance[1 - index][fire_plan[index]["target"]]
                expected_columns = gunnery_columns(salvos[index]["effective"], target["protection"])
                if [shot.get("net") for shot in shots if shot["group"] == index] != expected_columns:
                    raise ValueError("Gunnery must allocate the planned factors and deduct protection on each roll.")
        fired = {fire_plan[index]["source"] for index in firing}
    if pooled:
        group_plan = row["group_fire"]
        group_salvos = planned_group_salvos(group_plan, ordnance, armed, shot_range,
                                            full_secondary=gunnery_rules["full_secondary"], sea=gunnery_sea)
        firing = entitled.intersection(group_salvos)
        expected_rolls = []
        for index in sorted(firing):
            for salvo in group_salvos[index]:
                target = salvo["target"]
                columns = gunnery_columns(salvo["effective"], ordnance[1 - index][target]["protection"])
                expected_rolls.extend((index, target, column, salvo["modifier"], salvo["critical_drm"], salvo)
                                      for column in columns)
                fired.update(salvo["sources"])
        actual_rolls = [tuple(shot.get(field) for field in ("group", "target", "net", "modifier", "critical_drm", "calculation"))
                        for shot in shots]
        if actual_rolls != expected_rolls:
            raise ValueError("Gunnery rolls must match the allocation, target protection and fire-control penalties.")
    if calculated or pooled:
        prior_fire = row.get("prior_fired_ships")
        if (not isinstance(prior_fire, list) or any(not isinstance(uid, str) or not uid for uid in prior_fire)
                or prior_fire != sorted(set(prior_fire)) or (number == 1 and prior_fire)
                or row.get("fired_ships") != sorted(set(prior_fire) | fired)):
            raise ValueError("Calculated fire must record the ships that have fired in the engagement.")
        expending = fired - set(prior_fire)
    elif dispersal:
        previous_manual = dispersal.get("prior_manual_fired")
        if (not isinstance(previous_manual, list) or any(not isinstance(uid, str) for uid in previous_manual)
                or previous_manual != sorted(set(previous_manual)) or number == 1 and previous_manual):
            raise ValueError("Record which manually allocated ships have already fired during this engagement.")
        manual_fired = {uid for index in firing for uid in armed[index]}
        if dispersal.get("manual_fired") != sorted(manual_fired | set(previous_manual)):
            raise ValueError("Manually allocated reserves expend ammunition on their first firing round.")
        expending = manual_fired - set(previous_manual)
    if {shot["group"] for shot in shots} != firing:
        raise ValueError("Gunnery must match the groups entitled to fire.")
    expected = [{**group, "members": list(group["members"]), "fuel": max(0, group["fuel"] - bool(entitled))} for group in before]
    snapshots = {change["unit_id"]: change for change in changes}
    if pooled:
        for allocations in group_plan:
            for profile in allocations:
                snapshot = snapshots.get(profile["source"])
                if snapshot and (snapshot["before"].get("naval_hits", 0) != profile["hull_hits"]
                                 or bool(snapshot["before"].get("naval_ngs_spent")) != profile["ngs_spent"]):
                    raise ValueError("Pooled gunnery must use each firing ship's prior damage and ammunition state.")
    damage = {}
    for shot in shots:
        target_group = 1 - shot["group"]
        target = shot.get("target")
        if target not in fighting[target_group]["members"] or type(shot.get("modifier")) is not int or type(shot.get("critical_drm")) is not int:
            raise ValueError("Gunnery requires an opposing target and reviewed DRMs.")
        if shot.get("range") != shot_range:
            raise ValueError("Parting fire during disengagement uses long range.")
        if calculated:
            index = shot["group"]
            profile = fire_plan[index]
            source = profile["source"]
            snapshot = snapshots.get(source)
            if (shot.get("source") != source or target != profile["target"] or shot.get("calculation") != salvos[index]
                    or gunnery_rules is None and shot.get("net") != salvos[index]["net"] or snapshot and (
                        snapshot["before"].get("naval_hits", 0) != profile["hull_hits"]
                        or bool(snapshot["before"].get("naval_ngs_spent")) != profile["ngs_spent"])):
                raise ValueError("The calculated salvo must match the firing ship, target and damage.")
        roll = validate_roll(shot.get("roll"))
        target_rating = ordnance[target_group][target] if ordnance is not None else {}
        fuel_drm = 4 * surface_ship_depleted(before[target_group], target, target_rating)
        if target_rating.get("fuel_speed_by_ship") and shot.get("fuel_drm") != fuel_drm:
            raise ValueError("The fuel-depletion gunnery bonus must apply only to a depleted target ship.")
        modifier = shot["modifier"] + fuel_drm
        modifier += night_by_side[shot["group"]]["gunnery"]
        shot_sources = shot["calculation"]["sources"] if pooled else [source] if calculated else []
        floatplane_drm = fall_of_shot_drm(shot_sources, spotting)
        if shot.get("floatplane_drm", 0) != floatplane_drm:
            raise ValueError("Apply the Code F modifier only to supported fall-of-shot gunnery.")
        if floatplane_drm:
            spotted_firing.update(shot_sources)
            modifier += floatplane_drm
        if pooled:
            attack = shot["calculation"]
            modifier += attack["split_drm"] + attack["interference_drm"]
        if environments is not None:
            profile = environments[shot["group"]]
            if pooled:
                profile = attack.get("environment", profile)
            expected_drm = surface_gunnery_drms(date[0], conditions.get("sea"), profile, soviet_famine=famine)
            if shot.get("chart_drm") != expected_drm:
                raise ValueError("The gunnery DRM must match the recorded sea state, navy and radar.")
            modifier += sum(expected_drm.values())
        elif "chart_drm" in shot:
            raise ValueError("Record the gunnery chart selections used by this salvo.")
        protection = shot.get("protection")
        if ordnance is not None and ordnance[target_group][target]["protection"] != protection:
            raise ValueError("Gunnery must use the target's recorded protection.")
        result, hits = gunnery_result(shot.get("net"), protection, roll["value"], modifier)
        if roll["roll_type"] != "1D10" or shot.get("result") != result:
            raise ValueError("Gunnery result must match the recorded chart inputs.")
        night_critical = hits > 0 and night_by_side[shot["group"]]["critical"]
        if gunnery_rules:
            sources = shot["calculation"]["sources"] if pooled else [source]
            required = night_critical or any(
                gunnery_critical_required(result, hits, protection, ordnance[shot["group"]][uid]["code"],
                                          ordnance[target_group][target]["code"]) for uid in sources)
            if (shot.get("critical") is not None) != required:
                raise ValueError("Record the gunnery critical check required by the result and ship types.")
        elif night_critical and shot.get("critical") is None:
            raise ValueError("Record the critical check for the untrained target hit at night.")
        if shot.get("critical"):
            critical = validate_roll(shot["critical"])
            if (not hits or critical["roll_type"] != "1D10"
                    or not night_critical and result != "2H*" and protection not in (3, 4)):
                raise ValueError("Invalid critical hit allocation.")
            hits += critical_hits(critical["value"], shot["critical_drm"], protection)
        if shot.get("hits") != hits:
            raise ValueError("Gunnery hits must match the recorded damage snapshots.")
        if hits:
            damage[target] = damage.get(target, (0, protection))[0] + hits, protection
    torpedo_spent = {}
    if detailed:
        orders, torpedoes, date = (row.get(key) for key in ("torpedo_orders", "torpedoes", "date"))
        if (not all(isinstance(values, list) and len(values) == 2 for values in (orders, torpedoes))
                or not isinstance(date, list) or len(date) != 3 or type(date[0]) is not int
                or type(date[1]) is not int or not 1 <= date[1] <= 12 or date[2] not in ("I", "II")
                or ordnance is None):
            raise ValueError("Record both torpedo orders and the campaign date.")
        for manifest in ordnance:
            for ship in manifest.values():
                rating = ship.get("torpedo")
                if (not valid_hull_hits(ship.get("hull_hits")) or ship["hull_hits"] >= HIT_POINTS[ship["protection"] - 1]
                        or type(ship.get("torpedo_spent")) is not int or ship["torpedo_spent"] < 0
                        or rating is not None and (type(rating) is not int or rating < 0)
                        or not isinstance(ship.get("nation"), str)):
                    raise ValueError("Invalid reviewed hull or torpedo ratings.")
        gun_hits = {uid: hits for uid, (hits, _) in damage.items()}
        for index, (salvo, recorded) in enumerate(zip(orders, torpedoes)):
            plan = torpedo_ship_orders(salvo)
            if initial != "engaged" or contingent_day_torpedoes(night, number):
                if recorded is not None:
                    raise ValueError("Only eligible surviving ships may fire torpedoes.")
                continue
            if (isinstance(salvo, list) and not isinstance(recorded, list)
                    or not isinstance(salvo, list) and recorded is not None and not isinstance(recorded, dict)):
                raise ValueError("The recorded torpedo salvos must match the firing plan.")
            actuals = iter(torpedo_ship_orders(recorded))
            for order in plan:
                allocation = torpedo_allocation(order, index, bands, ordnance, gun_hits, tuple(date),
                                                sea=row.get("torpedo_sea"))
                if allocation is None:
                    continue
                attack, target, defect = allocation
                actual = next(actuals, None)
                if not isinstance(actual, dict):
                    raise ValueError("Record the resolved torpedo attacks.")
                pools = {}
                for purpose, key in (("Naval torpedo strike", "strikes"), ("Naval torpedo damage", "damage_rolls"),
                                     ("Naval torpedo critical hit", "critical")):
                    if not isinstance(actual.get(key), list):
                        raise ValueError("Record the torpedo dice.")
                    pools[purpose] = iter(actual[key])
                result = torpedo_damage(attack, target["protection"], target["code"], defect,
                                        lambda purpose: naval_combat_die(next(pools[purpose], None)), night=night_by_side[index])
                if actual != {**attack, **result}:
                    raise ValueError("Torpedo results must match the recorded rolls and chart inputs.")
                torpedo_spent[attack["source"]] = attack["attacks"]
                if result["hits"]:
                    old = damage.get(attack["target"], (0, None))[0]
                    damage[attack["target"]] = old + result["hits"], target["protection"]
            if next(actuals, None) is not None:
                raise ValueError("Record only the eligible torpedo allocations.")
    if set(snapshots) != set(damage) | expending | torpedo_spent.keys():
        raise ValueError("Naval snapshots must match ammunition expenditure and damage.")
    for index, group in enumerate(before):
        for uid in group["members"]:
            if uid not in snapshots:
                continue
            change = snapshots[uid]
            old = change["before"]
            hits, protection = damage.get(uid, (0, None))
            if ordnance is not None:
                ship = ordnance[index][uid]
                if old.get("naval_ammo_spent", 0) != ship["ammo"]:
                    raise ValueError("Recorded ammunition must match the ship's previous state.")
                result = transit_counter_result(old, ship, hits, uid in expending)
                if detailed and (old.get("naval_hits", 0) != ship["hull_hits"]
                                 or old.get("naval_torpedo_spent", 0) != ship["torpedo_spent"]):
                    raise ValueError("Recorded hull damage and torpedo expenditure must match the ship.")
                if result is not None and uid in torpedo_spent:
                    result["naval_torpedo_spent"] = ship["torpedo_spent"] + torpedo_spent[uid]
            else:
                total = old.get("naval_hits", 0) + hits
                result = None if total >= HIT_POINTS[protection - 1] else {**old, "naval_hits": total}
            if (old.get("naval_task_group") != groups[index] or tuple(old["hex_key"]) != tuple(group["site"])
                    or change["after"] != result):
                raise ValueError("Naval ammunition and damage must preserve the recorded ship instance.")
            if result is None:
                expected[index]["members"].remove(uid)
    launched = spotted_firing - set(prior_spotters)
    if row.get("floatplane_paid", []) != sorted(set(prior_spotters) | launched):
        raise ValueError("Keep a record of each Code F launch for the engagement.")
    for index, group in enumerate(before):
        members = set(group["members"])
        individual = bool(raw_ordnance and all(ship.get("fuel_speed_by_ship") for ship in raw_ordnance[index].values()))
        if (members & (launched | set(prior_spotters))
                or individual and (entitled or expected[index]["members"] != group["members"])):
            expected[index] = fall_of_shot_fuel(group, expected[index], int(bool(entitled)), members & launched)
    participating_after, _ = combat_manifests(after, raw_ordnance, escaped) if raw_ordnance else (after, None)
    if after != expected or row.get("status") != transit_round_status(number, withdrawals, shots, participating_after):
        raise ValueError("Transit results must match the recorded fire, withdrawal, and fuel costs.")
    if detailed:
        checks = row.get("range_checks")
        if not isinstance(checks, list) or any(not isinstance(check, dict) for check in checks):
            raise ValueError("Record any contested range changes.")
        dice = iter(check.get("roll") for check in checks)
        range_groups, _ = combat_manifests(after, raw_ordnance, unavailable)
        next_bands, expected_checks = change_range(
            bands, row.get("range_orders") if row["status"] == "engaged" else [None, None], range_groups, ordnance,
            {uid: hits for uid, (hits, _) in damage.items()}, lambda _: naval_combat_die(next(dice, None)),
            efficiencies=efficiencies, night_drm=night_by_side[0]["range"])
        if row.get("next_bands") != next_bands or checks != expected_checks:
            raise ValueError("The next range bands must match the resolved range changes.")
    return {**row, "counter_changes": changes}


def naval_combat_die(value):
    die = validate_roll(value)
    if die["roll_type"] != "1D10":
        raise ValueError("Naval combat requires a 1D10 roll.")
    return die


def validate_ob_naval_readiness(row, canonical_key=tuple, hexes=None):
    from game.arrival_supply import ARRIVAL_WINDOWS

    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    order = next((order for order in READINESS_ORDERS
                  if order.opening_id == row.get("opening_id") and row.get("due") == list(order.due)), None)
    if (order is None or row["ruling"] != order.reference
            or site != order.site or row.get("side") != "allied" or window[2] not in ARRIVAL_WINDOWS
            or len(changes) != 1):
        raise ValueError("Record a published readiness order at its specified port in the scheduled Soviet Initial Phase.")
    change = changes[0]
    if change["after"] != apply_naval_readiness_order(change["before"], order):
        raise ValueError("The OB order changes only the destroyer's readiness.")
    return {**row, "site": list(site), "counter_changes": changes}


def valid_nrp_month(month):
    return (isinstance(month, list) and len(month) == 2 and all(type(value) is int for value in month)
            and month[0] > 0 and 1 <= month[1] <= 12)


def validate_naval_repair_points(row, canonical_key=tuple, hexes=None):
    window = row.get("window")
    if (not isinstance(window, list) or len(window) != 3 or window[2] != DOCKYARD_INITIAL
            or row.get("side") not in SIDES or not valid_nrp_month(row.get("month"))
            or any(not isinstance(row.get(field), str) or not row[field].strip() for field in ("nation", "ruling"))):
        raise ValueError("Record naval repair points during the owning Initial Administration.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    if row.get("operation") == "receipt":
        points = to_fraction(row.get("points"))
        if (points <= 0 or (points * 2).denominator != 1 or not isinstance(row.get("reference"), str)
                or not row["reference"].strip()):
            raise ValueError("Record a positive receipt in half-NRP increments and cite a unique source.")
    elif row.get("operation") == "activate" and row.get("facility") in REPAIR_FACILITIES:
        row = {**row, "site": list(field_site(row.get("site"), canonical_key, hexes))}
    elif row.get("operation") == "restore_barge":
        if (any(not isinstance(row.get(field), str) or not row[field].strip() for field in ("loss_action", "barge"))
                or to_fraction(row.get("points")) <= 0):
            raise ValueError("Link the civilian restoration to its recorded barge loss and cost.")
    else:
        raise ValueError("Select a reviewed naval repair facility to activate for the month.")
    return row


def validate_naval_port_service(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    operation, facility, port_type = (row.get(key) for key in ("operation", "facility", "port_type"))
    code, protection = row.get("ship_code"), row.get("protection")
    if (operation not in (*SERVICE_KINDS, "complete") or facility not in SERVICE_FACILITIES or port_type not in PORT_BASING_CAPACITY
            or code not in SURFACE_SHIPS | CAPITAL_SHIPS | MAJOR_COMBATANTS or type(protection) is not int or not 1 <= protection <= len(HIT_POINTS)
            or row.get("side") not in ("axis", "allied") or type(row.get("supplied")) is not bool or type(row.get("arrived_now")) is not bool
            or row.get("phasing_side", row.get("side")) not in SIDES or len(changes) != 1 or changes[0]["after"] is None):
        raise ValueError("Invalid ship or facility in naval port work.")
    before, after = changes[0]["before"], changes[0]["after"]
    if field_site(before.get("hex_key"), canonical_key, hexes) != site:
        raise ValueError("Naval work must take place in the ship's recorded port.")
    work = before.get("naval_port_work")
    kind = work["kind"] if operation == "complete" and work else operation
    if ("nrp_activation" in row or "nrp_month" in row) and (
            operation != "dockyard" or row["side"] != "axis" or not isinstance(row.get("nrp_activation"), str)
            or not row["nrp_activation"] or not valid_nrp_month(row.get("nrp_month"))):
        raise ValueError("Record the paid monthly facility activation for this Axis repair.")
    if "nrp_start_date" in row and (not valid_dockyard_date(row["nrp_start_date"])
                                    or row["nrp_start_date"][:2] != row.get("nrp_month")):
        raise ValueError("Record the paid dockyard's starting date in its activated month.")
    if kind == "dockyard" and operation == "complete" and work.get("paid_calendar"):
        if (row["side"] != "axis" or facility != work["paid_calendar"]["facility"]
                or not valid_dockyard_date(row.get("nrp_completion_date"))
                or type(row.get("nrp_paid_turns")) is not int or row["nrp_paid_turns"] < work["ready"] - work["start"][0]):
            raise ValueError("Complete the paid dockyard repair at the same facility after its paid repair turns.")
    elif "nrp_completion_date" in row or "nrp_paid_turns" in row:
        raise ValueError("Only completed repairs with a paid calendar record elapsed paid turns.")
    recovery_until = row.get("recovery_until", 0)
    if (code not in SURFACE_SHIPS and kind != "rearm_aa"
            or type(recovery_until) is not int or recovery_until < 0 or recovery_until and operation != "rearm_aa"):
        raise ValueError("Invalid AA port service or extended patrol recovery record.")
    if "continental_reserve" in row and (row["continental_reserve"] is not True or kind != "rearm" or "base_stores_month" in row):
        raise ValueError("Continental reserve stores are available only for rearming.")
    if "base_stores_month" in row:
        month = row["base_stores_month"]
        if (kind != "rearm" or not isinstance(month, list) or len(month) != 2
                or not all(type(value) is int for value in month) or not 1941 <= month[0] <= 1943
                or not 1 <= month[1] <= 12 or port_type not in ("Small Port", "General Port")):
            raise ValueError("Record the applicable month and effective port for isolated base stores.")
    if kind == "emergency_dockyard":
        if window[2] != DOCKYARD_INITIAL:
            raise ValueError("Use the owning Initial Phase for emergency dockyard repair.")
    else:
        naval_segment(window)
    if operation == "emergency_dockyard":
        if (row.get("major_owner") not in MAJOR_DOCKYARD_OWNERS or type(row.get("fp_spent")) is not int
                or row["fp_spent"] != 1 or before.get("naval_emergency_repair")):
            raise ValueError("Emergency dockyard repairs require a major-power dockyard and 1 FP.")
        from rules.sides import nationality_key

        if ("emergency_fuel_nation" in row and row["emergency_fuel_nation"] != nationality_key(row["major_owner"])):
            raise ValueError("Emergency dockyard work spends fuel from the confirmed dockyard owner's stockpile.")
    elif any(key in row for key in ("major_owner", "fp_spent", "emergency_fuel_nation")):
        raise ValueError("Emergency dockyard fuel costs apply only on the start of emergency work.")
    if kind == "dockyard" and before.get("naval_emergency_repair") and facility != "Naval dockyard":
        raise ValueError("Follow-up work requires a Naval Dockyard.")
    support = row.get("support")
    if support is not None and (kind != "seaworthy" or not isinstance(support, dict)
                                or not isinstance(support.get("unit_id"), str) or not support["unit_id"]
                                or support["unit_id"] == before["unit_id"] or support.get("code") not in EMERGENCY_SUPPORT):
        raise ValueError("Record the qualifying tender or auxiliary supporting emergency work.")
    if not service_port_allowed(kind, code, port_type, facility, support) or (kind != "seaworthy" and not row["supplied"]):
        raise ValueError("The recorded port cannot perform this ship's work.")
    if operation == "complete":
        if (not work or not service_mature(work, window) or after != complete_service(before)
                or row.get("roll") is not None or row["arrived_now"] or work.get("support") != support):
            raise ValueError("Only finished naval work can change ammunition or damage.")
    else:
        hits = before.get("naval_hits", 0)
        if (work or not valid_hull_hits(hits) or hits >= HIT_POINTS[protection - 1]
                or kind == "dockyard" and not dockyard_repair_hits(before) or kind == "emergency_dockyard" and not hits
                or kind == "fuel_damage" and not before.get("naval_fuel_repair_turns")
                or kind in GAME_TURN_SERVICE and row["arrived_now"] or kind == "rearm" and not (
                    before.get("naval_ammo_spent") or before.get("naval_torpedo_spent") or before.get("naval_asw_spent") or before.get("naval_aa_spent"))
                or kind == "rearm_aa" and not before.get("naval_aa_spent")
                or kind == "seaworthy" and not needs_emergency_service(before, code, protection)):
            raise ValueError("The ship is ineligible for this port work.")
        roll = None
        if kind == "dockyard":
            roll = validate_roll(row.get("roll"))
            if roll["roll_type"] != "2D10":
                raise ValueError("Dockyard repairs require the sum of two D10 dice.")
        elif row.get("roll") is not None:
            raise ValueError("Emergency work and rearming require an entire naval segment.")
        ready = service_ready(kind, window, roll["value"] if roll else None, dockyard_repair_hits(before), row["arrived_now"],
                              fuel_damage=before.get("naval_fuel_repair_turns", 0), recovery_until=recovery_until)
        new_work = {"kind": kind, "start": window, "ready": ready}
        if "nrp_start_date" in row:
            new_work["paid_calendar"] = {"start_date": row["nrp_start_date"], "facility": facility}
        if support:
            new_work["support"] = support
        if after != {**before, "naval_port_work": new_work}:
            raise ValueError("Naval work duration must match the source rule.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_naval_refuel(row, canonical_key=tuple, hexes=None):
    from rules.naval_task_groups import reviewed_tank_balances, ship_fuel, with_ship_fuel

    window, changes = validate_facility_review(row, canonical_key, hexes)
    segment = naval_segment(window)
    site = field_site(row.get("site"), canonical_key, hexes)
    before, after = row.get("before_group"), row.get("after_group")
    nation = row.get("fuel_nation")
    restriction = row.get("fuel_restriction")
    small_nsp = row.get("small_nsp", False)
    if ("small_nsp" in row and small_nsp is not True or small_nsp and (
            row.get("port_type") != "Small Port" or row.get("codes") != ["NSP"] or restriction is not None
            or row.get("facility") not in SERVICE_FACILITIES)):
        raise ValueError("The Small Port exception services one NSP per naval segment.")
    if restriction is not None and (not isinstance(restriction, dict) or set(restriction) != {"grace_port"}
            or restriction["grace_port"] not in (None, "Large Port", "General Port", "Small Port")):
        raise ValueError("Record the applicable reduced port fuel capacity.")
    if (changes or row.get("side") not in ("axis", "allied") or not isinstance(row.get("group_id"), str)
            or row.get("phasing_side", row.get("side")) not in SIDES
            or not isinstance(before, dict) or not isinstance(after, dict) or not before.get("port")
            or field_site(before.get("site"), canonical_key, hexes) != site or type(row.get("supplied")) is not bool
            or not (small_nsp or row["supplied"] or nation or restriction and restriction["grace_port"])
            or nation is not None and (not isinstance(nation, str) or not nation.strip())
            or not isinstance(row.get("codes"), list) or len(row["codes"]) != len(before.get("members", ()))
            or row.get("fuel_budget") not in (None, "game_turn")):
        raise ValueError("Refueling requires a recorded task group at a supplied friendly port.")
    limit = None if small_nsp else port_fuel_limit(row.get("port_type"), row["codes"], row.get("facility"),
                                                  from_stock=bool(nation), restriction=restriction)
    work = before.get("refueling")
    if row.get("operation") == "start":
        order = after.get("refueling")
        if (work or not isinstance(order, dict) or after != {**before, "refueling": order}
                or type(order.get("full_fuel")) is not int or order["full_fuel"] <= 0
                or order.get("segment") != segment + (before["segment"] == segment)
                or order.get("facility") != row["facility"]
                or order.get("fuel_nation") != nation
                or order.get("fuel_restriction") != restriction
                or order.get("small_nsp", False) != small_nsp
                or (points := to_fraction(order.get("points"))) <= 0 or limit is not None and points > limit):
            raise ValueError("Refueling must reserve Fuel Points for a full segment in port.")
        if "ship_tanks" in order:
            tanks = reviewed_tank_balances(before, order["full_fuel"], order["ship_tanks"])
            if tanks != order["ship_tanks"] or not any(value > ship_fuel(before, uid) for uid, value in tanks.items()):
                raise ValueError("Record a full-tank balance for every ship and replenish at least one ship.")
        elif order["full_fuel"] <= before["fuel"]:
            raise ValueError("The limiting fuel balance must increase when refueling.")
    elif row.get("operation") == "complete":
        if (not work or segment < work["segment"] + refuel_duration(before) or row["facility"] != work["facility"]
                or work.get("fuel_nation") != nation or work.get("fuel_restriction") != restriction
                or work.get("small_nsp", False) != small_nsp):
            raise ValueError("Complete refueling after the recorded full segment at the same facility.")
        if "ship_tanks" in work:
            expected = with_ship_fuel(before, reviewed_tank_balances(before, work["full_fuel"], work["ship_tanks"]))
        else:
            expected = with_fuel(before, work["full_fuel"])
        expected.pop("refueling")
        expected.pop("depleted_refuel_segments", None)
        if after != expected:
            raise ValueError("Completed refueling restores the recorded full-tank allowance.")
    else:
        raise ValueError("Unknown refueling operation.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_amphibious_evacuation(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    operation = row.get("operation")
    if row.get("side") not in SIDES or operation not in ("declare", "embark", "arrive", "capture"):
        raise ValueError("Choose a side and an amphibious evacuation operation.")
    if operation != "declare" and (not isinstance(row.get("reference"), str) or not row["reference"]):
        raise ValueError("Identify the evacuation load.")
    if operation in ("declare", "capture"):
        if changes or window[2] not in EVACUATION_INITIAL:
            raise ValueError("Review the evacuation beach during the owning Initial Phase.")
    if operation == "capture":
        roll = validate_roll(row.get("roll"))
        replacement_amounts(row.get("left"))
        if (roll["roll_type"] != "1D10" or row.get("recovered") != capture_equipment(row["left"], roll["value"])
                or row.get("available_turn") != window[0] + 2 or any(not isinstance(row.get(key), str) or not row[key].strip()
                    for key in ("nation", "service", "theatre"))):
            raise ValueError("Captured evacuation equipment must match the roll and wait two Game Turns.")
    if operation in ("embark", "arrive"):
        before, cargo, lift = (row.get(field) for field in ("before_group", "cargo", "lift"))
        if (not isinstance(before, dict) or not isinstance(row.get("group_id"), str) or not row["group_id"]
                or not isinstance(lift, dict) or lift.keys() - set(before.get("members", ()))
                or any(not isinstance(item, list) or len(item) != 2 or item[0] not in ("LC", "NSP")
                       or type(item[1]) is not int or item[1] <= 0 for item in lift.values()) or not lift):
            raise ValueError("Review the convoy and its available shipping lift.")
        if cargo is not None:
            validate_srp_cargo(cargo)
        capacity = sum(points for _, points in lift.values())
        if row.get("after_group") != evacuation_booking(before, window, operation, row["reference"], cargo, capacity):
            raise ValueError("The evacuation must book the required movement and shipping capacity.")
        if operation == "embark":
            if row.get("sea_at_embarkation") not in (None, "Calm", "Rough", "Stormy"):
                raise ValueError("Record an applicable sea condition for the evacuation lift.")
            lift_review = row.get("beach_lift")
            if "beach_lift" in row:
                factor = evacuation_lift_factor(row.get("sea_at_embarkation"), row.get("storm_throughput"))
                if lift_review != {"segment": naval_segment(window), "factor": str(factor)}:
                    raise ValueError("Record the beach throughput that matches the evacuation weather and ruling.")
            saved, left = evacuation_equipment(row.get("basis"), row.get("ground_sp"), row.get("landing_craft"))
            if (len(changes) != 1 or changes[0]["after"] is not None or changes[0]["before"].get("naval_cargo")
                    or field_site(changes[0]["before"].get("hex_key"), canonical_key, hexes) != site
                    or any(not isinstance(row.get(field), str) or not row[field].strip() for field in ("nation", "service"))
                    or row.get("left") != {key: str(value) for key, value in left.items()}
                    or cargo != evacuation_freight(saved, row["nation"], row["service"], row["reference"], beach_lift=lift_review)):
                raise ValueError("Embarkation removes the ground unit and separates recovered from abandoned equipment.")
        elif (changes or field_site(before.get("site"), canonical_key, hexes) != site
              or not cargo or cargo.get("evacuation") != row["reference"]
              or row.get("port_type") not in PORT_BASING_CAPACITY
              or cargo["heavy"] and row["port_type"] == "Small Port"
              or not isinstance(row.get("theatre"), str) or not row["theatre"].strip()):
            raise ValueError("Discharge evacuation SRPs in a suitable friendly port to a named theatre pool.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_carrier_air(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes, allow_unchanged=True)
    site = field_site(row.get("site"), canonical_key, hexes)
    group, operation, ship = (row.get(field) for field in ("before_group", "operation", "ship"))
    if operation == "turnaround":
        naval_segment(window)
        if (len(changes) != 1 or changes[0]["unit_id"] != row.get("aircraft")
                or changes[0]["before"].get("naval_air_home") != ship or changes[0]["before"] != changes[0]["after"]
                or row.get("side") not in SIDES or not isinstance(row.get("sortie"), str) or not row["sortie"]
                or not isinstance(row.get("group_id"), str) or not isinstance(group, dict)
                or tuple(group.get("site") or ()) != site or group.get("port") or row.get("cost") != 1
                or row.get("after_group") != deck_fuel(group, ship, 1)
                or type(row.get("distance")) is not int or not 0 <= row["distance"] <= to_fraction(row.get("range"))
                or to_fraction(row.get("wings")) not in WING_SIZES.values()):
            raise ValueError("A turnaround needs the original aircraft, legal return and 1 carrier SMA.")
        amount = operating_deck_capacity(row["capacity"], group, ship, row.get("support_deck"))
        deck_load(amount, row.get("occupants"), row["aircraft"], row["wings"])
        return {**row, "site": list(site), "counter_changes": changes}
    if (len(changes) != 1 or changes[0]["unit_id"] != row.get("aircraft") or row.get("side") not in SIDES
            or not isinstance(group, dict) or tuple(group.get("site") or ()) != site
            or ship not in group.get("members", ())
            or not isinstance(row.get("group_id"), str) or type(row.get("transport")) is not bool
            or not eligible_deck_aircraft(row.get("deck_type"), row.get("aircraft_type"), row.get("codes"),
                                          transport=row["transport"])
            or to_fraction(row.get("wings")) not in WING_SIZES.values()
            or to_fraction(row.get("range")) <= 0 or type(row.get("distance")) is not int or row["distance"] < 0
            or not valid_hull_hits(row.get("ship_condition"))):
        raise ValueError("Record one aircraft, the reviewed carrier and the active squadron strength.")
    if operation in ("board", "fly_off"):
        shore = row.get("shore")
        if not valid_setup_location(shore) or shore["kind"] != "airbase":
            raise ValueError("Use a reviewed shore airbase for the flight.")
        field_site(shore.get("hex_key"), canonical_key, hexes)
        if operation == "board" and type(row.get("shore_ready")) is not bool:
            raise ValueError("Record whether a reviewed shore readiness assignment transfers to the carrier.")
    if operation == "launch":
        target = field_site(row.get("target"), canonical_key, hexes)
        if (target == site) != (row["distance"] == 0):
            raise ValueError("Record the launch and target positions.")
    state, new_group, cost = carrier_air_outcome({**row, "window": window, "site": list(site)}, changes[0]["before"])
    if state != changes[0]["after"] or row.get("after_group") != new_group or row.get("cost") != cost:
        raise ValueError("Carrier basing and launch must use the reviewed ship, range and fuel cost.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_organic_aa_destruction(row, canonical_key=tuple, hexes=None):
    window, calendar, assets = row.get("window"), row.get("calendar"), row.get("assets")
    if (not isinstance(window, list) or len(window) != 3 or type(window[0]) is not int or window[0] < 1
            or window[1] not in (0, 1) or not isinstance(window[2], str) or row.get("side") not in SIDES
            or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()
            or not isinstance(calendar, list) or len(calendar) != 3 or type(calendar[0]) is not int
            or type(calendar[1]) is not int or not 1 <= calendar[1] <= 12 or calendar[2] not in ("I", "II")
            or not isinstance(assets, dict) or not assets or any(type(points) is not int or points <= 0
                or points != organic_aa(feature, row.get("nation"), calendar) for feature, points in assets.items())):
        raise ValueError("Record the destroyed organic AA using the reviewed national chart ratings.")
    return {**row, "site": list(field_site(row.get("site"), canonical_key, hexes))}


def validate_organic_combat_defence(payload, before, attack, canonical_key, hexes, *, destroyed=None):
    evidence = payload.get("organic_defence")
    if evidence is None:
        if "organic_destroyed" in payload:
            raise ValueError("Organic AA destruction needs a record of the defending batteries.")
        return {}
    if not isinstance(evidence, dict):
        raise ValueError("Record the reviewed organic AA batteries at the target.")
    site = field_site(evidence.get("site"), canonical_key, hexes)
    calendar = [before["year"], before["month"], before["half"]]
    assets, limit = evidence.get("assets"), evidence.get("recovery_limit")
    if (site != canonical_key(attack["target_hex"]) or evidence.get("side") != non_phasing_side(before)
            or evidence.get("calendar") != calendar
            or limit is not None and (type(limit) is not int or limit < 1)
            or not isinstance(assets, dict) or not assets
            or any(type(points) is not int or points <= 0 or points != organic_aa(feature, evidence.get("nation"), calendar)
                   for feature, points in assets.items()) or not organic_ground_strength(evidence)):
        raise ValueError("Use the current national chart rating and recovery for organic ground defence.")
    if destroyed is None:
        if "organic_destroyed" in payload:
            raise ValueError("The attacker's losses do not destroy the defender's organic AA.")
    elif payload.get("organic_destroyed") is not destroyed:
        raise ValueError("Only a forced retreat or defender elimination destroys organic AA.")
    return {"organic_defence": {**evidence, "site": list(site)}}


def validate_air_recovery(row, canonical_key=tuple, hexes=None):
    _, changes = validate_facility_review(row, canonical_key, hexes, allow_unchanged=True)
    checked = validate_recovery(row, changes, lambda site: field_site(site, canonical_key, hexes),
                                route_key=lambda site: field_site(site, canonical_key))
    if deck := row.get("deck"):
        before = deck.get("before_group")
        if (row.get("mode") != "carrier" or not isinstance(before, dict) or before.get("port")
                or tuple(before.get("site", ())) != tuple(checked["site"])
                or row.get("carrier") not in before.get("members", ())
                or type(deck.get("distance")) is not int or not 0 <= deck["distance"] <= to_fraction(deck.get("range"))
                or to_fraction(deck.get("wings")) not in WING_SIZES.values()
                or deck.get("after_group") != deck_fuel(before, row["carrier"], 1)):
            raise ValueError("A deck recovery needs a legal return flight and a recorded 1 SMA debit.")
        capacity = operating_deck_capacity(deck["capacity"], before, row["carrier"], deck.get("support_deck"))
        deck_load(capacity, deck.get("occupants"), row["unit_id"], deck["wings"])
    return checked


def validate_naval_air_strike(row, canonical_key=tuple, hexes=None):
    _, changes = validate_facility_review(row, canonical_key, hexes, allow_unchanged=True)
    if row.get("carrier"):
        row = {**row, "carrier": {**row["carrier"], **{
            field: list(field_site(row["carrier"].get(field), canonical_key, hexes)) for field in ("origin", "target_site")
        }}}
    automatic = row.get("automatic")
    if "naval_raid" in row and (not isinstance(row["naval_raid"], str) or not row["naval_raid"]
                               or not isinstance(row.get("target_zone"), str) or not row["target_zone"]):
        raise ValueError("Record the shared naval attack and sea zone.")
    if automatic is None:
        if (row.get("defense") or {}).get("cap") is not None or "naval_raid" in row or "shore_sortie" in row:
            raise ValueError("Use calculated naval bombing to resolve this attack.")
        return validate_naval_air_result(row, changes)
    count = row.get("air_count")
    shore = row.get("shore_sortie")
    if (bool(row.get("carrier")) == bool(shore) or not isinstance(automatic, dict)
            or type(count) is not int or not 1 <= count <= len(changes) or not isinstance(row.get("defense"), dict)):
        raise ValueError("Record the source of the calculated flight and participating aircraft snapshots.")
    if shore:
        if not isinstance(shore, dict) or type(shore.get("repeat")) is not bool:
            raise ValueError("Record the shore flight's station and whether this is its second attempt.")
        row = {**row, "shore_sortie": {**shore, "station": list(field_site(shore.get("station"), canonical_key, hexes))}}
    wingmen = row.get("wingmen", {})
    if not isinstance(wingmen, dict) or row["aircraft"]["unit_id"] in wingmen or wingmen and not row.get("naval_raid"):
        raise ValueError("Record the other aircraft in a declared naval formation.")
    station = row["shore_sortie"]["station"] if shore else row["carrier"]["target_site"]
    normalized = {}
    charged = {row["carrier"]["ship"]: row["carrier"]} if not shore else {}
    air_changes = {change["unit_id"]: change for change in changes[:count]}
    for uid, member in wingmen.items():
        if (not isinstance(member, dict) or not isinstance(plane := member.get("aircraft"), dict)
                or plane.get("unit_id") != uid or uid not in air_changes or member.get("role") not in ("bomber", "escort")
                or bool(member.get("automatic")) != (member["role"] == "bomber")):
            raise ValueError("Record each bomber or escort in the flight once.")
        if shore:
            base = member.get("shore_sortie")
            if (not isinstance(base, dict) or member.get("carrier") or type(base.get("repeat")) is not bool
                    or list(field_site(base.get("station"), canonical_key, hexes)) != station):
                raise ValueError("Review the shore formation's common contact point.")
            member = {**member, "shore_sortie": {**base, "station": station}}
        else:
            deck = member.get("carrier")
            if not isinstance(deck, dict) or member.get("shore_sortie"):
                raise ValueError("Record each embarked aircraft's live deck.")
            deck = {**deck, **{name: list(field_site(deck.get(name), canonical_key, hexes))
                               for name in ("origin", "target_site")}}
            launch = charged.setdefault(deck.get("ship"), deck)
            if deck["target_site"] != station or any(deck.get(key) != launch.get(key) for key in
                   ("group_id", "origin", "target_site", "before_group", "after_group")):
                raise ValueError("Aircraft in a deck formation share one carrier launch and SMA charge.")
            member = {**member, "carrier": deck}
        validate_naval_flight(plane, air_changes[uid], member.get("carrier"), row["window"], row["method"],
                              row["target_port"], escort=member["role"] == "escort")
        normalized[uid] = member
    if normalized:
        row = {**row, "wingmen": normalized}
    cap = row["defense"].get("cap")
    if cap is not None:
        if (not isinstance(cap, dict) or not cap or row["target_port"] or not row["group_id"] or row["group_id"] == row.get("friendly")):
            raise ValueError("Record CAP only against a located enemy mission at sea.")
        if any(not isinstance(patrol, dict) or any(not isinstance(patrol.get(field), str) or not patrol[field]
                                                   for field in ("source", "ship", "group", "zone", "type"))
               or type(patrol.get("gci")) is not bool or patrol.get("side") not in SIDES or patrol["side"] == row["side"]
               for patrol in cap.values()):
            raise ValueError("Record the crew's CAP assignment, carrier and live sea zone.")
        row = {**row, "defense": {**row["defense"], "cap": {uid: {**patrol,
            "site": list(field_site(patrol.get("site"), canonical_key, hexes))} for uid, patrol in cap.items()}}}
    bombers = [member for member in naval_flights(row).values() if member.get("automatic")]
    flight = {**row, "site": station, "loads": [member["automatic"]["load"] for member in bombers],
              "counter_changes": changes[:count]}
    validate_cas(flight, canonical_key, hexes, bombing=True, naval=True)
    checked = validate_naval_air_result(row, [changes[0], *changes[count:]])
    actual = row["group_id"]
    torpedo = row["method"] == "Torpedo bombing"
    if (fire := row["defense"].get("aa_fire")) and (fire["mission"] != ("naval_torpedo" if torpedo else "naval_bombing")
                                                     or not actual or actual == row.get("friendly")):
        raise ValueError("Calculated AA must match the located enemy group and the attack method.")
    if fire and "icebreaker_access" in fire:
        access = fire["icebreaker_access"]
        if (not isinstance(access, dict) or access.get("full_supply") is not True or not row["target_port"]
                or not row.get("ice_drms") or type(access.get("distance")) is not int or not 0 <= access["distance"] <= 4
                or any(not isinstance(access.get(field), str) or not access[field] for field in ("marker", "zone"))):
            raise ValueError("Record the target fleet's full replenishment and its icebreaker access to the W-line.")
        field_site(access.get("anchor"), canonical_key, hexes)
    friendly = actual == row.get("friendly")
    has_target = bool(actual and row["before_group"]["members"])
    hits = defaultdict(int)
    for member in bombers:
        plane = member["aircraft"]
        evidence = member["automatic"]
        ship = evidence["target_ship"]
        grade = recorded_air_supply(air_changes[plane["unit_id"]]["before"], row["window"])
        if evidence["grade"] != grade:
            raise ValueError("Use the aircraft's saved supply condition.")
        points = 0
        if has_target:
            points = (aerial_torpedo_points(plane, plane["wings"], grade, friendly=friendly) if torpedo
                      else naval_bombing_points(evidence["printed"], plane["type"], plane["band"], plane["distance"],
                                                to_fraction(plane["range"]), grade, at_sea=not row["target_port"],
                                                friendly=friendly, code=plane["code"]))
        if (to_fraction(evidence["load"]["sent"]) != points or not actual and (ship is not None or row["defense"]["shots"])
                or has_target and ship not in row["before_group"]["members"] or not has_target and ship is not None
                or ship in row["ship_ratings"] and any(row["ship_ratings"][ship][key] != evidence[field]
                                                       for key, field in (("protection", "protection"), ("code", "target_code")))
                or ship in row["ship_ratings"] and row["ship_ratings"][ship].get("ijn_long_lance", False)
                != evidence.get("ijn_long_lance", False)):
            raise ValueError("The delivered factors and target must come from the contacted group and reviewed mission.")
        damage = replay_naval_air_damage(evidence, plane, row["target_port"], torpedo)
        if damage:
            hits[ship] += damage
    if row["hits"] != hits:
        raise ValueError("Ship damage must match the recorded bombing and critical results.")
    return {**checked, "counter_changes": changes}


def replay_naval_air_damage(evidence, plane, in_port, torpedo):
    dice = iter(evidence["dice"])

    def take(purpose):
        die = naval_combat_die(next(dice, None))
        if die["purpose"] != purpose:
            raise ValueError("Replay the strike and critical dice in order.")
        return die

    effect = (rolled_aerial_torpedoes(evidence["load"]["delivered"], evidence, plane, in_port=in_port, roll=take)
              if torpedo else rolled_naval_bombing(evidence["load"]["delivered"], evidence, plane, in_port, take))
    if effect != evidence["result"] or next(dice, None) is not None:
        raise ValueError("Ship damage must match the recorded bombing and critical results.")
    return effect["hits"]


def validate_cargo_movement(old, new, window, tactical_cost):
    movement = new.get("ground_movement")
    phase = "movement_ground_and_air" if window[2] == "movement_naval_segments" else PURSUIT
    if not isinstance(movement, dict) or movement.get("window") != [*window[:2], phase]:
        raise ValueError("Cargo handling needs a recorded charge against the active ground movement window.")
    prior = old.get("ground_movement", {})
    spent = to_fraction(prior["spent"]) if prior.get("window") == movement["window"] else 0
    mode = movement.get("mode")
    price = (MOVEMENT_MODE_MULTIPLIERS.get(mode) if phase == "movement_ground_and_air"
             else 1 if mode in ("Pursuit", "Road Pursuit") else None)
    if (price is None or prior.get("window") == movement["window"] and prior.get("mode") != mode
            or to_fraction(movement.get("spent")) != spent + tactical_cost * price):
        raise ValueError("Cargo handling must charge the recorded tactical movement points.")


def validate_barge_transhipment(row, window, site, changes):
    before, cargo = row.get("before_group"), row.get("cargo")
    group, reference = row.get("group_id"), row.get("cargo_id")
    if (not isinstance(before, dict) or tuple(before.get("site", ())) != site or not isinstance(cargo, dict)
            or row.get("side") not in SIDES or not isinstance(group, str) or not isinstance(reference, str)
            or len(changes) != 2 or not all(change["before"] and change["after"] for change in changes)):
        raise ValueError("Record the offshore convoy and both counter snapshots for transhipment.")
    barge, passenger = changes
    uid = barge["unit_id"]
    craft, embarked = barge["before"], passenger["before"]
    if (uid != cargo.get("landing_barge") or passenger["unit_id"] != cargo.get("unit_id")
            or tuple(craft["hex_key"] or ()) != site or craft.get("naval_task_group") != group
            or "landing_barge_cargo" in craft or barge["after"] != {
                **craft, "landing_barge_cargo": {"cargo_id": reference, "cargo": cargo}}
            or embarked.get("hex_key") is not None or embarked.get("naval_cargo") != group
            or passenger["after"] != {**embarked, "naval_cargo": barge_shipment(uid),
                                      "ground_movement": passenger["after"].get("ground_movement")}):
        raise ValueError("Transhipment must transfer the ground counter directly to one empty barge.")
    after, smp = barge_transhipment(before, window, reference, cargo, row.get("capacity"), row.get("sea"))
    if row.get("after_group") != after or row.get("smp") != smp:
        raise ValueError("Transhipment must debit the convoy and update its manifest.")
    validate_cargo_movement(embarked, passenger["after"], window, 4)
    return {**row, "site": list(site), "counter_changes": changes}


def validate_naval_cargo(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    if row.get("operation") == "tranship":
        return validate_barge_transhipment(row, window, site, changes)
    before, after, cargo = (row.get(field) for field in ("before_group", "after_group", "cargo"))
    beach = row.get("beach_support")
    landing = row.get("beach_landing")
    approach = beach or landing
    station = field_site(approach.get("anchor"), canonical_key, hexes) if isinstance(approach, dict) else site
    group, reference, operation, capacity = (row.get(field) for field in ("group_id", "cargo_id", "operation", "capacity"))
    if (row.get("side") not in SIDES or not isinstance(group, str) or not isinstance(reference, str)
            or not isinstance(before, dict) or tuple(before.get("site", ())) != station
            or not isinstance(cargo, dict) or cargo.get("kind") not in ("stock", "unit", "srp", "fuel", "base_stores")
            or type(cargo.get("heavy")) is not bool
            or operation not in ("load", "unload")):
        raise ValueError("Record the convoy, cargo and verified port evidence.")
    barge = cargo.get("landing_barge")
    lc = landing.get("lc") if isinstance(landing, dict) else None
    if landing is not None and (not isinstance(landing, dict) or bool(barge) == bool(lc) or beach is not None or station == site
                                or operation != "unload" or row.get("port_type") is not None or row.get("out_of_phase")):
        raise ValueError("Disembark ground cargo through one reviewed landing craft or barge.")
    if barge is not None:
        if (beach is not None or not isinstance(capacity, str) or to_fraction(capacity) < barge_load(cargo, barge)):
            raise ValueError("Record the supporting landing barge's available lift for the port booking.")
        if not changes or changes[0]["unit_id"] != barge:
            raise ValueError("Record the landing barge carrying this load.")
        old, new = changes[0]["before"], changes[0]["after"]
        ashore, loaded = (old, new) if operation == "load" else (new, old)
        if (not ashore or not loaded or tuple(ashore["hex_key"] or ()) != station or ashore.get("naval_task_group") != group
                or "landing_barge_cargo" in ashore
                or loaded != {**ashore, "landing_barge_cargo": {"cargo_id": reference, "cargo": cargo}}):
            raise ValueError("Preserve the barge and its exact embarked load.")
    elif lc is not None:
        if not isinstance(lc, str) or not isinstance(capacity, str) or to_fraction(capacity) <= 0:
            raise ValueError("Record the LC and its available lift.")
    elif type(capacity) is not int or capacity < 1:
        raise ValueError("Record the port booking's available NSP or tanker lift.")
    unit_changes = changes[1:] if barge is not None else changes
    if beach is not None:
        if (not isinstance(beach, dict) or station == site or operation != "unload" or craft_invalid(beach, before)
                or row.get("port_type") is not None or row.get("out_of_phase") or changes):
            raise ValueError("A beach delivery needs a reviewed landing craft manifest and an offshore convoy.")
    tactical_cost = 1
    if landing:
        expected, smp, tactical_cost = (lc_beach_booking(before, window, reference, cargo, capacity, landing) if lc
                                         else barge_beach_booking(before, window, cargo, capacity, landing))
        port_load = 0
    else:
        expected, port_load, smp = convoy_booking(before, window, row.get("port_type"), operation, reference, cargo, capacity,
                                                  beach=beach["craft_kind"] if beach else None)
    if expected != after or to_fraction(row.get("port_load")) != port_load or row.get("smp") != smp:
        raise ValueError("Convoy cargo reservation must match the ship and port capacities.")
    if cargo["kind"] == "srp":
        validate_srp_cargo(cargo)
        if (changes or cargo.get("evacuation") or operation != "unload"
                or not isinstance(row.get("theatre"), str) or not row["theatre"].strip()):
            raise ValueError("Disembark surviving SRPs to a named theatre replacement pool.")
    elif cargo["kind"] == "stock":
        validate_port_delivery(row, cargo, unloading=operation == "unload")
        if not isinstance(cargo.get("nation"), str) or not cargo["nation"]:
            raise ValueError("Record the nation owning the shipment.")
        if unit_changes:
            raise ValueError("Supply loading may only change the assigned cargo vessel.")
    elif cargo["kind"] in ("fuel", "base_stores"):
        tender = cargo.get("tender") if cargo["kind"] == "fuel" else None
        if cargo["heavy"] or not isinstance(cargo.get("nation"), str) or not cargo["nation"].strip() or bool(changes) != bool(tender):
            raise ValueError("Record a dedicated naval supply consignment with its owning nation.")
        if tender:
            if len(changes) != 1 or tender != changes[0]["unit_id"] or capacity != 1:
                raise ValueError("Record the type ST tanker carrying these Fuel Points.")
            old, updated = changes[0]["before"], changes[0]["after"]
            load = {"cargo_id": reference, "cargo": cargo}
            ashore, loaded = (old, updated) if operation == "load" else (updated, old)
            if (not ashore or not loaded or tuple(ashore["hex_key"]) != site or "tanker_fuel" in ashore
                    or loaded != {**ashore, "tanker_fuel": load}):
                raise ValueError("Tanker loading or unloading must preserve the ship and its exact fuel consignment.")
        if cargo["kind"] == "base_stores":
            month = row.get("month")
            origin = field_site(cargo.get("origin"), canonical_key, hexes)
            if (type(cargo.get("nsp")) is not int or not isinstance(month, list) or len(month) != 2
                    or not all(type(value) is int for value in month) or not 1941 <= month[0] <= 1943
                    or not 1 <= month[1] <= 12 or (origin == site) != (operation == "load")):
                raise ValueError("Record the base stores' departure port, actual delivery month and NSP load.")
    else:
        if len(unit_changes) != 1 or unit_changes[0]["unit_id"] != cargo.get("unit_id") or unit_changes[0]["after"] is None:
            raise ValueError("Cargo must preserve the ground counter's identity.")
        old, new = unit_changes[0]["before"], unit_changes[0]["after"]
        sailing = operation == "load"
        afloat, ashore = (new, old) if sailing else (old, new)
        movement = new.get("ground_movement")
        required_phase = "movement_ground_and_air" if window[2] == "movement_naval_segments" else "pursuit_movement"
        shipment = barge_shipment(barge) if barge is not None else group
        if (afloat.get("hex_key") is not None or afloat.get("naval_cargo") != shipment or ashore.get("naval_cargo") is not None
                or tuple(ashore["hex_key"]) != site
                or any(old.get(field) != new.get(field) for field in old.keys() | new.keys()
                       if field not in ("hex_key", "naval_cargo", "ground_movement", "stack_order"))):
            raise ValueError("The unit must move between this port and its convoy and record handling MPs.")
        handling = row.get("out_of_phase")
        if "terminal" in cargo:
            if (cargo["terminal"] is not True or to_fraction(cargo.get("sp")) != 10 or cargo.get("multiplier") != 1
                    or handling is not None or old.get("ground_movement") != movement
                    or old.get("terminal_transit") or old.get("terminal_emplacement") or old.get("entrained")):
                raise ValueError("Ship a packed terminal as 10 SP without changing ground movement spending.")
            return {**row, "site": list(site), "counter_changes": changes}
        if handling is not None:
            source = handling.get("source") if isinstance(handling, dict) else None
            if (required_phase != PURSUIT or not isinstance(source, list) or len(source) != 3 or source[2] != PURSUIT
                    or any(type(value) is not int for value in source[:2]) or source[:2] >= window[:2]
                    or handling.get("cost") != 1 or to_fraction(handling.get("remaining_before")) < 1
                    or movement != old.get("ground_movement")):
                raise ValueError("Record the out-of-phase debit against the prior owning Pursuit.")
            return {**row, "site": list(site), "counter_changes": changes}
        validate_cargo_movement(old, new, window, tactical_cost)
    return {**row, "site": list(site), "counter_changes": changes}


def craft_invalid(beach, before):
    craft, nsp = beach.get("craft"), beach.get("nsp")
    members = set(before["members"])
    return (beach.get("craft_kind") not in ("LC", "LB") or not isinstance(beach.get("support_id"), str)
            or beach.get("sea") not in SEA_EFFECTS_DRM
            or beach.get("sea") == "Stormy" and beach.get("craft_kind") == "LB"
            or not isinstance(craft, dict) or not craft or not craft.keys() <= members
            or any(to_fraction(amount) <= 0 for amount in craft.values())
            or not isinstance(nsp, list) or any(not isinstance(uid, str) for uid in nsp)
            or not nsp or len(set(nsp)) != len(nsp) or not set(nsp) <= members - craft.keys()
            or beach.get("basing_id") is not None and not isinstance(beach["basing_id"], str))


def recorded_engineer_support(entries, key, window, side, operation, site=None):
    active = active_engineer_support(entries, {side: window[:2]})
    index, assignment = active.get(key, (None, {}))
    if (assignment.get("operation") != operation or assignment["side"] != side
            or site is not None and tuple(assignment["site"]) != tuple(site)):
        return None
    members = {item["unit_id"]: tuple(item["site"]) for item in assignment["engineers"]}
    banks = set(members.values())
    for entry in entries[index + 1:]:
        if any(change["unit_id"] in members and
               (not change["after"] or change["after"].get("hex_key") != members[change["unit_id"]]
                or change["after"].get("entrained")) for change in counter_changes(entry)):
            return None
        if any(tuple(change["key"]) in banks and change["after"] != side for change in ownership_changes(entry)):
            return None
    return assignment


def validate_beach_delivery(entries, row):
    beach, window, side = row["beach_support"], row["window"], row["side"]
    supply = recorded_engineer_support(entries, beach["support_id"], window, side, "support_beach_supply", row["site"])
    if not supply or to_fraction(row["cargo"]["gsp"]) > beach_delivery_limit(
            entries, beach["support_id"], supply["capacity"], window, beach["craft"], sea=beach.get("sea")):
        raise ValueError("This beach delivery exceeds its committed engineer or landing-craft capacity.")
    if beach.get("basing_id"):
        if not recorded_engineer_support(entries, beach["basing_id"], window, side, "base_beach_craft", row["site"]):
            raise ValueError("Review a continuing assignment of landing craft engineers at this beach.")
    elif 4 * len(beach["nsp"]) < len(beach["craft"]):
        raise ValueError("Provide the landing craft's supporting NSPs or a reviewed engineering base.")
    if any(entry["kind"] == "naval_task_group" and entry["payload"].get("zones") and not entry["payload"].get("hold")
           and entry["payload"]["window"][:2] == window[:2]
           and set(entry["payload"]["after_group"]["members"]) & beach["craft"].keys() for entry in entries):
        raise ValueError("Landing craft must be in their sea zone throughout the owning Player Turn.")


def validate_convoy_scatter(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    naval_segment(window)
    groups, before, lift, armed = (row.get(field) for field in ("groups", "before_groups", "lift", "armed"))
    if (not isinstance(groups, list) or len(groups) != 2 or len(set(groups)) != 2
            or not all(isinstance(uid, str) for uid in groups) or not isinstance(before, list) or len(before) != 2
            or not all(isinstance(group, dict) for group in before)
            or not isinstance(lift, dict) or not lift or not isinstance(armed, list) or len(armed) != len(set(armed))
            or any(type(points) is not int or points <= 0 for points in lift.values())):
        raise ValueError("Record the opposing task group and convoy shipping manifest.")
    source, target = before
    individual_fuel = row.get("individual_fuel", False)
    if type(individual_fuel) is not bool:
        raise ValueError("Record the applicable convoy fuel accounting.")
    screened = row.get("screen_engagement")
    if screened is not None and (not isinstance(screened, str) or not screened or armed or row.get("evaded")
                                 or any(field in row for field in ("escort_evasion", "lighting", "calculated_scatter_gunnery"))):
        raise ValueError("Screened scatter losses use an already resolved naval engagement.")
    if (source.get("port") or target.get("port") or source["zone"].upper() != target["zone"].upper()
            or "Task Force" not in source["kind"] or "Convoy" not in target["kind"]
            or not set(lift) <= set(target["members"]) or not set(armed) <= set(source["members"])
            or row.get("evaded") and set(lift) == set(target["members"])):
        raise ValueError("Scattering requires two eligible groups at sea and any recorded evasion needs escorts.")
    evasion = row.get("escort_evasion")
    if evasion is not None:
        if not isinstance(evasion, dict) or row.get("rounds") != 0:
            raise ValueError("Roll escort evasion before convoy screening.")
        roll = naval_combat_die(evasion.get("roll"))
        expected = escort_evasion(evasion.get("speeds"), source, target, lift, evasion.get("sea"),
                                   evasion.get("modifier"), roll["value"], individual_fuel=individual_fuel)
        if any(evasion.get(key) != value for key, value in expected.items()) or row.get("evaded") != (expected["result"] == "S"):
            raise ValueError("Convoy losses must reflect the recorded escort evasion result.")
    light = row.get("lighting")
    if light is not None:
        if not isinstance(light, dict):
            raise ValueError("Record the convoy's light conditions.")
        expected_light = scattering_light(light.get("order"), light.get("month"), light.get("zone"),
                                          lambda _: naval_combat_die(light.get("roll")))
        if (light != expected_light or row.get("night") != light["active"] or row.get("radar") != light["exempt"]
                or row.get("rounds") and light["order"]["mode"] != "reviewed"):
            raise ValueError("Use the recorded night result and the applicable radar or training exception.")
    count = scatter_losses(row.get("gunnery"), row.get("rounds"), row.get("evaded"), row.get("night"), row.get("radar"))
    if row.get("winter_line") is True:
        count *= 2
    if not screened and (source["fuel"] <= 0 or row["rounds"] > source["fuel"]
                         or not armed and to_fraction(row["gunnery"]) > 0):
        raise ValueError("The attackers need fuel and ammunition to engage.")
    dice = iter(row.get("rolls", ()))
    ground = iter(row.get("ground_losses", ()))
    records = {change["unit_id"]: change for change in changes}
    profiles = row.get("calculated_scatter_gunnery")
    if profiles is not None:
        factors = scatter_gunnery(profiles)
        if (set(factors) - set(source["members"]) or sum(factors.values()) != to_fraction(row["gunnery"])
                or set(armed) != {uid for uid, factor in factors.items() if factor > 0}):
            raise ValueError("Scatter strength must match the attacking ships with usable guns.")
        for uid in armed:
            old = records.get(uid, {}).get("before", {})
            profile = profiles[uid]
            if (old.get("naval_hits", 0) != profile["hull_hits"]
                    or bool(old.get("naval_ngs_spent")) != profile["ngs_spent"]):
                raise ValueError("Scatter strength must use each attacking ship's recorded damage and ammunition.")
    expected = {}

    def digit():
        roll = validate_roll(next(dice, None))
        if roll["roll_type"] != "1D10":
            raise ValueError("Recorded convoy loss dice must be D10 digits.")
        return roll["faces"][0]

    def ground_loss(item):
        loss = next(ground, None)
        uid = item["unit_id"]
        if not isinstance(loss, dict) or loss.get("unit_id") != uid or uid not in records:
            raise ValueError("Allocate the rolled loss to the selected embarked unit.")
        prior = expected.get(uid, records[uid]["before"])
        after = loss.get("counter")
        result = loss.get("cargo")
        split = isinstance(result, dict) and result.get("kind") == "srp"
        companion = result.get("companion_srp") if isinstance(result, dict) else None
        if (not isinstance(prior, dict) or prior.get("naval_cargo") != groups[1] or prior.get("hex_key") is not None
                or (after is None) != (result is None or split)):
            raise ValueError("The loss must apply to this convoy's embarked manifest.")
        if after is not None:
            if hexes is not None:
                after = restore_units([after], canonical_key, hexes)[uid]
            if (not isinstance(result, dict)
                    or {**item, "sp": result.get("sp")} != {key: value for key, value in result.items() if key != "companion_srp"}
                    or not 0 < to_fraction(result["sp"]) < to_fraction(item["sp"])
                    or after.get("active_face") not in ("front", "back")
                    or prior.get("active_face") == after["active_face"]
                    or any(prior.get(field) != after.get(field) for field in prior.keys() | after.keys()
                           if field not in ("active_face", "face_assignment", "image_path"))):
                raise ValueError("A reduced embarked counter must keep its identity and have a smaller load.")
        if split:
            if count >= sum(lift.values()):
                raise ValueError("No SRP cargo survives the loss of all lift.")
            validate_srp_split(item, result)
        if companion is not None:
            if after is None:
                raise ValueError("Companion SRPs require a surviving reduced counter.")
            validate_srp_split(item, companion, result["sp"])
        if "sp" in loss and to_fraction(loss["sp"]) != to_fraction(item["sp"]) - embarked_points(result):
            raise ValueError("Record the exact SP lost in the convoy.")
        expected[uid] = after
        return result

    cargo = target.get("cargo", {})
    if sum(convoy_load(item)[0] for item in cargo.values()) > sum(lift.values()):
        raise ValueError("The departing cargo exceeds the convoy lift.")
    remaining, cargo = scatter_manifest(lift, cargo, count, digit, ground_loss)
    if next(dice, None) is not None or next(ground, None) is not None:
        raise ValueError("The convoy loss records must match the dice allocations.")
    for uid in armed if to_fraction(row["gunnery"]) > 0 else ():
        old = records.get(uid, {}).get("before", {})
        spent = old.get("naval_ammo_spent", 0)
        if old.get("naval_task_group") != groups[0] or spent >= MAGAZINE_CHARGES:
            raise ValueError("Only armed members of the attacking force can expend ammunition.")
        expected[uid] = {**old, "naval_ammo_spent": spent + 1}
    for uid, points in remaining.items():
        lost = lift[uid] - points
        if lost:
            old = records.get(uid, {}).get("before", {})
            if old.get("naval_task_group") != groups[1]:
                raise ValueError("Only NSPs in this convoy can receive shipping losses.")
            expected[uid] = {**old, "nsp_losses": old.get("nsp_losses", 0) + lost} if points else None
    after = scattered_group_fuel(source, target, remaining, cargo, 0 if screened else row["rounds"],
                                 individual_fuel=individual_fuel)
    if (row.get("after_groups") != after or row.get("losses") != sum(lift.values()) - sum(remaining.values())
            or expected != {uid: record["after"] for uid, record in records.items()}):
        raise ValueError("Shipping damage, loss snapshots and cargo must match the scattering result.")
    return {**row, "counter_changes": changes}


def validate_naval_spotting(row):
    if (not isinstance(row, dict) or row.get("side") not in ("axis", "allied")
            or any(not isinstance(row.get(key), str) or not row[key].strip() for key in ("spotter", "target", "zone", "ruling"))
            or row["spotter"] == row["target"]):
        raise ValueError("Naval spotting needs two opposing groups and reviewed evidence.")
    window = row.get("window")
    if not isinstance(window, list) or len(window) != 3:
        raise ValueError("Invalid spotting segment.")
    naval_segment(window)
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    uses_chart = "chart" in row
    for shot in (row, row.get("reciprocal")):
        if shot is None:
            continue
        if not isinstance(shot, dict):
            raise ValueError("Invalid reciprocal spotting record.")
        if shot is not row and type(shot.get("failed_transit")) is not bool:
            raise ValueError("Record whether reciprocal spotting follows a failed transit attempt.")
        roll = validate_roll(shot.get("roll"))
        search = shot.get("search_modifier", 0)
        if type(search) is not int or not 0 <= search <= 3 or type(shot.get("modifier")) is not int:
            raise ValueError("Invalid spotting modifier or Search Mode bonus.")
        chart_bonus = 0
        if uses_chart:
            chart = shot.get("chart")
            if not isinstance(chart, dict):
                raise ValueError("Record the chart evidence for each spotting roll.")
            drms = spotting_chart_modifiers(row.get("year"), row.get("sea"), chart.get("ships"), chart.get("radar"))
            if chart.get("drms") != drms:
                raise ValueError("Spotting modifiers must match their recorded chart evidence.")
            chart_bonus = sum(drms.values())
        elif "chart" in shot:
            raise ValueError("Record the chart evidence for both sides of a reciprocal attempt.")
        ice_drm = 2 if row.get("winter_line_weather") == "G" else 0
        floats = shot.get("floatplane_ships", [])
        if not isinstance(floats, list) or any(not isinstance(uid, str) or not uid for uid in floats) or len(set(floats)) != len(floats):
            raise ValueError("Identify each ship that aided spotting with Code F flight.")
        result = surface_spotting(shot.get("kind"), roll["value"],
                                  shot["modifier"] + search + chart_bonus + ice_drm + floatplane_drm(floats), reciprocal=shot is not row,
                                  failed_transit=shot.get("failed_transit", False))
        if roll["roll_type"] != "1D10" or any(shot.get(key) != value for key, value in result.items()):
            raise ValueError("The spotting result does not match its recorded roll.")
    return row


def validate_coastal_watch(row, canonical_key=tuple, hexes=None):
    if (not isinstance(row, dict) or row.get("side") not in SIDES
            or any(not isinstance(row.get(key), str) or not row[key].strip()
                   for key in ("group_id", "leg_id", "zone", "ruling"))):
        raise ValueError("Record the watching coast and the opposing group's arrival.")
    window = row.get("window")
    if not isinstance(window, list) or len(window) != 3:
        raise ValueError("Watchers require a recorded naval segment.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    naval_segment(window)
    die = naval_combat_die(row.get("roll"))
    result = coastal_watcher_result(row.get("year"), row.get("month"), row.get("weather_zone"), row.get("sea"),
                                    row.get("german"), row.get("modifier"), die["value"])
    if any(row.get(key) != value for key, value in result.items()):
        raise ValueError("The Coastal Watchers result must match its recorded roll and modifiers.")
    return {**row, "site": list(field_site(row.get("site"), canonical_key, hexes))}


def intelligence_window(row):
    if not isinstance(row, dict) or row.get("side") not in SIDES or not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
        raise ValueError("Record the intelligence side and assignment evidence.")
    window = row.get("window")
    if not isinstance(window, list) or len(window) != 3:
        raise ValueError("Invalid naval intelligence phase.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    return window


def validate_naval_nim(row):
    if intelligence_window(row)[2] != NIM_PHASE:
        raise ValueError("Naval intelligence rolls are made during Initial Administration.")
    die = naval_combat_die(row.get("roll"))
    result = nim_result(row.get("agency"), row["side"], row.get("year"), row.get("month"), die["value"])
    if "submarine_allowance" in row:
        amount = row["submarine_allowance"]
        if type(amount) is not int or amount != nim_submarine_allowance(row["agency"], row["year"], result["result"]):
            raise ValueError("The submarine allowance must match the recorded national intelligence roll.")
    if any(row.get(key) != value for key, value in result.items()):
        raise ValueError("Naval intelligence allowances must match the recorded roll and chart row.")
    return row


def validate_nim_contact(row, canonical_key=tuple, hexes=None):
    window = intelligence_window(row)
    operation, category = row.get("operation"), row.get("category")
    if (operation not in ("group", "port", "departing", "submarine") or not isinstance(category, str)
            or category not in NIM_KINDS or (category == "submarine") != (operation == "submarine")
            or not isinstance(row.get("search_id"), str) or not row["search_id"].strip()):
        raise ValueError("Choose a recorded search and an allotted type of naval contact.")
    if operation == "departing":
        naval_segment(window)
        if not isinstance(row.get("watch_id"), str) or not row["watch_id"].strip():
            raise ValueError("Record the port watch assigned to the departure.")
    elif window[2] != NIM_PHASE:
        raise ValueError("Allocate naval intelligence during Initial Administration.")
    if operation == "submarine":
        patrol = row.get("patrol")
        if (not isinstance(patrol, list) or not 1 <= len(patrol) <= 2
                or any(not isinstance(uid, str) or not uid.strip() for uid in patrol)
                or len(set(patrol)) != len(patrol) or not isinstance(row.get("zone"), str) or not row["zone"]
                or {"group_id", "site", "watch_id"} & row.keys()):
            raise ValueError("Record one submarine patrol or one coordinated pair on station.")
        return row
    group = row.get("group_id")
    if (operation == "port" and group is not None
            or operation != "port" and (not isinstance(group, str) or not group.strip())):
        raise ValueError("Choose the eligible task group or the port to watch.")
    if operation != "group":
        return {**row, "site": list(field_site(row.get("site"), canonical_key, hexes))}
    return row


def validate_cas(row, canonical_key=tuple, hexes=None, *, bombing=False, infrastructure=False, strategic=False,
                 carpet=False, naval=False):
    repeat = naval and bool(row.get("carrier", {}).get("turnaround") or row.get("shore_sortie", {}).get("repeat"))
    cap = (row.get("defense") or {}).get("cap") if naval else None
    wingmen = row.get("wingmen", {}) if naval else {}
    naval_escorts = {uid for uid, member in wingmen.items() if member["role"] == "escort"}
    repeats = {uid for uid, member in wingmen.items()
               if member.get("carrier", {}).get("turnaround") or member.get("shore_sortie", {}).get("repeat")}
    window, changes = validate_facility_review(row, canonical_key, hexes, allow_unchanged=repeat or bool(cap or repeats))
    site = field_site(row.get("site"), canonical_key, hexes)
    side, phasing, loads = row.get("side"), row.get("phasing"), row.get("loads")
    terrain = to_fraction(row.get("terrain_multiplier", 1))
    phases = (NAVAL_ORDER_WINDOWS if naval else (SUPPORT,) if carpet else ("movement_ground_and_air",) if strategic else INFRASTRUCTURE_PHASES.get(row.get("target_kind"), ()) if infrastructure else
              (AIRBASE_ATTACK_PHASE,) if bombing else (CAS_PHASE,))
    if (window[2] not in phases or side not in SIDES
            or not bombing and (phasing not in SIDES or terrain < 0 or side != phasing and terrain != 1
                                or not isinstance(row.get("attack_id"), str) or not row["attack_id"])
            or not isinstance(loads, list) or not loads or len(loads) > len(changes)):
        raise ValueError("CAS must belong to one side of a declared attack during the CAS substep.")
    air, aa, replies, returned, fighter_ids, atac_returns = {}, {}, {}, set(), set(), set()
    cas_ids = {change["unit_id"] for change in changes[:len(loads)]}
    if repeat and cas_ids:
        repeats.add(changes[0]["unit_id"])
    defense = row.get("defense")
    formation, outcomes, escorts = None, {}, set()
    fire, batteries = None, {}
    if strategic and not isinstance(defense, dict):
        raise ValueError("Record the strategic flight's interception and Heavy AA results.")
    if defense is not None:
        if (not isinstance(defense, dict) or not isinstance(defense.get("shots"), list)
                or not isinstance(defense.get("secondary_returns"), list)):
            raise ValueError("Record the CAS defense rolls and any secondary returns.")
        paired = {}
        fire = defense.get("aa_fire")
        if fire is not None:
            batteries = validate_aa_fire(fire, cas_ids)
            expected_missions = ((row["target_kind"],) if infrastructure and row.get("target_kind") in BAI_KINDS else
                                 ("bridge", "operational") if infrastructure and row.get("target_kind") == "bridge" else
                                 ("naval_bombing", "naval_torpedo") if naval else ("carpet",) if carpet else
                                 ("strategic",) if strategic else ("operational",) if bombing else ("cas",))
            if fire["mission"] not in expected_missions or fire["side"] == side:
                raise ValueError("The AA evidence must belong to this mission and the defending side.")
        formation = defense.get("formation")
        if formation is not None:
            try:
                outcomes = replay_engagement(formation, [change["unit_id"] for change in changes[:len(loads)]])
            except (KeyError, AttributeError, TypeError) as error:
                raise ValueError("Incomplete formation evidence.") from error
            fighter_ids = set(outcomes) - cas_ids
            escorts = set(formation["plan"].get("escorts", ()))
            enemy = "allied" if side == "axis" else "axis"
            if (formation.get("territory") not in (*SIDES, None)
                    or formation.get("sides") != {uid: side if uid in cas_ids | escorts else enemy for uid in outcomes}):
                raise ValueError("Record both formations' sides and the reviewed target territory.")
            air = {uid: outcomes[uid]["return"] or ("2" if not outcomes[uid]["steps"] else "1"
                   if outcomes[uid]["steps"] < formation["profiles"][uid]["steps"] else "-") for uid in cas_ids}
        if wingmen and (formation is None or escorts != naval_escorts
                        or fighter_ids != naval_escorts.union(cap or {})):
            raise ValueError("Replay the declared naval formation's escorts and defending patrols.")
        if cap and (formation is None or set(cap) != fighter_ids - escorts
                or set(cap) != set(formation["plan"].get("destroyers", ())) | set(formation["plan"].get("superiority", ()))
                or set(formation["plan"].get("gci", ())) != {uid for uid, patrol in cap.items() if patrol["gci"]}
                or any(formation["profiles"][uid]["distance"] != 0
                       or formation["profiles"][uid]["face"]["kind"] != patrol["type"] for uid, patrol in cap.items())):
            raise ValueError("Replay the recorded CAP fighters and their reviewed carrier GCI.")
        for shot in defense["shots"]:
            kind, target, source = (shot.get(key) for key in ("kind", "target", "source"))
            roll = validate_roll(shot.get("roll"))
            if formation is None and kind == "interception" and target in cas_ids and target not in air and source not in cas_ids | fighter_ids and source:
                paired[target] = source
                fighter_ids.add(source)
                result_map = air
            elif kind == "return_fire" and paired.get(source) == target and target not in replies:
                result_map = replies
            elif (kind == "aa" and source is None and target in cas_ids and target not in aa
                  and (formation is None or outcomes[target]["delivery"] and outcomes[target]["steps"])):
                result_map = aa
            else:
                raise ValueError("Invalid CAS defense engagement order or aircraft pairing.")
            chart = antiaircraft_result if kind == "aa" else air_to_air_result
            result = chart(shot.get("strength"), roll["value"], shot.get("modifier"))["result"]
            if roll["roll_type"] != "1D10" or shot.get("result") != result:
                raise ValueError("CAS defense result must match the recorded chart roll.")
            if fire is not None and kind == "aa" and (target not in batteries or any(
                    shot[field] != batteries[target][field] for field in ("strength", "modifier"))):
                raise ValueError("An AA roll must use its calculated strength and modifier.")
            result_map[target] = result
        if fire is not None and set(aa) != {uid for uid, battery in batteries.items() if battery["strength"]}:
            raise ValueError("Roll once per aircraft engaged by calculated target AA.")
        types = defense.get("aircraft_types", {})
        causes = set()
        for allocation in defense.get("interception_returns", ()):
            target, cause = allocation.get("target"), allocation.get("cause")
            results = air if cause in cas_ids else replies
            if (formation is not None or results.get(cause) != "2R" or cause in causes or target in atac_returns
                    or target not in (cas_ids if cause in cas_ids else fighter_ids)
                    or not types.get(cause) or types.get(cause) != types.get(target)
                    or results.get(target, "-") in ("R", "R*", "2", "2R") or not allocation.get("rolls")
                    or any(validate_roll(die)["roll_type"] != "percentile" for die in allocation["rolls"])):
                raise ValueError("An additional interception return needs a 2R result and an eligible matching aircraft.")
            causes.add(cause)
            atac_returns.add(target)
        for allocation in defense["secondary_returns"]:
            target = allocation.get("target")
            if (target not in cas_ids - returned - atac_returns or air.get(target, "-") != "-" or aa.get(target, "-") != "-"
                    or formation is not None and not outcomes[target]["delivery"]):
                raise ValueError("AA can return only a surviving, previously unaffected aircraft.")
            if not allocation.get("rolls") or any(validate_roll(die)["roll_type"] != "percentile" for die in allocation["rolls"]):
                raise ValueError("Record the percentile dice for secondary CAS returns.")
            returned.add(target)
        if len(returned) > sum(result == "1R" and air.get(uid) not in ("R", "R*") and uid not in atac_returns
                               for uid, result in aa.items()):
            raise ValueError("Secondary CAS returns require matching 1R results.")
        if fire is not None:
            expected = ({uid for uid in cas_ids if outcomes[uid]["delivery"] and outcomes[uid]["steps"]} if formation is not None else
                        {change["unit_id"] for change in changes[:len(loads)]
                         if air.get(change["unit_id"]) not in ("2", "2R")
                         and (air.get(change["unit_id"]) != "1" or change["after"] is not None or change["unit_id"] in aa)})
            if set(batteries) != expected:
                raise ValueError("Calculated AA must account for every aircraft still delivering after interception.")
    if len(changes) != len(loads) + len(fighter_ids) or {c["unit_id"] for c in changes[len(loads):]} != fighter_ids:
        raise ValueError("Record the aircraft snapshots for each CAS interceptor.")
    for change, load in zip(changes, loads):
        before = change["before"]
        if (not isinstance(load, dict) or load.get("unit_id") != change["unit_id"] or not (naval or before.get("air_base"))
                or before.get("mission") or change["unit_id"] not in repeats
                and (before.get("last_air_mission") or {}).get("player_turn") == window[:2]
                or not naval and (any(type(load.get(key)) is not bool for key in ("code_t", "extended"))
                                 or type(load.get("distance")) is not int)):
            raise ValueError("CAS snapshots must match ready aircraft and expend each mission.")
        if not bombing and "dive" in load and (
                type(load["dive"]) is not bool or load["code_t"] and change["before"]["type_id"] == JU88C6_CONFIGURABLE_T):
            raise ValueError("Record the reviewed dive-bomber and Close Air Support codes.")
        if infrastructure and row.get("target_kind") in BAI_KINDS:
            bonus, dive = load.get("bai_bonus"), load.get("dive")
            if type(bonus) is not int or bonus not in (0, 2, 5) or type(dive) is not bool or load["code_t"]:
                raise ValueError("Record the BAI sortie's Type D and Code T adjustments.")
            maximum = bai_ceiling(to_fraction(load.get("printed")), load["distance"], to_fraction(load.get("range")),
                                  load["extended"], dive, bonus)
        else:
            maximum = (to_fraction(load["sent"]) if naval else cas_ceiling(to_fraction(load.get("printed")), load["distance"],
                       to_fraction(load.get("range")), load["extended"], load["code_t"]))
        if (not naval and to_fraction(load.get("ceiling")) != maximum
                or not 0 <= to_fraction(load.get("delivered")) <= maximum):
            raise ValueError("CAS bombing factors must match the recorded range ceiling.")
        if defense is not None:
            uid = change["unit_id"]
            launch, surviving = to_fraction(load.get("sent")), to_fraction(load.get("after_interception"))
            air_result = "R" if uid in atac_returns else air.get(uid, "-")
            aa_result = aa.get(uid, "-")
            if fire is not None:
                battery = batteries.get(uid, {})
                if bool(battery.get("auto_eliminated")) != (battery.get("steps") == 1 and battery.get("automatic_loss") is True
                                                            and air_result not in ("R", "R*")):
                    raise ValueError("A determined attack must apply its mandatory hit before delivery.")
                targeted, dispersal = bombing_aa_payload(surviving, air_result,
                    "2" if battery.get("auto_eliminated") else aa_result, extra_return=uid in returned,
                    determined=fire["determined"], naval=naval)
                delivery_matches = to_fraction(load["delivered"]) == targeted and (not strategic or to_fraction(load.get("dispersed")) == dispersal)
            elif strategic:
                if load.get("bomber_group") not in ("western_hb", "other_bombers") or load["code_t"]:
                    raise ValueError("Record the printed strategic accuracy group for each aircraft.")
                delivery_matches = (to_fraction(load["delivered"]), to_fraction(load.get("dispersed"))) == strategic_after_defense(
                    surviving, air_result, aa_result, extra_return=uid in returned)
            else:
                delivery_matches = to_fraction(load["delivered"]) == cas_after_defense(surviving, air_result, aa_result, extra_return=uid in returned)
            expected_payload = launch
            if night_formation(defense, resolved=True):
                accuracy = to_fraction(formation["profiles"][uid].get("night_accuracy"))
                if strategic or naval or not 0 < accuracy <= 1:
                    raise ValueError("Use the reviewed night bombing accuracy for the flight.")
                expected_payload *= accuracy
            if formation is not None and not outcomes[uid]["delivery"]:
                expected_payload = 0
            has_reduction = (formation is not None and outcomes[uid]["delivery"]
                             and outcomes[uid]["steps"] < formation["profiles"][uid]["steps"])
            if (not 0 <= surviving <= expected_payload <= launch <= maximum or not delivery_matches
                    or not has_reduction and air.get(uid, "-") in ("-", "R", "R*") and surviving != expected_payload):
                raise ValueError("CAS delivery must reflect interception and AA dispersal.")
    for change in changes:
        uid, before, after = change["unit_id"], change["before"], change["after"]
        air_result = air.get(uid, "-")
        aa_effect = aa.get(uid, "-") if air_result not in ("R", "R*") and uid not in atac_returns else "-"
        mandatory = int(air_result not in ("R", "R*") and uid not in atac_returns and batteries.get(uid, {}).get("automatic_loss", False))
        if formation is None:
            loss = mandatory + sum(int(result[0]) for result in (air_result, aa_effect, replies.get(uid, "-")) if result[0].isdigit())
            if uid in batteries and bool(after) != (batteries[uid]["steps"] > mandatory + (int(aa_effect[0]) if aa_effect[0].isdigit() else 0)):
                raise ValueError("Calculated AA losses must match the recorded surviving squadrons.")
        else:
            initial_steps = formation["profiles"][uid]["steps"]
            if uid in batteries and batteries[uid]["steps"] != outcomes[uid]["steps"]:
                raise ValueError("Use the aircraft's post-ATAC strength for AA.")
            remaining = max(0, outcomes[uid]["steps"] - mandatory - (int(aa_effect[0]) if aa_effect[0].isdigit() else 0))
            if bool(after) != bool(remaining):
                raise ValueError("Formation and AA losses must match the surviving squadrons.")
            loss = initial_steps - remaining
        strike = ("naval_unit_bombing" if naval else "strategic_bombing" if strategic else "infrastructure_bombing"
                  if infrastructure else "airbase_attack" if bombing else "cas")
        if formation is not None and uid in formation["plan"].get("jettison", ()):
            escorts.add(uid)
        mission = {"kind": "escort" if uid in escorts else strike if uid in cas_ids else "interception",
                   "player_turn": window[:2]}
        fields = {"active_face", "face_assignment", "image_path"} if loss else set()
        expected = {**before, "last_air_mission": mission}
        patrol = cap.get(uid) if cap else None
        prior = before.get("last_air_mission") or {}
        if (not (naval and uid in (cas_ids | naval_escorts) or before.get("air_base") or patrol) or before.get("mission")
                or patrol and (before.get("naval_air_home") != patrol["ship"] or before.get("air_base") or before.get("deck_transport"))
                or prior.get("player_turn") == window[:2] and not (
                    uid in repeats or patrol and prior.get("kind") in (CARRIER_AIR, "interception"))
                or after is None and not loss or after is not None and (loss >= 2 or loss and after.get("active_face") == before.get("active_face")
                    or any(after.get(key) != expected.get(key) for key in after.keys() | expected.keys() if key not in fields))):
            raise ValueError("CAS aircraft losses and mission use must match the recorded defenses.")
    if not bombing:
        roll = validate_roll(row["roll"]) if row.get("roll") else None
        scale = reviewed_ground_bombing_scale(row.get("weather_adjustment"))
        if ((roll and roll["roll_type"] != "1D10")
                or row.get("factors") != cas_factors(loads, roll["value"] if roll else None, weather_scale=scale)):
            raise ValueError("CAS factors must match the pooled strength and fractional die.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_carpet(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    friendly = row.get("friendly_losses")
    if not isinstance(friendly, list):
        raise ValueError("Record any short bombing losses.")
    air_count = len(changes) - len(friendly)
    air = validate_cas({**row, "counter_changes": changes[:air_count]}, canonical_key, hexes,
                       bombing=True, strategic=True, carpet=True)
    short = validate_combat_order(row.get("short"))
    roll = validate_roll(row["roll"]) if row.get("roll") is not None else None
    if (row.get("side") != "allied" or to_fraction(row.get("wings")) < 25 or air_count <= 0
            or to_fraction(row.get("axis_cev")) < to_fraction("1/2")
            or short["operation"] != "short_roll" or short["window"] != window or short["mission"] != row.get("combat_mission")
            or roll and roll["roll_type"] != "1D10"
            or row.get("factors") != carpet_factors(air["loads"], roll["value"] if roll else None, weather=row.get("weather"))
            or row["counter_changes"][air_count:] != friendly):
        raise ValueError("Carpet bombing results must match the staged mission and recorded dice.")
    for change in friendly:
        if not short["loss"] or to_fraction(change.get("cf")) <= 0:
            raise ValueError("Friendly casualties require a recorded short bombing roll and positive combat factors lost.")
    return {**air, "roll": roll, "friendly_losses": changes[air_count:], "counter_changes": changes}


def validate_infrastructure_strike(row, canonical_key=tuple, hexes=None):
    kind = row["target_kind"]
    flight, river, water_multiplier, hull_changes = row, row.get("river_strike"), 1, []
    facility = row.get("facility_strike")
    ship_checks, repair_changes = None, []
    if kind == "naval_facility" and isinstance(facility, dict) and "ship_checks" in facility:
        ship_checks = facility["ship_checks"]
        if not isinstance(ship_checks, dict):
            raise ValueError("Record the listed ships undergoing repair at the targeted facility.")
        if ship_checks:
            size = len(ship_checks)
            flight = {**row, "counter_changes": row["counter_changes"][:-size]}
            repair_changes = validate_facility_snapshots(row["counter_changes"][-size:], canonical_key, hexes,
                                                         allow_unchanged=True)
    if kind == "river_craft":
        if (not isinstance(river, dict) or river.get("side") not in SIDES or river["side"] == row.get("side")
                or not isinstance(river.get("unit_id"), str) or not river["unit_id"]
                or not isinstance(river.get("water"), str) or river["water"] not in RIVER_BOMBING_WATERS):
            raise ValueError("Record the target river craft, opposing side, and reviewed water type.")
        water_multiplier = RIVER_BOMBING_WATERS[river["water"]]
        effect = river.get("effect")
        if "rqm_capacity" in river:
            if effect is not None:
                raise ValueError("A River Quartermaster strike records its hull capacity.")
            if row.get("hits", 0):
                flight = {**row, "counter_changes": row["counter_changes"][:-1]}
                hull_changes = validate_facility_snapshots(row["counter_changes"][-1:], canonical_key, hexes)
        if effect is not None:
            if not isinstance(effect, dict) or not isinstance(effect.get("cargo_losses"), list):
                raise ValueError("Record the verified hull and cargo effects from river craft bombing.")
            size = 1 + len(effect["cargo_losses"])
            flight = {**row, "counter_changes": row["counter_changes"][:-size]}
            hull_changes = validate_facility_snapshots(row["counter_changes"][-size:], canonical_key, hexes)
    elif "river_strike" in row:
        raise ValueError("Record river damage only for river craft bombing.")
    checked = validate_cas(flight, canonical_key, hexes, bombing=True, infrastructure=True)
    if ((kind == "bridge") != ("bridge_strike" in row)
            or any(type(load.get("dive")) is not bool or load["code_t"]
                   or "target_code_t" in load and (kind != "bridge" or load["target_code_t"] is not True or load["dive"])
                   for load in row["loads"])):
        raise ValueError("Only operational bombing factors contribute to an infrastructure strike.")
    sea = kind == "sea_bai"
    scale = (reviewed_sea_bombing_scale(row.get("weather_adjustment")) if sea
             else reviewed_ground_bombing_scale(row.get("weather_adjustment")))
    if kind in BAI_KINDS:
        before = {change["unit_id"]: change["before"] or {} for change in checked["counter_changes"]}
        for load in row["loads"]:
            if "bai_ground_configuration" not in load:
                continue
            configured = load["bai_ground_configuration"]
            if (type(configured) is not bool or before.get(load["unit_id"], {}).get("type_id") != JU88C6_CONFIGURABLE_T
                    or bool(load["bai_bonus"]) != configured):
                raise ValueError("The Ju 88 C-6 BAI bonus must match its declared ground-attack configuration.")
        points, level = bai_delivery(row["loads"], weather_scale=scale)
        area = row.get("bai_area")
        if not isinstance(area, list) or not area or (not sea and len(area) > 7):
            raise ValueError("Record the centre and mapped neighbors of the interdiction zone.")
        keys = [field_site(key, canonical_key, hexes if sea else None) for key in area]
        if (len(set(keys)) != len(keys) or keys[0] != tuple(checked["site"]) or row.get("bai_level") != level
                or row.get("hits") != level or to_fraction(row.get("points")) != points
                or any(row.get(field) is not None for field in ("roll", "before_hits", "after_hits", "port_type"))):
            raise ValueError("The saved BAI level must match the delivered factors and projected zone.")
        if sea:
            zone, link = row.get("sea_zone"), row.get("ferry_link")
            fire = (row.get("defense") or {}).get("aa_fire")
            if (not isinstance(zone, str) or not zone or zone != zone.strip().upper()
                    or not isinstance(link, list) or len(link) != 2
                    or (a := field_site(link[0], canonical_key)) == (b := field_site(link[1], canonical_key))
                    or a not in keys or b not in keys or fire and fire["divisor"] < len(keys)):
                raise ValueError("Record a reviewed sea zone, its ferry link and a valid AA divisor.")
            for load in row["loads"]:
                codes = load.get("naval_codes")
                if (not isinstance(codes, str) or not codes or set(codes) - set("AMOSV")
                        or bai_ceiling(to_fraction(load["printed"]), load["distance"], to_fraction(load["range"]),
                                       load["extended"], load["dive"], 0) <= 0):
                    raise ValueError("Sea-zone interdiction needs naval-coded aircraft with operational factors in range.")
            checked["ferry_link"] = [list(a), list(b)]
        return {**checked, "bai_area": [list(key) for key in keys]}
    points = strike_factors(row["loads"], weather_scale=scale) * water_multiplier
    roll = validate_roll(row["roll"]) if row.get("roll") else None
    hits = infrastructure_hits(kind, points, roll["value"] if roll else None)
    before, after, port = (row.get(key) for key in ("before_hits", "after_hits", "port_type"))
    if to_fraction(row.get("points")) != points or row.get("hits") != hits or roll and roll["roll_type"] != "percentile":
        raise ValueError("Bombing hits must match the delivered factors and recorded percentile.")
    if kind == "port":
        if (port not in PORT_BASING_CAPACITY or type(before) is not int or type(after) is not int or before < 0
                or not before <= after == port_hit_total(PORT_BASING_CAPACITY[port], before, hits)):
            raise ValueError("Port damage must match its reviewed capacity and previous condition.")
    elif any(value is not None for value in (before, after, port)):
        raise ValueError("A rail strike records a rail break and no port damage.")
    if kind == "yard":
        city, network, applied, rail_break = (row.get(key) for key in ("yard_city", "yard_network", "yard_hits", "yard_break"))
        if (city not in YARD_CITY_LIMITS or not valid_network(network) or type(applied) is not int or type(rail_break) is not bool
                or not 0 <= applied <= min(hits, YARD_CITY_LIMITS[city]) or row.get("functioning_yard") is not True):
            raise ValueError("Review the functioning yard, its network and city limit before applying hits.")
    if kind == "bridge":
        bridge = row["bridge_strike"]
        if not isinstance(bridge, dict):
            raise ValueError("Record the targeted bridge and its former condition.")
        site = field_site(bridge.get("site"), canonical_key, hexes)
        end = field_site(bridge.get("end"), canonical_key, hexes)
        lines = bridge.get("rail_lines")
        damage = bridge_bombing_damage(bridge.get("bridge_class"), bridge.get("prior_hits"),
                                       bridge.get("prior_connected"), hits)
        if (site != tuple(checked["site"]) or site == end or not isinstance(lines, list)
                or any(not isinstance(line, str) or line not in RAIL_TYPES for line in lines)
                or any(type(bridge.get(key)) is not type(value) or bridge[key] != value for key, value in damage.items())):
            raise ValueError("The bombing result must apply the recorded hits to one reviewed bridge.")
        fire = (row.get("defense") or {}).get("aa_fire") or {}
        if fire.get("mission") == "bridge" and (fire["divisor"] != 1 or fire.get("banks") != [list(site), list(end)]):
            raise ValueError("Calculate bridge AA from the two recorded banks without averaging the strength.")
        checked["bridge_strike"] = {**bridge, "site": list(site), "end": list(end)}
    if kind == "river_craft":
        if "rqm_capacity" in river:
            capacity = to_fraction(river["rqm_capacity"])
            if capacity <= 0 or hits and len(hull_changes) != 1:
                raise ValueError("Review the targeted River Quartermaster's capacity and damage.")
            if hull_changes:
                change = hull_changes[0]
                before = change["before"]
                if (change["unit_id"] != river["unit_id"] or tuple(before["hex_key"] or ()) != tuple(checked["site"])
                        or any(air["unit_id"] == change["unit_id"] for air in checked["counter_changes"])
                        or river_qm_damage(before, capacity, hits) != change["after"]):
                    raise ValueError("River Quartermaster damage must match the targeted counter and air hits.")
                checked["counter_changes"].append(change)
        elif bool(hits) != (effect is not None):
            raise ValueError("Bombing damage must match the calculated hits.")
        elif hull_changes:
            by_id = {change["unit_id"]: change for change in hull_changes}
            uid = river["unit_id"]
            affected = validate_river_hull_effect(uid, effect, by_id, from_air=True)
            if (effect["hits"] != hits or affected != set(by_id)
                    or field_site(by_id[uid]["before"]["hex_key"], canonical_key, hexes) != tuple(checked["site"])
                    or affected & {change["unit_id"] for change in checked["counter_changes"]}):
                raise ValueError("Apply the bombing hits to the selected river craft and its cargo.")
            checked["counter_changes"].extend(hull_changes)
    if kind == "coastal_battery":
        battery = row.get("battery_strike")
        if (not isinstance(battery, dict) or battery.get("side") not in SIDES or battery["side"] == row["side"]
                or not isinstance(battery.get("unit_id"), str) or not battery["unit_id"]
                or battery["unit_id"] in {change["unit_id"] for change in checked["counter_changes"]}):
            raise ValueError("Apply operational air suppression to a specific opposing coastal battery.")
    elif "battery_strike" in row:
        raise ValueError("Only coastal battery bombing can record these suppression hits.")
    if kind == "naval_facility":
        strike = facility
        if (not isinstance(strike, dict) or strike.get("facility") not in NAVAL_ENGINEERING_FACILITIES
                or type(strike.get("clear")) is not bool or type(strike.get("applied_hits")) is not int
                or strike["applied_hits"] != facility_bombing_hits(strike.get("capacity"), strike.get("prior_hits"), hits)
                or strike["applied_hits"] >= 2 and not strike["clear"]):
            raise ValueError("Review the targeted facility's capacity, bombing hits and shipping presence.")
        if ship_checks is not None:
            if (strike["applied_hits"] < 2 or set(ship_checks) != {change["unit_id"] for change in repair_changes}
                    or ship_checks.keys() & {change["unit_id"] for change in checked["counter_changes"]}):
                raise ValueError("The dockyard repair checks must match the ships exposed to the facility hits.")
            for change in repair_changes:
                check = ship_checks[change["unit_id"]]
                before = change["before"]
                if (not isinstance(check, dict) or not isinstance(check.get("booking"), str) or not check["booking"]
                        or tuple(before.get("hex_key") or ()) != tuple(checked["site"])
                        or repair_ship_bombing_result(before, check.get("code"), check.get("protection"),
                                                      check.get("rolls"), strike["applied_hits"] // 2) != change["after"]):
                    raise ValueError("The repair ship's damage and completion time must match its recorded dice.")
            groups_after = repair_ship_group_losses(strike.get("before_groups", {}), repair_changes, tuple(checked["site"]))
            if groups_after != strike.get("after_groups", {}):
                raise ValueError("Update the docked task group using the ships destroyed in repair.")
            checked["counter_changes"].extend(repair_changes)
    elif "facility_strike" in row:
        raise ValueError("Record this facility damage only for a naval facility strike.")
    return checked


def validate_yard_repair(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    if (window[2] != "movement_ground_and_air" or row.get("side") not in SIDES
            or row.get("repair_yard") is not True or len(changes) != 1):
        raise ValueError("Record one hit repaired in a friendly yard during Ground Movement.")
    before, after = changes[0]["before"], changes[0]["after"]
    allowance = to_fraction(row.get("allowance"))
    weather = row.get("weather")
    if weather not in (None, "G", "P", "S"):
        raise ValueError("Review the marshalling yard's weather.")
    cost = (yard_repair_cost(row.get("engineer"), row.get("rail_only"), allowance) * (2 if weather == "S" else 1)
            + engineering_bai_cost(row.get("bai_level", 0)))
    prior = before.get("ground_movement", {})
    spent = to_fraction(prior["spent"]) if prior.get("window") == window else 0
    expected = {**before, "ground_movement": {"window": window, "mode": "Tactical", "spent": str(spent + cost)}}
    if (tuple(before.get("hex_key") or ()) != site or row.get("mp") != str(cost) or spent + cost > allowance
            or prior.get("window") == window and prior.get("mode") != "Tactical" or after != expected):
        raise ValueError("The engineer must be at the yard and pay the recorded Tactical MP cost.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_port_repair(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    rate = port_repair_rate(row.get("engineer"), row.get("size"), row.get("weather")) + engineering_bai_cost(row.get("bai_level", 0))
    mp = to_fraction(row.get("mp"))
    if (window[2] != AIRBORNE_WINDOW or row.get("side") not in SIDES or len(changes) != 1
            or not 1 <= mp <= rate or to_fraction(row.get("rate")) != rate):
        raise ValueError("Record valid engineer work on a port during Ground Movement.")
    before, after = changes[0]["before"], changes[0]["after"]
    prior = before.get("ground_movement", {})
    spent = to_fraction(prior["spent"]) if prior.get("window") == window else 0
    expected = {**before, "ground_movement": {"window": window, "mode": "Tactical", "spent": str(spent + mp)}}
    if (tuple(before.get("hex_key") or ()) != site or spent + mp > to_fraction(row.get("allowance"))
            or prior.get("window") == window and prior.get("mode") != "Tactical" or after != expected):
        raise ValueError("The engineer must spend the recorded Tactical MPs at the port.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_airborne_surprise(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    roll = validate_roll(row.get("roll"))
    if (window[2] != "combat_resolution" or changes or row.get("side") not in SIDES
            or row.get("basis", "airborne") not in ("airborne", "amphibious", "reviewed_amphibious")
            or any(not isinstance(row.get(key), str) or not row[key] for key in ("attack_id", "unit_id"))
            or roll["roll_type"] != "1D10"
            or row.get("combat_drm") != surprise_combat_drm(roll["value"], row.get("modifier"))):
        raise ValueError("Record one valid tactical surprise roll for the airborne attack.")
    if "landing_conditions" in row:
        from rules.weather import require_amphibious_landing_conditions

        if row.get("basis") != "reviewed_amphibious":
            raise ValueError("Record reviewed sea conditions only for a reviewed amphibious landing.")
        require_amphibious_landing_conditions(row["landing_conditions"])
    return {**row, "site": list(site), "roll": roll}


def validate_ground_surprise(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    roll = validate_roll(row.get("roll"))
    force = row.get("commando_sp")
    if (window[2] != "combat_resolution" or changes or row.get("side") not in ("axis", "allied")
            or not isinstance(row.get("attack_id"), str) or not row["attack_id"]
            or roll["roll_type"] != "1D10" or type(row.get("alone")) is not bool
            or not isinstance(force, dict) or any(not isinstance(uid, str) or not uid for uid in force)):
        raise ValueError("Record one valid tactical surprise roll for the declared ground attack.")
    points = [to_fraction(sp) for sp in force.values()]
    if any(sp <= 0 for sp in points) or (not force and row["alone"]):
        raise ValueError("Record positive SP for participating commandos.")
    omsbon = row.get("omsbon", [])
    if (not isinstance(omsbon, list) or any(not isinstance(uid, str) or uid not in force for uid in omsbon)
            or omsbon != sorted(set(omsbon)) or (omsbon and row["side"] != "allied")):
        raise ValueError("The OMSBON surprise bonus requires a participating Soviet special forces counter.")
    modifier = commando_modifier(sum(points), alone=row["alone"]) if force else 0
    modifier += int(bool(omsbon))
    if (row.get("modifier") != modifier or type(row.get("modifier")) is not int
            or row.get("combat_drm") != ground_surprise_drm(roll["value"], modifier, commando=bool(force))):
        raise ValueError("The Success Table and combat modifiers must match the recorded surprise attempt.")
    return {**row, "site": list(site), "roll": roll}


def validate_airborne(row, canonical_key=tuple, hexes=None, *, planning=False):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    if row.get("side") not in SIDES:
        raise ValueError("Record the side operating the parachute assault.")
    if planning:
        operation = row.get("operation", "plan")
        plan_id, uid = row.get("plan_id"), row.get("unit_id")
        if (operation not in ("plan", "cancel") or operation == "plan" and window[2] not in AIRBORNE_PLANNING or changes
                or not isinstance(plan_id or uid, str) or not (plan_id or uid)
                or plan_id is not None and (not isinstance(plan_id, str) or not plan_id.strip())
                or uid is not None and (not isinstance(uid, str) or not uid.strip())):
            raise ValueError("Record a planned unit and target in the preceding Initial Phase.")
        if operation == "cancel":
            return {**row, "site": list(site), "counter_changes": []}
        arrival, components, formation = row.get("arrival"), row.get("components"), row.get("formation")
        if arrival is not None and (not isinstance(arrival, dict)
                or arrival.get("face") not in ("front", "back")
                or any(not isinstance(arrival.get(key), str) or not arrival[key].strip() for key in ("type_id", "reference"))):
            raise ValueError("A scheduled drop needs an identified OB reinforcement and its reviewed face.")
        if components is not None:
            if (not isinstance(components, list) or len(components) < 2 or not plan_id or uid is not None
                    or bool(formation) == bool(arrival) or formation and not isinstance(formation, str)):
                raise ValueError("Specify every breakdown component of the scheduled or on-map division.")
            checked, types, ids = [], set(), set()
            for part in components:
                key = part.get("type_id") if isinstance(part, dict) else None
                instance = part.get("unit_id") if key else None
                if (not isinstance(key, str) or not key or key in types
                        or instance is not None and (not isinstance(instance, str) or not instance or instance in ids)
                        or arrival and instance is not None):
                    raise ValueError("Planned division components must have distinct reviewed identities.")
                types.add(key)
                ids.add(instance)
                checked.append({**part, "site": list(field_site(part.get("site"), canonical_key, hexes))})
            if (checked[0]["site"] != list(site) or len({tuple(item["site"]) for item in checked}) > 3
                    or len({part.get("unit_id") is not None for part in checked}) != 1):
                raise ValueError("A division's drop zones must be within one cluster of adjacent hexes.")
            row = {**row, "components": checked}
        elif formation is not None or bool(uid) == bool(arrival) or arrival and not plan_id:
            raise ValueError("Identify exactly one existing unit or scheduled reinforcement.")
        return {**row, "site": list(site), "counter_changes": changes}
    plan_id, batch = row.get("plan_id"), row.get("batch")
    if plan_id is not None and (not isinstance(plan_id, str) or not plan_id.strip() or row.get("planned") is not True):
        raise ValueError("A recorded planned landing needs its plan identifier.")
    if batch is not None and (not isinstance(batch, dict) or not plan_id or batch.get("plan_id") != plan_id
                              or type(batch.get("size")) is not int or type(batch.get("index")) is not int
                              or batch["size"] < 2 or not 0 <= batch["index"] < batch["size"]):
        raise ValueError("Record the flight's position in the coordinated drop.")
    crash = row.get("crash_capture")
    if crash is not None and (not isinstance(crash, str) or not crash or row.get("planned")
                              or row.get("occupied") or row.get("glider") or len(changes) != 2):
        raise ValueError("Crash landings require a single transport and a recorded airbase capture.")
    if (window[2] not in (CRASH_WINDOWS if crash else (AIRBORNE_WINDOW,)) or len(changes) < 2
            or type(row.get("planned")) is not bool):
        raise ValueError("Parachute assaults need ground cargo and ready aircraft in Ground Movement.")
    ratings = row.get("ratings")
    if not isinstance(ratings, list) or len(ratings) != len(changes) - 1:
        raise ValueError("Record lift ratings for every transport.")
    glider = row.get("glider")
    lost = row.get("tug_lost", False)
    due = row.get("glider_recovery_turn")
    if glider is not None:
        if (not isinstance(glider, dict) or len(changes) != 3 or glider.get("tug_code") not in ("T", "HB")
                or [glider.get("tug_id"), glider.get("unit_id")] != [item["unit_id"] for item in changes[1:]]
                or type(lost) is not bool or type(row.get("reviewed_modifier")) is not int
                or row.get("modifier") != row["reviewed_modifier"] + 2
                or (due is not None if lost else type(due) is not int or due <= window[0])):
            raise ValueError("The recorded glider flight must match its tug, lift and recovery evidence.")
        capacity = glider_capacity(row.get("distance"), glider)
    else:
        if lost:
            raise ValueError("A tug loss requires a glider sortie.")
        capacity = parachute_capacity(row.get("distance"), ratings)
    die = None if lost or crash else validate_roll(row.get("roll"))
    occupied = row.get("occupied", False)
    result = "normal" if crash else "eliminated" if lost else disruption_result(die["value"], row.get("modifier"), occupied=occupied)
    if (type(occupied) is not bool or (row.get("roll") is not None if lost or crash else die["roll_type"] != "1D10")
            or row.get("result") != result
            or not 0 < to_fraction(row.get("load")) <= capacity == to_fraction(row.get("capacity"))):
        raise ValueError("Cargo capacity and disruption must match the recorded flight.")
    cargo, after = changes[0]["before"], changes[0]["after"]
    if cargo.get("hex_key") is None or tuple(cargo["hex_key"]) == site:
        raise ValueError("The airdrop needs a separate departure hex.")
    if cargo.get("airborne_landing", {}).get("player_turn") == window[:2]:
        raise ValueError("An airborne counter cannot fly another drop after landing this Player Turn.")
    landing = {"player_turn": window[:2], "result": result, "planned": row["planned"]}
    if crash:
        landing["method"] = "crash"
    if occupied:
        landing["assault_hex"] = list(site)
    if result == "eliminated":
        if after is not None:
            raise ValueError("An eliminated airdrop cannot place its cargo.")
    elif (after is None or tuple(after.get("hex_key") or ()) != site or after.get("airborne_landing") != landing
            or any(cargo.get(key) != after.get(key) for key in cargo.keys() | after.keys()
                   if key not in ("hex_key", "airborne_landing", "stack_order"))):
        raise ValueError("A surviving cargo counter must land with its recorded disruption result.")
    mission = {"kind": "airborne_drop", "player_turn": window[:2]}
    supply = row.get("tug_supply")
    if supply is not None:
        if (not glider or not isinstance(supply, dict) or not isinstance(supply.get("nation"), str)
                or not supply["nation"].strip() or type(supply.get("amount")) is not int or supply["amount"] < 1
                or type(supply.get("delivered")) is not int or not isinstance(supply.get("rolls"), list)
                or field_site(supply.get("origin"), canonical_key, hexes) != tuple(cargo["hex_key"])):
            raise ValueError("Record the tug's GSP stock, loading hex, and drop rolls.")
        available = glider_tug_gsp_capacity(row["distance"], glider, freezing=supply.get("freezing"))
        rolls = [validate_roll(roll) for roll in supply["rolls"]]
        groups = [] if lost else drop_groups(supply["amount"])
        delivered = sum(group for group, roll in zip(groups, rolls) if roll["value"] + row["reviewed_modifier"] >= 2)
        if (available != supply.get("capacity") or supply["amount"] > available or len(rolls) != len(groups)
                or any(roll["roll_type"] != "1D10" for roll in rolls) or delivered != supply["delivered"]):
            raise ValueError("The tug's GSP delivery must match capacity, aircraft losses and disruption rolls.")
    for change, rating in zip(changes[1:], ratings):
        old = change["before"]
        expected = None if lost or crash else {**old, "last_air_mission": mission}
        if glider and not lost and change["unit_id"] == glider["unit_id"]:
            expected["glider_recovery_turn"] = due
        if (rating.get("unit_id") != change["unit_id"] or not old.get("air_base") or old["hex_key"] != cargo["hex_key"]
                or old.get("mission") or (old.get("last_air_mission") or {}).get("player_turn") == window[:2]
                or change["after"] != expected):
            raise ValueError("Each surviving ready transport returns to its departure base after the flight.")
    owners = row.get("ownership_changes", [])
    if owners:
        owners = validate_ownership_changes(owners, canonical_key, hexes)
        if (not row["planned"] or occupied or result != "normal" or len(owners) != 1
                or tuple(owners[0]["key"]) != site or owners[0]["after"] != row["side"]):
            raise ValueError("Only a successful hostile landing may claim its target.")
    return {**row, "site": list(site), "counter_changes": changes, "ownership_changes": owners,
            **({"tug_supply": {**supply, "origin": list(cargo["hex_key"])}} if supply else {})}


def validate_airborne_plan_registration(entries, row):
    turn, side = row["window"][0], row["side"]
    identity = row.get("plan_id") or row["unit_id"]
    pending = active_plans(entries, side, turn) | active_plans(entries, side, turn + 1)
    if row.get("operation") == "cancel":
        original = pending.get(identity, (None, {}))[1]
        if not original and "plan_id" not in row:
            # The earlier format allowed an expired plan to be cancelled
            # manually. Preserve those already-recorded cancellations.
            for entry in reversed(entries):
                kind, data = entry["kind"], entry.get("payload")
                if kind == "airborne_plan" and data.get("unit_id") == identity:
                    if data["side"] == side and data.get("operation") != "cancel":
                        original = data
                    break
                if (kind == "airborne_drop" and data["planned"]
                        and data["counter_changes"][0]["unit_id"] == identity):
                    break
        if not original or original["site"] != row["site"]:
            raise ValueError("The cancellation must match an unused airborne plan.")
        return
    # Old saves could replace an earlier ordinary plan. New identifiers use an
    # explicit cancellation and enforce the single-plan limit.
    if not row.get("plan_id"):
        return
    group = formation_identity(row)
    members = {part.get("unit_id") for part in row.get("components", ())} - {None}
    if row.get("unit_id"):
        members.add(row["unit_id"])
    if row.get("formation") and active_breakdown(entries, row["formation"]) != {
        item["type_id"]: item["unit_id"] for item in row["components"] if item.get("unit_id")
    }:
        raise ValueError("The plan must use the exact components in the active breakdown box.")
    alternatives = 0
    for key, (_, previous) in pending.items():
        if key == identity:
            raise ValueError("Each airborne plan requires a unique identifier.")
        if group and formation_identity(previous) == group:
            if (previous.get("arrival") != row.get("arrival")
                    or {part["type_id"]: part.get("unit_id") for part in previous["components"]} !=
                    {part["type_id"]: part.get("unit_id") for part in row["components"]}):
                raise ValueError("Alternatives must use the same reviewed division and components.")
            alternatives += 1
            continue
        prior_members = {part.get("unit_id") for part in previous.get("components", ())} - {None}
        if previous.get("unit_id"):
            prior_members.add(previous["unit_id"])
        if (members & prior_members or row.get("arrival") and previous.get("arrival")
                and row["arrival"]["reference"].casefold() == previous["arrival"]["reference"].casefold()):
            raise ValueError("Cancel the existing plan before assigning these same counters separately.")
    if alternatives >= 3:
        raise ValueError("A division may have at most three simultaneous alternatives.")


def validate_airborne_assault_result(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    held = row.get("defenders_held")
    if window[2] != "combat_resolution" or row.get("side") not in SIDES or type(held) is not bool or not changes:
        raise ValueError("Resolve the assault during the combat phase after resolving the defenders' outcome.")
    for change in changes:
        before, after = change["before"], change["after"]
        expected = dict(before)
        expected["airborne_landing"] = {key: value for key, value in before.get("airborne_landing", {}).items()
                                        if key != "assault_hex"}
        if occupied_airborne_site(before, window) != site or after != (None if held else expected):
            raise ValueError("Held territory eliminates the assault force. A cleared drop keeps surviving units.")
    owners = row.get("ownership_changes", [])
    if owners:
        owners = validate_ownership_changes(owners, canonical_key, hexes)
        if held or len(owners) != 1 or tuple(owners[0]["key"]) != site or owners[0]["after"] != row["side"]:
            raise ValueError("Only a cleared assault hex can change ownership.")
    return {**row, "site": list(site), "counter_changes": changes, "ownership_changes": owners}


def validate_river_qm_interdiction(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    source = field_site(row.get("target_site"), canonical_key, hexes)
    destination = field_site(row.get("destination"), canonical_key, hexes)
    exposed = field_site(row.get("exposed"), canonical_key, hexes)
    before, after = row.get("before_group"), row.get("after_group")
    weather, sea = row.get("weather"), row.get("sea")
    combat_range, _ = transit_weather_effects(weather, sea)
    if (window[2] not in TASK_GROUP_WINDOWS or row.get("side") not in SIDES or source == destination
            or not isinstance(before, dict) or before.get("port") or before.get("fuel", 0) < 1
            or type(row.get("winter_line")) is not bool
            or row.get("zone") != before.get("zone", "").upper() or row.get("range") != combat_range
            or any(not isinstance(row.get(key), str) or not row[key] for key in ("group_id", "target"))
            or any(type(row.get(key)) is not int for key in ("spotting_drm", "gunnery_drm", "critical_drm", "search"))):
        raise ValueError("Record an eligible surface group and its convoy interception conditions.")
    water, route = row.get("water_link"), row.get("river_path")
    if (not isinstance(water, list) or not 1 <= len(water) <= 7 or not isinstance(route, list) or len(route) > 120
            or any(not isinstance(edge, list) or len(edge) != 2 for edge in route)):
        raise ValueError("Record the River Quartermaster's reviewed river and open-sea legs.")
    water = [field_site(site, canonical_key, hexes) for site in water]
    route = [[list(field_site(site, canonical_key, hexes)) for site in edge] for edge in route]
    if exposed not in water or len(set(water)) != len(water):
        raise ValueError("The spotted hex must be on the distinct sea leg of the route.")
    ship_codes = row.get("ship_codes")
    chart = spotting_chart_modifiers(row.get("year"), sea, ship_codes, row.get("radar"))
    floats = row.get("floatplanes")
    if (row.get("chart") != chart or set(ship_codes) != set(before["members"]) or not isinstance(floats, list)
            or any(not isinstance(uid, str) or uid not in ship_codes for uid in floats) or len(set(floats)) != len(floats)):
        raise ValueError("Spotting DRMs must match the searching force's recorded assignments.")
    prior = row.get("prior_contact")
    if prior is not None:
        if (not isinstance(prior, str) or not prior or row.get("spotting_roll") is not None
                or row.get("spotted") is not True or row.get("result") not in ("F*", "S")
                or type(row.get("adjusted")) is not int):
            raise ValueError("Reuse a recorded convoy contact without rerolling.")
        contact = {"spotted": True}
    else:
        spotting = validate_roll(row.get("spotting_roll"))
        modifier = (row["spotting_drm"] + row["search"] + floatplane_drm(floats) + sum(chart.values())
                    + 2 * (row["winter_line"] and weather == "G"))
        contact = surface_spotting(before["kind"], spotting["value"], modifier)
        if spotting["roll_type"] != "1D10" or any(row.get(key) != value for key, value in contact.items()):
            raise ValueError("The recorded convoy spotting must match its roll.")
    assignments = river_qm_fire_assignments(row)
    columns, interference = river_qm_fire_plan(assignments, row["target"], ship_codes, sea, combat_range)
    if row.get("interference_drm", 0) != interference:
        raise ValueError("Record the fire-control interference of the ships in the salvo.")
    lead_code = assignments[0]["ship"]["code"]
    shots = row.get("shots")
    if (not isinstance(shots, list)
            or len(shots) != (len(columns) if contact["spotted"] else 0)):
        raise ValueError("Fire only on a spotted River Quartermaster and resolve the available gunnery columns.")
    lost = 0
    for column, shot in zip(columns, shots):
        if not isinstance(shot, dict):
            raise ValueError("Record each gunnery result and its associated dice.")
        die = validate_roll(shot.get("roll"))
        result, hits = gunnery_result(column, 1, die["value"], row["gunnery_drm"] + interference)
        critical = shot.get("critical")
        if bool(critical) != gunnery_critical_required(result, hits, 1, lead_code, "RQM"):
            raise ValueError("Resolve each required naval critical.")
        if critical:
            critical = validate_roll(critical)
            if critical["roll_type"] != "1D10":
                raise ValueError("Naval criticals use a D10.")
            hits += critical_hits(critical["value"], row["critical_drm"], 1)
        if die["roll_type"] != "1D10" or (shot.get("column"), shot.get("result"), shot.get("hits")) != (column, result, hits):
            raise ValueError("The gunnery result must match its roll against protection one.")
        lost += 2 * hits
    capacity = to_fraction(row.get("capacity"))
    if (capacity <= 0 or row.get("damage_sp") != lost
            or len(changes) != (len(assignments) + int(lost > 0) if contact["spotted"] else 0)
            or after != (fall_of_shot_fuel(before, before, 1, ()) if contact["spotted"] else before)):
        raise ValueError("Record one combat fuel cost and two River Quartermaster SP lost per hit.")
    for gunner, assignment in zip(changes, assignments):
        uid, ship = assignment["profile"]["source"], assignment["ship"]
        gunner_before = gunner["before"]
        if (gunner["unit_id"] != uid or not gunner_before or gunner_before.get("naval_task_group") != row["group_id"]
                or gunner_before.get("naval_ammo_spent", 0) != ship["ammo"]
                or gunner["after"] != {**gunner_before, "naval_ammo_spent": ship["ammo"] + 1}):
            raise ValueError("Record one round's ammunition on the firing warship.")
    if lost:
        struck = changes[-1]
        unit = struck["before"]
        if (struck["unit_id"] != row["target"] or not unit or unit.get("hex_key") not in (source, list(source))
                or struck["after"] != river_qm_damage(unit, capacity, lost)):
            raise ValueError("River Quartermaster damage must match the recorded hull rating and gunnery hits.")
    return {**row, "target_site": list(source), "destination": list(destination), "exposed": list(exposed),
            "water_link": [list(site) for site in water], "river_path": route, "counter_changes": changes}


def validate_naval_gunfire(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key)
    before, after = row.get("before_group"), row.get("after_group")
    bombardments = [target for target in BOMBARDMENT_TARGETS if f"{target}_bombardment" in row]
    split = "bombardments" in row
    sea = row.get("gunnery_sea")
    if sea not in SEA_EFFECTS_DRM:
        raise ValueError("Record the sea condition used for naval gunfire.")
    strength = support_strength(row.get("gunnery"), row.get("spotted_gunnery"), sea)
    if (row.get("side") not in SIDES or not isinstance(row.get("group_id"), str)
            or not isinstance(before, dict)
            or not changes or len(bombardments) > 1 or split and bombardments
            or set(bombardments) & {"naval_facility", "airbase", "ship_in_port"}
            or to_fraction(row.get("strength")) != strength):
        raise ValueError("Gunfire strength and costs must match the task group's recorded firing position.")
    position = support_position(before, window, bombardment=split or bool(bombardments))
    if bombardments:
        field_site(row["site"], canonical_key, hexes)
        target, = bombardments
        hits = row[f"{target}_bombardment"]
        if type(hits) is not int or hits != bombardment_hits(target, strength):
            raise ValueError("Bombardment requires ten points for a rail break or four points per installation hit.")
    if ("coastal_battery" in bombardments) != ("battery_id" in row and isinstance(row["battery_id"], str)
                                             and bool(row["battery_id"])):
        raise ValueError("Only coastal battery bombardment identifies a battery target.")
    combined = {item["unit_id"]: item for item in changes if item["unit_id"] in before["members"]}
    if not combined:
        raise ValueError("Record the ships firing this mission.")
    for item in combined.values():
        unit = item["before"]
        if (unit.get("naval_task_group") != row["group_id"] or unit.get("naval_ammo_spent") or unit.get("naval_ngs_spent")
                or tuple(unit["hex_key"]) != tuple(before["site"])):
            raise ValueError("Gunfire requires fully munitioned ships in the supporting task group.")
        combined[item["unit_id"]] = {**item, "after": {**unit, "naval_ammo_spent": 1, "naval_ngs_spent": True}}
    if split:
        _, spotted = support_factors(row["gunnery"], row["spotted_gunnery"], sea)
        orders = allocate_bombardment(row["bombardments"], strength, replay=True, spotted_gunnery=spotted,
                                      site_key=lambda key: field_site(key, canonical_key, hexes))
        if tuple(orders[0]["site"]) != site:
            raise ValueError("The primary bombardment hex must match the first allocated target.")
        for attack in orders:
            if attack["target"] != "airbase":
                continue
            base = attack.get("before_base")
            if (not isinstance(base, dict) or base.get("side") not in SIDES or base["side"] == row["side"]
                    or base.get("removed") or base.get("water_only") or not valid_setup_location(base.get("base"))
                    or field_site(base["base"].get("hex_key"), canonical_key, hexes) != tuple(attack["site"])):
                raise ValueError("Shelling an airbase requires a registered opposing airbase at the target hex.")
            operational_air_capacity(base.get("capacity"), base.get("hits"))
            hits_before, hits = attack.get("hits_before"), attack.get("airbase_hits")
            if (type(hits_before) is not int or not base["hits"] <= hits_before <= base["capacity"] + 1
                    or hits_before > base["hits"] + len(base.get("engineering_repairs", ()))
                    or type(hits) is not int or hits != min(attack["hits"], base["capacity"] + 1 - hits_before)
                    or attack.get("after_base") != {**base, "hits": base["hits"] + hits}):
                raise ValueError("Naval shelling damage must respect the airbase hit limit.")
            attack["ground_changes"] = validate_based_aircraft_losses(attack, hits, combined, canonical_key, hexes)
        row = {**row, "bombardments": orders}
        port_attacks = [attack for attack in orders if attack["target"] == "ship_in_port"]
        if port_attacks:
            position = validate_port_bombardment(row, port_attacks, combined, position, canonical_key, hexes)
    if list(combined.values()) != changes or after != position:
        raise ValueError("Gunfire damage, ammunition and group changes must match the recorded attacks.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_port_bombardment(row, attacks, combined, position, canonical_key, hexes):
    from rules.naval_gunfire import bombard_ship, bombardment_survivors, return_port_fire, ship_bombardment_strength

    def roll_from(recorded):
        remaining = iter(recorded)

        def roll(_):
            die = validate_roll(next(remaining, None))
            if die["roll_type"] != "1D10":
                raise ValueError("A ship bombardment uses recorded D10 rolls.")
            return die

        return roll

    def profile(value):
        if (not isinstance(value, dict) or value.get("code") not in SURFACE_SHIPS | CAPITAL_SHIPS | MAJOR_COMBATANTS
                or type(value.get("protection")) is not int or not 1 <= value["protection"] <= len(HIT_POINTS)):
            raise ValueError("Record the bombarded ship's reviewed hull protection.")
        return value

    evidence = row.get("port_firing") or {}
    available = evidence.get("available")
    group = row["before_group"]
    firing = {uid for uid in combined if uid in group["members"]}
    groups = row.get("defending_groups")
    if (not isinstance(available, dict) or set(available) != firing or not isinstance(groups, dict)
            or any(to_fraction(value) < 0 for value in available.values())
            or to_fraction(row["gunnery"]) > sum(map(to_fraction, available.values()))):
        raise ValueError("Record the available gunnery and defending groups for port bombardment.")
    field_site(evidence.get("base"), canonical_key, hexes)
    route = evidence.get("route")
    if (not isinstance(route, list) or not 1 <= len(route) <= 6 or any(not isinstance(zone, str) for zone in route)
            or len(route) != len(set(route)) or route[-1] != group["zone"].upper()):
        raise ValueError("Record a route of at most six sea zones to the firing position.")
    sea = row.get("gunnery_sea")
    ship_bombardment_strength(attacks, available, evidence.get("code_f"), group["members"], sea=sea)
    victims, damages, replying, in_port = {}, defaultdict(int), set(), set()
    for attack in attacks:
        uid = attack["ship_id"]
        old = attack.get("ship_before")
        if hexes is not None and isinstance(old, dict):
            old = restore_units([old], canonical_key, hexes).get(uid)
        ratings, context, shots = profile(attack.get("ship_profile")), attack.get("context"), attack.get("shots")
        if (not isinstance(old, dict) or old.get("unit_id") != uid or uid in combined or not isinstance(shots, list)
                or field_site(old["hex_key"], canonical_key, hexes) != tuple(attack["site"])
                or not isinstance(context, dict) or not context.get("navy") or not context.get("sea")
                or sea is not None and context["sea"] != sea):
            raise ValueError("The ship bombardment must identify a reviewed opposing ship in the port.")
        attack["ship_before"] = old
        if "spotting" in attack and attack["spotting"] != ("floatplane" if context.get("floatplane") else "contact"):
            raise ValueError("Ship spotting evidence must match the recorded flight or contact.")
        gid = old.get("naval_task_group")
        if gid:
            state = groups.get(gid, {})
            if not state.get("port") or uid not in state["members"] or list(state["site"]) != attack["site"]:
                raise ValueError("The ship's naval group must be in the bombarded port.")
            in_port.add(gid)
        recorded = (shot[key] for shot in shots for key in ("roll", "critical") if shot.get(key))
        expected = bombard_ship(attack["hits"], ratings["protection"], context, roll_from(recorded))
        if expected != shots:
            raise ValueError("Ship bombardment hits must match the recorded rolls and modifiers.")
        victims[uid] = old, ratings
        damages[uid] += sum(shot["hits"] + shot["critical_hits"] for shot in shots)
        reply = attack.get("reply")
        if reply is None:
            continue
        target = reply.get("target")
        guns = reply.get("guns") or {}
        if (target not in firing or not attack["hits"] or old.get("naval_port_work") or old.get("naval_readiness")
                or old.get("naval_ammo_spent", 0) >= MAGAZINE_CHARGES
                or guns.get("source") != uid or guns.get("target") != target
                or guns.get("hull_hits") != old.get("naval_hits", 0)
                or guns.get("ngs_spent") is not bool(old.get("naval_ngs_spent"))):
            raise ValueError("Return fire must come from a targeted ship and aim at a firing enemy ship.")
        target_ratings = profile(reply.get("target_profile"))
        dice = [reply[key] for key in ("clearance", "roll", "critical") if reply.get(key)]
        if sea is not None and reply["context"].get("sea") != sea:
            raise ValueError("Return fire uses the firing position's sea condition.")
        reviewed = return_port_fire(ratings, target_ratings, guns, reply["context"], roll_from(dice), sea=sea)
        if {**reviewed, "target": target, "guns": guns, "target_profile": target_ratings, "context": reply["context"]} != reply:
            raise ValueError("Return fire must match the recorded permission and gunnery rolls.")
        if reviewed["permission"] == "S":
            replying.add(uid)
            victims[target] = combined[target]["before"], target_ratings
            damages[target] += reviewed["hits"] + reviewed["critical_hits"]
    for uid, (old, ratings) in victims.items():
        start = combined[uid]["after"] if uid in firing else old
        after = transit_counter_result(start, ratings, damages[uid], expend=uid in replying)
        if uid in firing or old != after:
            combined[uid] = {"unit_id": uid, "before": old, "after": after}
    sunk = {uid for uid, change in combined.items() if change["after"] is None}
    if set(groups) != in_port or row.get("after_defending_groups") != {
        gid: bombardment_survivors(state, sunk) for gid, state in groups.items()
    }:
        raise ValueError("Only groups in the targeted ports lose the ships sunk in this bombardment.")
    if "carrier_losses" in row:
        validate_bombardment_carrier_losses(row, victims, damages, sunk, combined, canonical_key, hexes)
    return bombardment_survivors(position, sunk)


def validate_bombardment_carrier_losses(row, victims, damages, sunk, combined, canonical_key, hexes):
    from rules.carrier_air import DECK_TYPES, carrier_damage_check

    affected = [uid for uid, (_, ratings) in victims.items() if damages[uid] and ratings["code"] in DECK_TYPES]
    losses = row["carrier_losses"]
    if not isinstance(losses, list) or [entry.get("ship") for entry in losses] != affected:
        raise ValueError("Record the aircraft disposition for each carrier damaged in the salvo.")
    for loss in losses:
        ship, candidates = loss["ship"], loss.get("aboard")
        if (not isinstance(candidates, list) or any(not isinstance(uid, str) for uid in candidates)
                or len(candidates) != len(set(candidates))):
            raise ValueError("Record distinct aircraft aboard each damaged carrier.")
        changes = validate_facility_snapshots(loss.get("changes"), canonical_key, hexes)
        check = loss.get("check")
        if ship in sunk:
            if check is not None or [change["unit_id"] for change in changes] != candidates or any(
                    change["after"] is not None for change in changes):
                raise ValueError("Aircraft still aboard a sunk carrier are lost together.")
        else:
            if not isinstance(check, dict):
                raise ValueError("A damaged carrier needs a recorded Naval Success check.")
            roll = validate_roll(check.get("roll"))
            if (roll["roll_type"] != "1D10" or check != carrier_damage_check(loss["year"], loss["navy"], loss["soviet_famine"], roll)
                    or len(changes) != (check["squadrons"] if candidates else 0)):
                raise ValueError("A failed Naval Success check costs one embarked squadron when available.")
        for change in changes:
            uid, before, after = (change[key] for key in ("unit_id", "before", "after"))
            if (uid not in candidates or uid in combined or before.get("naval_air_home") != ship or before.get("air_base")
                    or before["hex_key"] is not None
                    or before.get("deck_partner") or after and (
                        after["active_face"] == before["active_face"] or any(
                            before.get(key) != after.get(key) for key in before.keys() | after.keys()
                            if key not in ("active_face", "face_assignment", "image_path")))):
                raise ValueError("Carrier aircraft losses must change an embarked counter's active strength or remove it.")
            combined[uid] = change
        loss["changes"] = changes


def validate_coastal_fire(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    naval_segment(window)
    site = field_site(row.get("site"), canonical_key)
    before, targets, manifest, shots = (row.get(field) for field in ("before_group", "targets", "manifest", "shots"))
    group = row.get("group_id")
    transit = row.get("transit", False)
    if (row.get("side") not in SIDES or any(not isinstance(row.get(key), str) or not row[key].strip()
                                           for key in ("group_id", "mission_id", "battery_id"))
            or type(transit) is not bool or type(row.get("simultaneous")) is not bool
            or not isinstance(before, dict) or (before.get("port") and not transit)
            or not isinstance(targets, dict) or not isinstance(manifest, dict) or not isinstance(shots, list)
            or not targets or set(targets) != set(before.get("members", ())) or set(targets) != set(manifest)):
        raise ValueError("Record a coastal battery firing at an eligible naval task group.")
    if hexes is not None:
        targets = restore_units(list(targets.values()), canonical_key, hexes)
    counters = {uid: targets[uid] for uid in before["members"]}
    fleet = {uid: manifest[uid] for uid in before["members"]}
    for uid, unit in counters.items():
        ship = fleet[uid]
        if (unit.get("unit_id") != uid or unit.get("naval_task_group") != group or tuple(unit["hex_key"]) != tuple(before["site"])
                or not isinstance(ship, dict) or type(ship.get("protection")) is not int
                or not 1 <= ship["protection"] <= len(HIT_POINTS) or not isinstance(ship.get("code"), str)):
            raise ValueError("Each target must match the recorded ship manifest and protection.")
    dice = iter(shot[key] for shot in shots for key in ("roll", "critical") if shot.get(key) is not None)

    def roll(_):
        die = validate_roll(next(dice, None))
        if die["roll_type"] != "1D10":
            raise ValueError("Coastal fire needs recorded D10 rolls.")
        return die

    fire_context = row.get("fire_context")
    individual_fuel = row.get("individual_fuel", False)
    if type(individual_fuel) is not bool:
        raise ValueError("Record the applicable coastal-fire fuel accounting.")
    chart_drm = coastal_gunnery_drms(fire_context, before.get("fuel")) if fire_context is not None and not individual_fuel else None
    target_drms = coastal_target_drms(fire_context, before) if individual_fuel else None
    supply = "Full"
    if "supply" in row:
        evidence = row["supply"]
        if (not isinstance(evidence, dict) or evidence.get("status") not in COASTAL_SUPPLY_STATES[:2]
                or type(evidence.get("isolated")) is not bool):
            raise ValueError("Record the coastal battery's available ammunition and reviewed isolation.")
        supply = evidence["status"]
    exception = None
    if "ob_battery" in row:
        type_id = row["ob_battery"]
        exception = coastal_range_exception(type_id, "front") if isinstance(type_id, str) else None
        if exception is None:
            raise ValueError("Unknown published coastal battery range exception.")
    gunnery_sea = row.get("gunnery_sea")
    if gunnery_sea is not None and (gunnery_sea != "Stormy" or fire_context and fire_context.get("sea") != gunnery_sea):
        raise ValueError("The coastal battery reduction requires Stormy sea conditions.")
    expected_shots, surviving = coastal_fire_result(row.get("level"), row.get("long_range"), row.get("weather"),
                                                    row.get("drm"), row.get("critical_drm"), fleet, counters, roll,
                                                    transit=transit, chart_drm=chart_drm, target_drms=target_drms, supply=supply,
                                                    range_exception=exception, stormy=gunnery_sea == "Stormy")
    if row.get("level") == 0 and "torpedoes" not in row:
        raise ValueError("A battery with no usable gunnery must fire torpedoes.")
    if "torpedoes" in row:
        torpedoes = row["torpedoes"]
        pools_by_purpose = {"Naval torpedo strike": "strikes", "Naval torpedo damage": "damage_rolls",
                            "Naval torpedo critical hit": "critical"}
        if not isinstance(torpedoes, dict) or not isinstance(torpedoes.get("shots"), list):
            raise ValueError("Record the coastal torpedo allocations and rolls.")
        torpedo_shots = torpedoes["shots"]
        if any(not isinstance(shot, dict) or any(not isinstance(shot.get(field), list)
                                               for field in pools_by_purpose.values()) for shot in torpedo_shots):
            raise ValueError("Invalid recorded coastal torpedo dice.")
        orders = torpedoes.get("orders")
        torpedo_sea = torpedoes.get("sea")
        if torpedo_sea is not None and (torpedo_sea != "Stormy" or torpedo_sea != gunnery_sea):
            raise ValueError("Coastal torpedo limits must match the battery's recorded sea condition.")
        validate_coastal_torpedo_orders(torpedoes.get("indicator"), orders, fleet, supply=supply, sea=torpedo_sea)
        pools = {purpose: iter([die for shot in torpedo_shots for die in shot[key]])
                 for purpose, key in pools_by_purpose.items()}
        expected_torpedoes, surviving = coastal_torpedo_result(
            orders, fleet, surviving, lambda purpose: naval_combat_die(next(pools[purpose], None)))
        if torpedo_shots != expected_torpedoes or any(next(pool, None) is not None for pool in pools.values()):
            raise ValueError("Coastal torpedo damage must match the recorded rolls.")
    after = {**before, "members": [uid for uid in before["members"] if surviving[uid] is not None]}
    if individual_fuel and after["members"] != before["members"]:
        after = fall_of_shot_fuel(before, after, 0, ())
    expected = [{"unit_id": uid, "before": unit, "after": surviving[uid]} for uid, unit in counters.items() if unit != surviving[uid]]
    if row.get("after_group") != after or shots != expected_shots or changes != expected or next(dice, None) is not None:
        raise ValueError("Coastal fire and ship damage must match the recorded rounds.")
    return {**row, "site": list(site), "targets": targets, "counter_changes": changes}


def validate_coastal_supply(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    operation = row.get("operation")
    if (window[2] != COASTAL_EMPLACEMENT_PHASE or changes or row.get("side") not in SIDES
            or not isinstance(row.get("battery_id"), str) or not row["battery_id"].strip()
            or not isinstance(operation, str) or operation not in COASTAL_SUPPLY_OPERATIONS):
        raise ValueError("Record coastal battery resupply in friendly Initial Administration.")
    if operation == "gsp" and (not isinstance(row.get("nation"), str) or not row["nation"].strip()):
        raise ValueError("Choose a national GSP stockpile at the battery's hex.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_coastal_emplacement(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    faces, face = row.get("faces"), row.get("from_face")
    if (window[2] != COASTAL_EMPLACEMENT_PHASE or row.get("side") not in SIDES or len(changes) != 1
            or not isinstance(faces, dict) or set(faces) != {"artillery", "coastal"}
            or faces["artillery"] not in ("front", "back") or faces["coastal"] not in ("front", "back")
            or faces["artillery"] == faces["coastal"] or face not in faces.values()):
        raise ValueError("Coastal artillery work requires distinct reviewed faces and a friendly Initial Administration window.")
    before, after = changes[0]["before"], changes[0]["after"]
    if (after is None or tuple(before["hex_key"] or ()) != site or before.get("entrained")
            or before.get("active_face", "unassigned") not in ("unassigned", face)):
        raise ValueError("Coastal artillery work must preserve the placed counter.")
    state, new_face = emplacement_transition(before.get("coastal_emplacement"), face, faces, window[0])
    expected = dict(before)
    if state is None:
        expected.pop("coastal_emplacement", None)
    else:
        expected["coastal_emplacement"] = state
    if new_face:
        assignment = after.get("face_assignment")
        if (not isinstance(assignment, dict) or assignment.get("back_appearance") != "Printed image"
                or before.get("face_assignment") is not None and before["face_assignment"] != assignment
                or not isinstance(assignment.get(f"{new_face}_image"), str)):
            raise ValueError("Coastal artillery requires a reviewed printed face assignment.")
        expected.update(active_face=new_face, face_assignment=assignment, image_path=assignment[f"{new_face}_image"])
    if after != expected:
        raise ValueError("Only completed coastal work changes the active face.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_terminal_replacement(row, canonical_key=tuple, hexes=None, *, quartermaster=False):
    if quartermaster and "arrival_supply" in row:
        changes = row.get("counter_changes")
        if (not isinstance(changes, list) or len(changes) != 1 or not isinstance(changes[0], dict)
                or not isinstance(changes[0].get("unit_id"), str)
                or not isinstance(row.get("arrival_supply"), dict)
                or not isinstance(prepared := row["arrival_supply"].get("prepared"), dict)):
            raise ValueError("Record the lost Quartermaster and its arrival supply review.")
        change = changes[0]
        basis = {**change, "after": prepared}
        window, _ = validate_facility_review({**row, "counter_changes": [basis]}, canonical_key, hexes, allow_arrival=True)
        row, unit, final = validate_arrival_change(row, change, window[:2], "Ground unit", canonical_key, hexes)
        changes = [{**change, "after": final}]
    else:
        window, changes = validate_facility_review(row, canonical_key, hexes, allow_arrival=True)
        unit = changes[0]["after"] if len(changes) == 1 else None
    if quartermaster:
        motorised_qm_replacement_cost(row.get("rating"))
    movement_face = "movement" if quartermaster else "ST"
    site = list(field_site(row.get("site"), canonical_key, hexes))
    faces = row.get("faces")
    if (window[2] != "initial_administration" or row.get("side") not in SIDES
            or any(not isinstance(row.get(key), str) or not row[key].strip()
                   for key in ("nation", "service", "theatre", "loss_id"))
            or row["theatre"] == NATIONAL_SRP_POOL or not isinstance(faces, dict) or set(faces) != {movement_face, "OP"}
            or faces[movement_face] not in ("front", "back") or faces["OP"] not in ("front", "back")
            or faces[movement_face] == faces["OP"]
            or not unit or len(changes) != 1 or changes[0]["before"] is not None):
        raise ValueError("Record the lost counter and the Armour SRP pool for its replacement.")
    if "rsr_source" in row:
        rail_origin = field_site(row["rsr_source"], canonical_key, hexes)
        if quartermaster or rail_origin == tuple(site) or "qm_feeder" in row:
            raise ValueError("Link the replacement terminal to a distinct committed railway source.")
        row = {**row, "rsr_source": list(rail_origin)}
    if "qm_feeder" in row and (quartermaster or not isinstance(row["qm_feeder"], str)
                               or not row["qm_feeder"].strip() or row["qm_feeder"] == unit["unit_id"]):
        raise ValueError("Link the replacement terminal site to its selected operating Quartermaster.")
    if (list(unit.get("hex_key") or ()) != site or unit["active_face"] != faces[movement_face]
            or any(unit.get(key) for key in ("entrained", "naval_cargo", "terminal_transit", "terminal_emplacement",
                                            TERMINAL_QM_CARRIAGE, QM_EMPLACEMENT))):
        raise ValueError("Place the replacement on its transport face at the selected hex.")
    return {**row, "site": site, "counter_changes": changes}


def validate_terminal_emplacement(row, canonical_key=tuple, hexes=None, *, quartermaster=False):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    faces, face = row.get("faces"), row.get("from_face")
    roles = {"movement", "OP"} if quartermaster else {"ST", "OP"}
    if (window[2] != "initial_administration" or row.get("side") not in SIDES or len(changes) != 1
            or not isinstance(faces, dict) or set(faces) != roles
            or set(faces.values()) != {"front", "back"} or face not in faces.values()):
        raise ValueError("Logistics work requires reviewed movement and OP faces in Initial Administration.")
    before, after = changes[0]["before"], changes[0]["after"]
    if (not before or not after or tuple(before["hex_key"] or ()) != site or before.get("entrained")
            or quartermaster and before.get("naval_cargo")
            or before.get("active_face", "unassigned") not in ("unassigned", face)):
        raise ValueError("Emplacement or packing requires a placed counter available in the hex.")
    work_key = QM_EMPLACEMENT if quartermaster else TERMINAL_EMPLACEMENT
    work = quartermaster_work if quartermaster else terminal_work
    state, new_face = work(row.get("operation"), before.get(work_key), face, faces, window)
    if "rsr_source" in row:
        rail_origin = field_site(row["rsr_source"], canonical_key, hexes)
        if quartermaster or row["operation"] == "pack" or rail_origin == site or "qm_feeder" in row:
            raise ValueError("Link terminal emplacement to a distinct committed railway source.")
        row = {**row, "rsr_source": list(rail_origin)}
    if "qm_feeder" in row and (quartermaster or row["operation"] == "pack"
                               or not isinstance(row["qm_feeder"], str) or not row["qm_feeder"].strip()
                               or row["qm_feeder"] == changes[0]["unit_id"]):
        raise ValueError("Link terminal emplacement to its selected operating Quartermaster.")
    if "river" in row:
        needs_port = row["operation"] == "emplace" or row["operation"] == "complete" and new_face == faces["OP"]
        if (not quartermaster or row["river"] is not True or not isinstance(row.get("nation"), str) or not row["nation"]
                or needs_port != ("river_port" in row)):
            raise ValueError("Record the River Quartermaster's applicable emplacement evidence.")
        if needs_port:
            port = row["river_port"]
            if not isinstance(port, dict):
                raise ValueError("Record the verified River Quartermaster port.")
            capacity = None if port.get("capacity") is None else to_fraction(port["capacity"])
            profile = port.get("profile")
            if (not river_qm_port_allowed(port.get("class"), capacity, isinstance(profile, str) and bool(profile))
                    or port["class"] != "General Port" and (capacity is not None or profile is not None)):
                raise ValueError("A General Port emplacement needs the active exception and reviewed capacity.")
    elif "river_port" in row:
        raise ValueError("Record port evidence only for the River Quartermaster.")
    expected = dict(before)
    if state is None:
        expected.pop(work_key, None)
    else:
        expected[work_key] = state
    if new_face != face:
        assignment = after.get("face_assignment")
        if (not isinstance(assignment, dict) or assignment.get("back_appearance") != "Printed image"
                or before.get("face_assignment") is not None and before["face_assignment"] != assignment
                or not isinstance(assignment.get(f"{new_face}_image"), str)):
            raise ValueError("Emplacement or packing requires reviewed printed faces.")
        expected.update(active_face=new_face, face_assignment=assignment, image_path=assignment[f"{new_face}_image"])
    if expected != after:
        raise ValueError("The recorded face and emplacement time must match the operation.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_terminal_transit(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    operation, side = row.get("operation"), row.get("side")
    if len(changes) != 1 or side not in SIDES:
        raise ValueError("Record the relocating terminal and its owning side.")
    before, after = changes[0]["before"], changes[0]["after"]
    if not before or before.get("entrained") or before.get("terminal_emplacement"):
        raise ValueError("Only a packed Supply Terminal can use the two-turn move.")
    state = before.get("terminal_transit")
    if operation == "lost":
        if not state or after is not None or side != state["side"]:
            raise ValueError("A relocation loss must remove the in-transit terminal.")
        return {**row, "counter_changes": changes}
    path = row.get("path")
    gauge, networks = row.get("gauge"), row.get("capacity_networks")
    if (window[2] != "movement_ground_and_air" or not after or gauge not in GAUGES or not isinstance(path, list) or not path
            or not isinstance(networks, list) or len(path) != len(networks) or not all(map(valid_network, networks))
            or row.get("capacity_charges") != extend_journey([], networks)[1]
            or to_fraction(row.get("capacity_sp")) != 5 or not row.get("capacity_nation")):
        raise ValueError("The relocation needs its reviewed route and five rail SP this Game Turn.")
    path = [list(field_site(site, canonical_key, hexes)) for site in path]
    origin, destination = path[0], path[-1]
    if tuple(origin) != tuple(before["hex_key"]):
        raise ValueError("The relocated terminal must leave its recorded starting hex.")
    expected = dict(before)
    if operation == "start" and not state and origin != destination:
        expected["terminal_transit"] = {"origin": origin, "destination": destination, "start_turn": window[0],
                                        "side": side, "gauge": gauge}
    elif (state and state["gauge"] == gauge and state["side"] == side and origin == state["origin"]
          and window[0] == state["start_turn"] + 1 and (
              operation == "return" and destination == origin or operation == "arrive" and destination == state["destination"])):
        expected.pop("terminal_transit")
        if operation == "arrive":
            expected.update(hex_key=after["hex_key"], stack_order=after["stack_order"])
            if tuple(after["hex_key"]) != tuple(destination):
                raise ValueError("Arrival must place the terminal at the recorded destination.")
    else:
        raise ValueError("A two-turn relocation must arrive at its destination or return next Game Turn.")
    if after != expected:
        raise ValueError("Relocation must preserve unrelated counter state.")
    return {**row, "path": path, "counter_changes": changes}


def validate_airbase_strike(row, canonical_key=tuple, hexes=None):
    _, final = validate_facility_review(row, canonical_key, hexes)
    air = validate_cas({**row, "counter_changes": row.get("air_changes")}, canonical_key, hexes, bombing=True)
    base, after = row.get("before_base"), row.get("after_base")
    if (not isinstance(base, dict) or base.get("side") not in SIDES or base["side"] == row["side"]
            or not valid_setup_location(base.get("base")) or field_site(base["base"].get("hex_key"), canonical_key, hexes) != tuple(air["site"])
            or any(type(load.get("dive")) is not bool or load["code_t"]
                   or "target_code_t" in load and (load["target_code_t"] is not True or load["dive"]) for load in air["loads"])):
        raise ValueError("Airbase strikes need a reviewed enemy airbase and operational bombing factors.")
    operational_air_capacity(base.get("capacity"), base.get("hits"))
    for load in air["loads"]:
        shock = load.get("opening_shock")
        if shock is None:
            continue
        if (not isinstance(shock, dict) or row["window"][0] != 1 or row["side"] != "axis"
                or type(shock.get("distance")) is not int or not 0 <= shock["distance"] <= 50):
            raise ValueError("The doubled bombing rating only applies to a June II Soviet frontline airbase.")
        operational, strategic = (to_fraction(shock.get(field)) for field in ("operational", "strategic"))
        if min(operational, strategic) < 0 or to_fraction(load["printed"]) != 2 * max(operational, strategic):
            raise ValueError("The surprise strike must double the greater printed bombing rating.")
    roll = validate_roll(row["roll"]) if row.get("roll") else None
    scale = reviewed_ground_bombing_scale(row.get("weather_adjustment"))
    scored = strike_hits(air["loads"], roll["value"] if roll else None, weather_scale=scale)
    hits = min(scored, base["capacity"] + 1 - base["hits"])
    if (roll and roll["roll_type"] != "percentile" or row.get("hits") != hits
            or to_fraction(row.get("points")) != strike_factors(air["loads"], weather_scale=scale)
            or after != {**base, "hits": base["hits"] + hits}):
        raise ValueError("Airbase damage must match the delivered bombing factors.")
    combined = {change["unit_id"]: change for change in air["counter_changes"]}
    normalized = validate_based_aircraft_losses(row, hits, combined, canonical_key, hexes)
    if list(combined.values()) != final:
        raise ValueError("The airbase and aircraft changes must commit together.")
    return {**row, "site": air["site"], "air_changes": air["counter_changes"], "ground_changes": normalized,
            "counter_changes": final}


def validate_based_aircraft_losses(row, hits, combined, canonical_key, hexes):
    candidates, losses = row.get("ground_candidates"), row.get("ground_changes")
    if (not isinstance(candidates, list) or any(not isinstance(uid, str) for uid in candidates)
            or len(candidates) != len(set(candidates)) or len(candidates) > 100
            or not isinstance(losses, list) or len(losses) > hits):
        raise ValueError("Record the based aircraft and their random loss allocations.")
    pool, normalized = list(candidates), []
    for casualty in losses:
        if not isinstance(casualty, dict):
            raise ValueError("Record each based aircraft loss as a counter change.")
        uid = casualty.get("unit_id")
        rolls = [validate_roll(die) for die in casualty.get("rolls", ())]
        if not pool or not rolls or any(die["roll_type"] != "percentile" for die in rolls):
            raise ValueError("Based aircraft losses require recorded percentile allocations.")
        bound = 100 - 100 % len(pool)
        faces = [die["value"] - 1 for die in rolls]
        if any(face < bound for face in faces[:-1]) or faces[-1] >= bound or pool[faces[-1] % len(pool)] != uid:
            raise ValueError("Based aircraft loss does not match the recorded random selection.")
        change = validate_facility_snapshots([casualty], canonical_key, hexes)[0]
        before, new = change["before"], change["after"]
        if (field_site(before["hex_key"], canonical_key) != field_site(row["site"], canonical_key)
                or (before.get("air_base") or {}).get("kind") != "airbase"
                or uid in combined and combined[uid]["after"] != before
                or new and (before["active_face"] == new["active_face"] or any(
                    before.get(k) != new.get(k) for k in before.keys() | new.keys() if k not in ("active_face", "face_assignment", "image_path")))):
            raise ValueError("Apply a based aircraft step loss to its recorded instance.")
        combined[uid] = {"unit_id": uid, "before": combined.get(uid, change)["before"], "after": new}
        if new is None:
            pool.remove(uid)
        normalized.append(change)
    if len(losses) != hits and pool:
        raise ValueError("Record one based aircraft step loss per hit until the aircraft pool is empty.")
    return normalized


def validate_naval_group_change(row, canonical_key, hexes, *, group_only=False, reorganization=False):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    if reorganization and "cargo_destinations" in row:
        from rules.turn_sequence import PLAYER_TURN_SUBSTEPS

        if window[2] not in {step["substep_id"] for step in PLAYER_TURN_SUBSTEPS}:
            raise ValueError("Reorganize a task group during a recorded Player Turn.")
    else:
        naval_segment(window)
    before, after = row.get("before_groups"), row.get("after_groups")
    if (row.get("side") not in SIDES or not isinstance(before, dict) or not isinstance(after, dict)
            or not before or not after or not changes and not group_only):
        raise ValueError("Record the affected task groups and counter snapshots.")
    for uid, group in (before | after).items():
        if (not isinstance(uid, str) or not uid or not isinstance(group, dict) or not isinstance(group.get("members"), list)
                or not group["members"] or not isinstance(group.get("name"), str) or not group["name"].strip()):
            raise ValueError("Invalid task group in naval operation.")
        field_site(group.get("site"), canonical_key, hexes)
    return window, changes, before, after


def validate_naval_reorganize(row, canonical_key=tuple, hexes=None):
    window, changes, before, after = validate_naval_group_change(row, canonical_key, hexes, reorganization=True)
    primary, ratings = row.get("primary"), row.get("ratings")
    old_ids = {uid: key for key, group in before.items() for uid in group["members"]}
    new_ids = {uid: key for key, group in after.items() for uid in group["members"]}
    if (primary not in before or primary not in after or not isinstance(ratings, dict) or set(ratings) != set(old_ids)
            or any(not isinstance(info, dict) or not isinstance(info.get("code"), str) for info in ratings.values())):
        raise ValueError("Reorganization requires complete reviewed ship ratings and a surviving primary group.")
    if len(before) == 2 and before[primary]["kind"] == ESCORT_GROUP:
        raise ValueError("Attach the Escort/Support Group under the existing convoy ID.")
    ordered = {primary: before[primary], **{uid: group for uid, group in before.items() if uid != primary}}
    modern = "cargo_destinations" in row
    if modern and any(type(info.get(field, 0)) is not int or info.get(field, 0) < 0
                      for info in ratings.values() for field in ("lift", "evacuation_lift")):
        raise ValueError("Cargo allocation needs nonnegative reviewed shipping capacity.")
    manifests = {key: {"name": group["name"], "members": group["members"]} for key, group in after.items()}
    refit = row.get("escort_refit_due")
    if refit is not None and (not modern or len(after) != 2 or type(refit) is not int or refit != window[0] + 1):
        raise ValueError("Release scheduled upgrade ships one Game Turn before their reviewed upgrade.")
    ordered_manifests = {primary: manifests[primary], **{uid: state for uid, state in manifests.items() if uid != primary}}
    if after != reorganized_groups(ordered, ordered_manifests, ratings, individual=modern,
                                    cargo_destinations=row.get("cargo_destinations"), escort_refit=refit):
        raise ValueError("Reorganization must preserve reviewed fuel, segment spending, and time at sea.")
    moved = {uid for uid in old_ids if old_ids[uid] != new_ids[uid]}
    cargo_moves = {}
    if modern:
        for key, group in before.items():
            for cid, item in group.get("cargo", {}).items():
                target = row["cargo_destinations"][cid]
                if (uid := item.get("unit_id")) and target != key:
                    cargo_moves[uid] = key, target
    if moved | cargo_moves.keys() != {change["unit_id"] for change in changes}:
        raise ValueError("Reorganization must reassign every transferred ship.")
    for change in changes:
        uid, old, new = change["unit_id"], change["before"], change["after"]
        if uid in cargo_moves:
            source, target = cargo_moves[uid]
            if old.get("hex_key") is not None or old.get("naval_cargo") != source or new != {**old, "naval_cargo": target}:
                raise ValueError("An embarked unit's assignment must follow its consignment.")
            continue
        if (new is None or old.get("naval_port_work") or old.get("naval_task_group") != old_ids[uid]
                or tuple(old["hex_key"]) != tuple(before[old_ids[uid]]["site"])
                or new.get("naval_task_group") != new_ids[uid] or tuple(new["hex_key"]) != tuple(after[new_ids[uid]]["site"])
                or any(old.get(key) != new.get(key) for key in old.keys() | new.keys()
                       if key not in ("hex_key", "stack_order", "naval_task_group"))):
            raise ValueError("Changes must preserve each transferred ship's condition and identity.")
    return {**row, "counter_changes": changes}


def validate_naval_ras(row, canonical_key=tuple, hexes=None):
    capital = isinstance(row, dict) and row.get("operation") == "capital_transfer"
    window, changes, before, after = validate_naval_group_change(row, canonical_key, hexes, group_only=capital)
    source, navy = row.get("source"), row.get("navy")
    if capital:
        target = row.get("target")
        if changes or not all(isinstance(uid, str) for uid in (source, target)) or source == target or set(before) != {source, target}:
            raise ValueError("Record distinct supplying and escorting ships for the transfer.")
        donor, receiver, amounts = capital_ras_transfer(
            before[source], before[target], window, year=row.get("year"), provider=row.get("provider"), escort=row.get("escort"),
            source_full=row.get("source_full"), escort_full=row.get("escort_full"), target_fuel=row.get("target_fuel"), sea=row.get("sea"),
        )
        if after != {source: donor, target: receiver} or any(row.get(field) != amount for field, amount in amounts.items()):
            raise ValueError("The supplying ship's SMA debit and escort fuel must match the recorded transfer.")
        return {**row, "counter_changes": changes}
    supply_kind = row.get("supply_kind", "AO")
    if "restock_provisions" in row and (supply_kind != "ASR" or row.get("operation") != "transfer"
                                          or row["restock_provisions"] is not True):
        raise ValueError("Only an ASR fuel transfer can restart sea time by restocking provisions.")
    if (source not in before or before.keys() != after.keys() or not changes or navy not in ("japan", "allied", "germany")
            or supply_kind not in ("AO", "ASR")):
        raise ValueError("Record the replenishing oiler and participating group states.")
    change = changes[0]
    unit, updated = change["before"], change["after"]
    if (updated is None or unit.get("naval_task_group") != source or change["unit_id"] not in before[source]["members"]
            or tuple(unit["hex_key"]) != tuple(before[source]["site"])):
        raise ValueError("The fuel stock must belong to the source task group's oiler.")
    if row.get("operation") == "load":
        if (len(before) != 1 or len(changes) != 1
                or {"torpedoes", "aa_rearm", "ship_fuel_after", "reviewed_smp", "german_surface_review"} & row.keys()
                or not before[source]["port"]
                or before[source].get("refueling") or row.get("supplied") is not True):
            raise ValueError("Load oiler fuel at a supplied friendly port.")
        stock = updated.get("naval_oiler")
        if not isinstance(stock, dict):
            raise ValueError("Record the loaded oil stock.")
        expected_stock = oiler_stock(stock.get("named"), stock.get("capacity"), stock.get("fuel"), kind=supply_kind)
        expected_groups = before
    elif row.get("operation") == "transfer":
        target = row.get("target")
        if (target not in before or target == source or len(before) != 2 or any(group["port"] for group in before.values())
                or before[source]["zone"].upper() != before[target]["zone"].upper() or row.get("sea") not in ("Calm", "Rough")):
            raise ValueError("Replenishment requires two groups in the same sea zone and suitable conditions.")
        stock = unit.get("naval_oiler")
        amount = to_fraction(row.get("points"))
        if not isinstance(stock, dict) or stock.get("kind", "AO") != supply_kind or not 0 < amount <= to_fraction(stock["fuel"]):
            raise ValueError("The transfer cannot exceed the oiler's remaining Fuel Points.")
        receiver, cost, idle = replenish_receiver(before[target], window, navy, stock["named"], row.get("target_fuel"),
                                                  provisions=row.get("restock_provisions", False),
                                                  ship_fuel_after=row.get("ship_fuel_after"), reviewed_smp=row.get("reviewed_smp"),
                                                  german_surface_review=row.get("german_surface_review", False))
        if (row.get("smp"), row.get("idle")) != (cost, idle):
            raise ValueError("The transfer must use the applicable maneuver and fuel costs.")
        expected_stock = {**stock, "fuel": str(to_fraction(stock["fuel"]) - amount)}
        expected_groups = {**before, target: receiver}
        torpedoes, aa = row.get("torpedoes", []), row.get("aa_rearm", [])
        receiving = row.get("ship_fuel_after")
        filled = set(receiving) if receiving is not None else set(before[target]["members"])
        if (any(not isinstance(items, list) or any(not isinstance(uid, str) or not uid for uid in items)
                or len(items) != len(set(items)) for items in (torpedoes, aa))
                or list(dict.fromkeys([*torpedoes, *aa])) != [item["unit_id"] for item in changes[1:]]
                or any(key in row and (supply_kind != "ASR" or not row[key]) for key in ("torpedoes", "aa_rearm"))):
            raise ValueError("Only ASR fuel transfers can include torpedo and AA replenishment.")
        for change in changes[1:]:
            ship = change["before"]
            uid = change["unit_id"]
            expected = replenish_torpedoes(ship) if uid in torpedoes else ship
            if uid in aa:
                expected = replenish_naval_aa(expected)
            if (uid not in filled or ship.get("naval_task_group") != target
                    or tuple(ship["hex_key"]) != tuple(before[target]["site"])
                    or change["after"] != expected):
                raise ValueError("Ammunition replenishment must preserve the receiving ship's other state.")
    else:
        raise ValueError("Unknown oiler operation.")
    if updated != {**unit, "naval_oiler": expected_stock} or after != expected_groups:
        raise ValueError("Recorded group fuel and oiler stock must match the transfer.")
    return {**row, "counter_changes": changes}


def validate_factory_draw_routes(row, canonical_key, hexes):
    if "local_factory_draws" not in row:
        return row
    draws = row["local_factory_draws"]
    if not isinstance(draws, list) or not draws or any(
            not isinstance(draw, dict) or not isinstance(draw.get("path"), list) or not draw["path"]
            or not isinstance(draw.get("paid"), dict) for draw in draws):
        raise ValueError("Record the direct supply route and amount for each factory draw.")
    return {**row, "local_factory_draws": [
        {**draw, "path": [list(field_site(site, canonical_key, hexes)) for site in draw["path"]]} for draw in draws]}


def validate_air_replacement(kind, row, canonical_key=tuple, hexes=None):
    fields = () if kind in ("air_wing_allowance", ARP_INFANTRY_CONVERSION) else ("model",)
    if (not isinstance(row, dict) or row.get("side") not in ("axis", "allied")
            or any(not isinstance(row.get(key), str) or not row[key].strip()
                   for key in ("nation", "service", "theatre", "ruling") + fields)):
        raise ValueError("Air replacements require a reviewed nation, service, theatre, model and ruling.")
    if kind == "glider_arp_replace":
        window, changes = validate_facility_review(row, canonical_key, hexes)
        if (window[2] != "initial_air_and_naval_coop" or len(changes) != 1
                or type(row.get("squadrons")) is not int or row["squadrons"] not in (1, 2)):
            raise ValueError("Replace waiting gliders in Air Pool Balancing at one ARP per squadron.")
        before, after = changes[0]["before"], changes[0]["after"]
        if (not before.get("air_base") or type(before.get("glider_recovery_turn")) is not int
                or before["glider_recovery_turn"] <= window[0]
                or after != {**before, "glider_recovery_turn": window[0]}):
            raise ValueError("Glider replacement must resolve a pending recovery without changing other counter state.")
        return {**row, "counter_changes": changes}
    if kind in ("air_arp_post", "air_rebuild", AIR_DEAD_TRANSFER) and any(
            not isinstance(row.get(key), str) or not row[key].strip() for key in ("source_id", "unit_id")):
        raise ValueError("Claim a recorded aircraft loss.")
    if kind == "air_rebuild":
        window = row.get("window")
        if not isinstance(window, list) or len(window) != 3 or window[2] != "initial_air_and_naval_coop":
            raise ValueError("Aircraft rebuilding belongs in Initial Air Pool Balancing.")
        validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
        changes = row.get("counter_changes")
        if (not isinstance(changes, list) or len(changes) != 1 or not isinstance(change := changes[0], dict)
                or change.get("unit_id") != row.get("unit_id")):
            raise ValueError("Rebuilding must restore the posted aircraft instance.")
        if (type(row.get("steps")) is not int or row["steps"] not in (1, 2) or type(row.get("rate")) is not int
                or row["rate"] not in (1, 2)):
            raise ValueError("Invalid aircraft rebuild step cost.")
        specialist = to_fraction(row.get("specialist_used", 0))
        if not 0 <= specialist <= row["steps"] or to_fraction(row.get("cost")) != specialist + (row["steps"] - specialist) * row["rate"]:
            raise ValueError("The rebuild cost must match the specialist and ordinary ARP rates.")
        if "wing_steps_before" in row and (type(row["wing_steps_before"]) is not int or row["wing_steps_before"] < 0):
            raise ValueError("Record the active service's Wing Allowance usage in aircraft steps.")
        site = field_site(row.get("site"), canonical_key, hexes)
        row, after, final = validate_arrival_change(row, change, window[:2], "Air unit", canonical_key, hexes)
        before = change.get("before")
        if (not isinstance(after, dict) or after.get("unit_id") != row["unit_id"] or field_site(after.get("hex_key"), canonical_key, hexes) != site
                or not valid_setup_location(base := after.get("air_base")) or base["kind"] != "airbase"
                or field_site(base.get("hex_key"), canonical_key, hexes) != site):
            raise ValueError("A rebuilt aircraft must be based at the recorded airfield.")
        if before is not None and (not isinstance(before, dict) or before.get("unit_id") != row["unit_id"]
                                   or before.get("type_id") != after.get("type_id") or before.get("hex_key") != after.get("hex_key")
                                   or before.get("active_face") == after.get("active_face")):
            raise ValueError("A surviving squadron rebuilds at its existing location with the same counter type.")
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[row["unit_id"]] if before else None
        row = validate_factory_draw_routes(row, canonical_key, hexes)
        return {**row, "site": list(site), "counter_changes": [{**change, "before": before, "after": final}]}
    validate_collapse_check({"player_turn": row.get("player_turn"), "u3_rolls": 0})
    if kind == SOVIET_AIR_PRODUCTION:
        date = row.get("date")
        if (row["side"] != "allied" or row["nation"] != "soviet union" or row.get("specialist")
                or not isinstance(row.get("unit_id"), str) or not row["unit_id"]
                or not isinstance(date, list) or len(date) != 3 or type(date[0]) is not int or date[0] < 1941
                or type(date[1]) is not int or not 1 <= date[1] <= 12 or date[2] not in ("I", "II")):
            raise ValueError("Record an operating Soviet aircraft factory and the date of production.")
        if type(row.get("don_shortfall", False)) is not bool:
            raise ValueError("Invalid Don Basin production status.")
        if "connected_engines" in row:
            engines = row["connected_engines"]
            if (not isinstance(engines, list) or any(not isinstance(uid, str) or not uid for uid in engines)
                    or len(set(engines)) != len(engines) or type(row.get("engines")) is not int or len(engines) > row["engines"]):
                raise ValueError("Review the engine factories connected to this aircraft factory.")
        if "river_engines" in row:
            river = row["river_engines"]
            if (not isinstance(river, list) or any(not isinstance(uid, str) or uid not in row.get("connected_engines", [])
                                                  for uid in river) or len(set(river)) != len(river)):
                raise ValueError("River engine sources must belong to the factory's recorded connections.")
        if "mixed_engine_links" in row:
            from game.factory_intermodal import validate_mixed_engine_routes

            only_mixed = set(row.get("connected_engines", ())) - set(row.get("river_engines", ()))
            if isinstance(row.get("omsk_engine_link"), dict):
                only_mixed.discard(row["omsk_engine_link"].get("engine"))
            mixed = validate_mixed_engine_routes(row["mixed_engine_links"], row.get("site"), only_mixed,
                                                lambda key: field_site(key, canonical_key))
            row = {**row, "mixed_engine_links": mixed}
        if "omsk_engine_link" in row:
            link = row["omsk_engine_link"]
            if (not isinstance(link, dict) or not isinstance(link.get("engine"), str)
                    or link["engine"] not in row.get("connected_engines", ()) or link["engine"] in row.get("river_engines", ())
                    or not isinstance(link.get("location"), str) or not link["location"]
                    or link.get("gauge") not in ("broad", "standard")
                    or not isinstance(path := link.get("bases"), list) or len(path) < 2
                    or any(not isinstance(key, str) or not key for key in path) or len(set(path)) != len(path)):
                raise ValueError("Record the Omsk engine counter and its reviewed high-capacity railway.")
        if row.get("site") is not None:
            row = {**row, "site": list(field_site(row["site"], canonical_key, None))}
        if "capture_id" in row:
            if row["theatre"] != "national pool":
                raise ValueError("Recovered Soviet aircraft output uses the national pool or local factory stock.")
            row = validate_recovered_factory_route(row, canonical_key)
        credit = soviet_air_factory_credit(row["player_turn"], date, engines=row.get("engines"),
                                           half_capacity=row.get("half_capacity"), don_shortfall=row.get("don_shortfall", False))
        hits = row.get("production_hits", 0)
        if (type(hits) is not int or hits < 0
                or max(0, credit - Fraction(hits, 2)) * factory_supply_scale(row) != to_fraction(row.get("amount"))):
            raise ValueError("Aircraft production must use the recorded engine availability and capacity.")
    elif kind == "air_arp_post":
        loss_credit(row.get("steps"), row.get("disposition"))
    elif kind == "air_wing_allowance":
        if type(row.get("limit_steps")) is not int or row["limit_steps"] < 0:
            raise ValueError("Enter the Wing Allowance in whole or half wings.")
        if "off_map" in row and (row["off_map"] is not True or "transfer" in row or "purchase" in row):
            raise ValueError("Register an off-map theatre before transferring its Wing Allowance.")
        if "transfer" in row:
            transfer = row["transfer"]
            if (not isinstance(transfer, dict) or "purchase" in row
                    or not isinstance(transfer.get("origin"), str) or not transfer["origin"].strip()
                    or transfer["origin"] == row["theatre"]
                    or not isinstance(transfer.get("reference"), str) or not transfer["reference"].strip()
                    or type(transfer.get("steps")) is not int or transfer["steps"] <= 0
                    or type(transfer.get("active_steps")) is not int or transfer["active_steps"] < 0):
                raise ValueError("Review the originating theatre, transfer amount and remaining active wings.")
        if "purchase" in row:
            purchase = row["purchase"]
            if (not isinstance(purchase, dict) or type(purchase.get("wings")) is not int or purchase["wings"] < 1
                    or not valid_arp_payment(purchase, 4 * purchase["wings"]) or purchase["origin"] == row["theatre"]):
                raise ValueError("Pay exactly four ARPs per Wing Allowance point from a reviewed national pool.")
    elif kind == ARP_INFANTRY_CONVERSION:
        srp = row.get("infantry_srp")
        if (type(srp) is not int or srp < 1 or not isinstance(row.get("initial_phase"), str)
                or row["initial_phase"] not in INITIAL_TASKS
                or not isinstance(row.get("ground_service"), str) or not row["ground_service"].strip()
                or not valid_arp_payment(row.get("payment"), 6 * srp)):
            raise ValueError("Convert exactly six ARPs per Infantry SRP during the Initial Phase.")
    elif kind == AIR_DEAD_TRANSFER:
        origin = row.get("from_theatre")
        if not isinstance(origin, str) or not origin.strip() or origin == row["theatre"]:
            raise ValueError("Choose a different theatre for the eliminated aircraft.")
    elif to_fraction(row.get("amount")) <= 0 or type(row.get("specialist", False)) is not bool:
        raise ValueError("Record a positive ARP receipt.")
    if kind == "air_arp_schedule":
        validate_collapse_check({"player_turn": row.get("due"), "u3_rolls": 0})
        if row["due"] < row["player_turn"] or not isinstance(row.get("source_ref"), str) or not row["source_ref"].strip():
            raise ValueError("Record a unique Order of Appearance reference and a current or future Player Turn.")
    if kind == "air_arp_transfer":
        if (not isinstance(row.get("from_theatre"), str) or not row["from_theatre"].strip()
                or row["from_theatre"] == row["theatre"]
                or not isinstance(row.get("reference"), str) or not row["reference"].strip()):
            raise ValueError("Record distinct ARP pools and a unique transfer reference.")
    return row


def validate_recovered_factory_route(row, canonical_key):
    capture_id = row.get("capture_id")
    if not isinstance(capture_id, str) or not capture_id:
        raise ValueError("Link the recovered factory to its current capture.")
    site = field_site(row.get("site"), canonical_key, None)
    if row.get("isolated_since") is not None:
        if "rail_path" in row or not isinstance(row.get("isolated_link_id"), str) or not row["isolated_link_id"]:
            raise ValueError("Link isolated output to the earlier connected production posting.")
        checked = {**row, "site": list(site)}
        factory_supply_scale(checked)
        return checked
    if "isolated_link_id" in row:
        raise ValueError("Connected output requires a live railway instead of an isolation link.")
    route = row.get("rail_path")
    if not isinstance(route, list) or len(route) < (2 if row["side"] == "axis" else 1):
        raise ValueError("Record the National Supply Source and high-capacity railway to the factory.")
    keys = [field_site(key, canonical_key, None) for key in route]
    if len(set(keys)) != len(keys) or keys[-1] != site:
        raise ValueError("The reviewed railway must end at the captured factory without repeating hexes.")
    return {**row, "site": list(site), "rail_path": [list(key) for key in keys]}


def validate_recovered_factory_context(entries, row, factory_type):
    uid = row["unit_id"]
    capture_index = next((i for i in range(len(entries) - 1, -1, -1) if entries[i]["kind"] == SOVIET_FACTORY_CAPTURE
                          and entries[i]["payload"]["counter_changes"][0]["unit_id"] == uid), None)
    capture = entries[capture_index] if capture_index is not None else None
    if (not capture or capture["action_id"] != row["capture_id"] or capture["payload"]["side"] != row["side"]
            or capture["payload"]["factory_type"] != factory_type
            or not (after := capture["payload"]["counter_changes"][0]["after"])
            or row["player_turn"][0] < after["soviet_factory_capture"]["ready"]):
        raise ValueError("Recovered factory production requires the current capture and elapsed delay.")
    site = capture["payload"]["site"]
    if row["side"] == "allied":
        site = next((event["payload"]["site"] for event in reversed(entries[capture_index + 1:])
                     if event["kind"] == SOVIET_FACTORY_COMMISSION and event["payload"]["operation"] == "finish"
                     and event["payload"]["counter_changes"][0]["unit_id"] == uid), site)
    if site != row["site"]:
        raise ValueError("Use the factory site from its capture or its latest completed commissioning.")


def air_replacement_history(entries, player_turn=None):
    balances, posted, restored, sources = {}, {}, {}, {}
    specialist, scheduled, paid, allowances, schedule_refs = {}, [], set(), {}, set()
    transfers, wing_transfers, off_map_allowances = set(), set(), set()
    aid_deliveries, aid_references = {}, set()
    factory_turns, engine_reviews = set(), {}
    guards_slots = set()
    closed_nations = set()
    defections = {}
    soviet_ledger = SovietCampaignLedger()

    def receive(scope, row):
        if scope[1] in closed_nations:
            return
        ledger = specialist if row.get("specialist") else balances
        ledger[scope] = ledger.get(scope, 0) + to_fraction(row["amount"])

    def debit_models(service, payment):
        ledger = specialist if payment["specialist"] else balances
        debits = {(*service[:3], payment["origin"], model): to_fraction(amount)
                  for model, amount in payment["models"].items()}
        if any(ledger.get(pool, 0) < amount for pool, amount in debits.items()):
            raise ValueError("The originating pool has insufficient ARPs of this model and class.")
        for pool, amount in debits.items():
            ledger[pool] -= amount

    def mature(turn):
        for scope, row in scheduled:
            key = (*scope, row["source_ref"].casefold())
            if key not in paid and row["due"] <= turn:
                if not replacement_barred(defections, scope[1], scope[0], row["due"][0]):
                    receive(scope, row)
                paid.add(key)

    for index, entry in enumerate(entries):
        kind, row = entry["kind"], entry.get("payload", {})
        if kind in DEFECTION_NAMES and row.get("result") == "defected":
            mature(row["window"][:2])
            names = DEFECTION_NAMES[kind]
            defections.update(dict.fromkeys(names, row["window"][0]))
            for ledger in (balances, specialist, allowances):
                for scope in [scope for scope in ledger if scope[1] in names]:
                    del ledger[scope]
            scheduled = [(scope, receipt) for scope, receipt in scheduled if scope[1] not in names or scope[0] != "axis"]
        if kind == NATIONAL_SURRENDER and (nation := closed_replacement_nation(row)):
            mature(row["window"][:2])
            for ledger in (balances, specialist):
                for scope in [scope for scope in ledger if scope[1] == nation]:
                    del ledger[scope]
            if row["terms"]["policy"] == "finnish_armistice":
                closed_nations.add(nation)
        if kind == SOVIET_CAMPAIGN_REVIEW:
            soviet_ledger.apply(row)
        if kind == GUARDS_CONVERSION:
            slot = row["kind"], row["target"]
            if slot in guards_slots:
                raise ValueError("This dated Guards conversion has already been used.")
            guards_slots.add(slot)
            mature(row["window"][:2])
            for debit in row["debits"]:
                pool, amount = tuple(debit["pool"]), to_fraction(debit["amount"])
                if balances.get(pool, 0) < amount:
                    raise ValueError("The matching Soviet ARP pool cannot cover this Guards upgrade.")
                balances[pool] -= amount
        if kind in AIR_LOSS_SOURCES or finnish_internment(entry):
            sources[entry["action_id"]] = entry
        if kind == FOREIGN_AID:
            aid = apply_aid(aid_deliveries, aid_references, entry)
            if aid["branch"] == "arp":
                mature(row["window"][:2])
                amount, _ = aid_quantity(aid)
                if row["operation"] == "deliver":
                    scope = aid_air_scope(aid, "donor")
                    if balances.get(scope, 0) < amount:
                        raise ValueError("The donor has insufficient ordinary ARPs of the reviewed aircraft model.")
                    balances[scope] -= amount
                elif row["operation"] == "release":
                    scope = aid_air_scope(aid, "recipient")
                    balances[scope] = balances.get(scope, 0) + amount
            continue
        if kind not in AIR_REPLACEMENT_EVENTS:
            continue
        service = tuple(row[field] for field in ("side", "nation", "service", "theatre"))
        turn = (row.get("due") or row.get("player_turn") or row.get("window") or [0])[0]
        if replacement_barred(defections, service[1], service[0], turn):
            raise ValueError("National air replacements are suspended after defection and no longer available to the Axis.")
        if service[1] in closed_nations:
            raise ValueError("Finnish air replacements cease after the mutual armistice.")
        if kind == "air_wing_allowance":
            if purchase := row.get("purchase"):
                mature(row["player_turn"])
                if (service not in allowances or service in off_map_allowances
                        or row["limit_steps"] != allowances[service] + 2 * purchase["wings"]):
                    raise ValueError("A purchase must add to the recorded on-map allowance for this service.")
                debit_models(service, purchase)
            elif transfer := row.get("transfer"):
                origin = (*service[:3], transfer["origin"])
                if (origin not in allowances or service not in allowances
                        or (origin in off_map_allowances) == (service in off_map_allowances)):
                    raise ValueError("Choose a recorded on-map and a recorded off-map theatre for the same service.")
                reference = service[:3], " ".join(transfer["reference"].casefold().split())
                if reference in wing_transfers:
                    raise ValueError("This Wing Allowance transfer has already been credited.")
                origin_limit, destination_limit = transfer_wing_steps(
                    allowances[origin], allowances[service], transfer["steps"], transfer["active_steps"])
                if row["limit_steps"] != destination_limit:
                    raise ValueError("A transfer must conserve this service's total Wing Allowance.")
                allowances[origin] = origin_limit
                wing_transfers.add(reference)
            elif row.get("off_map"):
                if service in allowances:
                    raise ValueError("This theatre's Wing Allowance is already recorded.")
                off_map_allowances.add(service)
            elif service in off_map_allowances:
                raise ValueError("An off-map allowance can change through a reviewed transfer.")
            allowances[service] = row["limit_steps"]
            continue
        if kind == ARP_INFANTRY_CONVERSION:
            mature(row["player_turn"])
            debit_models(service, row["payment"])
            continue
        scope = (*service, row["model"])
        if kind == "air_arp_transfer":
            mature(row["player_turn"])
            reference = service[:3], " ".join(row["reference"].casefold().split())
            if reference in transfers:
                raise ValueError("This ARP transfer has already been credited.")
            origin = (*service[:3], row["from_theatre"], row["model"])
            ledger = specialist if row.get("specialist") else balances
            amount = to_fraction(row["amount"])
            if ledger.get(origin, 0) < amount:
                raise ValueError("The originating pool has insufficient ARPs of this model and class.")
            ledger[origin] -= amount
            ledger[scope] = ledger.get(scope, 0) + amount
            transfers.add(reference)
            continue
        if kind == "air_arp_schedule":
            ref = (*scope, row["source_ref"].casefold())
            if ref in schedule_refs:
                raise ValueError("This Order of Appearance receipt has already been scheduled.")
            schedule_refs.add(ref)
            scheduled.append((scope, row))
            continue
        if kind in ("air_rebuild", "glider_arp_replace"):
            mature(row["window"][:2])
        balance = balances.get(scope, 0)
        if kind == "glider_arp_replace":
            if balance < row["squadrons"]:
                raise ValueError("The matching ARP pool cannot cover the glider replacement.")
            balances[scope] = balance - row["squadrons"]
            continue
        if kind == SOVIET_AIR_PRODUCTION:
            validate_factory_supply_history(entries[:index], row)
            if "capture_id" in row:
                validate_recovered_factory_context(entries[:index], row, "Aircraft Factory")
                sites = set(map(tuple, row.get("rail_path", [row["site"]])))
                owners = {tuple(change["key"]): change["after"] for previous in entries[:index]
                          for change in ownership_changes(previous) if tuple(change["key"]) in sites}
                if any(owner != "allied" for owner in owners.values()):
                    raise ValueError("The recovered aircraft factory railway must remain in friendly territory.")
            validate_soviet_production_context(row, soviet_ledger)
            if link := row.get("omsk_engine_link"):
                validate_omsk_engine_link(entries[:index], row.get("site"), link)
            if row.get("production_hits", 0) != production_hits(entries[:index], row["unit_id"]):
                raise ValueError("Aircraft output must include the factory's recorded production hits.")
            turn = row["player_turn"][0]
            stamp = row["unit_id"], turn
            if stamp in factory_turns:
                raise ValueError("This aircraft factory's production was already posted for the Game Turn.")
            if "connected_engines" not in row and engine_reviews.setdefault(turn, row["engines"]) != row["engines"]:
                raise ValueError("Soviet aircraft production must use the same engine-factory review throughout the Game Turn.")
            factory_turns.add(stamp)
            if row.get("isolated_since") is None:
                receive(scope, row)
            continue
        if kind == "air_arp_receipt":
            receive(scope, row)
            continue
        key = row["source_id"], row["unit_id"]
        source = sources.get(key[0])
        loss = next((change for change in counter_changes(source) if change["unit_id"] == key[1]), None) if source else None
        carrier_loss = (source and source["kind"] == NAVAL_AIR_STRIKE and (
                        naval_flights(source["payload"]).get(key[1], {}).get("carrier")
                        or key[1] in (source["payload"].get("defense") or {}).get("cap", {})))
        if (not loss or not ((loss["before"] or {}).get("air_base") or carrier_loss
                             or source["kind"] in (AIR_RECOVERY, *AIR_QM_COMBAT) or finnish_internment(source))
                or loss["after"] is not None
                and loss["before"].get("active_face") == loss["after"].get("active_face")):
            raise ValueError("The ARP record must reference a recorded aircraft casualty.")
        if kind == AIR_DEAD_TRANSFER:
            credit = posted.get(key)
            origin = (*scope[:3], row["from_theatre"], scope[-1])
            if (not credit or restored.get(key) or loss["after"] is not None or credit["player_turn"] > row["player_turn"]
                    or tuple(credit[field] for field in ("side", "nation", "service", "theatre", "model")) != origin):
                raise ValueError("Transfer only a posted eliminated aircraft from its current dead pool.")
            posted[key] = {**credit, "theatre": row["theatre"]}
            continue
        if kind == "air_arp_post":
            qm_displacement = source["kind"] == AIR_QM_ASSIGNMENT
            if (key in posted or source["payload"]["window"][:2] >= row["player_turn"]
                    or (row["disposition"] == "interned") != finnish_internment(source)
                    or qm_displacement and (row["disposition"] != "EFT"
                                            or source["payload"].get("displaced", {}).get(key[1], {}).get("combat_credit") is not False)
                    or source["kind"] == AIR_QM_INTERDICTION and (row["disposition"] != "EHT"
                       or row["steps"] != source["payload"]["losses"].get(key[1], {}).get("steps"))
                    or source["kind"] == AIR_QM_FIGHTERS and (row["disposition"], row["steps"]) != (
                        (outcome := source["payload"]["fighter_losses"].get(key[1], {})).get("disposition", "EHT"),
                        outcome.get("steps", source["payload"]["losses"].get(key[1], {}).get("steps")))
                    or source["kind"] == "airbase_operation" and row["disposition"] != airbase_loss_disposition(source["payload"], key[1])
                    or source["kind"] == "airborne_drop" and source["payload"].get("crash_capture")
                    and row["disposition"] != "EHT"
                    or source["kind"] == NAVAL_AIR_STRIKE
                    and carrier_strike_loss_disposition(source["payload"]) not in (None, row["disposition"])
                    or source["kind"] == "air_transport"
                    and (airlift_atac_disposition(source["payload"], key[1]) or airlift_loss_disposition(source["payload"], key[1]))
                    not in (None, row["disposition"])
                    or formation_loss_disposition(source["payload"], key[1]) not in (None, row["disposition"])
                    or source["kind"] == AIR_RECOVERY and source["payload"].get("disposition")
                    and source["payload"]["disposition"] != row["disposition"]):
                raise ValueError("An aircraft loss can post once in a later Initial Phase with the applicable territory rate.")
            posted[key] = row
            balances[scope] = balance if qm_displacement else balance + loss_credit(row["steps"], row["disposition"])
        else:
            credit = posted.get(key)
            prior_steps = restored.get(key, 0)
            spent = to_fraction(row.get("specialist_used", 0))
            ordinary = to_fraction(row["cost"]) - spent
            if "specialist_used" in row and (spent, ordinary) != arp_spend(row["steps"], row["rate"], specialist.get(scope, 0)):
                raise ValueError("The rebuild must draw from matching specialist stock before ordinary ARPs.")
            ordinary = charge_isolated_factory(entries[:index], row, {"arp": ordinary}, air=True)["arp"]
            if service in off_map_allowances:
                raise ValueError("Aircraft rebuilding on the map requires the on-map theatre.")
            if service in allowances and ("wing_steps_before" not in row
                    or row["wing_steps_before"] + row["steps"] > allowances[service]):
                raise ValueError("The rebuild would exceed the recorded Wing Allowance.")
            if (credit is None or prior_steps + row["steps"] > credit["steps"] or tuple(credit[field] for field in
                    ("side", "nation", "service", "theatre", "model")) != scope or balance < ordinary
                    or credit["player_turn"] > row["window"][:2]
                    or (loss["after"] is None and prior_steps == 0) != (row["counter_changes"][0]["before"] is None)
                    or arrival_counter(row, row["counter_changes"][0])["type_id"] != loss["before"]["type_id"]):
                raise ValueError("Aircraft rebuilding needs matching unrestored steps and sufficient ARPs in its pool.")
            balances[scope] = balance - ordinary
            specialist[scope] = specialist.get(scope, 0) - spent
            restored[key] = prior_steps + row["steps"]
    if player_turn is not None:
        mature(player_turn)
    return balances, posted, restored, specialist, allowances


def validate_air_defense_review(row, canonical_key=tuple, hexes=None, *, air_to_air=False):
    if (not isinstance(row, dict) or row.get("side") not in ("axis", "allied")
            or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()):
        raise ValueError("Record the firing side and air combat evidence.")
    validate_collapse_check({"player_turn": row.get("player_turn"), "u3_rolls": 0})
    roll = validate_roll(row.get("roll"))
    modifier = row.get("modifier")
    if "u3_atac" in row:
        supply = row["u3_atac"]
        if (not air_to_air or not isinstance(supply, dict) or type(supply.get("base_modifier")) is not int
                or set(supply) - {"base_modifier", "firing", "opposing"} or len(supply) < 2):
            raise ValueError("Invalid U3 air-to-air combat adjustment.")
        for role in ("firing", "opposing"):
            if role in supply and (not isinstance(supply[role], dict)
                    or not isinstance(supply[role].get("unit_id"), str) or not supply[role]["unit_id"]
                    or type(supply[role].get("acev")) is not int):
                raise ValueError("Record the U3 aircraft and its reviewed ACEV.")
        modifier = supply["base_modifier"]
        if row.get("modifier") != modifier + u3_atac_modifier(
                *(supply.get(role, {}).get("acev") for role in ("firing", "opposing"))):
            raise ValueError("Air combat must use the recorded U3 aircraft adjustment.")
    if "soviet_acev" in row:
        acev = row["soviet_acev"]
        if (not air_to_air or not isinstance(acev, dict)
                or (row["side"], acev.get("role")) not in (("allied", "firing"), ("axis", "opposing"))
                or any(type(acev.get(key)) is not int for key in ("printed", "effective", "relief", "original_modifier"))
                or not 0 <= acev["relief"] < 6 or FoodEffects(famine=True, relief=acev["relief"]).acev(acev["printed"]) != acev["effective"]):
            raise ValueError("Invalid Soviet famine ACEV adjustment.")
        delta = acev["effective"] - acev["printed"]
        if modifier != acev["original_modifier"] + delta * (1 if row["side"] == "allied" else -1):
            raise ValueError("Air combat must use the adjusted Soviet ACEV difference.")
    evaluator, strength_key = (air_to_air_result, "differential") if air_to_air else (antiaircraft_result, "aa")
    result = evaluator(row.get(strength_key), roll["value"], row.get("modifier"))
    if roll["roll_type"] != "1D10" or any(row.get(field) != value for field, value in result.items()):
        raise ValueError("The recorded air combat result does not match the roll and chart column.")
    return {**row, "site": list(field_site(row.get("site"), canonical_key, hexes)), "roll": roll}


def validate_heavy_aa_mode(row, canonical_key=tuple, hexes=None):
    window = row.get("window")
    if (not isinstance(window, list) or len(window) != 3 or not isinstance(window[2], str)
            or row.get("side") not in SIDES or row.get("mode") not in ("AA", "AT")
            or not isinstance(row.get("unit_id"), str) or not row["unit_id"]
            or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()):
        raise ValueError("Record a reviewed Heavy AA deployment in the current Player Turn.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    return {**row, "site": list(field_site(row.get("site"), canonical_key, hexes))}


def validate_positional_aa_transfer(row, canonical_key=tuple, hexes=None):
    _, changes = validate_facility_review(row, canonical_key, hexes, allow_arrival=True)
    site = field_site(row.get("site"), canonical_key, hexes)
    amount, printed = row.get("amount"), row.get("printed_points")
    if (row.get("side") not in SIDES or type(amount) is not int or amount < 1
            or type(printed) is not int or printed < 1 or len(changes) != 2
            or any(tuple(unit.get("hex_key") or ()) != site for change in changes
                   for unit in (change["before"], change["after"]) if unit is not None)):
        raise ValueError("Redistribute whole positional AA points within one hex.")
    donor, recipient = changes
    before, prior, after = donor["before"], recipient["before"], recipient["after"]
    if not before or not after or not positional_aa_transfer_compatible(before, prior or after):
        raise ValueError("Match the positional batteries and retain their campaign condition.")
    available = before.get("positional_aa_points", printed)
    if type(available) is not int or not 0 < amount <= available or prior is None and amount == available:
        raise ValueError("Redistribute points already held by the donor.")
    donor_after = {**before, "positional_aa_points": available - amount} if amount < available else None
    if prior is None:
        expected = {**before, "unit_id": recipient["unit_id"], "stack_order": after["stack_order"]}
        expected.pop("opening_entry_id", None)
        previous_points = 0
    else:
        expected = {**prior}
        previous_points = prior.get("positional_aa_points", printed)
    if (type(previous_points) is not int or previous_points < 0 or donor["after"] != donor_after
            or after != {**expected, "positional_aa_points": previous_points + amount}):
        raise ValueError("A split or combination must conserve the recorded AA points.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_field_event(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or row.get("side") not in ("axis", "allied"):
        raise ValueError("Invalid field fortification record.")
    if not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
        raise ValueError("Record the construction or field fortification evidence.")
    engineering_bai_cost(row.get("bai_level", 0))
    window = row.get("window")
    if not isinstance(window, list) or len(window) != 3:
        raise ValueError("Invalid field fortification phase.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    site = field_site(row.get("site"), canonical_key, hexes)
    operation = row.get("operation")
    if "construction_freezing_turns" in row and (operation != "build"
            or type(row["construction_freezing_turns"]) is not int or row["construction_freezing_turns"] < 0):
        raise ValueError("Record the consecutive Freezing turns for fortification construction only.")
    if operation != "build":
        level = row.get("level")
        if (operation not in ("record", "retain", "remove") or window[2] != FIELD_PHASE
                or type(level) is not int or not 1 <= level <= 4 or row.get("counter_changes")):
            raise ValueError("Invalid Initial Phase fortification ruling.")
        return {**row, "site": site}
    start, levels = (row.get(field) for field in ("from_level", "levels"))
    if (window[2] != "movement_ground_and_air" or type(start) is not int or not 0 <= start <= 3
            or type(levels) is not int or levels not in (1, 2) or start + levels > 4):
        raise ValueError("Build at most two complete field fortification levels in Movement.")
    changes = row.get("counter_changes")
    if not isinstance(changes, list) or not changes:
        raise ValueError("Field construction needs the contributing engineer snapshots.")
    checked, seen, progress = [], set(), to_fraction(0)
    for change in changes:
        if not isinstance(change, dict):
            raise ValueError("Invalid engineer contribution.")
        uid, amount = change.get("unit_id"), to_fraction(change.get("mp"))
        rate = to_fraction(change.get("rate"))
        before, after = change.get("before"), change.get("after")
        if (not isinstance(uid, str) or uid in seen or amount < 1 or rate <= 0
                or any(not isinstance(unit, dict) or unit.get("unit_id") != uid for unit in (before, after))):
            raise ValueError("Each contributing engineer spends at least one MP.")
        seen.add(uid)
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[uid]
            after = restore_units([after], canonical_key, hexes)[uid]
        prior = before.get("ground_movement", {})
        same_window = prior.get("window") == window
        spent = to_fraction(prior["spent"]) if same_window else 0
        mode = after.get("ground_movement", {}).get("mode")
        if (mode not in ("Tactical", "Operational", "Administrative")
                or same_window and mode != prior.get("mode")
                or field_site(before.get("hex_key"), canonical_key, hexes) != site
                or after != {**before, "ground_movement": {"window": window, "mode": mode, "spent": str(spent + amount)}}):
            raise ValueError("Engineer snapshots must preserve the hex and unrelated state.")
        progress += to_fraction(amount) / rate
        checked.append({**change, "before": before, "after": after})
    if progress != levels:
        raise ValueError("Engineer contributions must exactly pay for completed field fortification levels.")
    return {**row, "site": site, "counter_changes": checked}


def validate_turn_transition(payload):
    if not isinstance(payload, dict):
        raise ValueError("Invalid turn transition payload.")
    before = validate_turn_state(payload.get("before_turn"))
    after = validate_turn_state(payload.get("after_turn"))
    if before == after:
        raise ValueError("Turn transition before and after states cannot be identical.")
    return {"before_turn": before, "after_turn": after}


def validate_optional_rules_change(payload):
    transition = validate_turn_transition(payload)
    before, after = transition["before_turn"], transition["after_turn"]
    options = after["rules_profile"]["options"]
    prior_options = before["rules_profile"]["options"]
    updates = {key: options[key] for key in OPTIONAL_RULES_REGISTRY if options[key] != prior_options[key]}
    expected = change_optional_rules(before["rules_profile"], updates, can_choose_fog=can_choose_fog(before))
    if not updates or after != {**before, "rules_profile": expected}:
        raise ValueError("An optional-rule decision can only change registered options in the current turn.")
    return {**payload, **transition}


def validate_optional_rule_history(history, turn):
    """Check continuity and the active cursor for campaigns with profile decisions."""
    def choices(state):
        options = state["rules_profile"]["options"]
        return tuple(options[key] for key in OPTIONAL_RULES_REGISTRY)

    active = previous = None
    first = next((entry["payload"]["before_turn"] for entry in history["entries"]
                  if entry["kind"] == OPTIONAL_RULES_CHANGE), turn)
    options = first["rules_profile"]["options"]
    for i, entry in enumerate(history["entries"]):
        if entry["kind"] == "air_transport":
            for field, option in (("outbound_aa", "mid_course_aa"), ("outbound_atac", "mid_course_interception")):
                if entry["payload"].get(field) and not effective_option(options, option):
                    raise ValueError("Each outbound airlift defence requires its mid-course option in the recorded window.")
        if entry["kind"] != OPTIONAL_RULES_CHANGE:
            continue
        row = entry["payload"]
        before = choices(row["before_turn"])
        if previous is not None and before != previous:
            raise ValueError("Campaign optional-rule history is out of sequence.")
        if active is None:
            active = before
        previous = choices(row["after_turn"])
        options = row["after_turn"]["rules_profile"]["options"]
        if i < history["cursor"]:
            active = previous
    if active is not None and choices(turn) != active:
        raise ValueError("Campaign optional-rule settings do not match the active history.")


def validate_turn_advance_event(payload, canonical_key=tuple, hexes=None):
    transition = validate_turn_transition(payload)
    if advance_turn_state(transition["before_turn"]) != transition["after_turn"]:
        raise ValueError("A phase advance must follow the campaign turn sequence.")
    if "phase_cleanup" in payload:
        ids = payload["phase_cleanup"]
        if not isinstance(ids, list) or not ids or any(not isinstance(uid, str) or not uid for uid in ids) or len(set(ids)) != len(ids):
            raise ValueError("Invalid phase cleanup references.")
    if "combat_orders" in payload and (type(payload["combat_orders"]) is not bool
            or current_substep(transition["after_turn"])["substep_id"] != DECLARE
            or advance_turn_state(transition["before_turn"]) != transition["after_turn"]):
        raise ValueError("Guided Combat starts at the normal entry from Movement.")
    if "pursuit_reserve" in payload:
        balance = payload["pursuit_reserve"]
        if (current_substep(transition["before_turn"])["substep_id"] != PURSUIT
                or advance_turn_state(transition["before_turn"]) != transition["after_turn"]
                or not isinstance(balance, dict)
                or any(not isinstance(uid, str) or not uid or to_fraction(value) < 0 for uid, value in balance.items())):
            raise ValueError("Unused Pursuit MPs must be recorded on the transition to Air Return.")
    if "air_return_roster" in payload:
        if (current_substep(transition["after_turn"])["substep_id"] != AIR_RETURN
                or advance_turn_state(transition["before_turn"]) != transition["after_turn"]):
            raise ValueError("An Air Return roster belongs at the normal entry from Pursuit.")
        payload = {**payload, "air_return_roster": validate_roster(
            payload["air_return_roster"], lambda site: field_site(site, canonical_key))}
    if "end_turn_review" in payload and (current_substep(transition["before_turn"])["substep_id"] != END_TURN
            or not isinstance(payload["end_turn_review"], str) or not payload["end_turn_review"]):
        raise ValueError("A closing review must accompany End Player Turn.")
    if "pursuit_orders" in payload and (payload["pursuit_orders"] is not True
            or current_substep(transition["after_turn"])["substep_id"] != PURSUIT
            or advance_turn_state(transition["before_turn"]) != transition["after_turn"]):
        raise ValueError("Pursuit orders begin at the normal entry from Reaction.")
    if "movement_orders" in payload and (payload["movement_orders"] is not True
            or current_substep(transition["after_turn"])["substep_id"] != RAIDS
            or advance_turn_state(transition["before_turn"]) != transition["after_turn"]):
        raise ValueError("Movement orders begin at the normal entry to Movement.")
    if "initial_review" in payload:
        before = transition["before_turn"]
        if advance_turn_state(before) != transition["after_turn"]:
            raise ValueError("An Initial Phase review must accompany its normal phase transition.")
        payload = {**payload, "initial_review": validate_initial_review(
            current_substep(before)["substep_id"], payload["initial_review"])}
    if "lost_reinforcements" in payload:
        losses = payload["lost_reinforcements"]
        before = transition["before_turn"]
        if (phasing_side(before) != "allied" or current_substep(before)["substep_id"] != "initial_air_and_naval_coop"
                or not isinstance(losses, list) or not losses
                or any(not isinstance(row, dict) or any(not isinstance(row.get(field), str) or not row[field].strip()
                       for field in ("type_id", "name", "reference")) for row in losses)
                or len({row["type_id"] for row in losses}) != len(losses)):
            raise ValueError("Record distinct blocked reinforcements when the Soviet Initial Phase closes.")
        payload = {**payload, "lost_reinforcements": [
            {**row, "site": list(field_site(row.get("site"), canonical_key, hexes))} for row in losses]}
    if "norway_ssf_returns" in payload:
        rows = payload["norway_ssf_returns"]
        after = transition["after_turn"]
        if (not isinstance(rows, list) or not rows or current_substep(after)["substep_id"] != "initial_administration"
                or phasing_side(after) != "axis" or advance_turn_state(transition["before_turn"]) != after):
            raise ValueError("Norway submarine replacements arrive in the Axis Initial Phase.")
        checked = []
        for row in rows:
            if (not isinstance(row, dict) or row.get("before") is not None or not isinstance(row.get("after"), dict)
                    or not isinstance(row.get("unit_id"), str) or row["after"].get("unit_id") != row["unit_id"]):
                raise ValueError("Invalid Norway submarine replacement snapshot.")
            if hexes is not None:
                row = {**row, "after": restore_units([row["after"]], canonical_key, hexes)[row["unit_id"]]}
            checked.append(row)
        payload = {**payload, "norway_ssf_returns": checked}
    if "field_decay" in payload:
        before = transition["before_turn"]
        if current_substep(before)["substep_id"] != FIELD_PHASE or advance_turn_state(before) != transition["after_turn"]:
            raise ValueError("Field fortification maintenance occurs in Initial Phase administration.")
        rows = payload["field_decay"]
        if not isinstance(rows, list) or not rows:
            raise ValueError("Invalid field fortification removals.")
        checked, seen = [], set()
        for row in rows:
            if (not isinstance(row, dict) or row.get("side") != before["side_order"][before["player_turn_index"]]
                    or type(row.get("level")) is not int or not 1 <= row["level"] <= 4):
                raise ValueError("Only the owning side's unmaintained field works can lapse.")
            key = field_site(row.get("site"), canonical_key, hexes)
            if key in seen:
                raise ValueError("Duplicate field fortification removal.")
            seen.add(key)
            checked.append({**row, "site": key})
        payload = {**payload, "field_decay": checked}
    if "stacking_review" not in payload:
        return {**payload, **transition}
    before = transition["before_turn"]
    if (current_substep(before)["substep_id"] not in PHASE_END_STACKING_SUBSTEPS
            or advance_turn_state(before) != transition["after_turn"]):
        raise ValueError("A stacking review requires a phase-end transition.")
    rows = payload["stacking_review"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("Invalid recorded phase-end stacking review.")
    review, seen = [], set()
    for finding in rows:
        if not isinstance(finding, dict):
            raise ValueError("Invalid stacking finding.")
        key = finding.get("hex")
        if (not isinstance(key, (tuple, list)) or len(key) != 4
                or any(not isinstance(part, str) for part in key[:2])
                or any(type(part) is not int for part in key[2:])):
            raise ValueError("Invalid stacking review hex.")
        key = canonical_key(key)
        if (key in seen or (hexes is not None and key not in hexes)
                or any(not isinstance(finding.get(field), str) or not finding[field].strip()
                       for field in ("reference", "explanation"))):
            raise ValueError("Duplicate or incomplete stacking review finding.")
        seen.add(key)
        review.append({**finding, "hex": list(key)})
    return {**payload, **transition, "stacking_review": review}


def validate_reaction_overrun(payload, canonical_key=tuple, hexes=None):
    checked = validate_turn_transition(payload)
    before, after = checked["before_turn"], checked["after_turn"]
    known = before.get("cleared_overruns", [])
    entries = after.get("cleared_overruns", [])
    if len(entries) != len(known) + 1 or record_cleared_overrun(before, entries[-1]) != after:
        raise ValueError("A prior overrun record must add one cleared hex during ground movement.")
    if hexes is not None and canonical_key(entries[-1]) not in hexes:
        raise ValueError("The recorded overrun hex is missing from the campaign.")
    return {**payload, **checked}


def validate_ground_overrun(payload, canonical_key=tuple, hexes=None):
    if not isinstance(payload, dict):
        raise ValueError("Invalid ground overrun record.")
    before = validate_turn_state(payload.get("before_turn"))
    after = validate_turn_state(payload.get("after_turn"))
    window = current_substep(before)["substep_id"]

    def key_for(value):
        if (not isinstance(value, (list, tuple)) or len(value) != 4
                or any(not isinstance(part, str) for part in value[:2])
                or any(type(part) is not int for part in value[2:])):
            raise ValueError("Invalid overrun hex key.")
        key = canonical_key(value)
        if hexes is not None and key not in hexes:
            raise ValueError("An overrun hex is missing from the campaign.")
        return key

    target = key_for(payload.get("target"))
    attack_id = payload.get("attack_id")
    if window not in OVERRUN_WINDOWS or (window == "combat_resolution") != (attack_id is not None):
        raise ValueError("The recorded overrun is outside an eligible phase.")
    participants = {}
    for field in ("attackers", "defenders"):
        ids = payload.get(field)
        if (not isinstance(ids, list) or (not ids and (field == "attackers" or not payload.get("organic_defence")))
                or any(not isinstance(uid, str) for uid in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError("Invalid overrun participants.")
        participants[field] = set(ids)
    attackers, defenders = participants["attackers"], participants["defenders"]
    if attackers & defenders:
        raise ValueError("An overrun counter cannot participate on both sides.")
    if attack_id is not None:
        resolved = before["resolved_attack_ids"]
        attack = next((item for item in before["declared_attacks"] if item["attack_id"] == attack_id), None)
        if (not resolved or attack_id != resolved[-1] or attack is None
                or key_for(attack["target_hex"]) != target or attackers - set(attack["attacker_ids"])):
            raise ValueError("Combat advance overrun must use the latest resolved attack and its attackers.")
    for flag in ("retreat_first", "weak_defence", "annihilate_attackers", "ends_movement"):
        if type(payload.get(flag)) is not bool:
            raise ValueError("Invalid recorded overrun condition.")
    airborne = payload.get("airborne_stop")
    if (not isinstance(airborne, list) or any(not isinstance(uid, str) or uid not in attackers for uid in airborne)
            or len(set(airborne)) != len(airborne)):
        raise ValueError("Invalid recorded airborne movement stop.")
    review = payload.get("review")
    if not isinstance(review, dict) or (review.get("river_required") and not review.get("river_success")):
        raise ValueError("The overrun needs its site review and any required Major River success.")
    if crossing := review.get("river_check"):
        if not isinstance(crossing, dict):
            raise ValueError("Invalid Major River Success Table record.")
        check = validate_roll(crossing.get("roll"))
        modifier = crossing.get("modifier")
        if (not review.get("river_required") or check["roll_type"] != "1D10"
                or type(modifier) is not int or check["value"] + modifier <= 6):
            raise ValueError("A Major River crossing requires Success Table S.")
    retreat = payload["retreat_first"]
    roll = validate_roll(payload["roll"]) if payload.get("roll") is not None else None
    modes, costs = payload.get("modes"), payload.get("costs")
    if (not isinstance(modes, dict) or set(modes) != attackers or
            any(mode not in ("Tactical", "Operational", "Pursuit", "Road Pursuit") for mode in modes.values())
            or not isinstance(costs, dict) or set(costs) != attackers):
        raise ValueError("Invalid recorded overrun spending.")
    factors = payload.get("factors")
    if not isinstance(factors, list) or len(factors) != 2:
        raise ValueError("Invalid recorded attack and defence factors.")
    operational = "Operational" in modes.values()
    # Keep the recorded outcome in legacy saves that predate Rule 7.D.2.b.ii enforcement.
    if operational and to_fraction(factors[1]) > 0 and "movement_mode_rules" not in review:
        operational = False
    odds = overrun_odds(*factors, operational=operational)
    if "disrupted_airborne_printed" in review:
        printed = to_fraction(review["disrupted_airborne_printed"])
        if not 0 <= printed <= to_fraction(factors[0]) or retreat:
            raise ValueError("Match the disrupted airborne stack's printed strength for its 12:1 overrun.")
        odds = Fraction(12)
    opening_shock = "opening_shock_ase" in review
    july_shock = "july_shock" in review
    defenders_hold = False
    if july_shock:
        if retreat or opening_shock:
            raise ValueError("July shock requires an actual overrun.")
        defenders_hold = july_shock_review(before, odds, review["july_shock"])
    if opening_shock:
        if retreat:
            raise ValueError("Opening shock requires an actual overrun against the defending stack.")
        odds = opening_shock_odds(before, odds, review["opening_shock_ase"])
    organic = validate_organic_combat_defence(payload, before, {"target_hex": target}, canonical_key, hexes,
                                             destroyed=not defenders_hold)
    if organic:
        organic_strength = organic_ground_strength(organic["organic_defence"])
        subtotal = to_fraction(review.get("defence_input"))
        fort = review.get("fort")
        if (retreat or payload["weak_defence"] or subtotal < 0 or not defenders and subtotal
                or "disrupted_airborne_printed" in review or (not defenders and (opening_shock or july_shock))
                or type(fort) is not int or fort not in (0, 1, 2)
                or to_fraction(factors[1]) != (subtotal + organic_strength) * (2 if fort == 2 else 1)):
            raise ValueError("An overrun must include the fixed organic AA ground defence in its odds.")
    if odds != to_fraction(payload["odds"]) or ((retreat or opening_shock) and roll is not None):
        raise ValueError("The recorded overrun odds or dice are inconsistent.")
    required, da = (0, False) if retreat or opening_shock else overrun_loss(
        10 if july_shock else odds, payload["attacking_sp"], roll, weak_defence=payload["weak_defence"],
    )
    expected_turn = before
    if not defenders_hold and window == "movement_ground_and_air" and list(target) not in before.get("cleared_overruns", []):
        expected_turn = record_cleared_overrun(before, target)
    if after != expected_turn:
        raise ValueError("The overrun changed unrelated turn state.")
    if required != to_fraction(payload["required_sp"]) or da != payload["annihilate_attackers"]:
        raise ValueError("The recorded overrun loss does not match the odds and dice.")
    casualty_sp = {}
    casualties = payload.get("casualties")
    snapshots = payload.get("counter_changes")
    if not isinstance(casualties, list) or not isinstance(snapshots, list):
        raise ValueError("The overrun needs staged casualties and counter snapshots.")
    if "disrupted_airborne_printed" in review:
        opposed = {change["unit_id"]: change["before"] for change in snapshots
                   if isinstance(change, dict) and change.get("unit_id") in defenders}
        landed_window = [before["game_turn"], before["player_turn_index"], window]
        if set(opposed) != defenders or not all(isinstance(unit, dict) and landing_disrupted(unit, landed_window)
                                                for unit in opposed.values()):
            raise ValueError("The special 12:1 overrun requires a wholly disrupted airborne defending stack.")
    for change in casualties:
        if not isinstance(change, dict):
            raise ValueError("Invalid recorded attacker casualty.")
        uid = change.get("unit_id")
        points = to_fraction(change.get("sp"))
        if uid not in attackers or uid in casualty_sp or points < 0:
            raise ValueError("Invalid or duplicate attacker casualty.")
        casualty_sp[uid] = points
    if (sum(casualty_sp.values()) < required or (not required and casualty_sp)
            or sum(casualty_sp.values()) > to_fraction(payload["attacking_sp"])):
        raise ValueError("The staged attacker losses do not satisfy the result.")

    seen, checked, origins = set(), [], set()
    for change in snapshots:
        if not isinstance(change, dict) or not isinstance(change.get("path"), list):
            raise ValueError("Invalid overrun counter snapshots or path.")
        uid, old, new = (change.get(field) for field in ("unit_id", "before", "after"))
        if (uid in seen or uid not in attackers | defenders or not isinstance(old, dict) or old.get("unit_id") != uid
                or (new is not None and (not isinstance(new, dict) or new.get("unit_id") != uid))):
            raise ValueError("Invalid overrun counter snapshots.")
        seen.add(uid)
        path = [key_for(item) for item in change["path"]]
        origin = key_for(old["hex_key"])
        if not path or path[0] != origin or len(set(path)) != len(path):
            raise ValueError("Invalid overrun movement or retreat path.")
        if hexes is not None:
            old = restore_units([old], canonical_key, hexes)[uid]
            new = restore_units([new], canonical_key, hexes)[uid] if new is not None else None
        allowed = {"hex_key", "stack_order", "active_face", "face_assignment", "image_path"}
        if uid in attackers:
            origins.add(origin)
            if origin == target or (new is None and (uid not in casualty_sp or len(path) != 1)):
                raise ValueError("An attacker must enter the overrun hex or be eliminated.")
            if new is not None:
                expected_path = [origin] if defenders_hold else [origin, target]
                if key_for(new["hex_key"]) != expected_path[-1] or path != expected_path or da and uid in casualty_sp:
                    raise ValueError("Invalid surviving overrun attacker.")
                if uid not in casualty_sp:
                    allowed -= {"active_face", "face_assignment", "image_path"}
                allowed.update(("ground_movement", "overrun_effects"))
                cost = costs[uid]
                if (not isinstance(cost, dict) or to_fraction(cost.get("entry")) <= 0
                        or type(cost.get("surcharge")) is not int or cost["surcharge"] < 0
                        or (retreat and cost["surcharge"] != 1)
                        or to_fraction(cost.get("total")) != to_fraction(cost["entry"]) + cost["surcharge"]):
                    raise ValueError("Invalid overrun costs.")
                if attack_id is None:
                    move = new.get("ground_movement", {})
                    expected_window = [before["game_turn"], before["player_turn_index"], window]
                    previous = old.get("ground_movement", {})
                    spent = to_fraction(previous["spent"]) if previous.get("window") == expected_window else 0
                    if (move.get("window") != expected_window or move.get("mode") != modes[uid]
                            or to_fraction(move.get("spent")) != spent + to_fraction(cost["total"])):
                        raise ValueError("The overrun did not debit the recorded movement points.")
                elif not new.get("overrun_effects", {}).get("pursuit_half"):
                    raise ValueError("An advance overrun must halve the survivor's Pursuit allowance.")
                effects = new.get("overrun_effects", {})
                if uid in airborne and not effects.get("airborne_stop"):
                    raise ValueError("The airborne counter must stop for the Player Turn.")
                if payload["ends_movement"] and window not in effects.get("ended", ()):
                    raise ValueError("The fortification must end movement for each survivor.")
        elif defenders_hold:
            if origin != target or path != [target] or old != new:
                raise ValueError("The small defending stack holds without losses in a July shock overrun.")
        elif (origin != target or (new is not None) != retreat or
              (retreat and (len(path) < 2 or key_for(new["hex_key"]) != path[-1])) or
              (not retreat and path != [target])):
            raise ValueError("An overrun defender must be annihilated or complete a before-combat retreat.")
        if new is not None and any(old.get(key) != new.get(key) for key in old.keys() | new.keys() if key not in allowed):
            raise ValueError("The overrun changed an unrelated counter field.")
        checked.append({**change, "before": old, "after": new, "path": path})
    if seen != attackers | defenders or (attack_id is None and len(origins) != 1):
        raise ValueError("Overrun snapshots must account for both forces and the entry hex.")
    owners = payload.get("ownership_changes", [])
    if owners:
        if defenders_hold:
            raise ValueError("The defending stack still occupies the July shock target.")
        owners = validate_ownership_changes(owners, canonical_key, hexes)
        if len(owners) != 1 or tuple(owners[0]["key"]) != target or not any(
            item["unit_id"] in attackers and item["after"] is not None for item in checked
        ):
            raise ValueError("Only an occupied overrun destination can change ownership.")
    return {**payload, **organic, "before_turn": before, "after_turn": after, "target": list(target),
            "counter_changes": checked, "ownership_changes": owners, "roll": roll}


def validate_storm_passengers(storm, barge_changes, canonical_key, hexes):
    if "civilian_barges" in storm:
        costs = storm["civilian_barges"]
        sunk = {change["unit_id"]: change["before"] for change in barge_changes if change["after"] is None}
        if (not isinstance(costs, dict) or not costs or not costs.keys() <= sunk.keys()
                or any(not isinstance(cost, dict) or cost.get("side") not in SIDES or not isinstance(cost.get("nation"), str)
                       or not cost["nation"].strip() or cost.get("name") != sunk[barge]["name"]
                       or to_fraction(cost.get("points")) <= 0 for barge, cost in costs.items())):
            raise ValueError("Civilian barge restoration costs must belong to barges removed by the storm.")
    embarked = lost_barge_passengers(barge_changes)
    passengers = validate_facility_snapshots(storm.get("cargo_losses", []), canonical_key, hexes)
    if set(embarked) != {change["unit_id"] for change in passengers} or any(
        change["after"] is not None or change["before"].get("hex_key") is not None
        or change["before"].get("naval_cargo") != embarked[change["unit_id"]] for change in passengers
    ):
        raise ValueError("All ground cargo on the lost barges is eliminated without combat replacements.")
    return {**storm, "cargo_losses": passengers} if passengers else storm


def validate_offshore_storms(storms, canonical_key, hexes):
    if not isinstance(storms, dict) or not storms:
        raise ValueError("Record each offshore convoy that lost barges in the storm.")
    checked = {}
    for uid, storm in storms.items():
        before, after = storm["before_group"], storm["after_group"]
        site = field_site(before["site"], canonical_key, hexes)
        changes = validate_facility_snapshots(storm["counter_changes"], canonical_key, hexes)
        barges = {change["unit_id"] for change in changes}
        if (not isinstance(uid, str) or not uid or before["port"] or not barges
                or "Convoy" not in before["kind"] or not barges <= set(before["members"])
                or after != sailing_loss_survivors(before, barges)
                or any(change["after"] is not None or tuple(change["before"]["hex_key"] or ()) != site
                       or change["before"].get("naval_task_group") != uid for change in changes)):
            raise ValueError("Storm losses must remove only barges from their recorded offshore convoy.")
        checked[uid] = {**validate_storm_passengers(storm, changes, canonical_key, hexes), "counter_changes": changes}
    return checked


def validate_weather_roll_event(payload, canonical_key=tuple, hexes=None):
    if not isinstance(payload, dict):
        raise ValueError("Invalid weather roll payload.")
    roll = validate_roll(payload.get("roll"))
    if roll.get("roll_type") != "percentile":
        raise ValueError("Weather determination must use a 2D10 (tens/ones) roll.")
    before = validate_turn_state(payload.get("before_turn"))
    after = validate_turn_state(payload.get("after_turn"))
    if before == after:
        raise ValueError("Weather roll before and after turn states cannot be identical.")
    result = {"roll": roll, "before_turn": before, "after_turn": after}
    if "subzone_rolls" in payload:
        from rules.weather import advance_weather_state, roll_subzone_weather

        local_rolls = payload["subzone_rolls"]
        if not isinstance(local_rolls, dict):
            raise ValueError("Record one die roll per occupied climate subzone.")
        expected = advance_weather_state(before["weather_state"], before["month"], faces=roll["faces"],
                                         roll_id=roll["roll_id"], require_subzones=True)
        checked = {}
        for zone, local in local_rolls.items():
            die = validate_roll(local)
            if die["roll_type"] != "1D10" or any(prior["roll_id"] == die["roll_id"] for prior in checked.values()):
                raise ValueError("Each climate subzone requires its own 1D10 roll.")
            expected = roll_subzone_weather(expected, zone, die_face=die["faces"][0], roll_id=die["roll_id"])
            checked[zone] = die
        if after != {**before, "weather_determined": True, "weather_state": expected}:
            raise ValueError("Weather does not match the Game Turn and local dice.")
        result["subzone_rolls"] = checked
    if "lake_thaw_losses" in payload:
        from rules.weather import hex_weather_status

        changes = validate_facility_snapshots(payload["lake_thaw_losses"], canonical_key, hexes)
        for change in changes:
            site = change["before"]["hex_key"]
            if site is None or change["after"] is not None:
                raise ValueError("Lake thaw losses must remove counters from the map.")
            props = {"weather_zone": change.get("weather_zone")}
            old_ice = hex_weather_status(props, before["weather_state"], allow_pending_subzone=True).get("value") or {}
            new_ice = hex_weather_status(props, after["weather_state"], allow_pending_subzone=True).get("value") or {}
            if (old_ice.get("frozen_tier", 0) < 2 or "frozen_tier" not in new_ice or new_ice["frozen_tier"] >= 2):
                raise ValueError("Lake thaw losses require a recorded change from frozen to open water.")
        result["lake_thaw_losses"] = changes
    if "storm_barges" in payload:
        result["storm_barges"] = validate_offshore_storms(payload["storm_barges"], canonical_key, hexes)
    return result


def validate_subzone_weather_event(payload):
    from rules.weather import parse_climate_zone_parts, roll_subzone_weather

    before = validate_turn_state(payload["before_turn"])
    after = validate_turn_state(payload["after_turn"])
    roll = validate_roll(payload["roll"])
    code = payload["subzone"]
    if (not before["weather_determined"] or roll["roll_type"] != "1D10" or not code
            or parse_climate_zone_parts(code)[1] != code):
        raise ValueError("Record a climate subzone's 1D10 weather roll for this Game Turn.")
    expected = roll_subzone_weather(before["weather_state"], code, die_face=roll["faces"][0], roll_id=roll["roll_id"])
    if after != {**before, "weather_state": expected}:
        raise ValueError("Local weather does not match its recorded die.")
    return {"before_turn": before, "after_turn": after, "roll": roll, "subzone": code}


def validate_regional_ice_roll(row):
    from game.regional_ice import season
    from rules.sea_ice import REGIONAL_ICE_NAMES, seasonal_ice_allowance, seasonal_ice_dice

    turn = validate_turn_state(row["turn"])
    roll = validate_roll(row["roll"])
    region, direction = row.get("region"), row.get("direction")
    if (region not in REGIONAL_ICE_NAMES or direction not in ("advance", "retreat")
            or roll["roll_type"] != seasonal_ice_dice(region) or turn["game_turn"] != row.get("game_turn")
            or row.get("season") != season(region, turn["year"], turn["month"])
            or type(row.get("arctic_entry_confirmed")) is not bool
            or ("arctic_entry" in row and (region != "arctic" or direction != "advance"
                                           or row["arctic_entry"] not in ("on_map", "off_map")))
            or not isinstance(row.get("climate"), str) or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()):
        raise ValueError("Record the Game Turn, climate and printed boundary for the regional sea ice roll.")
    if (row.get("allowance"), row.get("unit")) != seasonal_ice_allowance(region, direction, turn["month"], roll["value"]):
        raise ValueError("The number of regional ice markers or rows must match the recorded roll.")
    return {**row, "turn": turn, "roll": roll}


def validate_regional_ice_apply(row, canonical_key=tuple, hexes=None):
    from rules.sea_ice import REGIONAL_ICE_NAMES

    if (row.get("region") not in REGIONAL_ICE_NAMES or row.get("direction") not in ("advance", "retreat")
            or type(row.get("game_turn")) is not int or row["game_turn"] < 1 or not isinstance(row.get("roll_id"), str)
            or type(row.get("allowance")) is not int or row.get("unit") not in ("markers", "rows")
            or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()
            or not isinstance(row.get("remainder_reason"), str) or not isinstance(row.get("markers"), list)):
        raise ValueError("Record the reviewed marker selection for the regional ice roll.")
    markers, names, sites = [], set(), {}
    for marker in row["markers"]:
        if (not isinstance(marker, dict) or not isinstance(name := marker.get("name"), str) or not name.strip()
                or name in names or not isinstance(marker.get("band"), str)
                or row["unit"] == "rows" and not marker["band"].strip()
                or not isinstance(marker.get("sites"), list) or not marker["sites"]):
            raise ValueError("Give each marker a distinct name, reviewed hexes and its row when required.")
        names.add(name)
        checked = []
        for record in marker["sites"]:
            site = field_site(record["site"], canonical_key, hexes)
            if site in sites or record.get("condition") not in ICE_CONDITIONS.get(record.get("surface"), {}) or record["condition"] == "open":
                raise ValueError("Sea ice markers must cover distinct water or coastal hexes.")
            sites[site] = record["condition"]
            checked.append({**record, "site": list(site)})
        markers.append({**marker, "sites": checked})
    used = len(markers) if row["unit"] == "markers" else len({marker["band"] for marker in markers})
    if used > row["allowance"] or used < row["allowance"] and not row["remainder_reason"].strip():
        raise ValueError("Select the rolled number of markers or rows, or record the limiting printed boundary.")
    losses = validate_facility_snapshots(row.get("counter_changes"), canonical_key, hexes)
    if any(row["direction"] != "retreat" or change["after"] is not None
           or sites.get(tuple(change["before"]["hex_key"])) not in FULL_ICE for change in losses):
        raise ValueError("Regional thaw can remove only ground counters on the thawing full ice.")
    return {**row, "markers": markers, "counter_changes": losses}


def validate_initiative_event(payload):
    checked = validate_turn_transition(payload)
    roll = payload.get("roll")
    if roll is not None:
        roll = validate_roll(roll)
        if roll["roll_type"] != "percentile":
            raise ValueError("Initiative requires percentile dice.")
    expected = apply_initiative_check(checked["before_turn"], roll["value"] if roll else None)
    if checked["after_turn"] != expected:
        raise ValueError("Initiative record does not match its turn order or roll.")
    if "evidence" in payload:
        required = initiative_required(initiative_rule(checked["before_turn"]), payload["evidence"])
        if required is None or required != (roll is not None):
            raise ValueError("Initiative roll does not match the confirmed location evidence.")
        checked["evidence"] = deepcopy(payload["evidence"])
    return {**payload, **checked, "roll": roll}


def counter_changes(entry):
    if entry["kind"] == "regional_ice_apply":
        return entry["payload"]["counter_changes"]
    if entry["kind"] == "weather_roll":
        payload = entry["payload"]
        return [*payload.get("lake_thaw_losses", []),
                *(change for storm in payload.get("storm_barges", {}).values()
                  for change in (*storm["counter_changes"], *storm.get("cargo_losses", ())))]
    if entry["kind"] == "naval_task_group":
        payload = entry["payload"]
        return [*payload["counter_changes"], *payload.get("storm_barges", {}).get("cargo_losses", ()),
                *payload.get("strategic_approach", {}).get("cargo_loss", {}).get("counter_changes", ()),
                *(change for storm in payload.get("offshore_storms", {}).values()
                  for change in (*storm["counter_changes"], *storm.get("cargo_losses", ())))]
    if entry["kind"] in (STRATEGIC_STRIKE, CARPET):
        return entry["payload"].get("counter_changes", [])
    if entry["kind"] == "combat_stavka":
        payload = entry["payload"]
        base = payload.get("decisive_base", {})
        losses = {row["unit_id"]: row["sp"] for row in base.get("replacement_losses", ())}
        changes = {row["unit_id"]: {**row, "sp": losses[row["unit_id"]]} for row in base.get("counter_changes", ())}
        for stage in payload["stages"]:
            for change in stage["counter_changes"]:
                uid = change["unit_id"]
                first = changes.get(uid, change)
                previous = to_fraction(changes.get(uid, {}).get("sp", 0))
                changes[uid] = {**change, "before": first["before"], "sp": str(previous + to_fraction(change["sp"]))}
        for change in payload.get("advances", ()):
            uid = change["unit_id"]
            changes[uid] = {**changes.get(uid, change), "after": change["after"]}
        return list(changes.values())
    if entry["kind"] == "stack_move":
        return [*entry["payload"]["counter_changes"], *entry["payload"].get("quartermaster_losses", ()),
                *entry["payload"].get("transport_losses", ())]
    if entry["kind"] in (*GROUND_MOVEMENT_EVENTS, *FACILITY_COUNTER_EVENTS, "air_transport", "air_supply"):
        return entry["payload"]["counter_changes"]
    if entry["kind"] in (FIELD_EVENT, FORMATION_EVENT, ENGINEERING_EVENT):
        return entry["payload"].get("counter_changes", [])
    if entry["kind"] == "turn_advance":
        return entry["payload"].get("norway_ssf_returns", [])
    if entry["kind"] in ("combat_advance", "combat_retreat", "combat_decisive"):
        payload = entry["payload"]
        changes = {change["unit_id"]: change for change in payload.get("counter_changes", [])}
        for change in payload.get("attacker_losses", {}).get("counter_changes", []):
            changes[change["unit_id"]] = change
        for advance in payload.get("advances", []):
            uid = advance["unit_id"]
            changes[uid] = {**advance, "before": changes.get(uid, advance)["before"]}
        return list(changes.values())
    if entry["kind"] == "supply_logistics":
        return entry["payload"].get("counter_changes", [])
    if entry["kind"] in ("combat_losses", "supply_collapse", "supply_batch", ORANIENBAUM_SUPPLY):
        return entry["payload"]["counter_changes"]
    if entry["kind"] == "ground_overrun":
        return entry["payload"]["counter_changes"]
    if entry["kind"] == "air_transfer":
        payload = entry["payload"]
        return [payload["counter_change"], payload["tow"]["glider"]] if payload.get("tow") else [payload["counter_change"]]
    if entry["kind"] in (OB_CAVALRY_DISBAND, OB_NOVEMBER_WITHDRAWAL):
        change = entry["payload"].get("counter_change")
        return [change] if change else []
    if entry["kind"] in ("replacement_rebuild", "motor_restore", OB_MECH_CONVERSION, OB_ENGINEER_CONVERSION):
        return [entry["payload"]["counter_change"]]
    if entry["kind"] in RAIL_EVENTS + WATER_EVENTS:
        change = entry["payload"].get("counter_change")
        return [change] if change else []
    return [entry, *entry.get("quartermaster_losses", ()), *entry.get("transport_losses", ())] if entry["kind"] in COUNTER_ACTIONS else []


def validate_water_event(kind, row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or row.get("side") not in ("axis", "allied"):
        raise ValueError("Invalid ferry action.")
    window = row.get("window")
    if not isinstance(window, list) or len(window) != 3 or not isinstance(window[2], str):
        raise ValueError("Invalid ferry action window.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    for field in ("service", "ruling"):
        if not isinstance(row.get(field), str) or not row[field].strip():
            raise ValueError("Record the ferry service and its reviewed conditions.")

    def key(raw, require_hex=True):
        if (not isinstance(raw, (list, tuple)) or len(raw) != 4
                or any(not isinstance(part, str) for part in raw[:2]) or any(type(part) is not int for part in raw[2:])):
            raise ValueError("Invalid ferry hex reference.")
        site = canonical_key(raw)
        if require_hex and hexes is not None and site not in hexes:
            raise ValueError("Ferry port is missing from the campaign.")
        return site

    if kind == WATER_DAMAGE:
        action, hits, nms = row.get("action"), row.get("hits"), row.get("nms")
        if (action not in ("hit", "repair_last", "order_replacement", "restore_service")
                or type(hits) is not int or not 1 <= hits <= 3 or type(nms) is not int or nms not in (1, 2)
                or (action == "hit" and window[2] not in ("movement_naval_segments", "pursuit_movement"))
                or (action != "hit" and window[2] not in ("initial_supply_and_events", "initial_administration"))):
            raise ValueError("Invalid ferry damage or repair action.")
        return row
    service_kind = row.get("kind")
    if service_kind not in WATER_KINDS:
        raise ValueError("Invalid ferry service type.")
    if kind == WATER_SERVICE:
        for field in ("theatre", "group"):
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise ValueError("Confirm a theatre and a common ferry route or navigable stretch.")
        for field in ("navigation_review", "heavy_allowed", "continental"):
            if type(row.get(field)) is not bool:
                raise ValueError("Invalid ferry service ruling.")
        if "derrick" in row and type(row["derrick"]) is not bool:
            raise ValueError("Invalid Small Port loading ruling.")
        if (service_kind in RAIL_FERRIES and row.get("gauge") not in GAUGES
                or service_kind not in RAIL_FERRIES and row.get("gauge") is not None):
            raise ValueError("A rail ferry needs a reviewed gauge.")
        if not isinstance(row.get("ends"), (list, tuple)) or len(row["ends"]) != 2:
            raise ValueError("A ferry service needs two ports.")
        ends = tuple(key(value) for value in row["ends"])
        path = row.get("path")
        if ends[0] == ends[1] or not isinstance(path, (tuple, list)) or not path:
            raise ValueError("Invalid ferry route.")
        if service_kind == "river_general":
            checked = []
            for pair in path:
                if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                    raise ValueError("River ferry paths must follow hexsides.")
                link = tuple(sorted(key(value, False) for value in pair))
                if link[0] == link[1] or checked and not set(checked[-1]).intersection(link):
                    raise ValueError("River hexsides must form one connected stretch.")
                checked.append(link)
            if ends[0] not in checked[0] or ends[1] not in checked[-1] or len(set(checked)) != len(checked):
                raise ValueError("The navigable stretch must connect both reviewed ports.")
        else:
            checked = [key(value, False) for value in path]
            if (checked[0], checked[-1]) != ends or len(set(checked)) != len(checked):
                raise ValueError("The ferry path must connect both reviewed ports.")
            if service_kind == "river_rail" and len(checked) != 2:
                raise ValueError("River rail ferries cross between opposite ports.")
        return {**row, "ends": ends, "path": tuple(checked)}

    phases = ("movement_naval_segments", "pursuit_movement") if service_kind in OPEN_WATER else ("movement_ground_and_air",)
    if window[2] not in phases or to_fraction(row.get("ferry_sp")) <= 0:
        raise ValueError("Invalid ferry window or transport load.")
    if service_kind in RAIL_FERRIES and type(row.get("start_ruling")) is not bool:
        raise ValueError("Record the rail ferry turn-start ownership evidence.")
    origin, destination = key(row.get("origin")), key(row.get("destination"))
    if origin == destination:
        raise ValueError("A ferry trip needs a different arrival port.")
    row = {**row, "origin": origin, "destination": destination}
    if kind == WATER_CARGO:
        validate_port_delivery(row, row, unloading=True)
        if (not isinstance(row.get("nation"), str)
                or not row["nation"] or ferry_load(row) != to_fraction(row["ferry_sp"])):
            raise ValueError("Invalid ferry stockpile transfer.")
        if service_kind in RAIL_FERRIES:
            networks = row.get("capacity_networks")
            if (row.get("stock_entrained") is not True or row.get("gauge") not in GAUGES
                    or not isinstance(networks, list) or len(networks) != 2 or not all(map(valid_network, networks))
                    or service_kind == "river_rail" and networks[0] != networks[1]
                    or not isinstance(row.get("capacity_nation"), str) or not row["capacity_nation"]
                    or to_fraction(row.get("capacity_sp")) != ferry_load(row)
                    or row.get("capacity_charges") != extend_journey([], networks)[1]):
                raise ValueError("Invalid rail ferry freight booking.")
        return row
    change = row.get("counter_change")
    if not isinstance(change, dict) or not isinstance(change.get("unit_id"), str):
        raise ValueError("Ferry movement needs a counter snapshot.")
    uid, before, after = change["unit_id"], change.get("before"), change.get("after")
    if any(not isinstance(unit, dict) or unit.get("unit_id") != uid for unit in (before, after)):
        raise ValueError("Ferry snapshots must reference the same counter.")
    if hexes is not None:
        before = restore_units([before], canonical_key, hexes)[uid]
        after = restore_units([after], canonical_key, hexes)[uid]
    if origin != key(before.get("hex_key")) or destination != key(after.get("hex_key")):
        raise ValueError("Ferry counter snapshots must match the service ports.")
    price = to_fraction(row.get("mp"))
    extra = to_fraction(row.get("bai_mp", 0))
    ferry_path = row.get("bai_ferry_path")
    if ferry_path is not None:
        if (service_kind not in OPEN_WATER or not isinstance(ferry_path, (tuple, list)) or len(ferry_path) < 2
                or key(ferry_path[0]) != origin or key(ferry_path[-1]) != destination
                or len({key(site, False) for site in ferry_path}) != len(ferry_path) or extra < 0):
            raise ValueError("Record interdiction on a connected open-water passenger route.")
        row["bai_ferry_path"] = [list(key(site, False)) for site in ferry_path]
    elif extra:
        raise ValueError("Record the ferry path when charging interdiction MPs.")
    pursuit = row.get("pursuit_handling") is True
    if pursuit and (window[2] != PURSUIT or service_kind not in OPEN_WATER):
        raise ValueError("Only an open-water crossing can book Pursuit handling MPs.")
    ground_window = window if pursuit else [*window[:2], "movement_ground_and_air"]
    prior = before.get("ground_movement", {})
    mode = after.get("ground_movement", {}).get("mode")
    modes = ("Pursuit", "Road Pursuit") if pursuit else ("Tactical", "Operational", "Administrative")
    if (row.get("ground_window") != ground_window or mode not in modes
            or prior.get("window") == ground_window and mode != prior["mode"]
            or bool(before.get("entrained")) != (service_kind in RAIL_FERRIES)):
        raise ValueError("The ferry does not match the counter's movement or entrainment state.")
    if row.get("positional_aa") is True:
        aa_rating = row.get("positional_aa_rating", 1)
        if (service_kind in RAIL_FERRIES or price != extra or type(aa_rating) is not int or aa_rating < 1
                or aa_rating != before.get("positional_aa_points", aa_rating)
                or to_fraction(row["ferry_sp"]) != Fraction(aa_rating, 4)
                or service_kind == "river_general" and (
                    type(row.get("river_sides")) is not int or not 1 <= row["river_sides"] <= 120
                    or row.get("printed_ma") != "1"
                )):
            raise ValueError("Invalid positional AA ferry load or R-row movement.")
    elif service_kind == "river_general":
        sides = row.get("river_sides")
        if type(sides) is not int or sides < 1 or price != 2 + river_mp(sides, row.get("printed_ma")):
            raise ValueError("Incorrect port or river movement cost.")
    elif (service_kind == "river_rail" and price not in (1, 2)) or (service_kind in OPEN_WATER and price != 2 + extra):
        raise ValueError("Incorrect ferry MP charge.")
    spent = to_fraction(prior["spent"]) if prior.get("window") == ground_window else 0
    mode_mp = price
    if "mode_mp" in row:
        mode_mp = to_fraction(row["mode_mp"])
        if mode_mp != price * MOVEMENT_MODE_MULTIPLIERS.get(mode, 1):
            raise ValueError("Incorrect proportional ferry MP charge.")
    expected = {**before, "hex_key": after["hex_key"], "stack_order": after["stack_order"],
                "ground_movement": {"window": ground_window, "mode": mode, "spent": str(spent + mode_mp)}}
    if service_kind in RAIL_FERRIES:
        gauge, networks = row.get("gauge"), row.get("capacity_networks")
        load = to_fraction(row.get("capacity_sp"))
        travel = before.get("rail_travel", {})
        current = travel.get("window") == ground_window
        previous = travel.get("networks", row.get("legacy_networks", [])) if current else []
        if (gauge not in GAUGES or travel.get("gauge", gauge) != gauge or load < 0
                or not isinstance(networks, list) or len(networks) != 2 or not all(map(valid_network, networks))
                or service_kind == "river_rail" and networks[0] != networks[1]
                or not isinstance(row.get("capacity_nation"), str) or not row["capacity_nation"]
                or previous and previous[-1] != networks[0]):
            raise ValueError("Review the rail ferry gauge, network and capacity booking.")
        journey, charges = extend_journey(previous, networks)
        if row.get("capacity_charges") != (charges if load else []):
            raise ValueError("The rail ferry booking does not match the continuous train route.")
        expected["rail_travel"] = {"gauge": gauge, "window": ground_window, "bank": travel["bank"] if current else 0,
                                   "networks": journey, "load_sp": str(load)}
    if after != expected:
        raise ValueError("Ferry movement changed unrelated counter data.")
    return {**row, "counter_change": {**change, "before": before, "after": after}}


def validate_soviet_rail_event(kind, row, key, canonical_key, hexes):
    window = row["window"]
    changes = validate_facility_snapshots([row.get("counter_change")], canonical_key, hexes)
    change = changes[0]
    before, after = change["before"], change["after"]
    if (row["side"] != "allied" or window[2] != SOVIET_RAIL_MOVEMENT or after is None
            or type(after.get("stack_order")) is not int or after["stack_order"] < 0):
        raise ValueError("Record Soviet rail relocation during the Allied Ground Movement substep.")
    start = key(before["hex_key"]) if before.get("hex_key") is not None else None
    finish = key(after["hex_key"]) if after.get("hex_key") is not None else None
    if kind == SOVIET_RAIL_TRANSFER:
        if ((start is None) == (finish is None) or row.get("gauge") != "broad" or row.get("capacity_nation") != "ussr"
                or type(row.get("points")) is not int or row["points"] <= 0
                or type(row.get("rate")) is not int or row["rate"] not in RAIL_POINTS):
            raise ValueError("Record one reviewed Soviet broad-gauge leg between the map and the interior.")
        mode = row.get("mode")
        prior = before.get("ground_movement", {})
        if mode not in ("Tactical", "Operational", "Administrative") or prior.get("window") == window and mode != prior.get("mode"):
            raise ValueError("The transfer must retain the current ground movement mode.")
        load = to_fraction(row.get("capacity_sp"))
        if load < 0:
            raise ValueError("The recorded rail load cannot be negative.")
        networks, journey, charges, mp, bank = transfer_rail_quote(before, window, row["rate"], row["points"], load)
        spending = mp * MOVEMENT_MODE_MULTIPLIERS[mode]
        expected = transfer_counter_result(before, window=window, site=finish, order=after["stack_order"], mode=mode,
                                           load=load, journey=journey, bank=bank, mp=spending)
        if networks != row.get("capacity_networks") or charges != row.get("capacity_charges"):
            raise ValueError("A Soviet strategic transfer charges the network where the train started.")
    else:
        operation, cost = row.get("operation"), row.get("rail_cost")
        interior, interior_cost = row.get("interior"), row.get("interior_cost", 0)
        goal = key(row.get("goal"))
        raw_path = row.get("path")
        if (operation not in ("entrain", "move", "arrive", "cancel") or row.get("factory_type") not in SOVIET_FACTORY_TYPES
                or type(cost) is not int or not isinstance(raw_path, list) or not raw_path
                or ((start is None or finish is None) and operation not in ("move", "arrive"))):
            raise ValueError("Record the Soviet factory, map destination or handoff, and evacuation step.")
        if interior is not None:
            if (operation != "entrain" or not isinstance(interior, dict)
                    or not valid_setup_location(location := interior.get("location"))
                    or location["kind"] != "holding" or location["hex_key"] is not None
                    or type(remaining := interior.get("remaining")) is not int or remaining <= 0 or remaining % 3):
                raise ValueError("Record a named off-map factory destination and triple rail distance.")
        path = [key(value) for value in raw_path]
        if ((path[0] != start if start is not None else path != [goal] or cost != interior_cost)
                or (finish is not None and path[-1] != finish) or len(set(path)) != len(path)
                or type(interior_cost) is not int or not 0 <= interior_cost <= cost or interior_cost % 3
                or operation in ("entrain", "cancel") and (len(path) != 1 or cost)
                or operation in ("move", "arrive") and (not cost or (len(path) == 1 and cost != interior_cost)
                                                       or cost - interior_cost < 3 * (len(path) - 1) or cost % 3)):
            raise ValueError("The factory route and triple rail costs must match the movement snapshots.")
        expected = factory_work_result(before, operation=operation, turn=window[0], goal=goal, site=path[-1],
                                       order=after["stack_order"], cost=cost, interior=interior, interior_cost=interior_cost)
    if "hex_key" in expected and expected["hex_key"] is not None and hexes is None:
        expected["hex_key"] = after["hex_key"]
    if after != expected:
        raise ValueError("The recorded Soviet rail move changes unrelated fields or disagrees with its cost.")
    return {**row, "counter_change": change}


def validate_rail_event(kind, payload, canonical_key=tuple, hexes=None):
    if not isinstance(payload, dict) or payload.get("side") not in ("axis", "allied"):
        raise ValueError("Invalid rail action.")
    window = payload.get("window")
    if not isinstance(window, list) or len(window) != 3 or not isinstance(window[2], str) or not window[2]:
        raise ValueError("Invalid rail action window.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    if not isinstance(payload.get("ruling"), str) or not payload["ruling"].strip():
        raise ValueError("Record the reviewed rail conditions and any player ruling.")

    def key(value):
        if (not isinstance(value, (list, tuple)) or len(value) != 4
                or not all(isinstance(part, str) for part in value[:2])
                or not all(type(part) is int for part in value[2:])):
            raise ValueError("Invalid rail hex.")
        canonical = canonical_key(value)
        if hexes is not None and canonical not in hexes:
            raise ValueError("Rail action references a missing campaign hex.")
        return canonical

    if kind in (SOVIET_RAIL_TRANSFER, SOVIET_FACTORY_EVACUATION):
        return validate_soviet_rail_event(kind, payload, key, canonical_key, hexes)

    if kind == SOVIET_RAIL_CAPTURE:
        date = payload.get("date")
        isolated, capture = payload.get("isolated_turn"), payload.get("capture_turn")
        if (payload["side"] != "axis" or payload.get("city") not in ("Major City", "Great City")
                or not isinstance(date, list) or len(date) != 3 or type(date[0]) is not int or date[0] < 1941
                or type(date[1]) is not int or not 1 <= date[1] <= 12 or date[2] not in ("I", "II")
                or type(isolated) is not int or type(capture) is not int or not 1 <= isolated < capture <= window[0]):
            raise ValueError("Record a full Game Turn isolated without a rail LOC before capture.")
        return {**payload, "site": list(key(payload.get("site")))}

    if kind == INVADED_RAIL_NETWORK:
        network, defender, raw = (payload.get(field) for field in ("network", "defender", "cities"))
        if (not valid_network(network) or not network.startswith("reviewed:")
                or not isinstance(defender, str) or defender not in CHART_NETWORKS or defender == CAPTURED_SOVIET_RAIL
                or payload["side"] == "axis" and defender == "ussr_on_map" or not isinstance(raw, list) or not raw):
            raise ValueError("Verify the complete list of railway cities for the invaded network.")
        cities = [key(value) for value in raw]
        if len(set(cities)) != len(cities):
            raise ValueError("List each railway city hex only once.")
        return {**payload, "cities": list(map(list, cities))}

    if kind == INVADED_RAIL_YARD:
        network, defender, invader, gauge = (payload.get(field) for field in ("network", "defender", "invader", "gauge"))
        raw_path, raw_sites = payload.get("path"), payload.get("sites")
        if (not valid_network(network) or not network.startswith("reviewed:")
                or not isinstance(defender, str) or defender not in CHART_NETWORKS or defender == CAPTURED_SOVIET_RAIL
                or not isinstance(invader, str) or invader == CHART_NETWORKS[defender][1]
                or gauge not in {chart[2] for name, chart in CHART_NETWORKS.items()
                                 if chart[1] == invader and name != CAPTURED_SOVIET_RAIL}
                or payload["side"] == "axis" and defender == "ussr_on_map"
                or not isinstance(payload.get("capture_id"), str) or not payload["capture_id"]
                or not isinstance(raw_path, list) or len(raw_path) < 2 or not isinstance(raw_sites, list)):
            raise ValueError("Record the invaded yard, opposing network, capture and reviewed railway.")
        invaded_yard_capacity(payload.get("city"), defender)
        site = key(payload.get("site"))
        path, sites = [key(value) for value in raw_path], [key(value) for value in raw_sites]
        if (path[-1] != site or site not in sites or not set(sites) <= set(path)
                or len(set(path)) != len(path) or len(set(sites)) != len(sites)):
            raise ValueError("The captured yard's route must end at that site and identify its assigned hexes.")
        return {**payload, "site": list(site), "path": list(map(list, path)), "sites": list(map(list, sites))}

    if kind == CAPACITY_EVENT:
        network, gauge, sites = (payload.get(field) for field in ("network", "gauge", "sites"))
        access = payload.get("access")
        if (not valid_network(network) or gauge not in GAUGES or not isinstance(sites, list)
                or (network in CHART_NETWORKS and CHART_NETWORKS[network][2] != gauge)
                or (access is not None and (not isinstance(access, str) or not access.strip()))):
            raise ValueError("Invalid railway network ruling.")
        sites = [key(site) for site in sites]
        if len(set(sites)) != len(sites):
            raise ValueError("A hex may be listed only once in a rail network ruling.")
        checked = {**payload, "sites": sites}
        for field in ("limit", "carry_in"):
            if payload.get(field) is not None:
                value = to_fraction(payload[field])
                if value < 0:
                    raise ValueError("Rail capacity and prior spending cannot be negative.")
                checked[field] = str(value)
        return checked

    operation = payload.get("operation") if kind == "rail_work" else "move"
    if operation in ("break", "repair"):
        payload = {**payload, "hex": key(payload.get("hex"))}
    elif operation in ("regauge", "bridge"):
        segment = payload.get("segment")
        if not isinstance(segment, (tuple, list)) or len(segment) != 3 or segment[2] not in RAIL_TYPES:
            raise ValueError("Rail work needs a reviewed line between adjacent hexes.")
        a, b = key(segment[0]), key(segment[1])
        if a == b or (operation == "regauge" and payload.get("gauge") not in GAUGES
                      or operation == "bridge" and payload.get("bridge") not in BRIDGE_RULINGS):
            raise ValueError("Invalid gauge or bridge ruling.")
        payload = {**payload, "segment": [a, b, segment[2]]}
    elif operation != "move":
        raise ValueError("Unknown rail work operation.")

    change = payload.get("counter_change")
    price = to_fraction(payload.get("mp"))
    if change is None:
        if operation not in ("break", "bridge") or price != 0:
            raise ValueError("This rail operation needs a counter and its MP spending.")
        return payload
    if (not isinstance(change, dict) or not isinstance(change.get("unit_id"), str)
            or not all(isinstance(change.get(field), dict) and change[field].get("unit_id") == change["unit_id"]
                       for field in ("before", "after"))):
        raise ValueError("Rail action snapshots must refer to one counter.")
    uid = change["unit_id"]
    before, after = change["before"], change["after"]
    if hexes is not None:
        before = restore_units([before], canonical_key, hexes)[uid]
        after = restore_units([after], canonical_key, hexes)[uid]
    mode = after.get("ground_movement", {}).get("mode")
    prior = before.get("ground_movement", {})
    current = prior.get("window") == window
    modes = ("Pursuit", "Road Pursuit") if window[2] == PURSUIT else ("Tactical", "Operational", "Administrative")
    if (price < 0 or current and mode != prior.get("mode") or mode not in modes
            or window[2] == PURSUIT and (operation != "break" or price != 1)):
        raise ValueError("Invalid rail action MP spending or movement mode. Only demolition can spend Pursuit MPs.")
        raise ValueError("Invalid rail action MP spending or movement mode.")
    mode_mp = price
    if "mode_mp" in payload:
        mode_mp = to_fraction(payload["mode_mp"])
        if operation != "move" or mode_mp != price * MOVEMENT_MODE_MULTIPLIERS[mode]:
            raise ValueError("Incorrect proportional railway MP charge.")
    expected = {**before, "ground_movement": {"window": window, "mode": mode,
                                             "spent": str((to_fraction(prior["spent"]) if current else 0) + mode_mp)}}
    if operation == "move":
        raw_path, links, points = (payload.get(field) for field in ("path", "lines", "points"))
        bai_levels = payload.get("bai_levels", [0] * len(points) if isinstance(points, (tuple, list)) else [])
        if (not isinstance(raw_path, (tuple, list)) or len(raw_path) < 2
                or not isinstance(links, (tuple, list)) or not isinstance(points, (tuple, list))
                or len(links) != len(raw_path) - 1 or len(points) != len(links)
                or any(kind not in RAIL_TYPES for kind in links)
                or not isinstance(bai_levels, list) or len(bai_levels) != len(points)
                or any(type(level) is not int or not 0 <= level <= 4 for level in bai_levels)
                or any(type(p) is not int or p - BAI_RAIL_COST[level] not in (1, 4) for p, level in zip(points, bai_levels))
                or window[2] != "movement_ground_and_air" or payload.get("gauge") not in GAUGES):
            raise ValueError("Invalid recorded rail route.")
        path = [key(value) for value in raw_path]
        if len(set(path)) != len(path) or path[0] != key(before["hex_key"]) or path[-1] != key(after["hex_key"]):
            raise ValueError("Rail route endpoints must match the counter snapshots.")
        rate, rail_only = payload.get("rate"), payload.get("rail_only")
        if (type(rate) is not int or rate not in RAIL_POINTS or type(rail_only) is not bool
                or rail_only and rate != RAIL_POINTS[0] or to_fraction(payload.get("capacity_sp")) < 0):
            raise ValueError("Invalid rail conversion rate.")
        travel = before.get("rail_travel", {})
        if before.get("entrained") and travel.get("gauge", payload["gauge"]) != payload["gauge"]:
            raise ValueError("The counter must detrain before switching gauges.")
        bank = travel["bank"] if before.get("entrained") and travel.get("window") == window else 0
        spent, remaining = rail_trip_cost(sum(points), rate, bank, rail_only)
        if spent != price:
            raise ValueError("Recorded rail MP spending does not match the journey.")
        next_travel = {"gauge": payload["gauge"], "window": window, "bank": remaining}
        if "capacity_networks" not in payload and any(
            field in payload for field in ("capacity_charges", "capacity_nation", "legacy_networks")
        ):
            raise ValueError("The recorded rail capacity evidence is incomplete.")
        if "capacity_networks" in payload:
            networks = payload["capacity_networks"]
            nation = payload.get("capacity_nation")
            if (not isinstance(networks, list) or len(networks) != len(path)
                    or not all(valid_network(item) and
                               (item not in CHART_NETWORKS or CHART_NETWORKS[item][2] == payload["gauge"])
                               for item in networks)
                    or not isinstance(nation, str) or not nation.strip()):
                raise ValueError("Invalid railway network evidence for the recorded route.")
            continuing = before.get("entrained") and travel.get("window") == window
            previous = travel.get("networks", []) if continuing else []
            if "legacy_networks" in payload:
                legacy = payload["legacy_networks"]
                if (not continuing or "networks" in travel or not isinstance(legacy, list) or not legacy
                        or not all(valid_network(item) for item in legacy) or legacy != compact_networks(legacy)
                        or legacy[-1] != networks[0]):
                    raise ValueError("Invalid capacity reconciliation for an earlier rail journey.")
                previous = legacy
            if previous and previous[-1] != networks[0]:
                raise ValueError("The rail network at the start differs from the current train's recorded network.")
            amount = to_fraction(payload["capacity_sp"])
            if previous and travel.get("load_sp") is not None and amount != to_fraction(travel["load_sp"]):
                raise ValueError("The train's capacity load changed during the journey.")
            journey, charges = extend_journey(previous, networks)
            if payload.get("capacity_charges") != (charges if amount else []):
                raise ValueError("The recorded network charges do not match the railway journey.")
            next_travel.update(networks=journey, load_sp=str(amount))
        expected.update(hex_key=after["hex_key"], stack_order=after["stack_order"], entrained=True,
                        rail_travel=next_travel)
        payload = {**payload, "path": path}
    else:
        site = key(before["hex_key"])
        repair_rate = {None: Fraction(1, 2), "Railway Engineer": Fraction(1, 4),
                       "Construction Engineer": Fraction(1, 2), "Combat Engineer": Fraction(1, 2)}
        repair_cost = repair_rate.get(payload.get("repair_engineer"))
        if operation == "repair" and repair_cost is not None:
            weather, mud = payload.get("repair_weather"), payload.get("repair_mud", False)
            if weather not in (None, "G", "P", "S") or type(mud) is not bool:
                raise ValueError("Review the rail break's weather and mud.")
            repair_cost = repair_cost * (2 if weather == "S" else 1) * (2 if mud else 1) + engineering_bai_cost(payload.get("bai_level", 0))
        if (operation == "break" and (price != 1 or site != payload["hex"])
                or operation == "repair" and (price != repair_cost or site != payload["hex"])
                or operation == "regauge" and (not price or site not in payload["segment"][:2])
                or operation == "bridge" or window[2] != "movement_ground_and_air" and not (window[2] == PURSUIT and operation == "break")):
            raise ValueError("Invalid work site, phase or MP charge for railway work.")
    if after != expected:
        raise ValueError("The rail action changed unrelated counter state.")
    return {**payload, "counter_change": {**change, "before": before, "after": after}}


def validate_foreign_aid(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict):
        raise ValueError("Invalid foreign aid record.")
    window = row.get("window")
    if (not isinstance(window, list) or len(window) != 3 or window[2] not in AID_PHASES
            or row.get("side") not in SIDES or row.get("operation") not in ("deliver", "activate", "release")
            or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()):
        raise ValueError("Review foreign aid in the owning Initial Phase.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    if row["operation"] != "deliver":
        if not isinstance(row.get("delivery_id"), str) or not row["delivery_id"]:
            raise ValueError("Select a prior foreign aid delivery.")
        return row
    fields = ("donor_nation", "recipient_nation", "manifest")
    if row.get("branch") != "fuel":
        fields += ("donor_service", "donor_theatre", "recipient_service", "recipient_theatre")
    if (any(not isinstance(row.get(key), str) or not row[key].strip() for key in fields)
            or row["donor_nation"] == row["recipient_nation"]
            or row.get("recipient_theatre") == NATIONAL_SRP_POOL
            or row.get("branch") not in AID_RATES or to_fraction(row.get("amount")) <= 0
            or row.get("mode") not in ("rail", "sea", "air")):
        raise ValueError("Record a positive aid delivery to the theatre of a different recipient nation.")
    if row["branch"] == "arp" and any(not isinstance(row.get(key), str) or not row[key].strip()
                                       for key in ("model", "donor_air_service", "recipient_air_service")):
        raise ValueError("Identify the ordinary ARP model and each air service.")
    site = field_site(row.get("site"), canonical_key, hexes)
    result = {**row, "site": list(site)}
    if row["branch"] == "fuel":
        result["origin_site"] = list(field_site(row.get("origin_site"), canonical_key, hexes))
    if row["mode"] == "rail":
        path = row.get("path")
        if not isinstance(path, list) or len(path) < 2:
            raise ValueError("Record the reviewed high-capacity rail route from the source.")
        path = [field_site(key, canonical_key, hexes) for key in path]
        if (path[-1] != site or len(set(path)) != len(path)
                or row["branch"] == "fuel" and list(path[0]) != result["origin_site"]):
            raise ValueError("The rail route must end at the recipient city without repeating hexes.")
        result["path"] = [list(key) for key in path]
    return result


def validate_strategic_map_action(kind, row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    if row.get("side") not in SIDES:
        raise ValueError("Recognize the side responsible for this strategic map action.")
    result = {**row, "counter_changes": changes}
    if kind == STRATEGIC_REVIEW:
        if changes:
            raise ValueError("Strategic map review records geography without changing counters.")
        if row.get("operation") == "approach":
            if not isinstance(row.get("base_id"), str) or not row["base_id"].strip():
                raise ValueError("Identify the reviewed strategic port with the approach hazard.")
            return result
        if row.get("operation") == "base":
            base = row.get("base")
            if (not isinstance(base, dict) or not isinstance(base.get("id"), str) or not base["id"].strip()
                    or not isinstance(base.get("zone"), str) or not base["zone"].strip()
                    or not valid_setup_location(location := base.get("location"))
                    or not isinstance(base.get("services"), list) or not base["services"]
                    or any(service not in BASE_TYPES for service in base["services"])
                    or len(set(base["services"])) != len(base["services"]) or base.get("owner") != row["side"]
                    or not isinstance(source := base.get("map_source"), dict)
                    or any(not isinstance(source.get(field), str) or not source[field].strip() for field in ("file", "edition"))
                    or type(source.get("segment")) is not int or source["segment"] < 1
                    or not isinstance(base.get("printed_reference"), str) or not base["printed_reference"].strip()):
                raise ValueError("Identify the strategic zone, published base, and its services.")
            if (xy := base.get("xy")) is not None and (not isinstance(xy, list) or len(xy) != 2
                                                     or any(type(part) is not int or part < 0 for part in xy)):
                raise ValueError("Use a location read from the original strategic artwork.")
            if "naval" in base["services"] and (
                    not isinstance(base.get("naval_exit"), str) or not base["naval_exit"].strip()):
                raise ValueError("Identify the port's printed sea-zone exit.")
            if location.get("hex_key") is not None:
                key = field_site(location["hex_key"], canonical_key, hexes)
                result["base"] = {**base, "location": {**location, "hex_key": list(key)}}
            return result
        if (row.get("operation") != "rail" or row.get("gauge") not in GAUGES
                or not isinstance(row.get("network"), str) or not valid_network(row["network"])
                or any(not isinstance(row.get(field), str) or not row[field].strip() for field in ("origin", "destination"))
                or row["origin"] == row["destination"]
                or any(type(row.get(field)) is not int or row[field] < 0 for field in ("high_hexes", "low_hexes"))
                or not (row["high_hexes"] + row["low_hexes"])):
            raise ValueError("Review a dated non-empty rail corridor and its network.")
        return result
    if len(changes) != 1:
        raise ValueError("Select one strategic-map counter.")
    before, after = changes[0]["before"], changes[0]["after"]
    if kind == STRATEGIC_SWITCH:
        base = row.get("base_id")
        needs_group_loss = not row.get("notified") and bool(before.get("naval_task_group"))
        if (not isinstance(base, str) or not base or type(row.get("notified")) is not bool
                or type(row.get("to_strategic")) is not bool
                or needs_group_loss != ("naval_group_loss" in row)
                or row["to_strategic"] == (before.get("strategic_display") == base)):
            raise ValueError("Record the other map and whether the transfer was notified.")
        if needs_group_loss:
            loss = row["naval_group_loss"]
            if (not isinstance(loss, dict) or loss.get("group_id") != before["naval_task_group"]
                    or before["hex_key"] is None or before.get("naval_port_work")
                    or loss.get("after") != docked_switch_survivors(loss.get("before"), changes[0]["unit_id"],
                                                                   before["hex_key"])):
                raise ValueError("Remove only the switching ship and keep the surviving group records.")
        expected = None
        if row["notified"]:
            expected = dict(before)
            if row["to_strategic"]:
                expected["strategic_display"] = base
            else:
                expected.pop("strategic_display", None)
        if after != expected:
            raise ValueError("A notified map switch preserves location, base and movement expenditure.")
        return result
    path = row.get("path")
    if (window[2] != "movement_ground_and_air" or not after or before.get("entrained")
            or row.get("mode") not in MOVEMENT_MODE_MULTIPLIERS or row.get("gauge") not in GAUGES
            or not isinstance(path, list) or len(path) < 2 or any(not isinstance(key, str) for key in path)
            or len(path) != len(set(path)) or type(row.get("points")) is not int or row["points"] <= 0
            or type(row.get("rail_only")) is not bool or not isinstance(row.get("capacity_nation"), str)
            or not row["capacity_nation"] or to_fraction(row.get("capacity_sp")) < 0):
        raise ValueError("Record a ground movement between reviewed strategic rail bases.")
    rate = strategic_rate(row.get("printed_ma"), rail_only=row["rail_only"])
    cost, _ = rail_spending(row["points"], rate, row["rail_only"], MOVEMENT_MODE_MULTIPLIERS[row["mode"]])
    prior = before.get("ground_movement") or {}
    spent = to_fraction(prior["spent"]) if prior.get("window") == window else Fraction(0)
    travel = after.get("off_map_location") or {"hex_key": after["hex_key"]}
    networks = row.get("capacity_networks")
    charges = row.get("capacity_charges")
    if (not isinstance(networks, list) or not networks or not isinstance(charges, list)
            or any(not isinstance(name, str) or not valid_network(name) for name in (*networks, *charges))
            or row.get("rate") != rate or to_fraction(row.get("mode_mp")) != cost
            or after != rail_transfer_result(before, window=window, base={"location": travel}, gauge=row["gauge"],
                                             order=after["stack_order"], mode=row["mode"], spent=spent + cost,
                                             load=row["capacity_sp"], networks=compact_networks(networks))):
        raise ValueError("Strategic rail snapshots must match the converted movement cost and arrival.")
    return result


def validate_replacement_event(kind, payload, canonical_key=tuple, hexes=None):
    if not isinstance(payload, dict):
        raise ValueError("Invalid ground replacement record.")
    if kind == REPLACEMENT_GROUP:
        posts = payload.get("posts")
        if not isinstance(posts, list) or len(posts) < 2:
            raise ValueError("A replacement group needs at least two reviewed casualties.")
        posts = [validate_replacement_event("replacement_post", row, canonical_key, hexes) for row in posts]
        if (len({(row["source_id"], row["unit_id"]) for row in posts}) != len(posts)
                or any((row["side"], row["player_turn"]) != (posts[0]["side"], posts[0]["player_turn"]) for row in posts)):
            raise ValueError("Post distinct casualties from the same side and Initial Phase in one group.")
        return {**payload, "side": posts[0]["side"], "player_turn": posts[0]["player_turn"], "posts": posts}
    fields = ("nation", "service", "ruling")
    if (kind != OB_NOVEMBER_WITHDRAWAL
            and (kind != OB_CAVALRY_DISBAND or payload.get("counter_change") is not None)):
        fields += ("theatre",)
    if kind == "replacement_donation":
        fields += ("recipient_nation", "recipient_service")
    elif kind in (SCHEDULED_SRP_RECEIPT, SRP_SHIPMENT, OB_CAVALRY_DISBAND, OB_MECH_CONVERSION,
                  OB_NOVEMBER_WITHDRAWAL, OB_ENGINEER_CONVERSION):
        fields += ("reference",)
    elif kind in ("motor_restore", FACTORY_SRP_PRODUCTION):
        fields += ("unit_id",)
    else:
        fields += ("source_id", "unit_id")
    for field in fields:
        if not isinstance(payload.get(field), str) or not payload[field].strip():
            raise ValueError(f"Ground replacement requires a recorded {field.replace('_', ' ')}.")
    validate_collapse_check({"player_turn": payload.get("player_turn"), "u3_rolls": 0})
    if payload.get("side") not in ("axis", "allied"):
        raise ValueError("Invalid replacement pool side.")
    if kind == FINNISH_EQUIPMENT_CAPTURE:
        attackers = payload.get("attacker_types")
        equipment_class = payload.get("equipment_class")
        equipment = FINNISH_EQUIPMENT.get(equipment_class) if isinstance(equipment_class, str) else None
        if (payload["nation"] != "finland" or payload["service"] != "finnish army"
                or not isinstance(attackers, dict) or not attackers
                or any(not isinstance(item, str) or not item for item in (*attackers, *attackers.values()))
                or equipment is None or replacement_amounts(payload.get("basis")) != {
                    **dict.fromkeys(BRANCHES, 0), "armour": equipment[0], "artillery": equipment[1]}):
            raise ValueError("Record the qualifying Finnish attack and the printed Soviet equipment credit.")
        return payload
    if kind == OB_CAVALRY_DISBAND:
        from rules.grand_campaign_arrivals import JULY_II_CAVALRY_DISBAND, JULY_II_DISBAND_REFERENCE, SOVIET_JULY_II

        change = payload.get("counter_change")
        before = change.get("before") if isinstance(change, dict) else None
        type_id = payload.get("type_id") or (before.get("type_id") if isinstance(before, dict) else None)
        if (tuple(receipt_date(payload.get("date"))) != SOVIET_JULY_II
                or (payload["side"], payload["nation"], payload["service"]) != ("allied", "soviet union", "red army")
                or not isinstance(type_id, str) or type_id not in JULY_II_CAVALRY_DISBAND
                or payload.get("theatre") == NATIONAL_SRP_POOL or payload["reference"] != JULY_II_DISBAND_REFERENCE):
            raise ValueError("Record the permanent July II disbanding of 6K or 36K.")
        if change is None and payload.get("theatre") is None:
            return payload
        if (not isinstance(before, dict) or before.get("type_id") != type_id
                or change.get("unit_id") != before.get("unit_id") or not change.get("unit_id")
                or "after" not in change or change["after"] is not None):
            raise ValueError("Credit theatre SRPs only when the disbanding removes a recorded on-map cavalry counter.")
        field_site(before.get("hex_key"), canonical_key, hexes)
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[change["unit_id"]]
        return {**payload, "counter_change": {**change, "before": before}}
    if kind == OB_NOVEMBER_WITHDRAWAL:
        from rules.grand_campaign_arrivals import NOVEMBER_I_POLICE, SOVIET_NOVEMBER_I, november_withdrawal_source
        from rules.sides import nationality_key

        type_id = payload.get("type_id")
        if not isinstance(type_id, str):
            raise ValueError("Record the Soviet counter being withdrawn.")
        service, reference = november_withdrawal_source(type_id)
        change = payload.get("counter_change")
        theatre = payload.get("theatre")
        paid = change is not None and type_id in NOVEMBER_I_POLICE
        valid_pool = (isinstance(theatre, str) and nationality_key(theatre) == theatre
                      and theatre not in ("", NATIONAL_SRP_POOL, "unknown"))
        if (tuple(receipt_date(payload.get("date"))) != SOVIET_NOVEMBER_I
                or (payload["side"], payload["nation"], payload["service"]) != ("allied", "soviet union", service)
                or payload["reference"] != reference or (not valid_pool if paid else theatre is not None)):
            raise ValueError("Record the November I withdrawal and a theatre pool for any police disbanding credit.")
        if change is None:
            return payload
        before = change.get("before") if isinstance(change, dict) else None
        if (not isinstance(before, dict) or before.get("type_id") != type_id
                or change.get("unit_id") != before.get("unit_id") or not change.get("unit_id")
                or "after" not in change or change["after"] is not None):
            raise ValueError("A November I withdrawal must remove the recorded counter.")
        field_site(before.get("hex_key"), canonical_key, hexes)
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[change["unit_id"]]
        return {**payload, "counter_change": {**change, "before": before}}
    if kind in (OB_MECH_CONVERSION, OB_ENGINEER_CONVERSION):
        from rules.grand_campaign_arrivals import (JULY_II_MECH_REFERENCE, JULY_II_MECH_SOURCES, JULY_II_MECH_TARGETS,
                                                  NOVEMBER_I_ENGINEER_REFERENCE, NOVEMBER_I_ENGINEERS,
                                                  REVERSIBLE_ENGINEERS, SOVIET_JULY_II, SOVIET_NOVEMBER_I)

        change = payload.get("counter_change")
        before, after = (change.get("before"), change.get("after")) if isinstance(change, dict) else (None, None)
        if ((payload["side"], payload["nation"], payload["service"]) != ("allied", "soviet union", "red army")
                or payload["theatre"] == NATIONAL_SRP_POOL or not isinstance(before, dict) or not isinstance(after, dict)
                or after.get("active_face") != "front" or not change.get("unit_id") or change["unit_id"] != before.get("unit_id")):
            raise ValueError("Record the published Soviet conversion and its counter change.")
        date = receipt_date(payload.get("date"))
        if kind == OB_MECH_CONVERSION:
            if (date < SOVIET_JULY_II or payload["reference"] != JULY_II_MECH_REFERENCE
                    or before.get("type_id") not in JULY_II_MECH_SOURCES or after.get("type_id") not in JULY_II_MECH_TARGETS):
                raise ValueError("Record a published July II conversion to a remaining semi-motorised rifle regiment.")
        else:
            battalion = payload.get("battalion_type")
            target = NOVEMBER_I_ENGINEERS.get(battalion) if isinstance(battalion, str) else None
            source_type = before.get("type_id")
            source_face = "front" if source_type == battalion else "back"
            if (date < SOVIET_NOVEMBER_I or payload["reference"] != NOVEMBER_I_ENGINEER_REFERENCE
                    or target is None or after.get("type_id") != target[1]
                    or (source_type != battalion and REVERSIBLE_ENGINEERS.get(source_type) != battalion)
                    or before.get("active_face", "unassigned") not in ("unassigned", source_face)
                    or payload["theatre"] == "unknown"):
                raise ValueError("Record the listed November engineer battalion and its matching regiment.")
        field_site(before.get("hex_key"), canonical_key, hexes)
        permitted = {"type_id", "name", "image_path", "active_face", "face_assignment"}
        if any(before.get(key) != after.get(key) for key in before.keys() | after.keys() if key not in permitted):
            raise ValueError("An on-map conversion must preserve the counter's other campaign state.")
        if "zoi" in payload:
            zoi = payload["zoi"]
            other_units = zoi.get("other_units") if isinstance(zoi, dict) else None
            if (not isinstance(other_units, list) or zoi.get("level") not in ("Full", "Reduced")
                    or any(not isinstance(row, dict) or not isinstance(row.get("unit_id"), str) or not row["unit_id"]
                           or row["unit_id"] == change["unit_id"] or to_fraction(row.get("srp")) <= 0 for row in other_units)
                    or len({row["unit_id"] for row in other_units}) != len(other_units)
                    or sum(to_fraction(row["srp"]) for row in other_units) < 2):
                raise ValueError("An enemy-ZOI conversion needs 2 SRP of other friendly non-support units.")
        if hexes is not None:
            uid = change["unit_id"]
            before = restore_units([before], canonical_key, hexes)[uid]
            after = restore_units([after], canonical_key, hexes)[uid]
        return {**payload, "counter_change": {**change, "before": before, "after": after}}
    if kind in (SCHEDULED_SRP_RECEIPT, SRP_SHIPMENT):
        quantities = replacement_amounts(payload.get("basis"))
        if not any(quantities.values()):
            raise ValueError("Enter a positive quantity in at least one SRP branch.")
        if quantities["heavy_armour"] and payload["nation"] != "germany":
            raise ValueError("Heavy Armour is a separate German replacement branch.")
        if kind == SCHEDULED_SRP_RECEIPT:
            if (payload["theatre"] != NATIONAL_SRP_POOL
                    or receipt_date(payload.get("due")) > receipt_date(payload.get("date"))):
                raise ValueError("Post only a due replacement schedule row to its national pool.")
            if "active_operations" in payload:
                page, expected = active_operations_srp(payload["nation"], payload["active_operations"])
                if (quantities != expected
                        or payload["reference"] != f"AX-REP p{page} {payload['nation']} monthly active operations"):
                    raise ValueError("The active-operations receipt must match the published monthly allowance.")
        else:
            if (payload["theatre"] == NATIONAL_SRP_POOL or payload.get("mode") not in ("rail", "sea", "air")
                    or type(payload.get("overseas")) is not bool
                    or payload["mode"] == "sea" and not payload["overseas"]
                    or payload["overseas"] and (not isinstance(payload.get("terminal_id"), str)
                                                or not payload["terminal_id"].strip())
                    or not payload["overseas"] and payload.get("terminal_id") is not None):
                raise ValueError("Record the reviewed transport mode and any required overseas port terminal.")
            if payload["overseas"]:
                payload = {**payload, "site": list(field_site(payload.get("site"), canonical_key, hexes))}
        return payload
    if payload["theatre"] == NATIONAL_SRP_POOL and kind != FACTORY_SRP_PRODUCTION:
        raise ValueError("National SRPs must be shipped to a theatre before spending or donation.")
    if kind == DEAD_PILE_TRANSFER:
        origin = payload.get("from_theatre")
        if not isinstance(origin, str) or not origin.strip() or origin in (payload["theatre"], NATIONAL_SRP_POOL):
            raise ValueError("Transfer the dead pile entry between different theatres.")
        return payload
    if kind == FACTORY_SRP_PRODUCTION:
        date = payload.get("date")
        captured = "capture_id" in payload
        if (not isinstance(date, list) or len(date) != 3 or type(date[0]) is not int or date[0] < 1941
                or type(date[1]) is not int or not 1 <= date[1] <= 12 or date[2] not in ("I", "II")
                or type(payload.get("don_shortfall", False)) is not bool
                or to_fraction(payload.get("basis")) <= 0 or to_fraction(payload.get("credit")) < 0):
            raise ValueError("Record a ground factory, calendar date, and verified production capacity.")
        ground_factory_credits(payload)
        if captured:
            axis = payload["side"] == "axis"
            if (payload["theatre"] != NATIONAL_SRP_POOL
                    or (axis and (payload["nation"], payload["service"]) != ("germany", "german army"))
                    or (not axis and (payload["side"], payload["nation"]) != ("allied", "soviet union"))
                    or not isinstance(payload["capture_id"], str) or not payload["capture_id"]
                    or (axis and payload.get("don_shortfall"))):
                raise ValueError("Link the recovered factory to its current owner's national production record.")
            return validate_recovered_factory_route(payload, canonical_key)
        if (payload["side"], payload["nation"]) != ("allied", "soviet union"):
            raise ValueError("Record a Soviet factory or a linked captured factory.")
        if payload.get("site") is not None:
            payload = {**payload, "site": list(field_site(payload["site"], canonical_key, None))}
        if payload.get("factory_mark"):
            if payload["theatre"] != NATIONAL_SRP_POOL:
                raise ValueError("Track Heavy Armour output in the national pool or retain it at the isolated factory.")
            if payload.get("isolated_since") is None:
                route = payload.get("rail_path")
                if not isinstance(route, list) or not route:
                    raise ValueError("Record the high-capacity railway from the National Supply Source.")
                keys = [field_site(key, canonical_key, None) for key in route]
                if len(set(keys)) != len(keys) or list(keys[-1]) != payload.get("site"):
                    raise ValueError("The reviewed railway must end at the Heavy Armour factory without repeating hexes.")
                payload = {**payload, "rail_path": [list(key) for key in keys]}
            elif "rail_path" in payload:
                raise ValueError("An isolated Heavy Armour factory cannot use a live railway.")
        return payload
    if kind == "replacement_donation":
        if payload["nation"] == payload["recipient_nation"]:
            raise ValueError("A donation must go to a different friendly nation.")
        donation_amounts(payload)
        return payload
    if kind == "replacement_post":
        if type(payload.get("replaceable")) is not bool or type(payload.get("penal")) is not bool:
            raise ValueError("Review the order of battle and any Penal return before posting.")
        combat_credit(payload.get("basis"), payload.get("mode"), payload.get("divisor"),
                      payload.get("share"), payload.get("disposition"))
        return payload
    if kind == "motor_restore":
        change = payload.get("counter_change")
        uid = payload["unit_id"]
        if not isinstance(change, dict) or change.get("unit_id") != uid or payload["side"] != "axis":
            raise ValueError("Restoring trucks needs a de-motorised Axis counter.")
        before, after = change.get("before"), change.get("after")
        if (not isinstance(before, dict) or not before.get("demotorised") or before.get("unit_id") != uid
                or after != {key: value for key, value in before.items() if key != "demotorised"}
                or to_fraction(payload.get("armour_value")) <= 0):
            raise ValueError("Restoring motorisation needs a positive reviewed Armour SRP value and preserves unrelated state.")
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[uid]
            after = restore_units([after], canonical_key, hexes)[uid]
        return {**payload, "counter_change": {**change, "before": before, "after": after}}
    change = payload.get("counter_change")
    if not isinstance(change, dict) or change.get("unit_id") != payload["unit_id"]:
        raise ValueError("Rebuild must change the counter from the recorded loss.")
    payload, after, final = validate_arrival_change(payload, change, payload["player_turn"], "Ground unit", canonical_key, hexes)
    before = change.get("before")
    for snapshot in (before, after):
        if snapshot is not None and (not isinstance(snapshot, dict) or snapshot.get("unit_id") != payload["unit_id"]):
            raise ValueError("Invalid ground replacement counter snapshot.")
    if (not after or not after.get("hex_key") or after == before
            or after.get("active_face") not in ("front", "back")
            or (before and (before["hex_key"] != after["hex_key"] or before["type_id"] != after["type_id"]))):
        raise ValueError("A rebuilt counter needs a reviewed face and a legal placement.")
    step = payload.get("step")
    if step not in ("dead_to_full", "dead_to_reduced", "reduced_to_full", "penal_return") or (
        (before is not None) != (step == "reduced_to_full")
    ):
        raise ValueError("Rebuild type does not match its counter state.")
    if payload["source_id"] == CARRIED_REDUCED and (
            step != "reduced_to_full" or any(before.get(field) != after.get(field)
                                             for field in before.keys() | after.keys()
                                             if field not in ("image_path", "active_face", "face_assignment"))):
        raise ValueError("A carried reduced formation rebuild changes only its face.")
    if step != "penal_return":
        rebuild_cost(payload.get("basis"), step, payload.get("heavy"), payload.get("heavy_class"), payload["nation"])
    elif "local_factory_draws" in payload:
        raise ValueError("Penal returns do not debit factory output.")
    if hexes is not None:
        uid = change["unit_id"]
        before = restore_units([before], canonical_key, hexes)[uid] if before else None
    payload = validate_factory_draw_routes(payload, canonical_key, hexes)
    return {**payload, "counter_change": {**change, "before": before, "after": final}}


def arko_replacement_losses(entries):
    """Project an eliminated Arko into its held battalions for Rule 14.A.3.c."""
    active, result = {}, {}
    legacy_posts = {(row["source_id"], row["unit_id"]) for entry in entries for row in combat_loss_posts(entry)}
    for entry in entries:
        kind = entry["kind"]
        if kind == FORMATION_EVENT:
            row = entry["payload"]
            uid = row["formation"]
            if row["operation"] == "assemble_arko":
                active[uid] = row
            elif row["operation"] == "disassemble_arko":
                active.pop(uid, None)
        if not active:
            continue
        for loss in counter_changes(entry):
            host = loss["unit_id"]
            if host not in active or loss["after"] is not None or loss["before"] is None:
                continue
            assembly = active.pop(host)
            if loss["before"].get("active_face") != "back" or (
                    (entry["action_id"], host) in legacy_posts and not assembly.get("component_replacements")):
                continue
            before = loss["before"]
            projected = []
            for member in assembly["counter_changes"]:
                saved = dict(member["before"])
                saved.update(hex_key=before["hex_key"])
                saved.pop("ground_movement", None)
                for field in ("ground_supply", "supply_marker"):
                    saved.pop(field, None)
                    if field in before:
                        saved[field] = before[field]
                projected.append({"unit_id": member["unit_id"], "before": saved, "after": None, "arko_host": host})
            result.setdefault(entry["action_id"], {})[host] = projected
    return result


def replacement_casualty_changes(entry, arko):
    if entry["kind"] == "move":
        return entry.get("transport_losses", [])
    if entry["kind"] == "stack_move":
        return entry["payload"].get("transport_losses", [])
    snapshots = entry["payload"]["friendly_losses"] if entry["kind"] == CARPET else counter_changes(entry)
    projected = arko.get(entry.get("action_id"), {})
    return [member for change in snapshots for member in projected.get(change["unit_id"], (change,))]


def replacement_loss_window(entry):
    if entry["kind"] == "move":
        return entry["after"]["ground_movement"]["window"][:2]
    row = entry["payload"]
    if "before_turn" not in row:
        window = row.get("window") or row.get("player_turn")
        if window:
            return window[:2]
    return casualty_window(entry)


def replacement_disposition(entry, uid):
    if finnish_internment(entry):
        return "interned"
    if entry["kind"] not in (*LOSS_ACTIONS, PARTISAN_ALLOCATION, "convoy_engagement", "amphibious_evacuation", SUBMARINE_PATROL,
                             "naval_task_group"):
        return "annihilated"
    return loss_disposition(entry, uid)


def terminal_loss_changes(entry):
    kind = entry["kind"]
    if kind == TERMINAL_TRANSIT and entry["payload"]["operation"] != "lost":
        return ()
    if kind not in (*LOSS_ACTIONS, "move", "stack_move", "combat_advance", "convoy_engagement", "naval_task_group",
                    "supply_collapse", "weather_roll", QM_WEATHER_LOSSES, PARTISAN_ALLOCATION, SUBMARINE_PATROL, TERMINAL_TRANSIT,
                    SUPPLY_TERMINAL_CAPTURE):
        return ()
    changes = [*counter_changes(entry), *replacement_casualty_changes(entry, {})]
    if kind == "move":
        changes.extend(entry.get("quartermaster_losses", ()))
    return tuple(change for change in changes if change["before"] and change["after"] is None)


def terminal_losses(entries):
    losses = {}
    for entry in entries:
        if entry["kind"] in LOGISTICS_REPLACEMENTS:
            row = entry["payload"]
            change = row["counter_changes"][0]
            uid = change["unit_id"]
            losses.pop(uid, None)
            if change["after"] is None:
                losses[uid] = entry, arrival_counter(row, change)
        for change in terminal_loss_changes(entry):
            losses[change["unit_id"]] = entry, change["before"]
    return losses


def replacement_history(entries):
    """Reconstruct exact theatre balances and the reviewed dead/reduced records."""
    if any(entry["kind"] == REPLACEMENT_GROUP for entry in entries):
        expanded = []
        for entry in entries:
            if entry["kind"] == REPLACEMENT_GROUP:
                expanded.extend({**entry, "kind": "replacement_post", "payload": row}
                                for row in combat_loss_posts(entry))
            else:
                expanded.append(entry)
        entries = expanded
    balances, posts, rebuilt = {}, {}, {}
    sources = {}
    arko = arko_replacement_losses(entries)
    factory_turns, reviewed_factory_marks = set(), {}
    scheduled_receipts, shipments, ob_disbands, ob_targets = set(), set(), set(), set()
    finnish_claims = set()
    pending_conversion_credit = []
    pending_infantry_credit = []
    aid_deliveries, aid_references = {}, set()
    baku_capture = None
    soviet_ledger = SovietCampaignLedger()
    ownership_sources, manpower_claims, formations = {}, set(), set()
    closed_nations = set()
    defections = {}
    captured_equipment, evacuation_sources = [], {}

    def evacuation_credit(scope, values, game_turn):
        if (scope[1] in closed_nations or replacement_barred(defections, scope[1], scope[0], game_turn)):
            return False
        pool = balances.setdefault(scope, dict.fromkeys(BRANCHES, to_fraction(0)))
        for branch, amount in values.items():
            pool[branch] += to_fraction(amount)
        return True

    def pay(pool, row, prior):
        cost = rebuild_cost(row["basis"], row["step"], row["heavy"], row["heavy_class"], row["nation"])
        cost = charge_isolated_factory(prior, row, cost)
        if any(cost[branch] > pool[branch] for branch in BRANCHES):
            raise ValueError("This theatre pool has insufficient SRPs in the required branches.")
        for branch in BRANCHES:
            pool[branch] -= cost[branch]

    for index, entry in enumerate(entries):
        kind = entry["kind"]
        if kind in LOGISTICS_REPLACEMENTS:
            row = entry["payload"]
            restored = arrival_counter(row, row["counter_changes"][0])
            prior = terminal_losses(entries[:index]).get(restored["unit_id"])
            if (not prior or row["loss_id"] != prior[0]["action_id"]
                    or any(restored.get(key) != prior[1].get(key) for key in ("type_id", "name"))):
                raise ValueError("Replace only the recorded lost counter, once for each loss.")
            if row["nation"] in closed_nations or replacement_barred(defections, row["nation"], row["side"], row["window"][0]):
                raise ValueError("The owning nation's replacement rules suspend this Armour pool.")
            scope = tuple(row[key] for key in ("side", "nation", "service", "theatre"))
            pool = balances.get(scope)
            cost = motorised_qm_replacement_cost(row["rating"]) if kind == QM_REPLACEMENT else 1
            if not pool or pool["armour"] < cost:
                raise ValueError("The selected theatre has insufficient Armour SRPs for the replacement.")
            pool["armour"] -= cost
            continue
        if kind == ARP_INFANTRY_CONVERSION:
            row = entry["payload"]
            scope = row["side"], row["nation"], row["ground_service"], row["theatre"]
            pending_infantry_credit.append((row["player_turn"][0] + 2, scope, row["infantry_srp"]))
            continue
        if kind == "turn_advance" and pending_infantry_credit:
            state = entry["payload"]["after_turn"]
            if not state["at_game_turn_start"] and current_substep(state)["substep_id"] == INITIAL_SUPPLY:
                side, turn = phasing_side(state), state["game_turn"]
                still_pending = []
                for due, scope, amount in pending_infantry_credit:
                    if scope[0] != side or due > turn or not evacuation_credit(scope, {"infantry": amount}, turn):
                        still_pending.append((due, scope, amount))
                pending_infantry_credit = still_pending
        if kind == "turn_advance" and pending_conversion_credit:
            state = entry["payload"]["after_turn"]
            if (phasing_side(state) == "allied" and not state["at_game_turn_start"]
                    and current_substep(state)["substep_id"] == "initial_administration"):
                for available_turn, scope in pending_conversion_credit:
                    if available_turn <= state["game_turn"]:
                        pool = balances.setdefault(scope, dict.fromkeys(BRANCHES, Fraction(0)))
                        pool["armour"] += Fraction(1, 2)
                pending_conversion_credit = [item for item in pending_conversion_credit if item[0] > state["game_turn"]]
        if kind == "turn_advance" and captured_equipment:
            current_turn = entry["payload"]["after_turn"]["game_turn"]
            matured = [row for row in captured_equipment if row["available_turn"] <= current_turn]
            for row in matured:
                scope = tuple(row[field] for field in ("side", "nation", "service", "theatre"))
                evacuation_credit(scope, row["recovered"], current_turn)
            captured_equipment = [row for row in captured_equipment if row["available_turn"] > current_turn]
        if kind == EVACUATION:
            row = entry["payload"]
            current_turn = row["window"][0]
            if row["operation"] == "embark":
                evacuation_sources[row["reference"]] = entry
            elif row["operation"] == "capture" and any(replacement_amounts(row["recovered"]).values()):
                captured_equipment.append(row)
            elif row["operation"] == "arrive":
                cargo = row["cargo"]
                scope = (row["side"], cargo["nation"], cargo["service"], row["theatre"])
                values = {branch: share * to_fraction(cargo["sp"]) for branch, share in validate_srp_cargo(cargo).items()}
                if not evacuation_credit(scope, values, current_turn):
                    continue
                source = evacuation_sources.get(row["reference"])
                if source is None:
                    raise ValueError("The evacuation arrival has no embarkation record.")
                change = source["payload"]["counter_changes"][0]
                sources[source["action_id"]] = source
                posts[(source["action_id"], change["unit_id"])] = (
                    {**dict(zip(("side", "nation", "service", "theatre"), scope)), "player_turn": row["window"][:2],
                     "source_id": source["action_id"], "unit_id": change["unit_id"], "replaceable": True, "penal": False}, change)
        if kind in DEFECTION_NAMES and entry["payload"].get("result") == "defected":
            names = DEFECTION_NAMES[kind]
            defections.update(dict.fromkeys(names, entry["payload"]["window"][0]))
            for scope in [scope for scope in balances if scope[1] in names]:
                del balances[scope]
        if kind == NATIONAL_SURRENDER:
            row = entry["payload"]
            if nation := closed_replacement_nation(row):
                for scope in [scope for scope in balances if scope[1] == nation]:
                    del balances[scope]
                if row["terms"]["policy"] == "finnish_armistice":
                    closed_nations.add(nation)
        if kind == "naval_cargo":
            row = entry["payload"]
            cargo = row["cargo"]
            if cargo["kind"] == "srp":
                if cargo["nation"] in closed_nations:
                    raise ValueError("The armistice closed this nation's replacement pools.")
                if replacement_barred(defections, cargo["nation"], row["side"], row["window"][0]):
                    raise ValueError("That national replacement pool is suspended after defection.")
                scope = (row["side"], cargo["nation"], cargo["service"], row["theatre"])
                pool = balances.setdefault(scope, dict.fromkeys(BRANCHES, to_fraction(0)))
                for branch, share in validate_srp_cargo(cargo).items():
                    pool[branch] += to_fraction(cargo["sp"]) * share
        if kind == GUARDS_FORMATION:
            row = entry["payload"]
            recipe = row["recipe"]
            if recipe in formations:
                raise ValueError("This dated Guards formation entry was already used.")
            formations.add(recipe)
            spec = SOVIET_FORMATIONS[recipe]
            for branch in ("artillery", "infantry"):
                cost = to_fraction(spec.get(branch, "0"))
                if not cost:
                    continue
                scope = ("allied", "soviet union", "red army", row["theatre"])
                pool = balances.setdefault(scope, dict.fromkeys(BRANCHES, to_fraction(0)))
                if pool[branch] < cost:
                    raise ValueError(f"The selected Red Army pool needs {cost} {branch.title()} SRP.")
                pool[branch] -= cost
        for change in ownership_changes(entry):
            site = tuple(change["key"])
            ownership_sources[site] = (entry["action_id"], change["before"], change["after"])
        if kind == GUARDS_CONVERSION and entry["payload"]["target"] == "1M":
            row = entry["payload"]
            scope = ("allied", "soviet union", "red army", row["theatre"])
            pool = balances.setdefault(scope, dict.fromkeys(BRANCHES, to_fraction(0)))
            pool["armour"] += row["armour"]
        if kind == SOVIET_MANPOWER:
            row = entry["payload"]
            site = tuple(row["site"])
            if row["kind"] == "Partisan":
                stamp = ("band", row["counter_changes"][0]["unit_id"])
            else:
                stamp = ("site", site)
                if ownership_sources.get(site) != (row["source_id"], "axis", "allied"):
                    raise ValueError("Liberation manpower requires the latest Axis-to-Allied ownership change.")
            if stamp in manpower_claims:
                raise ValueError("This partisan band or liberated hex already posted Soviet manpower.")
            manpower_claims.add(stamp)
            scope = ("allied", "soviet union", row["service"], row["theatre"])
            pool = balances.setdefault(scope, dict.fromkeys(BRANCHES, to_fraction(0)))
            pool["infantry"] += to_fraction(row["credit"])
        if kind == BAKU_LOSS:
            baku_capture = entry["payload"]["window"][0]
        if kind == SOVIET_CAMPAIGN_REVIEW:
            soviet_ledger.apply(entry["payload"])
        if (kind in LOSS_ACTIONS or finnish_internment(entry) or cargo_replacement_losses(entry) or entry.get("action_id") in arko
                or kind == "move" and entry.get("transport_losses") or kind == "stack_move" and entry["payload"].get("transport_losses")):
            sources[entry["action_id"]] = entry
        if kind == FOREIGN_AID:
            row = entry["payload"]
            aid = apply_aid(aid_deliveries, aid_references, entry)
            delivery = row["operation"] == "deliver"
            involved = (aid["donor_nation"], aid["recipient_nation"]) if delivery else (aid["recipient_nation"],)
            if any(nation in closed_nations or replacement_barred(defections, nation, aid["side"], row["window"][0])
                   for nation in involved):
                raise ValueError("The applicable national rules close or suspend this aid pool.")
            if aid["branch"] == "fuel":
                continue
            scope = aid_scope(aid, "donor" if delivery else "recipient")
            amount, infantry = aid_quantity(aid)
            pool = balances.setdefault(scope, dict.fromkeys(BRANCHES, Fraction(0)))
            branch = aid["branch"]
            if delivery:
                if branch != "arp":
                    if pool[branch] < amount:
                        raise ValueError("The donor has insufficient SRPs in the selected branch.")
                    pool[branch] -= amount
                pool["infantry"] += infantry
            elif row["operation"] == "activate":
                if pool["infantry"] < infantry:
                    raise ValueError("The recipient has insufficient Infantry SRPs to activate this aid.")
                pool["infantry"] -= infantry
            elif branch != "arp":
                pool[branch] += amount
            continue
        if kind not in (*REPLACEMENT_ACTIONS, "infantry_air_stock"):
            continue
        row = entry["payload"]
        if kind == OB_MECH_CONVERSION:
            change = row["counter_change"]
            source, target = change["before"]["type_id"], change["after"]["type_id"]
            if source in ob_disbands or target in ob_targets:
                raise ValueError("Each mechanised division and rifle regiment can be used by the conversion orders only once.")
            ob_disbands.add(source)
            ob_targets.add(target)
            scope = tuple(row[field] for field in ("side", "nation", "service", "theatre"))
            pending_conversion_credit.append((row["player_turn"][0] + 1, scope))
            continue
        if kind in (OB_CAVALRY_DISBAND, OB_NOVEMBER_WITHDRAWAL):
            type_id = ob_retirement_type(row)
            if type_id in ob_disbands:
                raise ValueError("This counter's permanent disbanding or withdrawal was already recorded.")
            ob_disbands.add(type_id)
            if row.get("counter_change") and row.get("theatre"):
                scope = tuple(row[field] for field in ("side", "nation", "service", "theatre"))
                pool = balances.setdefault(scope, dict.fromkeys(BRANCHES, Fraction(0)))
                pool["infantry"] += Fraction(3, 2)
                if kind == OB_CAVALRY_DISBAND:
                    pool["armour"] += Fraction(1, 2)
            continue
        scope = tuple(row[field] for field in ("side", "nation", "service", "theatre"))
        if any(replacement_barred(defections, nation, scope[0], row["player_turn"][0])
               for nation in (scope[1], row.get("recipient_nation"))):
            raise ValueError("National replacements are unavailable until the six-Game-Turn defection suspension ends.")
        if scope[1] in closed_nations or row.get("recipient_nation") in closed_nations:
            raise ValueError("Finnish ground replacements cease after the mutual armistice.")
        pool = balances.setdefault(scope, dict.fromkeys(BRANCHES, to_fraction(0)))
        if kind == FINNISH_EQUIPMENT_CAPTURE:
            stamp = row["source_id"], row["unit_id"]
            source = sources.get(stamp[0])
            evidence = finnish_equipment_source(source, stamp[1])
            if (not evidence or stamp in finnish_claims or set(row["attacker_types"]) != set(evidence[1])
                    or phasing_side(source["payload"]["before_turn"]) != row["side"]
                    or row["player_turn"][0] <= casualty_window(source)[0]):
                raise ValueError("Claim each isolated Soviet defender once, from the next Game Turn after the Finnish attack.")
            finnish_claims.add(stamp)
            for branch, value in replacement_amounts(row["basis"]).items():
                pool[branch] += value
            continue
        if kind == OB_ENGINEER_CONVERSION:
            source = row["battalion_type"]
            target = row["counter_change"]["after"]["type_id"]
            if source in ob_disbands or target in ob_targets:
                raise ValueError("This engineer battalion has already converted.")
            cost = Fraction(1, 2)
            if pool["infantry"] < cost:
                raise ValueError("This theatre pool needs ½ Infantry SRP for the engineer conversion.")
            pool["infantry"] -= cost
            ob_disbands.add(source)
            ob_targets.add(target)
            continue
        if kind == SCHEDULED_SRP_RECEIPT:
            stamp = scope[1], tuple(row["due"][:2]), " ".join(row["reference"].casefold().split())
            if stamp in scheduled_receipts:
                raise ValueError("This schedule row was already received for that date and nation.")
            scheduled_receipts.add(stamp)
            for branch, value in replacement_amounts(row["basis"]).items():
                pool[branch] += value
            continue
        if kind == SRP_SHIPMENT:
            stamp = scope[1], " ".join(row["reference"].casefold().split())
            if stamp in shipments:
                raise ValueError("This transport manifest was already credited.")
            shipments.add(stamp)
            national = balances.get((*scope[:3], NATIONAL_SRP_POOL), {})
            values = replacement_amounts(row["basis"])
            if any(value > national.get(branch, 0) for branch, value in values.items()):
                raise ValueError("The national pool has insufficient SRPs for this shipment.")
            for branch, value in values.items():
                national[branch] -= value
                pool[branch] += value
            continue
        if kind == FACTORY_SRP_PRODUCTION:
            validate_factory_supply_history(entries[:index], row)
            uid, mark = row["unit_id"], row.get("factory_mark")
            if uid in reviewed_factory_marks and mark != reviewed_factory_marks[uid]:
                raise ValueError("Keep the factory's recorded Heavy Armour specialization.")
            if mark:
                reviewed_factory_marks[uid] = mark
            stamp = uid, row["player_turn"][0]
            if stamp in factory_turns:
                raise ValueError("This factory's production was already posted for the Game Turn.")
            if "capture_id" in row:
                validate_recovered_factory_context(entries[:index], row, row["factory_type"])
                if any(key in ownership_sources and ownership_sources[key][2] != row["side"]
                       for key in map(tuple, row.get("rail_path", [row["site"]]))):
                    raise ValueError("The recovered factory railway must remain in friendly territory.")
            if row["side"] == "axis":
                credit = to_fraction(row["basis"])
            else:
                if mark and any(key in ownership_sources and ownership_sources[key][2] != "allied"
                                for key in map(tuple, row.get("rail_path", ()))):
                    raise ValueError("The Heavy Armour factory railway must remain in friendly territory.")
                shortfall = validate_soviet_production_context(row, soviet_ledger)
                credit = soviet_factory_credit(row["basis"], row["player_turn"], row["date"], baku_capture=baku_capture,
                                               don_shortfall=shortfall and row["factory_type"] == "Armour Factory")
            credit = max(0, credit - Fraction(production_hits(entries[:index], row["unit_id"]), 3)) * factory_supply_scale(row)
            if credit != to_fraction(row["credit"]):
                raise ValueError("Factory production must match the applicable production and damage modifiers.")
            factory_turns.add(stamp)
            if row.get("isolated_since") is None:
                for branch, amount in ground_factory_credits(row).items():
                    pool[branch] += amount
            continue
        if kind == "infantry_air_stock":
            amount = to_fraction(row["amount"])
            pool["infantry"] += amount * (-1 if row["operation"] == "stage" else 1)
            if pool["infantry"] < 0:
                raise ValueError("The theatre pool has insufficient Infantry SRPs to stage.")
            continue
        if kind == "replacement_donation":
            recipient = (row["side"], row["recipient_nation"], row["recipient_service"], row["theatre"])
            destination = balances.setdefault(recipient, dict.fromkeys(BRANCHES, to_fraction(0)))
            values = donation_amounts(row)
            if any(pool[branch] < values[branch] for branch in BRANCHES):
                raise ValueError("Insufficient SRPs in the donating theatre pool.")
            for branch in BRANCHES:
                pool[branch] -= values[branch]
                destination[branch] += values[branch]
            continue
        if kind == "motor_restore":
            cost = to_fraction(row["armour_value"]) / 2
            if pool["armour"] < cost:
                raise ValueError("This theatre pool has insufficient Armour SRPs to restore motorisation.")
            pool["armour"] -= cost
            continue
        loss_id = row["source_id"], row["unit_id"]
        if row["source_id"] == CARRIED_REDUCED:
            if (kind != "replacement_rebuild" or loss_id in rebuilt or row["step"] != "reduced_to_full"
                    or scope[:2] != ("axis", "germany") or any(
                        change["unit_id"] == row["unit_id"] and change["before"] and (
                            not change["after"] or any(change["before"].get(field) != change["after"].get(field)
                                                      for field in ("active_face", "image_path")))
                        for entry in sources.values() for change in replacement_casualty_changes(entry, arko))):
                raise ValueError("A carried reduced rebuild requires an existing German counter without a logged casualty.")
            pay(pool, row, entries[:index] if "local_factory_draws" in row else ())
            rebuilt[loss_id] = row
            continue
        source = sources.get(row["source_id"])
        change = next((change for change in replacement_casualty_changes(source, arko) if change["unit_id"] == row["unit_id"]), None
                      ) if source else None
        casualty = change.get("arko_host", row["unit_id"]) if change else row["unit_id"]
        if (not change or not change["before"]
                or (source["kind"] in (PARTISAN_ALLOCATION, "convoy_engagement", SUBMARINE_PATROL, "naval_task_group")
                    and casualty not in cargo_replacement_losses(source))
                or (source["kind"] == CARPET and casualty not in {item["unit_id"] for item in source["payload"]["friendly_losses"]})
                or (change["after"] is not None
                and all(change["before"].get(field) == change["after"].get(field)
                        for field in ("active_face", "image_path")))):
            raise ValueError("Ground replacements must reference an actual earlier combat casualty.")
        loss_turn = replacement_loss_window(source)
        if loss_turn >= row["player_turn"]:
            raise ValueError("Ground replacements are available from the next owning Initial Phase.")
        if kind == "replacement_post":
            if loss_id in posts or row["disposition"] != replacement_disposition(source, casualty):
                raise ValueError("This casualty has already been reviewed or the combat disposition has changed.")
            credit = combat_credit(row["basis"], row["mode"], row["divisor"], row["share"], row["disposition"])
            posts[loss_id] = (row, change)
            for branch in BRANCHES:
                pool[branch] += credit[branch]
            continue
        posted = posts.get(loss_id)
        if kind == DEAD_PILE_TRANSFER:
            if (not posted or loss_id in rebuilt or change["after"] is not None
                    or not posted[0]["replaceable"] or posted[0]["penal"]
                    or row["player_turn"] < posted[0]["player_turn"]
                    or row["from_theatre"] != posted[0]["theatre"]
                    or any(row[field] != posted[0][field] for field in ("side", "nation", "service"))):
                raise ValueError("Only an available eliminated and rebuildable counter can change theatre dead piles.")
            posts[loss_id] = ({**posted[0], "theatre": row["theatre"]}, posted[1])
            continue
        step = row["step"]
        previous = rebuilt.get(loss_id)
        topping_up = (previous and previous["step"] == "dead_to_reduced" and step == "reduced_to_full"
                      and row["player_turn"] > previous["player_turn"])
        if (not posted or (previous and not topping_up) or not posted[0]["replaceable"]
                or ob_counter_type(change["before"]) in ob_disbands
                or any(row[field] != posted[0][field] for field in ("side", "nation", "service", "theatre"))
                or row["player_turn"] < posted[0]["player_turn"]
                or (step == "reduced_to_full") != (change["after"] is not None or bool(topping_up))
                or arrival_counter(row, row["counter_change"])["type_id"] != change["before"]["type_id"]):
            raise ValueError("This loss cannot be rebuilt from the selected replacement pool.")
        penal = posted[0]["penal"] and change["after"] is None
        if step == "penal_return":
            if not penal or row["player_turn"][0] < loss_turn[0] + 2:
                raise ValueError("An eliminated Penal unit returns after one month.")
        else:
            if penal:
                raise ValueError("An eliminated Penal unit belongs on the one-month return track.")
            pay(pool, row, entries[:index] if "local_factory_draws" in row else ())
        rebuilt[loss_id] = row
    return balances, posts, rebuilt


def validate_system_action(kind, row, canonical_key=tuple, hexes=None):
    row = validate_system_event(kind, row, lambda site: field_site(site, canonical_key, hexes if kind == SUPPLY_AQM else None))
    if kind == SUPPLY_RAIL and not valid_network(row["network"]):
        raise ValueError("Record a recognized rail capacity network.")
    if kind != SUPPLY_USE:
        return row
    _, changes = validate_facility_review(row, canonical_key, hexes)
    if len(changes) != 1 or changes[0]["unit_id"] != row["unit_id"]:
        raise ValueError("Profiled supply changes only the stated recipient.")
    before, after = changes[0]["before"], changes[0]["after"]
    permitted = {"ground_supply", "supply_marker", "collapse_check"}
    continued = row.get("continuing_air_qm")
    if (not before or not after or after.get("ground_supply", {}).get("status") != row["status"]
            or after["ground_supply"].get("player_turn") != row["window"][:2]
            or any(before.get(key) != after.get(key) for key in before.keys() | after.keys() if key not in permitted)
            or after["ground_supply"].get("profile_mode") != row["mode"]
            or row["status"] == "Offensive" and before.get("ground_supply", {}).get("status") != "General"
            and not (row["mode"] == "asr" and air_dropped_general(before, row["window"]))
            or continued and (not after.get("supply_marker") or before.get("supply_marker") != after["supply_marker"]
                              or supply_marker_status(validate_supply_marker(after["supply_marker"])) != "E2")
            or not continued and row["status"] in ("E1", "E2") and ((after.get("supply_marker") or {}).get("kind") != "E"
                                                   or after["supply_marker"].get("initial_level") != int(row["status"][1]))
            or row["status"] not in ("E1", "E2") and "supply_marker" in after):
        raise ValueError("The profiled supply snapshot does not match the reviewed effect.")
    return {**row, "counter_changes": changes}


def validate_logistics_event(payload, canonical_key=tuple, hexes=None):
    if not isinstance(payload, dict):
        raise ValueError("Invalid supply ledger entry.")
    operation = payload.get("operation")
    if "offensive_preparation" in payload:
        prep = payload["offensive_preparation"]
        if (operation not in ("gsp_offensive", "hq_offensive", "hq_gsp_offensive") or not isinstance(prep, dict)
                or prep.get("phase") != INITIAL_ADMIN or prep.get("purpose") not in INITIAL_OFFENSIVE_PURPOSES
                or not isinstance(prep.get("ruling"), str) or not prep["ruling"].strip()):
            raise ValueError("Initial Offensive Supply requires a reviewed air or amphibious operation.")
    if "rail_gauge" in payload and payload["rail_gauge"] not in GAUGES:
        raise ValueError("A supply rail gauge ruling requires a recognized gauge.")
    delta = logistics_delta(payload)
    if "air_qualification" in payload:
        evidence = payload["air_qualification"]
        if (payload.get("operation") != "receipt" or delta[1] <= 0 or not isinstance(evidence, dict)
                or evidence.get("kind") not in ("start", "rail", "qm")
                or not isinstance(evidence.get("ruling"), str) or not evidence["ruling"].strip()):
            raise ValueError("An air-eligible GSP receipt needs turn-start, rail or QM evidence.")
    window = payload.get("player_turn")
    validate_collapse_check({"player_turn": window, "u3_rolls": 0})
    key = payload.get("hex_key")
    if (payload.get("side") not in ("axis", "allied") or not isinstance(payload.get("nation"), str)
            or not payload["nation"].strip() or not isinstance(key, (list, tuple)) or len(key) != 4
            or any(not isinstance(x, str) for x in key[:2]) or any(type(x) is not int for x in key[2:])):
        raise ValueError("Invalid owner or hex for the supply stockpile.")
    key = canonical_key(key)
    if hexes is not None and key not in hexes:
        raise ValueError("Supply stockpile hex is missing from the campaign.")
    if operation in ("army_lp", "hq_offensive"):
        for name in ("army_id", "route"):
            if not isinstance(payload.get(name), str) or not payload[name]:
                raise ValueError("A supply allocation needs an Army HQ and a traced route.")
        if any(type(payload.get(flag, False)) is not bool for flag in ("terminal_moving", "front_hq_lost")):
            raise ValueError("Invalid terminal operating mode for the allocation.")
        group, role = payload.get("army_group_id"), payload.get("army_group_role")
        if (group is not None and (not isinstance(group, str) or not group or group == payload["army_id"]
                                   or role not in ("front", "rear_bonus", "extended")) or group is None and role is not None
                or role == "rear_bonus" and (payload["nation"] != "germany" or payload.get("terminal_moving"))):
            raise ValueError("Invalid Army Group HQ assignment.")
        if role == "extended":
            if (not isinstance(payload.get("qm_id"), str) or not payload["qm_id"]
                    or not isinstance(payload.get("qm_evidence"), str) or payload.get("terminal_moving")
                    or payload.get("qm_limit") is not None and to_fraction(payload["qm_limit"]) <= 0
                    or operation == "hq_offensive" and to_fraction(payload.get("qm_sp")) <= 0):
                raise ValueError("Record the Extended Continental Quartermaster and its capacity.")
    if operation == "hq_general":
        if not isinstance(payload.get("route"), str) or not payload["route"].strip() or any(
                value is not None and (not isinstance(value, str) or not value)
                for value in (payload.get(role) for role in ("terminal_id", "army_group_id", "army_id", "corps_id"))):
            raise ValueError("A General Supply distribution requires a verified route and valid relay identities.")
        if payload.get("army_group_id") is not None and (payload.get("army_group_role") != "front"
                                                        or payload.get("terminal_id") is None):
            raise ValueError("A front Army Group HQ needs its Continental terminal.")
    if operation in ("hq_gsp_general", "hq_gsp_offensive"):
        if any(not isinstance(payload.get(field), str) or not payload[field].strip() for field in ("army_id", "route")):
            raise ValueError("GSP distribution requires a co-located Army HQ and a verified route.")
    if operation in ("army_lp", "hq_offensive") and (
        not isinstance(payload.get("terminal_id"), str) or not payload["terminal_id"]
    ):
        raise ValueError("An LP allocation needs a supply terminal.")
    if operation in ("hq_offensive", "hq_gsp_general", "hq_gsp_offensive") and payload.get("corps_id") is not None and not isinstance(payload["corps_id"], str):
        raise ValueError("Invalid Corps HQ assignment.")
    changes = payload.get("counter_changes", [])
    is_gsp = operation in ("gsp_general", "gsp_offensive", "hq_gsp_general", "hq_gsp_offensive")
    supplies_unit = is_gsp or operation in ("hq_general", "hq_offensive")
    if not isinstance(changes, list) or len(changes) != int(supplies_unit):
        raise ValueError("A unit supply expenditure needs one recipient snapshot.")
    checked = []
    if supplies_unit:
        change = changes[0]
        if not isinstance(change, dict):
            raise ValueError("Invalid GSP recipient snapshots.")
        uid, before, after = (change.get(field) for field in ("unit_id", "before", "after"))
        if (not isinstance(uid, str) or any(not isinstance(record, dict) or record.get("unit_id") != uid
                                           for record in (before, after))):
            raise ValueError("Invalid GSP recipient.")
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[uid]
            after = restore_units([after], canonical_key, hexes)[uid]
        new_status = "General" if operation in ("gsp_general", "hq_general", "hq_gsp_general") else "Offensive"
        assessment = after.get("ground_supply", {})
        was_general = before.get("ground_supply", {}).get("status") == "General" and (
            before["ground_supply"].get("player_turn") == window
        )
        if operation == "gsp_offensive":
            was_general = was_general or air_dropped_general(before, window)
        permitted = {"ground_supply", "supply_marker", "collapse_check"}
        if (after == before or (new_status == "Offensive" and not was_general)
                or "supply_marker" in after or assessment.get("status") != new_status
                or assessment.get("player_turn") != window
                or any(before.get(k) != after.get(k) for k in before.keys() | after.keys() if k not in permitted)):
            raise ValueError("The recorded GSP expenditure does not match its supply effect.")
        checked.append({**change, "before": before, "after": after})
    record = {**payload, "hex_key": list(key), "counter_changes": checked}
    if "national_source" in payload:
        source = payload["national_source"]
        if (operation not in ("army_lp", "hq_general", "hq_offensive") or not isinstance(source, (list, tuple)) or len(source) != 4
                or any(not isinstance(value, str) for value in source[:2])
                or any(type(value) is not int for value in source[2:])):
            raise ValueError("Invalid national source for the supply allocation.")
        source = canonical_key(source)
        if hexes is not None and source not in hexes:
            raise ValueError("The national source hex is missing from the campaign.")
        record["national_source"] = list(source)
    if operation == "receipt" or is_gsp:
        record["gsp"] = str(abs(delta[1]))
    return record


def validate_supply_event(payload, kind, canonical_key=tuple, hexes=None):
    if not isinstance(payload, dict):
        raise ValueError("Invalid supply history payload.")
    window = payload.get("player_turn")
    validate_collapse_check({"player_turn": window, "u3_rolls": 0})
    changes = payload.get("counter_changes")
    if not isinstance(changes, list) or not changes or (kind == "supply_collapse" and len(changes) != 1):
        raise ValueError("Invalid supply history counter changes.")
    if kind == ORANIENBAUM_SUPPLY:
        grade, spent = payload.get("status"), payload.get("spent_at")
        points = payload.get("points")
        if (grade not in ("General", "E1") or not isinstance(payload.get("ruling"), str) or not payload["ruling"].strip()
                or not isinstance(points, dict) or any(to_fraction(sp) < 0 for sp in points.values())):
            raise ValueError("Record Oranienbaum barge supply evidence and the recipients' stacking points.")
        if grade == "E1" and field_site(spent, canonical_key, hexes) not in LENINGRAD_CORE or grade == "General" and spent is not None:
            raise ValueError("E1 barge supply must reference the recorded Leningrad expenditure.")
    seen, checked = set(), []
    for change in changes:
        if not isinstance(change, dict) or not all(k in change for k in ("unit_id", "before", "after")):
            raise ValueError("Invalid supply snapshot.")
        uid, before, after = change["unit_id"], change["before"], change["after"]
        if (not isinstance(uid, str) or uid in seen or not isinstance(before, dict) or before.get("unit_id") != uid
                or (after is not None and (not isinstance(after, dict) or after.get("unit_id") != uid))):
            raise ValueError("Invalid or duplicate supply counter ID.")
        seen.add(uid)
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[uid]
            after = restore_units([after], canonical_key, hexes)[uid] if after is not None else None
        if kind == "supply_collapse":
            for field in ("city_evidence", "weather_evidence"):
                if field in payload and (not isinstance(payload[field], str) or not payload[field].strip()):
                    raise ValueError("Invalid collapse evidence.")
            details = pending_collapse(before, window)
            roll = validate_roll(payload.get("roll"))
            if details is None or roll["roll_type"] != "1D10":
                raise ValueError("A recorded collapse needs a pending U2/U3 check and a 1D10 roll.")
            status, prior = details
            threshold, modifiers = collapse_modifiers(status, prior, payload.get("city"), payload.get("freezing"),
                                                      aircraft=bool(before["ground_supply"].get("aircraft")))
            adjusted = roll["value"] + sum(modifiers.values())
            outcome = payload.get("outcome")
            expected = "survived" if adjusted < threshold else ("eliminated" if after is None else "reduced")
            if (outcome != expected or (after is None) != (expected == "eliminated")
                    or payload.get("modifiers") != modifiers or payload.get("adjusted") != adjusted):
                raise ValueError("Collapse outcome does not match the roll.")
            if after is not None:
                check = {"player_turn": window, "u3_rolls": prior + 1 if status == "U3" else 0}
                if after.get("collapse_check") != check:
                    raise ValueError("Invalid recorded collapse check.")
                allowed = {"collapse_check"}
                if outcome == "reduced":
                    allowed.update(("active_face", "image_path", "face_assignment"))
                    if after.get("active_face") not in ("front", "back") or after.get("active_face") == before.get("active_face"):
                        raise ValueError("Collapse reduction must change the counter face.")
        elif kind == ORANIENBAUM_SUPPLY:
            assessment = (after or {}).get("ground_supply", {})
            marker = (after or {}).get("supply_marker")
            gt = window[0]
            expected_marker = ({"kind": "E", "phase_side": "allied", "initial_level": 1,
                                "onset_game_turn": gt, "aged_through": gt} if grade == "E1" else None)
            if (field_site(before.get("hex_key"), canonical_key, hexes) != ORANIENBAUM
                    or assessment.get("status") != grade or assessment.get("player_turn") != window
                    or marker != expected_marker):
                raise ValueError("Barge supply can only apply the selected grade to counters in Oranienbaum.")
            allowed = {"ground_supply", "supply_marker", "collapse_check"}
        else:
            if (after is None or after.get("ground_supply", {}).get("status") != "General"
                    or after["ground_supply"].get("player_turn") != window or "supply_marker" in after):
                raise ValueError("A batch supply review can only confirm General Supply.")
            allowed = {"ground_supply", "supply_marker", "collapse_check"}
        if after is not None and any(before.get(k) != after.get(k)
                                     for k in before.keys() | after.keys() if k not in allowed):
            raise ValueError("Supply review changed an unrelated counter field.")
        checked.append({**change, "before": before, "after": after})
    if kind == ORANIENBAUM_SUPPLY and set(points) != seen:
        raise ValueError("Record stacking points for every Oranienbaum recipient.")
    return {**payload, "counter_changes": checked}


def arrival_counter(row, change):
    return row["arrival_supply"]["prepared"] if "arrival_supply" in row else change["after"]


def validate_arrival_change(row, change, window, category, canonical_key, hexes):
    from rules.soviet_special_units import DOVATOR_COUNTER_ID

    final = change.get("after")
    uid = change["unit_id"]
    if "arrival_supply" not in row:
        original = final
        if hexes is not None and final is not None:
            final = restore_units([final], canonical_key, hexes)[uid]
        return row, original, final
    review = row["arrival_supply"]
    if (change.get("before") is not None or not isinstance(review, dict) or review.get("category") != category
            or not isinstance(review.get("ruling"), str) or not review["ruling"].strip()
            or not isinstance(prepared := review.get("prepared"), dict) or prepared.get("unit_id") != uid
            or (review.get("grade") not in ("General", "E1", "E2", "U1", "U2", "U3")
                and not (review.get("grade") == "Offensive" and category == "Ground unit"
                         and prepared.get("type_id") == DOVATOR_COUNTER_ID and row.get("side") == "allied"))
            or category == "Naval unit" and review["grade"] != "General"):
        raise ValueError("Record the new counter, its reviewed arrival supply and evidence.")
    status = prepared.get("ground_supply")
    marker = prepared.get("supply_marker")
    if (not isinstance(status, dict) or status.get("player_turn") != window or status.get("status") != review["grade"]
            or bool(status.get("aircraft")) != (category == "Air unit") or "collapse_check" in prepared
            or (marker is None if review["grade"] not in ("General", "Offensive") else marker is not None)
            or marker is not None and supply_marker_status(validate_supply_marker(marker)) != review["grade"]):
        raise ValueError("Arrival supply must match the recorded grade before any collapse roll.")
    field_site(prepared.get("hex_key"), canonical_key, hexes)
    if hexes is not None:
        prepared = restore_units([prepared], canonical_key, hexes)[uid]
        final = restore_units([final], canonical_key, hexes)[uid] if final is not None else None
    if pending_collapse(prepared, window):
        check = review.get("collapse")
        if not isinstance(check, dict) or check.get("player_turn") != window:
            raise ValueError("A vulnerable arrival must resolve its immediate collapse in the same action.")
        validate_supply_event({**check, "counter_changes": [{"unit_id": uid, "before": prepared, "after": final}]},
                              "supply_collapse", canonical_key, hexes)
    elif final != prepared or "collapse" in review:
        raise ValueError("An arrival outside a collapse grade must preserve the assessed counter.")
    return {**row, "arrival_supply": {**review, "prepared": prepared}}, prepared, final


def validate_reinforcement_arrival(row, canonical_key=tuple, hexes=None):
    window = row.get("window")
    changes = row.get("counter_changes")
    category = row.get("category")
    linked = row.get("linked_withdrawal")
    if (not isinstance(window, list) or len(window) != 3 or window[2] not in (
            "initial_supply_and_events", "initial_administration", "initial_air_and_naval_coop")
            or row.get("side") not in SIDES or category not in ("Ground unit", "Air unit", "Naval unit")
            or not isinstance(changes, list) or len(changes) != (2 if linked is not None else 1)
            or not isinstance(change := changes[0], dict)
            or not isinstance(change.get("unit_id"), str) or "arrival_supply" not in row):
        raise ValueError("Record an on-map reinforcement in the owning Initial Phase.")
    row, prepared, final = validate_arrival_change(row, change, window[:2], category, canonical_key, hexes)
    if "naval_commission" in row:
        order = LENINGRAD_COMMISSIONS.get(prepared["type_id"])
        if (not order or row["naval_commission"] != order[1] or category != "Naval unit" or row["side"] != "allied"
                or {"linked_withdrawal", "ground_schedule", "airborne_arrival"} & row.keys()
                or prepared.get("active_face") != "front"
                or tuple(prepared["hex_key"]) != LENINGRAD_PORT
                or prepared.get("naval_home_port") != on_map_location_id("port", LENINGRAD_PORT)
                or any(prepared.get(field) for field in ("naval_readiness", "mission", "naval_task_group", "naval_port_work"))):
            raise ValueError("Record the published operational commissioning at Leningrad.")
    if "airborne_arrival" in row and (category != "Ground unit" or not isinstance(row["airborne_arrival"], str)
                                     or not row["airborne_arrival"].strip()):
        raise ValueError("A scheduled airborne reinforcement needs an identified ground arrival.")
    if "ground_schedule" in row:
        schedule = row["ground_schedule"]
        if (category != "Ground unit" or "airborne_arrival" in row or not isinstance(schedule, dict)
                or any(not isinstance(schedule.get(field), str) or not schedule[field].strip()
                       for field in ("reference", "nation"))
                or prepared["active_face"] not in ("front", "back")):
            raise ValueError("Identify the published ground OB slot and the arriving face.")
        reinforcement_date(schedule.get("mode"), schedule.get("date"), schedule.get("due"))
    if category == "Air unit" and (not valid_setup_location(base := prepared.get("air_base")) or base["kind"] != "airbase"
            or field_site(base["hex_key"], canonical_key, hexes) != tuple(prepared["hex_key"])):
        raise ValueError("An arriving air unit needs its recorded airbase.")
    checked = [{**change, "after": final}]
    if linked is not None:
        schedule, outgoing = row.get("ground_schedule") or {}, changes[1]
        if (linked != LENIN_LINK or not isinstance(outgoing, dict) or outgoing.get("after") is not None
                or "after" not in outgoing or not isinstance(uid := outgoing.get("unit_id"), str)
                or not uid or uid == change["unit_id"] or prepared.get("type_id") != LENIN_BATTALION
                or prepared.get("active_face") != "front" or row["side"] != "allied"
                or field_site(prepared.get("hex_key"), canonical_key, hexes) != LENIN_SITE
                or schedule.get("mode") != "scheduled" or schedule.get("date") != list(SOVIET_JUNE_II)
                or schedule.get("due") != list(SOVIET_JUNE_II) or schedule.get("reference") != LENIN_REFERENCE
                or schedule.get("nation") != "soviet union"):
            raise ValueError("Record the published Lenin withdrawal and static battalion as one Soviet June II arrival.")
        ship = outgoing.get("before")
        require_lenin_at_liepaja(ship)
        if ship.get("unit_id") != uid:
            raise ValueError("Withdraw the recorded at-start DD Lenin instance.")
        if hexes is not None:
            ship = restore_units([ship], canonical_key, hexes)[uid]
        checked.append({**outgoing, "before": ship})
    return {**row, "counter_changes": checked}


def validate_combat_losses_event(payload, canonical_key=tuple, hexes=None, *, combined=False):
    transition = validate_turn_transition(payload)
    attack_id = payload.get("attack_id")
    result = payload.get("result")
    if result not in (("QR", "HR", "QH", "HQ", "DQ", "DH") if combined else ("AH", "AQ")) or not isinstance(attack_id, str):
        raise ValueError("Invalid recorded combat losses result.")
    before = transition["before_turn"]
    if record_ground_combat_complete(before, attack_id) != transition["after_turn"]:
        raise ValueError("Recorded combat losses do not match their declared attack.")
    attack = next(item for item in before["declared_attacks"] if item["attack_id"] == attack_id)
    organic = validate_organic_combat_defence(payload, before, attack, canonical_key, hexes)
    changes = payload.get("counter_changes")
    if not isinstance(changes, list):
        raise ValueError("Invalid recorded combat counter changes.")
    seen = set()
    checked = []
    for change in changes:
        if not isinstance(change, dict) or not all(key in change for key in ("unit_id", "before", "after", "sp")):
            raise ValueError("Invalid recorded combat counter change.")
        uid = change["unit_id"]
        if uid not in attack["attacker_ids"] or uid in seen or not isinstance(change["before"], dict):
            raise ValueError("Recorded casualty must be a distinct declared attacker.")
        seen.add(uid)
        old, new = change["before"], change["after"]
        if hexes is not None:
            old = restore_units([old], canonical_key, hexes).get(uid)
            if new is not None:
                new = restore_units([new], canonical_key, hexes).get(uid)
        if old is None or old.get("unit_id") != uid:
            raise ValueError("Invalid original combat counter snapshot.")
        if change["after"] is not None and (
            not isinstance(new, dict)
            or any(new.get(field) != old.get(field) for field in (old.keys() | new.keys())
                   if field not in ("active_face", "face_assignment", "image_path"))
            or new.get("active_face") not in ("front", "back") or new.get("active_face") == old.get("active_face")
        ):
            raise ValueError("Invalid reduced combat counter snapshot.")
        points = to_fraction(change["sp"])
        if points <= 0:
            raise ValueError("Recorded losses must be positive.")
        checked.append({**change, "before": old, "after": new, "sp": str(points)})
    required = to_fraction(payload.get("required_sp"))
    ice_ids = payload.get("ice_loss_ids", [])
    if not isinstance(ice_ids, list) or any(uid not in attack["attacker_ids"] for uid in ice_ids):
        raise ValueError("Sea-ice losses must affect declared attackers.")
    actual = sum(to_fraction(change["sp"]) / (2 if change["unit_id"] in ice_ids else 1) for change in checked)
    defending = to_fraction(payload.get("defending_sp"))
    retreated = to_fraction(payload.get("retreated_sp"))
    expected, _, _ = ground_combat_losses(result, defending, retreated)
    if ice_ids:
        capacity = to_fraction(payload.get("ice_loss_capacity"))
        if capacity < actual or capacity <= 0:
            raise ValueError("Sea-ice losses cannot exceed the participating force.")
        expected = min(capacity, expected)
    if (not defending and not organic) or required != expected or actual < required or (not required and actual):
        raise ValueError("Recorded combat casualties do not satisfy the required losses.")
    return {**payload, **transition, "defending_sp": str(defending), "retreated_sp": str(retreated),
            "required_sp": str(required), "counter_changes": checked, **organic}


def validate_advance_changes(payload, attack, canonical_key, hexes):
    target = canonical_key(attack["target_hex"])
    advances = payload.get("advances", [])
    if not isinstance(advances, list):
        raise ValueError("Invalid combat advance snapshots.")
    checked, seen = [], set()
    for change in advances:
        if not isinstance(change, dict):
            raise ValueError("Invalid combat advance snapshot.")
        uid, old, new = (change.get(field) for field in ("unit_id", "before", "after"))
        if (not isinstance(uid, str) or uid in seen or uid not in attack["attacker_ids"]
                or any(not isinstance(unit, dict) or unit.get("unit_id") != uid for unit in (old, new))):
            raise ValueError("Only distinct declared attackers can advance.")
        if hexes is not None:
            old = restore_units([old], canonical_key, hexes)[uid]
            new = restore_units([new], canonical_key, hexes)[uid]
        if (tuple(old.get("hex_key", ())) == target or tuple(new.get("hex_key", ())) != target
                or any(old.get(field) != new.get(field) for field in old.keys() | new.keys()
                       if field not in ("hex_key", "stack_order"))):
            raise ValueError("Advance snapshots must move the counter into the attacked hex.")
        seen.add(uid)
        checked.append({**change, "before": old, "after": new})
    result = {"advances": checked}
    owners = payload.get("ownership_changes", [])
    if not isinstance(owners, list):
        raise ValueError("Invalid combat advance ownership changes.")
    if owners:
        owners = validate_ownership_changes(owners, canonical_key, hexes)
        if not checked or len(owners) != 1 or tuple(owners[0]["key"]) != target:
            raise ValueError("Only an occupied combat target can change ownership.")
        result["ownership_changes"] = owners
    return result


def validate_stavka_combat(payload, canonical_key=tuple, hexes=None):
    transition = validate_turn_transition(payload)
    before = transition["before_turn"]
    attack_id = payload.get("attack_id")
    if phasing_side(before) != "axis" or record_ground_combat_complete(before, attack_id) != transition["after_turn"]:
        raise ValueError("Order No. 270 must resolve the recorded Axis attack.")
    attack = next(item for item in before["declared_attacks"] if item["attack_id"] == attack_id)
    target = canonical_key(attack["target_hex"])
    attackers, defenders = attack["attacker_ids"], payload.get("defenders")
    if (not isinstance(defenders, list) or not defenders or any(not isinstance(uid, str) for uid in defenders)
            or len(defenders) != len(set(defenders)) or set(defenders) & set(attackers)):
        raise ValueError("Record the Soviet defending counters.")
    stages = payload.get("stages")
    chain, checked = {}, []
    specs = (("soviet_order", 4, defenders), ("axis_order", 1, attackers))
    decisive = payload.get("decisive_base")
    extra = {}
    if decisive is not None:
        if not isinstance(decisive, dict):
            raise ValueError("Record the staged decisive casualties before applying STAVKA.")
        core = validate_combat_decisive_event(
            {**decisive, **transition, "result": payload.get("result"), "attack_id": attack_id,
             "advances": [], "ownership_changes": []}, canonical_key, hexes, stand_firm=True,
        )
        if core["decisive"]["defender_ids"] != defenders:
            raise ValueError("The decisive and STAVKA results must cover the same defenders.")
        chain.update((change["unit_id"], change["after"]) for change in core["counter_changes"])
        extra["decisive_base"] = {field: core[field] for field in ("decisive", "counter_changes", "replacement_losses")}
    else:
        axis, soviet, retreat = ground_combat_losses(payload.get("result"), payload.get("defending_sp"), payload.get("retreated_sp"))
        if not retreat:
            raise ValueError("Order No. 270 requires a CRT result with a forced retreat.")
        specs = (("axis_crt", axis, attackers), ("soviet_crt", soviet, defenders), *specs)
    if not isinstance(stages, list) or len(stages) != len(specs):
        raise ValueError("Record the ordinary and additional casualties separately.")
    for stage, (name, minimum, force) in zip(stages, specs):
        if not isinstance(stage, dict) or stage.get("stage") != name:
            raise ValueError("The CRT losses must precede both sets of Order No. 270 casualties.")
        eligible, ice = stage.get("eligible"), stage.get("ice")
        if (not isinstance(eligible, list) or any(uid not in force or uid in chain and chain[uid] is None for uid in eligible)
                or len(set(eligible)) != len(eligible) or not isinstance(ice, list) or any(uid not in eligible for uid in ice)):
            raise ValueError("Order No. 270 casualties must come from eligible surviving counters.")
        capacity = to_fraction(stage.get("capacity"))
        paid = 0
        changes = validate_facility_snapshots(stage.get("counter_changes"), canonical_key, hexes)
        for change in changes:
            uid, old, new = change["unit_id"], change["before"], change["after"]
            sp = to_fraction(change.get("sp"))
            if (uid not in eligible or uid in chain and chain[uid] != old or sp <= 0
                    or (name.startswith("soviet") != (tuple(old["hex_key"]) == target))
                    or new is not None and (new.get("active_face") == old.get("active_face")
                        or any(new.get(field) != old.get(field) for field in new.keys() | old.keys()
                               if field not in ("active_face", "face_assignment", "image_path")))):
                raise ValueError("Invalid Order No. 270 combat casualty.")
            chain[uid] = new
            paid += sp / (2 if uid in ice else 1)
        required = min(capacity, minimum)
        if capacity < 0 or to_fraction(stage.get("required")) != required or not required <= paid <= capacity or not required and paid:
            raise ValueError("The recorded casualties do not meet the Order No. 270 requirement.")
        checked.append({**stage, "counter_changes": changes})
    advance = validate_advance_changes(payload, attack, canonical_key, hexes)
    if advance["advances"] and any(chain.get(uid, True) is not None for uid in defenders):
        raise ValueError("Surviving Soviet defenders must hold the hex.")
    if any(change["unit_id"] in chain and chain[change["unit_id"]] != change["before"] for change in advance["advances"]):
        raise ValueError("Only the surviving face may advance after Order No. 270.")
    return {**payload, **transition, **advance, **extra, "stages": checked}


def validate_combat_advance_event(payload, canonical_key=tuple, hexes=None):
    transition = validate_turn_transition(payload)
    before = transition["before_turn"]
    attack_id = payload.get("attack_id")
    if not isinstance(attack_id, str) or record_ground_combat_complete(before, attack_id) != transition["after_turn"]:
        raise ValueError("Recorded advance does not match its declared attack.")
    attack = next(item for item in before["declared_attacks"] if item["attack_id"] == attack_id)
    checked = validate_advance_changes(payload, attack, canonical_key, hexes)
    if not checked["advances"] or not isinstance(payload.get("outcome"), str) or not payload["outcome"].strip():
        raise ValueError("A manual result with advance needs an outcome and advancing counters.")
    if "defender_retreated" in payload and payload["defender_retreated"] is not True:
        raise ValueError("A manual printed-works reduction requires a confirmed defending retreat.")
    return {**payload, **transition, **checked}


def validate_retreat_escorts(records, changes, canonical_key):
    from rules.commando_retreat import ESCORT_EFFECTS, escort_effect

    checked = {row["unit_id"]: row for row in changes}
    expected = {uid: effect for uid, change in checked.items() for effect in change["effects"]
                if effect in (*ESCORT_EFFECTS, "commando escort")}
    if not isinstance(records, list):
        raise ValueError("Invalid commando escort records.")
    recorded, roll_ids = set(), set()
    for row in records:
        if not isinstance(row, dict) or not isinstance(row.get("leader"), str):
            raise ValueError("Record an escorting commando and its retreating counters.")
        leader = row["leader"]
        members = row.get("members")
        if not isinstance(members, dict) or not members or leader in members or expected.get(leader) != "commando escort":
            raise ValueError("Recorded escort must link one commando and its companions.")
        path = [field_site(row.get(field), canonical_key) for field in ("origin", "destination")]
        for uid in (leader, *members):
            if uid in recorded or uid not in expected or checked[uid]["path"][:2] != path:
                raise ValueError("Escort records must match the staged retreat route.")
            recorded.add(uid)
        for uid, result in members.items():
            if (not isinstance(result, dict)
                    or result.get("effect") != escort_effect(result.get("roll"), row.get("commando_sp"), result.get("can_reduce"))
                    or expected[uid] != result["effect"] or result["roll"]["roll_id"] in roll_ids):
                raise ValueError("The recorded escort result must match the Success Table roll.")
            roll_ids.add(result["roll"]["roll_id"])
    if recorded != expected.keys():
        raise ValueError("Every escorted retreat must have its recorded Success Table checks.")


def validate_combat_retreat_event(payload, canonical_key=tuple, hexes=None):
    from rules.commando_retreat import ESCORT_EFFECTS, ESCORT_ELIMINATIONS

    transition = validate_turn_transition(payload)
    before = transition["before_turn"]
    attack_id = payload.get("attack_id")
    if not isinstance(attack_id, str) or record_ground_combat_complete(before, attack_id) != transition["after_turn"]:
        raise ValueError("Recorded retreat does not match its declared attack.")
    attack = next(item for item in before["declared_attacks"] if item["attack_id"] == attack_id)
    target = tuple(attack["target_hex"])
    result = payload.get("result", "DR")
    hold = payload.get("hold", False)
    political_police = payload.get("political_police", False)
    if type(political_police) is not bool or (political_police and (hold or result not in ("QH", "HQ", "DQ", "DH"))):
        raise ValueError("Invalid recorded Political Police retreat adjustment.")
    if type(hold) is not bool or (hold and (result != "HQ" or payload.get("advances"))):
        raise ValueError("Invalid HQ hold record.")
    organic = validate_organic_combat_defence(payload, before, attack, canonical_key, hexes, destroyed=not hold)
    changes = payload.get("counter_changes")
    if not isinstance(changes, list) or (not changes and not hold and not organic):
        raise ValueError("A recorded retreat needs defending counters.")
    checked, seen = [], set()
    for change in changes:
        if not isinstance(change, dict) or not all(k in change for k in ("unit_id", "before", "after", "path", "effects")):
            raise ValueError("Invalid recorded retreat counter change.")
        uid, old, new = change["unit_id"], change["before"], change["after"]
        if (not isinstance(uid, str) or uid in seen or uid in attack["attacker_ids"]
                or not isinstance(old, dict) or old.get("unit_id") != uid):
            raise ValueError("Invalid or duplicate defender in retreat history.")
        seen.add(uid)
        path, effects = change["path"], change["effects"]
        known = ("retreat", "commando retreat", QM_RETREAT_UNEMPLACEMENT, "stacking reduction", "enemy ZOI reduction", "enemy ZOI elimination",
                 "no legal retreat", "commando escort", *ESCORT_EFFECTS)
        if not isinstance(effects, list) or not effects:
            raise ValueError("Invalid recorded retreat effects.")
        casualty = effects[0] if result in ("QH", "HQ", "DQ", "DH") and effects[0] in (
            "combat loss elimination", "combat loss reduction"
        ) else None
        retreat_effects = effects[1:] if casualty else effects
        if (not isinstance(path, list) or not path
                or (casualty == "combat loss elimination" and (retreat_effects or len(path) != 1))
                or (hold and (not casualty or retreat_effects or len(path) != 1))
                or (not hold and casualty != "combat loss elimination" and (
                    not retreat_effects or any(effect not in known for effect in retreat_effects)
                    or len(retreat_effects) != len(path) - (retreat_effects[-1] != "no legal retreat")
                ))):
            raise ValueError("Invalid recorded retreat path or effect.")
        if any(not isinstance(key, (tuple, list)) or len(key) != 4
               or not all(isinstance(part, str) for part in key[:2])
               or any(type(part) is not int for part in key[2:]) for key in path):
            raise ValueError("Invalid hex in recorded retreat path.")
        path = [canonical_key(key) for key in path]
        if len(set(path)) != len(path) or path[0] != canonical_key(target) or (
            hexes is not None and any(key not in hexes for key in path)
        ):
            raise ValueError("Recorded retreat path does not match the campaign.")
        if hexes is not None:
            old = restore_units([old], canonical_key, hexes)[uid]
            if new is not None:
                new = restore_units([new], canonical_key, hexes).get(uid)
                if new is None:
                    raise ValueError("Recorded retreat counter changes instance ID.")
        eliminated = effects[-1] in ("enemy ZOI elimination", "no legal retreat", "combat loss elimination", *ESCORT_ELIMINATIONS)
        allowed_changes = {"hex_key", "stack_order"}
        if len(path) > 1 and QM_EMPLACEMENT in old and isinstance(new, dict) and QM_EMPLACEMENT not in new:
            allowed_changes.add(QM_EMPLACEMENT)
        if QM_RETREAT_UNEMPLACEMENT in effects:
            if (retreat_effects.count(QM_RETREAT_UNEMPLACEMENT) != 1 or retreat_effects[0] != QM_RETREAT_UNEMPLACEMENT
                    or new is not None and (not isinstance(new, dict) or new.get("active_face") not in ("front", "back")
                                            or old.get("active_face") == new["active_face"])):
                raise ValueError("An emplaced Quartermaster must switch to its movement face when retreating.")
        if QM_RETREAT_UNEMPLACEMENT in effects or any(effect.endswith("reduction") for effect in effects):
            allowed_changes.update(("active_face", "face_assignment", "image_path"))
        if tuple(old.get("hex_key", ())) != path[0] or eliminated != (new is None) or (
            new is not None and (
                not isinstance(new, dict) or tuple(new.get("hex_key", ())) != path[-1]
                or any(new.get(k) != old.get(k) for k in old.keys() | new.keys() if k not in allowed_changes)
            )
        ):
            raise ValueError("Recorded retreat snapshots do not match the retreat path.")
        checked.append({**change, "before": old, "after": new, "path": path})
    validate_retreat_escorts(payload.get("escorts", []), checked, canonical_key)
    advance = validate_advance_changes(payload, attack, canonical_key, hexes)
    extra = {}
    if result in ("QR", "HR", "QH", "HQ", "DQ", "DH"):
        losses = payload.get("attacker_losses")
        if not isinstance(losses, dict):
            raise ValueError("A combined result requires attacker loss records.")
        validated = validate_combat_losses_event(
            {**losses, **transition, **organic, "attack_id": attack_id, "result": result},
            canonical_key, hexes, combined=True,
        )
        after_losses = {change["unit_id"]: change["after"] for change in validated["counter_changes"]}
        for change in advance["advances"]:
            uid = change["unit_id"]
            if uid in after_losses and change["before"] != after_losses[uid]:
                raise ValueError("An advance must use the surviving counter after its losses.")
        extra["attacker_losses"] = {key: validated[key] for key in
                                    ("defending_sp", "retreated_sp", "required_sp", "counter_changes",
                                     "ice_loss_ids", "ice_loss_capacity") if key in validated}
        if ice_losses := payload.get("defender_ice_losses"):
            casualty_ids = {item["unit_id"] for item in checked if item["effects"][0] in (
                "combat loss reduction", "combat loss elimination")}
            physical = ice_losses.get("losses")
            if not isinstance(physical, dict) or set(physical) != casualty_ids:
                raise ValueError("Record doubled losses for each affected defending casualty.")
            _, minimum, _ = ground_combat_losses(result, validated["defending_sp"], validated["retreated_sp"],
                                                 hold=hold, political_police=political_police)
            capacity = to_fraction(ice_losses.get("capacity"))
            paid = sum(to_fraction(value) / 2 for value in physical.values())
            if capacity < 0 or paid > capacity or paid < min(capacity, minimum):
                raise ValueError("Defending sea-ice casualties do not satisfy their doubled losses.")
    elif result != "DR" or "attacker_losses" in payload:
        raise ValueError("Invalid recorded retreat result.")
    return {**payload, **transition, "counter_changes": checked, **advance, **extra, **organic}


def validate_combat_decisive_event(payload, canonical_key=tuple, hexes=None, *, stand_firm=False):
    from rules.commando_retreat import ESCORT_EFFECTS, ESCORT_ELIMINATIONS, escort_disposition

    transition = validate_turn_transition(payload)
    before = transition["before_turn"]
    attack_id = payload.get("attack_id")
    result, decision = payload.get("result"), payload.get("decisive")
    if (result not in DECISIVE_GROUND_RESULTS or not isinstance(decision, dict)
            or not isinstance(attack_id, str) or record_ground_combat_complete(before, attack_id) != transition["after_turn"]):
        raise ValueError("Invalid decisive combat transition.")
    attack = next(item for item in before["declared_attacks"] if item["attack_id"] == attack_id)
    target = canonical_key(attack["target_hex"])
    removed = decision.get("recce_removed", [])
    if (not isinstance(removed, list) or any(not isinstance(uid, str) or uid not in attack["attacker_ids"] for uid in removed)
            or len(set(removed)) != len(removed)):
        raise ValueError("Invalid recce casualties removed before combat.")
    expected_attackers = [uid for uid in attack["attacker_ids"] if uid not in removed]
    attackers = set(expected_attackers)
    defenders = decision.get("defender_ids")
    prior = decision.get("previously_retreated")
    if (not attackers or decision.get("attacker_ids") != expected_attackers or not isinstance(defenders, list)
            or (not defenders and "organic_defence" not in payload)
            or not isinstance(prior, list) or any(not isinstance(uid, str) for uid in [*defenders, *prior])
            or len(set(defenders)) != len(defenders) or attackers.intersection(defenders)
            or not set(prior).issubset(defenders) or len(set(prior)) != len(prior)):
        raise ValueError("Invalid decisive combat participants.")
    defenders = set(defenders)
    loser = decisive_loss_side(result, to_fraction(decision.get("attacking_sp")),
                               to_fraction(decision.get("contributing_defending_sp")))
    initial, reciprocal = decision.get("initial_losses"), decision.get("exchange_losses")
    losing = {"attacker": attackers, "defender": defenders, "both": attackers | defenders}[loser]
    if (decision.get("loss_side") != loser or not isinstance(initial, dict) or set(initial) != losing
            or not isinstance(reciprocal, dict) or set(reciprocal) - ((attackers | defenders) - losing)
            or any(to_fraction(value) < 0 for value in (*initial.values(), *reciprocal.values()))):
        raise ValueError("Invalid decisive combat losses.")
    required = (exchange_loss(result, sum(to_fraction(sp) for uid, sp in initial.items() if uid not in prior))
                if result in ("EX", "HX") and loser != "both" else 0)
    ice_ids = decision.get("ice_loss_ids", [])
    if not isinstance(ice_ids, list) or any(uid not in attackers | defenders for uid in ice_ids):
        raise ValueError("Only participants can take doubled losses on sea ice.")
    if "ice_exchange_capacity" in decision:
        capacity = to_fraction(decision["ice_exchange_capacity"])
        if not ice_ids or capacity < 0:
            raise ValueError("Record the exposed force's capacity for exchange losses.")
        required = min(required, capacity)
    if (to_fraction(decision.get("required_exchange_sp")) != required
            or sum(to_fraction(value) / (2 if uid in ice_ids else 1) for uid, value in reciprocal.items()) < required
            or (not required and reciprocal)):
        raise ValueError("Recorded exchange losses do not match the smaller force's actual loss.")
    retires = decision.get("defender_retires")
    changes = payload.get("counter_changes")
    if type(retires) is not bool or not isinstance(changes, list):
        raise ValueError("Invalid decisive combat snapshots.")
    organic = validate_organic_combat_defence(payload, before, attack, canonical_key, hexes,
                                              destroyed=not stand_firm and (loser == "defender" or retires))
    if not defenders and (not organic or to_fraction(decision.get("contributing_defending_sp"))):
        raise ValueError("Organic AA defending alone supplies no stacking points.")
    retreat_force = attackers if result == "AE" else (
        defenders if retires or (loser == "defender" and result != "DA") else set()
    )
    if stand_firm:
        if result not in ("DE", "EX", "HX") or loser != "defender" or retires:
            raise ValueError("Only a required Soviet decisive retreat can be denied by Order No. 270.")
        retreat_force = set()
    checked = {}
    retreated, eliminated_at_start, losses_with_effect = set(), set(), set()
    for change in changes:
        if not isinstance(change, dict):
            raise ValueError("Invalid decisive casualty.")
        uid, old, new = (change.get(field) for field in ("unit_id", "before", "after"))
        path, effects = change.get("path"), change.get("effects")
        if (not isinstance(uid, str) or uid in checked or uid not in attackers | defenders
                or not isinstance(old, dict) or old.get("unit_id") != uid
                or (new is not None and (not isinstance(new, dict) or new.get("unit_id") != uid))
                or not isinstance(path, list) or not path or not isinstance(effects, list) or not effects
                or any(not isinstance(key, (tuple, list)) or len(key) != 4
                       or any(not isinstance(v, str) for v in key[:2])
                       or any(type(v) is not int for v in key[2:]) for key in path)):
            raise ValueError("Invalid decisive combat counter, path, or effects.")
        path = [canonical_key(key) for key in path]
        if hexes is not None:
            if any(key not in hexes for key in path):
                raise ValueError("A decisive combat retreat hex is missing from the campaign.")
            old = restore_units([old], canonical_key, hexes)[uid]
            new = restore_units([new], canonical_key, hexes)[uid] if new is not None else None
        casualty = uid in initial or uid in reciprocal
        retreat = effects[1:] if casualty else effects
        valid_retreat_effects = ("retreat", "commando retreat", QM_RETREAT_UNEMPLACEMENT, "stacking reduction", "enemy ZOI reduction",
                                 "enemy ZOI elimination", "no legal retreat", "commando escort", *ESCORT_EFFECTS)
        eliminated = effects[-1] in ("combat loss elimination", "enemy ZOI elimination", "no legal retreat", *ESCORT_ELIMINATIONS)
        allowed_fields = {"hex_key", "stack_order"}
        if len(path) > 1 and QM_EMPLACEMENT in old and new is not None and QM_EMPLACEMENT not in new:
            allowed_fields.add(QM_EMPLACEMENT)
        reduced = any(effect.endswith("reduction") for effect in effects)
        unemplaces = QM_RETREAT_UNEMPLACEMENT in effects
        if reduced or unemplaces:
            allowed_fields.update(("active_face", "face_assignment", "image_path"))
        if (path[0] != tuple(old["hex_key"]) or len(set(path)) != len(path)
                or (uid in defenders) != (path[0] == target)
                or (casualty and effects[0] not in ("combat loss elimination", "combat loss reduction"))
                or (uid in initial and uid in ice_ids and effects[0] != "combat loss elimination")
                or (retreat and uid not in retreat_force)
                or (unemplaces and (retreat.count(QM_RETREAT_UNEMPLACEMENT) != 1 or retreat[0] != QM_RETREAT_UNEMPLACEMENT))
                or any(effect not in valid_retreat_effects for effect in retreat)
                or (effects[0] == "combat loss elimination" and retreat)
                or len(path) != 1 + sum(effect != "no legal retreat" for effect in retreat)
                or eliminated != (new is None) or (result == "DA" and new is not None)
                or (new is not None and (
                    tuple(new["hex_key"]) != path[-1] or
                    ((reduced or unemplaces) and (new.get("active_face") not in ("front", "back")
                                  or new.get("active_face") == old.get("active_face"))) or
                    any(new.get(key) != old.get(key) for key in old.keys() | new.keys() if key not in allowed_fields)
                ))):
            raise ValueError("Recorded decisive combat effects do not match the snapshots.")
        if retreat:
            retreated.add(uid)
        if effects[0] == "combat loss elimination":
            eliminated_at_start.add(uid)
        if eliminated or reduced:
            losses_with_effect.add(uid)
        checked[uid] = {**change, "before": old, "after": new, "path": path}
    if (not (set(initial) | set(reciprocal)).issubset(checked)
            or retreat_force - retreated - eliminated_at_start
            or stand_firm and not (defenders - eliminated_at_start)
            or retires and (result != "HX" or loser != "attacker"
                            or any(checked[uid]["after"] is not None for uid in attackers))):
        raise ValueError("The decisive combat casualties or defender election are incomplete.")
    validate_retreat_escorts(payload.get("escorts", []), checked.values(), canonical_key)
    advance = validate_advance_changes(payload, attack, canonical_key, hexes)
    if advance["advances"] and (loser != "defender" or any(
        uid not in checked or (checked[uid]["after"] is not None and checked[uid]["after"]["hex_key"] == target)
        for uid in defenders
    )):
        raise ValueError("Only a cleared target can receive a decisive combat advance.")
    for move in advance["advances"]:
        uid = move["unit_id"]
        if uid in checked and move["before"] != checked[uid]["after"]:
            raise ValueError("Advance must use the surviving attacker after combat losses.")
    losses = payload.get("replacement_losses")
    if not isinstance(losses, list):
        raise ValueError("Missing decisive combat replacement evidence.")
    seen = set()
    for row in losses:
        if not isinstance(row, dict) or not isinstance(row.get("unit_id"), str):
            raise ValueError("Invalid decisive combat replacement evidence.")
        uid = row["unit_id"]
        side = "attacker" if uid in attackers else "defender"
        disposition = ("annihilated" if result == "DA" else "attacker_advanced" if advance["advances"]
                       else "review_required") if side == "defender" else "review_required"
        if uid in checked:
            disposition = escort_disposition(checked[uid]["effects"]) or disposition
        if (uid not in checked or uid in seen or row.get("side") != side or row.get("disposition") != disposition
                or row.get("name") != checked[uid]["before"]["name"] or to_fraction(row.get("sp")) < 0):
            raise ValueError("Decisive combat replacement evidence does not match the result.")
        seen.add(uid)
    if seen != losses_with_effect:
        raise ValueError("Replacement evidence must account for each actual decisive loss.")
    return {**payload, **transition, **advance, **organic, "counter_changes": list(checked.values())}


def empty_history():
    return {"version": 1, "entries": [], "cursor": 0}


def validate_move_route(route, before, after, canonical_key=tuple, hexes=None):
    if not isinstance(route, dict):
        raise ValueError("Invalid movement route.")
    path, steps = route.get("path"), route.get("steps")
    if (not isinstance(path, list) or not isinstance(steps, list)
            or not steps or len(path) != len(steps) + 1):
        raise ValueError("Movement route and step costs must have matching lengths.")
    keys = []
    for key in path:
        if (not isinstance(key, (list, tuple)) or len(key) != 4
                or any(not isinstance(value, str) for value in key[:2])
                or any(type(value) is not int for value in key[2:])):
            raise ValueError("Invalid movement route hex.")
        key = canonical_key(key)
        if (keys and key == keys[-1]) or (hexes is not None and key not in hexes):
            raise ValueError("Movement route contains a repeated step or missing hex.")
        keys.append(key)
    if keys[0] != tuple(before["hex_key"]) or keys[-1] != tuple(after["hex_key"]):
        raise ValueError("Movement route endpoints do not match its counter snapshots.")
    spent = 0
    for step in steps:
        if not isinstance(step, dict) or type(step.get("estimated")) is not bool:
            raise ValueError("Invalid movement step.")
        paid = to_fraction(step.get("spent"))
        cost = to_fraction(step.get("terrain_cost"))
        if not 0 <= paid <= cost or cost <= 0:
            raise ValueError("Invalid movement step cost.")
        spent += paid
    movement = after.get("ground_movement")
    prior = before.get("ground_movement", {})
    if movement is None:
        raise ValueError("Movement route needs a recorded MP ledger.")
    if prior.get("window") == movement["window"] and prior.get("mode") != movement["mode"]:
        raise ValueError("A route must retain the counter's committed movement mode.")
    prior_spent = prior["spent"] if prior.get("window") == movement["window"] else 0
    if spent != to_fraction(movement["spent"]) - to_fraction(prior_spent):
        raise ValueError("Movement step costs do not match the counter's MP ledger.")
    return {**route, "path": [list(key) for key in keys]}


def validate_chart_factors(record, chart, column):
    if not isinstance(record, dict) or any(type(record.get(key)) is not bool for key in (
        "attack_adjustments_complete", "round_down", "assume_full_supply",
    )):
        raise ValueError("Invalid recorded combat factors.")
    for key in ("attack", "defence", "calculated_attack", "calculated_defence"):
        value = record.get(key)
        if value is None and key.startswith("calculated_"):
            continue
        if not isinstance(value, str) or to_fraction(value) < 0:
            raise ValueError("Invalid recorded combat strength.")
    manual, concentric, modifiers = (record.get(key) for key in ("manual_drm", "concentric_drm", "modifiers"))
    if (type(manual) is not int or type(concentric) is not int or concentric not in (0, 1)
            or not isinstance(modifiers, list) or any(
                not isinstance(pair, list) or len(pair) != 2 or not isinstance(pair[0], str)
                or not pair[0].strip() or type(pair[1]) is not int for pair in modifiers
            ) or manual + concentric + sum(value for _, value in modifiers) != chart["modifier"]):
        raise ValueError("Recorded combat factor modifiers do not match the CRT modifier.")
    leads, bai, evidence = (record.get(key) for key in ("contingent_leads", "bai", "bai_source"))
    if (not isinstance(leads, dict) or any(side not in ("Attacking", "Defending")
            or not isinstance(nation, str) or not nation.strip() for side, nation in leads.items())
            or not isinstance(bai, dict) or not isinstance(evidence, str) or (bai and not evidence.strip())):
        raise ValueError("Invalid recorded combat factor ruling.")
    for uid, levels in bai.items():
        if not isinstance(uid, str) or not uid.strip() or not isinstance(levels, list) or not levels:
            raise ValueError("Invalid recorded combat BAI levels.")
        interdicted_combat_supply(None, levels)
    for key in ("heavy_aa", "ade_ready"):
        deployments = record.get(key, [])
        if (not isinstance(deployments, list) or any(not isinstance(uid, str) or not uid.strip() for uid in deployments)
                or len(set(deployments)) != len(deployments)):
            raise ValueError("Invalid recorded special combat deployment.")
    ade_source = record.get("ade_source", "")
    if not isinstance(ade_source, str) or (record.get("ade_ready") and not ade_source.strip()):
        raise ValueError("Invalid recorded national armour defence evidence.")
    at_scale, at_source = record.get("at_terrain_scale"), record.get("at_terrain_source", "")
    if not isinstance(at_source, str) or (at_scale is not None and (
            not isinstance(at_scale, str) or to_fraction(at_scale) < 0 or not at_source.strip())):
        raise ValueError("Invalid recorded anti-tank terrain ruling.")
    attack, defence = (to_fraction(record[key]) for key in ("attack", "defence"))
    if not attack or not defence:
        if not chart["manual_column"]:
            raise ValueError("A zero combat strength needs a recorded player ruling.")
        return
    odds = ground_combat_odds(attack, defence, record.get("percentile"), round_down=record["round_down"])
    allowed = ((odds.lower, odds.upper) if chart["manual_column"] and odds.threshold is None
               and odds.column is None else (odds.column,) if not chart["manual_column"] else ())
    if column not in allowed:
        raise ValueError("Recorded adjusted combat strengths do not match the CRT column.")


def validate_event_chart(kind, payload, checked):
    if kind not in ("combat_losses", "combat_retreat", "combat_advance", "combat_completion", "combat_decisive", "combat_stavka") or "chart" not in payload:
        return checked
    chart = payload["chart"]
    if not isinstance(chart, dict) or type(chart.get("manual_column")) is not bool:
        raise ValueError("Invalid recorded combat chart check.")
    if "field_fortification" in chart:
        record = chart["field_fortification"]
        if (not isinstance(record, dict) or type(record.get("level")) is not int or not 1 <= record["level"] <= 4
                or not isinstance(record.get("ruling"), str) or not record["ruling"].strip()
                or record.get("applied") != field_contribution(record["level"], record.get("other_equivalent"))):
            raise ValueError("Invalid recorded combined fortification ruling.")
    column = next((value for value in GROUND_CRT_COLUMNS
                   if f"{value.numerator}:{value.denominator}" == chart.get("column")), None)
    if column is None:
        raise ValueError("Invalid recorded CRT column.")
    _, row = ground_combat_row(chart.get("die_face"), chart.get("modifier"))
    result = ground_combat_result(column, row)
    if (type(chart.get("row")) is not int or chart["row"] != row or chart.get("result") != result
            or (kind in ("combat_losses", "combat_retreat", "combat_decisive", "combat_stavka") and checked["result"] != result)):
        raise ValueError("Recorded CRT result does not match its column, roll or combat outcome.")
    if "factors" in chart:
        validate_chart_factors(chart["factors"], chart, column)
    if "coastal_ammunition" in chart:
        supply = chart["coastal_ammunition"]
        factors = chart.get("factors") or {}
        defence = factors.get("calculated_defence")
        if (not isinstance(supply, dict) or not supply or chart["manual_column"]
                or factors.get("assume_full_supply") is not False or defence is None or to_fraction(defence) <= 0
                or to_fraction(defence) != to_fraction(factors.get("defence"))
                or any(not isinstance(uid, str) or not uid or ammo not in ("Full", "Partial")
                       for uid, ammo in supply.items())):
            raise ValueError("Coastal ammunition expenditure requires a verified contribution to the combat defence.")
    return {**checked, "chart": deepcopy(chart)}


def append_action(history, kind, before, after, description, *, ownership=None, route=None,
                  quartermaster_losses=(), transport_losses=()):
    if before == after:
        return
    entry = {"action_id": uuid4().hex, "timestamp": datetime.now(timezone.utc).isoformat(),
             "kind": kind, "unit_id": (after or before)["unit_id"],
             "description": description, "before": deepcopy(before), "after": deepcopy(after)}
    if ownership:
        entry["ownership_changes"] = validate_ownership_changes(deepcopy(ownership))
    if route is not None:
        entry["movement_route"] = validate_move_route(deepcopy(route), before, after)
    for field, losses in (("quartermaster_losses", quartermaster_losses), ("transport_losses", transport_losses)):
        if losses:
            entry[field] = validate_ground_entry_move(entry, losses, field)
    # A new action after Undo replaces the abandoned redo branch.
    history["entries"][history["cursor"]:] = [entry]
    history["cursor"] += 1


def validate_ground_entry_move(entry, losses, field, canonical_key=tuple, hexes=None):
    window = (entry["after"].get("ground_movement") or {}).get("window", [])
    route = entry.get("movement_route")
    windows = {"movement_ground_and_air", "pursuit_movement"}
    if field == "transport_losses":
        windows.add("reaction_movement")
    if entry["kind"] != "move" or len(window) != 3 or window[2] not in windows or not route:
        raise ValueError("Record reviewed entry losses in an eligible ground movement window.")
    return validate_ground_entry_losses(losses, route["path"][1:], {entry["unit_id"]}, canonical_key, hexes)


def validate_soviet_attack_on_finland(payload):
    if not isinstance(payload, dict):
        raise ValueError("Invalid Soviet attack ruling.")
    year, month, half = (payload.get(key) for key in ("year", "month", "half"))
    if type(year) is not int or year < 1939 or type(month) is not int or not 1 <= month <= 12 or half not in ("I", "II"):
        raise ValueError("The Soviet attack ruling needs a valid campaign date.")
    return dict(payload)


def validate_swedish_transit(row, canonical_key=tuple, hexes=None):
    swedish_transit_charge(row)
    origin = field_site(row.get("origin"), canonical_key, hexes)
    destination = field_site(row.get("destination"), canonical_key, hexes)
    if tuple(destination) != TORNIO or origin == destination or row.get("route_confirmed") is not True:
        raise ValueError("German Swedish transit requires a confirmed route to Tornio.")
    return {**row, "origin": origin, "destination": destination, "sp": str(to_fraction(row.get("sp")))}


def validate_swedish_dominance(row):
    if (campaign_month(row) < (1943, 7) or type(row.get("axis_invaded_ussr")) is not bool
            or type(row.get("soviet_surrender_by_deadline")) is not bool):
        raise ValueError("The Swedish dominance ruling needs both facts at the July I 1943 deadline.")
    return dict(row)


def validate_axis_rail_boundary(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or row.get("position") not in ("east", "west"):
        raise ValueError("Choose which side of the 1939 Inter-Polish boundary contains the hex.")
    return {**row, "site": field_site(row.get("site"), canonical_key, hexes)}


def append_event(history, kind, payload, description):
    validator = {
        RESOURCE_EVENT: lambda row: validate_resource_event(row, lambda site: field_site(site, tuple)),
        "dice_roll": validate_roll,
        "attack_result": validate_attack_result,
        "combat_losses": lambda payload: validate_combat_losses_event(deepcopy(payload)),
        "combat_retreat": lambda payload: validate_combat_retreat_event(deepcopy(payload)),
        "combat_decisive": lambda payload: validate_combat_decisive_event(deepcopy(payload)),
        "combat_stavka": validate_stavka_combat,
        "combat_advance": lambda payload: validate_combat_advance_event(deepcopy(payload)),
        "supply_collapse": lambda payload: validate_supply_event(deepcopy(payload), "supply_collapse"),
        "supply_batch": lambda payload: validate_supply_event(deepcopy(payload), "supply_batch"),
        "reinforcement_arrival": validate_reinforcement_arrival,
        FOREIGN_AID: validate_foreign_aid,
        ORANIENBAUM_SUPPLY: lambda payload: validate_supply_event(deepcopy(payload), ORANIENBAUM_SUPPLY),
        ROAD_OF_LIFE_REVIEW: validate_road_of_life_review,
        "supply_logistics": lambda payload: validate_logistics_event(deepcopy(payload)),
        "soviet_attack_on_finland": validate_soviet_attack_on_finland,
        IDENTITY_REVIEW: validate_identity_review,
        "swedish_transit": validate_swedish_transit,
        "swedish_dominance": validate_swedish_dominance,
        "national_operation": validate_national_operation,
        ORDER_227: lambda row: validate_soviet_order_event(ORDER_227, row),
        ORDER_270: lambda row: validate_soviet_order_event(ORDER_270, row),
        STAVKA_WITHDRAWAL: lambda row: validate_soviet_order_event(STAVKA_WITHDRAWAL, row),
        **{event: lambda row, event=event: validate_baku_event(event, row) for event in BAKU_EVENTS},
        SWEDISH_RAIL_CONCESSION: validate_swedish_concession,
        "axis_rail_boundary": validate_axis_rail_boundary,
        "turn_advance": validate_turn_advance_event,
        OPTIONAL_RULES_CHANGE: validate_optional_rules_change,
        NAVAL_AIR_ASSIGNMENT: validate_naval_air_assignment,
        ORDER: validate_order,
        COMBAT_ORDER: validate_combat_order,
        CARPET: validate_carpet,
        CARPET_REVIEW: validate_carpet_review,
        AIR_SPOTTING: validate_air_spotting,
        NAVAL_AIR_STRIKE: validate_naval_air_strike,
        AIR_RECOVERY: validate_air_recovery,
        AIR_QM_ASSIGNMENT: validate_air_qm_assignment,
        AIR_QM_INTERDICTION: validate_air_qm_interdiction,
        AIR_QM_FIGHTERS: lambda row: validate_air_qm_interdiction(row, fighters=True),
        CARRIER_AIR: validate_carrier_air,
        TURN_END_REVIEW: validate_end_review,
        TURN_REMINDER: validate_reminder,
        SOURCE_ROSTER: lambda row: validate_source_roster(row, field_site),
        **{kind: lambda row, kind=kind: validate_system_action(kind, row)
           for kind in (SUPPLY_PROFILE, SUPPLY_FUND, SUPPLY_RAIL, SUPPLY_USE, SUPPLY_AQM)},
        HANDOFF_OPENED: validate_opened,
        "reaction_overrun": validate_reaction_overrun,
        "ground_overrun": lambda payload: validate_ground_overrun(deepcopy(payload)),
        **dict.fromkeys(COMBAT_TURN_ACTIONS, validate_turn_transition),
        "weather_roll": validate_weather_roll_event,
        "subzone_weather": validate_subzone_weather_event,
        "regional_ice_roll": validate_regional_ice_roll,
        "regional_ice_apply": validate_regional_ice_apply,
        "initiative_check": validate_initiative_event,
        "hex_ownership": lambda changes: validate_ownership_changes(changes, allow_neutral=True),
        "sea_ice_review": validate_sea_ice_review,
        "sea_ice_survival": validate_ice_exposure,
        "sea_ice_thaw": lambda row: validate_ice_exposure(row, thaw=True),
        "air_readiness": validate_air_readiness,
        "air_transfer": validate_air_transfer,
        "air_transport": validate_air_transport,
        "airbase_operation": validate_airbase_operation,
        PORT_RESTORATION: validate_port_restoration,
        PORT_SHIPPING: validate_port_shipping,
        "naval_task_group": validate_naval_task_group,
        "naval_transit": validate_naval_transit,
        DIVISION_ROUND: validate_division_round,
        DIVISION_SPLIT: validate_division_split,
        NAVAL_DISPERSAL: validate_naval_dispersal,
        "naval_port_service": validate_naval_port_service,
        NRP_EVENT: validate_naval_repair_points,
        OB_NAVAL_READINESS: validate_ob_naval_readiness,
        NORWAY_SSF_LOSS: validate_norway_ssf_loss,
        SOVIET_FACTORY_COMMISSION: validate_factory_commission,
        SOVIET_FACTORY_CAPTURE: validate_factory_capture,
        FACTORY_RECONSTRUCTION: validate_factory_reconstruction,
        SOVIET_NAVAL_MAINTENANCE: validate_soviet_naval_maintenance,
        SOVIET_POCKET_SURRENDER: validate_opening_pocket_surrender,
        SOVIET_CAMPAIGN_REVIEW: validate_soviet_campaign_review,
        SOVIET_RECOVERY: validate_soviet_recovery,
        SOVIET_MANPOWER: validate_soviet_manpower,
        GUARDS_CONVERSION: validate_guards_conversion,
        GUARDS_FORMATION: validate_guards_formation,
        PARTISAN_ACTION: validate_partisan_action,
        PARTISAN_ALLOCATION: validate_partisan_allocation,
        NATIONAL_SURRENDER: validate_national_surrender,
        ROMANIAN_DEFECTION: validate_minor_peace,
        FINNISH_DECISION: lambda row: validate_minor_peace(row, finnish=True),
        FINNISH_RETREAT: validate_finnish_retreat,
        STRATEGIC_STRIKE: validate_strategic_strike,
        **{event: lambda row, event=event: validate_strategic_map_action(event, row) for event in STRATEGIC_EVENTS},
        GROUND_NIM: validate_ground_nim,
        GROUND_NIM_CONTACT: validate_ground_nim_contact,
        VICTORY_EVENT: validate_victory_event,
        SUPPLY_TERMINAL_CAPTURE: validate_supply_terminal_capture,
        DEFECTION_PRIZE: validate_defection_prize,
        DEFECTION_ESCAPE: validate_defection_escape,
        DEFECTION_TRANSPORT_RELEASE: validate_defection_transport_release,
        STACK_REVEAL: validate_stack_marker,
        SOVIET_SPECIAL_ACTION: validate_soviet_special_action,
        SPECIAL_FORCES_STRANDED: validate_stranded_special_forces,
        QM_WEATHER_LOSSES: validate_qm_weather,
        RIVER_MOVE: validate_river_move,
        RIVER_FERRY: validate_river_ferry,
        RIVER_SUPPORT: validate_river_support,
        RIVER_CARGO: validate_river_cargo,
        EVACUATION: validate_amphibious_evacuation,
        RIVER_ASSAULT_RESULT: validate_river_assault_result,
        RIVER_DAMAGE: lambda row: validate_river_hull(row, damage=True),
        RIVER_REPAIR: validate_river_hull,
        RIVER_OPERATION: validate_river_operation,
        SOVIET_SKI_CONVERSION: validate_ski_conversion,
        GROUND_RECCE: validate_ground_recce,
        OPENING_AIR_REVIEW: validate_opening_air_review,
        "naval_refuel": validate_naval_refuel,
        "naval_cargo": validate_naval_cargo,
        "convoy_engagement": validate_convoy_scatter,
        "sea_route_review": validate_sea_route,
        NAVAL_ICE_REVIEW: validate_naval_ice_review,
        ARCTIC_TURNAROUND: validate_arctic_turnaround,
        SUBMARINE_PATROL: validate_submarine_patrol,
        AIR_ASW: validate_air_asw,
        "naval_spotting": validate_naval_spotting,
        "coastal_watch": validate_coastal_watch,
        "naval_nim": validate_naval_nim,
        "nim_contact": validate_nim_contact,
        "close_air_support": validate_cas,
        "airbase_strike": validate_airbase_strike,
        "infrastructure_strike": validate_infrastructure_strike,
        "yard_repair": validate_yard_repair,
        "port_repair": validate_port_repair,
        "airborne_surprise": validate_airborne_surprise,
        "ground_surprise": validate_ground_surprise,
        "airborne_plan": lambda row: validate_airborne(row, planning=True),
        "airborne_drop": validate_airborne,
        "airborne_assault_result": validate_airborne_assault_result,
        "naval_gunfire": validate_naval_gunfire,
        RIVER_QM_INTERDICTION: validate_river_qm_interdiction,
        "coastal_fire": validate_coastal_fire,
        "coastal_supply": validate_coastal_supply,
        FORT_STATUS: validate_fortification_status,
        "coastal_emplacement": validate_coastal_emplacement,
        TERMINAL_EMPLACEMENT: validate_terminal_emplacement,
        TERMINAL_REPLACEMENT: validate_terminal_replacement,
        QM_REPLACEMENT: lambda row: validate_terminal_replacement(row, quartermaster=True),
        QM_EMPLACEMENT: lambda row: validate_terminal_emplacement(row, quartermaster=True),
        TERMINAL_QM_CARRIAGE: validate_terminal_qm_carriage,
        TERMINAL_TRANSIT: validate_terminal_transit,
        "naval_reorganize": validate_naval_reorganize,
        "naval_ras": validate_naval_ras,
        **{event: lambda row, event=event: validate_air_replacement(event, row) for event in AIR_REPLACEMENT_EVENTS},
        "air_supply": validate_air_supply,
        "infantry_air_stock": validate_infantry_air_stock,
        "air_aa_review": validate_air_defense_review,
        HEAVY_AA_MODE: validate_heavy_aa_mode,
        POSITIONAL_AA_TRANSFER: validate_positional_aa_transfer,
        ORGANIC_AA_DESTROYED: validate_organic_aa_destruction,
        "air_atac_review": lambda row: validate_air_defense_review(row, air_to_air=True),
        "ownership_ruling": validate_ownership_ruling,
        "opening_ur": validate_fortified_region_event,
        **{event: lambda value, event=event: validate_ground_movement_event(event, deepcopy(value))
           for event in GROUND_MOVEMENT_EVENTS},
        **{event: lambda value, event=event: validate_replacement_event(event, deepcopy(value))
           for event in REPLACEMENT_ACTIONS},
        **{event: lambda value, event=event: validate_rail_event(event, deepcopy(value)) for event in RAIL_EVENTS},
        **{event: lambda value, event=event: validate_water_event(event, deepcopy(value)) for event in WATER_EVENTS},
        FIELD_EVENT: lambda value: validate_field_event(deepcopy(value)),
        FORMATION_EVENT: validate_formation_change,
        ENGINEERING_EVENT: validate_engineering_work,
    }.get(kind)
    if validator is None:
        raise ValueError("Unsupported history event.")
    if (kind in LOSS_ACTIONS and payload.get("attack_id") and isinstance(payload.get("before_turn"), dict)
            and (state := combat_orders(history["entries"][:history["cursor"]], payload["before_turn"])) is not None):
        payload = {**payload, "replacement_isolation": isolation_findings(state, payload["attack_id"])}
    entry = {"action_id": uuid4().hex, "timestamp": datetime.now(timezone.utc).isoformat(),
             "kind": kind, "description": description,
             "payload": validate_event_chart(kind, payload, validator(payload)),
             "before": None, "after": None}
    chart = payload.get("chart") if isinstance(payload, dict) else None
    if isinstance(chart, dict) and chart.get("coastal_ammunition"):
        records = [*history["entries"][:history["cursor"]], entry]
        validate_combat_history(records)
        CoastalSupplyLedger(records)
    if kind in REPLACEMENT_ACTIONS:
        replacement_history([*history["entries"][:history["cursor"]], entry])
    if kind in LOGISTICS_REPLACEMENTS:
        records = [*history["entries"][:history["cursor"]], entry]
        replacement_history(records)
        if kind == TERMINAL_REPLACEMENT:
            supply_balances(records)
    if kind == NRP_EVENT:
        naval_repair_accounts([*history["entries"][:history["cursor"]], entry])
    if kind == FOREIGN_AID:
        records = [*history["entries"][:history["cursor"]], entry]
        replacement_history(records)
        air_replacement_history(records)
        supply_balances(records)
    if kind in (EVACUATION, "turn_advance") and any(
            row["kind"] == EVACUATION for row in [*history["entries"][:history["cursor"]], entry]):
        replacement_history([*history["entries"][:history["cursor"]], entry])
    if kind == FACTORY_RECONSTRUCTION:
        FactoryReconstructionLedger([*history["entries"][:history["cursor"]], entry])
    if kind in (*MAINTENANCE_ACTIVITY, SOVIET_NAVAL_MAINTENANCE, "naval_task_group"):
        SovietNavalMaintenanceLedger([*history["entries"][:history["cursor"]], entry])
    if kind in (SOVIET_NAVAL_MAINTENANCE, RIVER_OPERATION, "reinforcement_arrival"):
        supply_balances([*history["entries"][:history["cursor"]], entry])
    if kind == "ground_overrun" and {"opening_shock_ase", "july_shock"} & entry["payload"]["review"].keys():
        opening_shock_usage([*history["entries"][:history["cursor"]], entry])
    if kind == "ground_overrun" and entry["payload"].get("organic_defence"):
        validate_facility_history([*history["entries"][:history["cursor"]], entry])
    if kind in (*FACILITY_COUNTER_EVENTS, SUPPLY_AQM, ENGINEERING_EVENT, NAVAL_ICE_REVIEW, NAVAL_DISPERSAL, NAVAL_AIR_ASSIGNMENT,
                "naval_spotting", "coastal_watch", "naval_nim", "nim_contact") or (
            kind == STRATEGIC_SWITCH and "naval_group_loss" in entry["payload"]):
        validate_facility_history([*history["entries"][:history["cursor"]], entry])
    from game.target_aa import modes_in_entry, validate_mode_history

    if modes_in_entry(entry)[1]:
        validate_mode_history([*history["entries"][:history["cursor"]], entry])
    if kind == FORMATION_EVENT:
        validate_formation_history([*history["entries"][:history["cursor"]], entry])
    if kind in ("naval_refuel", "naval_port_service"):
        supply_balances([*history["entries"][:history["cursor"]], entry])
    if kind == ARCTIC_TURNAROUND:
        supply_balances([*history["entries"][:history["cursor"]], entry])
    if kind in (NORWAY_SSF_LOSS, "turn_advance"):
        norway_ssf_pending([*history["entries"][:history["cursor"]], entry])
    if kind == "coastal_supply" and entry["payload"]["operation"] == "gsp":
        supply_balances([*history["entries"][:history["cursor"]], entry])
    if kind == RESOURCE_EVENT:
        records = [*history["entries"][:history["cursor"]], entry]
        supply_balances(records)
        if entry["payload"]["operation"] == "rail":
            CapacityLedger(records)
    if kind == TERMINAL_TRANSIT and entry["payload"]["operation"] != "lost":
        CapacityLedger([*history["entries"][:history["cursor"]], entry])
    if kind == "swedish_transit":
        supply_balances([*history["entries"][:history["cursor"]], entry])
    if kind == SOVIET_FACTORY_COMMISSION:
        supply_balances([*history["entries"][:history["cursor"]], entry])
    if kind == SWEDISH_RAIL_CONCESSION:
        swedish_concession_state([*history["entries"][:history["cursor"]], entry])
    if kind == "national_operation":
        validate_national_operation_history([*history["entries"][:history["cursor"]], entry])
    if kind in (OPENING_AIR_REVIEW, ORDER_227, ORDER_270, STAVKA_WITHDRAWAL, "combat_stavka"):
        validate_soviet_order_history([*history["entries"][:history["cursor"]], entry])
    if kind in BAKU_EVENTS:
        validate_baku_history([*history["entries"][:history["cursor"]], entry])
    if kind in (SOVIET_CAMPAIGN_REVIEW, SOVIET_POCKET_SURRENDER):
        campaign_ledger([*history["entries"][:history["cursor"]], entry])
    if kind == SOVIET_RECOVERY:
        SovietRecoveryLedger([*history["entries"][:history["cursor"]], entry])
    if kind in (SOVIET_SPECIAL_ACTION, SOVIET_SKI_CONVERSION):
        validate_soviet_special_history([*history["entries"][:history["cursor"]], entry])
    if kind in (RIVER_MOVE, RIVER_FERRY):
        river_movement_history([*history["entries"][:history["cursor"]], entry])
    if kind == RIVER_SUPPORT:
        river_support_history([*history["entries"][:history["cursor"]], entry])
    if kind in (RIVER_CARGO, RIVER_DAMAGE, RIVER_OPERATION) or (
            kind == "infrastructure_strike" and entry["payload"].get("river_strike")):
        records = [*history["entries"][:history["cursor"]], entry]
        cargo_manifest(records)
        if kind == RIVER_CARGO and entry["payload"]["cargo"].get("kind") == "stock":
            supply_balances(records)
    if kind in (GROUND_RECCE, "combat_decisive", "combat_stavka"):
        validate_ground_recce_history([*history["entries"][:history["cursor"]], entry])
    if kind in (SOVIET_MANPOWER, GUARDS_FORMATION):
        replacement_history([*history["entries"][:history["cursor"]], entry])
    if kind in (PARTISAN_ACTION, PARTISAN_ALLOCATION):
        validate_partisan_history([*history["entries"][:history["cursor"]], entry])
    if kind in (GROUND_NIM, GROUND_NIM_CONTACT):
        validate_ground_nim_history([*history["entries"][:history["cursor"]], entry])
    if kind in (VICTORY_EVENT, SUPPLY_TERMINAL_CAPTURE):
        validate_victory_history([*history["entries"][:history["cursor"]], entry])
    if kind == NATIONAL_SURRENDER:
        records = [*history["entries"][:history["cursor"]], entry]
        validate_government_history(records)
        validate_finnish_decision_history(records)
        if closed_replacement_nation(entry["payload"]):
            replacement_history(records)
            air_replacement_history(records)
    if kind in DEFECTION_NAMES:
        records = [*history["entries"][:history["cursor"]], entry]
        if kind == FINNISH_DECISION:
            validate_finnish_decision_history(records)
        else:
            romanian_campaign_state(records)
        if entry["payload"].get("result") == "defected":
            replacement_history(records)
            air_replacement_history(records)
    if kind == FINNISH_RETREAT:
        validate_finnish_decision_history([*history["entries"][:history["cursor"]], entry])
    if kind == STRATEGIC_STRIKE or kind in OTHER_ENGINEERING_EVENTS:
        validate_strategic_history([*history["entries"][:history["cursor"]], entry])
    if kind in (STACK_REVEAL, SOVIET_SPECIAL_ACTION):
        validate_stack_marker_history([*history["entries"][:history["cursor"]], entry])
    if kind in (ORANIENBAUM_SUPPLY, ROAD_OF_LIFE_REVIEW):
        northern_supply_history([*history["entries"][:history["cursor"]], entry])
    if kind in (*AIR_REPLACEMENT_EVENTS, GUARDS_CONVERSION):
        air_replacement_history([*history["entries"][:history["cursor"]], entry])
    if kind in ("air_supply", "infantry_air_stock", "naval_cargo"):
        prefix = history["entries"][:history["cursor"]]
        records = [*prefix, entry]
        if kind == "air_supply":
            row = entry["payload"]
            available = air_supply_available(prefix, row["side"], row["nation"], row["service"], tuple(row["origin"]),
                                             row["window"][:2], row["resource"])
            if to_fraction(row.get("requested_amount", row["amount"])) > available:
                raise ValueError("The departure supply was not eligible to fly this Player Turn.")
            supply_balances(records)
        elif kind == "infantry_air_stock":
            replacement_history(records)
        else:
            supply_balances(records)
            if entry["payload"]["cargo"]["kind"] == "srp":
                replacement_history(records)
        infantry_air_stock(records)
    if kind in (CAPACITY_EVENT, INVADED_RAIL_NETWORK, INVADED_RAIL_YARD, SOVIET_RAIL_CAPTURE, SOVIET_RAIL_TRANSFER, SOVIET_FACTORY_EVACUATION,
                SOVIET_FACTORY_CAPTURE, STRATEGIC_RAIL_MOVE, "rail_move", WATER_MOVE, WATER_CARGO):
        CapacityLedger([*history["entries"][:history["cursor"]], entry])
    if kind in STRATEGIC_EVENTS:
        validate_strategic_map_history([*history["entries"][:history["cursor"]], entry])
    if kind in WATER_EVENTS:
        records = [*history["entries"][:history["cursor"]], entry]
        WaterLedger(records)
        if kind == WATER_CARGO:
            supply_balances(records)
    if kind == FIELD_EVENT or kind == "turn_advance" and "field_decay" in entry["payload"]:
        field_fortifications([*history["entries"][:history["cursor"]], entry])
    if kind in (SUPPLY_PROFILE, SUPPLY_FUND, SUPPLY_RAIL, SUPPLY_USE, SUPPLY_AQM) or (
            kind == QM_EMPLACEMENT and entry["payload"].get("river_port")):
        records = [*history["entries"][:history["cursor"]], entry]
        SupplyProfileLedger(records)
        if kind == SUPPLY_RAIL:
            CapacityLedger(records)
        if kind in (SUPPLY_FUND, SUPPLY_USE, SUPPLY_AQM):
            supply_balances(records)
    history["entries"][history["cursor"]:] = [entry]
    history["cursor"] += 1


def river_hull_history(entries):
    repairs, declared, applied = {}, {}, set()
    outcomes, builds, engagements, journeys = set(), set(), set(), {}
    for entry in entries:
        kind, row = entry["kind"], entry.get("payload") or {}
        if kind == "combat_declaration":
            state = row["after_turn"]
            stamp = [state["game_turn"], state["player_turn_index"]]
            for attack in state["declared_attacks"]:
                declared[attack["attack_id"]] = (list(attack["target_hex"]), stamp, phasing_side(state))
        if kind == RIVER_DAMAGE:
            key = row["attack_id"], row["unit_id"]
            enemy = "allied" if row["side"] == "axis" else "axis"
            if key in applied or declared.get(key[0]) != (row["site"], row["window"][:2], enemy):
                raise ValueError("Record flotilla hull damage once per declared ground attack at its bank.")
            applied.add(key)
        if kind == RIVER_MOVE:
            journeys[entry["action_id"]] = row
        if kind == RIVER_OPERATION:
            operation, uid = row["operation"], row["unit_id"]
            if operation == "rebuild":
                authority = row["side"], row["authority"].strip().casefold()
                if authority in builds:
                    raise ValueError("This RSP arrival authority has already been used.")
                builds.add(authority)
            elif operation in ("engage", "coastal"):
                stamp = tuple(row["window"]), tuple(sorted(row["participants"])), row.get("coastal_leg")
                if stamp in engagements:
                    raise ValueError("This pair of craft has already resolved that river contact.")
                engagements.add(stamp)
                if operation == "coastal":
                    leg = journeys.get(row.get("coastal_leg"), {})
                    if (leg.get("unit_id") != uid or leg.get("window") != row["window"]
                            or not any(step["waterway"] == "Partial Sea" for step in leg.get("steps", ()))):
                        raise ValueError("Coastal interception must match the recorded transit leg.")
                else:
                    repairs.pop(uid, None)
            elif operation != "forced_entry" or row["window"][2] == "combat_resolution":
                snapshot = next(change for change in row["counter_changes"] if change["unit_id"] == uid)
                key = row.get("attack_id"), uid, operation
                enemy = "allied" if row["side"] == "axis" else "axis"
                if (key in outcomes or declared.get(key[0]) != (list(snapshot["before"]["hex_key"]), row["window"][:2], enemy)):
                    raise ValueError("Record the river defender's result once at the declared ground battle.")
                outcomes.add(key)
        if kind == RIVER_REPAIR:
            uid = row["unit_id"]
            prior = repairs.get(uid)
            if row["operation"] == "start":
                if prior:
                    raise ValueError("Repair is already underway at this river town.")
                repairs[uid] = row
            elif (not prior or (prior["site"], prior["side"]) != (row["site"], row["side"])
                    or row["window"][0] <= prior["window"][0]):
                raise ValueError("Repairs require a full idle Game Turn at the same friendly river town or city.")
            else:
                del repairs[uid]
            continue
        if not repairs:
            continue
        if kind in (RIVER_MOVE, RIVER_FERRY, RIVER_SUPPORT, RIVER_CARGO):
            repairs.pop(row.get("carrier") if kind == RIVER_CARGO else row.get("unit_id"), None)
        if kind == "move":
            repairs.pop(entry["unit_id"], None)
        for change in counter_changes(entry):
            before, after = change["before"] or {}, change["after"] or {}
            if any(before.get(field) != after.get(field) for field in ("hex_key", "mission", "naval_task_group")):
                repairs.pop(change["unit_id"], None)
        for change in ownership_changes(entry):
            for uid, prior in list(repairs.items()):
                if list(change["key"]) == prior["site"] and change["after"] != prior["side"]:
                    del repairs[uid]
    return repairs


def validate_facility_history(entries):
    from game.regional_ice import pending_regional_rolls, regional_markers, regional_timing
    from game.sea_ice import regional_conditions
    from game.target_aa import organic_recovery_limit
    validate_project_history(entries)
    FortificationLedger(entries)
    if any(entry["kind"] in (RIVER_DAMAGE, RIVER_REPAIR, RIVER_OPERATION) for entry in entries):
        river_hull_history(entries)
    bases, groups = {}, {}
    commando_sabotage = set()
    evacuation_beaches, evacuation_legs, evacuation_loads = set(), set(), {}
    evacuation_captures, evacuation_units, evacuation_lc, evacuation_contacts = set(), set(), {}, {}
    coastal_supply = CoastalSupplyLedger()
    watchers = CoastalWatchContacts()
    nim = NavalIntelligenceContacts()
    port_damage = PortDamage()
    yard_strikes = []
    airborne_landings, declared_attacks = {}, {}
    river_landings, glider_flights = {}, []
    surprise_attacks = set()
    anchors, edges, visited, zone_water = {}, {}, {}, {}
    strategic_ports, strategic_approaches = {}, {}
    spotted_attempts = set()
    spotted_groups, failed_spotters, engagements = set(), set(), {}
    division_engagements, actual_spotters, pending_screens = {}, defaultdict(set), set()
    carrier_sorties, carrier_turnarounds, convoy_air_assignments = {}, {}, {}
    evaded_attacks = set()
    naval_support, sailing_legs, coastal_responses = {}, {}, set()
    search_by_zone, port_fuel, legacy_port_fuel, port_cargo = {}, {}, {}, {}
    small_port_nsp = set()
    floatplane_rows = defaultdict(list)
    landed_cargo = set()
    beach_committed, beach_lc_used = set(), set()
    scattered = set()
    cas_sides = {}
    ice_by_site, ice_checks, persistent_ice, sea_variation_windows = {}, set(), set(), set()
    winter_lines, icebreakers = defaultdict(dict), {}
    submarine_states, submarine_pairs, submarine_rows, dispersals, extended_by_segment = {}, {}, [], {}, {}
    dkm_departures = {}
    ground_arrivals = set()
    naval_commissioned = set()
    readiness_orders = set()
    port_restorations = {}
    shipping_captures, shipping_releases = {}, set()
    air_qm_assignments = {}
    air_qm_losses, air_qm_shots, air_qm_affected, profiled_deliveries = {}, set(), set(), {}
    latest_supply_delivery, current_general_delivery, offensive_commitments = {}, {}, {}

    def has_contact(turn, side, group):
        key = turn, side, group
        state = groups.get(group, (None, {}))[1]
        return (key in spotted_groups or key in evacuation_contacts and evacuation_contacts[key] == state.get("site")
                or watchers.spotted(side, group) or nim.spotted(turn, side, group)
                or group in shadow_contacts(submarine_rows, list(turn), side))

    for index, entry in enumerate(entries):
        kind = entry["kind"]
        payload = entry.get("payload")
        if kind == AIR_QM_ASSIGNMENT:
            marker = payload["marker"]
            prior = air_qm_assignments.get(marker)
            if payload["operation"] == "form":
                if prior and prior["operation"] == "form":
                    raise ValueError("Release the previous Air Quartermaster roster before assigning another.")
            elif (not prior or prior["operation"] != "form" or payload["site"] != prior["site"]
                  or any(prior["lift"].get(uid) != amount for uid, amount in payload["lift"].items())):
                raise ValueError("Release only aircraft from the current Air Quartermaster assignment.")
            air_qm_assignments[marker] = payload
            air_qm_losses[marker] = set()
        if kind == SUPPLY_AQM:
            assignment = air_qm_assignments.get(payload["marker"])
            if (not assignment or assignment["operation"] != "form" or assignment["site"] != payload["base"]
                    or assignment["side"] != payload["side"] or assignment["window"][0] >= payload["window"][0]):
                raise ValueError("Reserve priority lift for a live Air Quartermaster at its recorded base.")
        if kind == SUPPLY_USE:
            uid = payload["unit_id"]
            if continuation := payload.get("continuing_air_qm"):
                marker = next(iter(payload.get("air_qm_legs", {})), None)
                prior = profiled_deliveries.get(continuation)
                supply_marker = payload["counter_changes"][0]["after"]["supply_marker"]
                if (continuation != latest_supply_delivery.get(uid)
                        or not continues_air_qm_drop(payload, prior, supply_marker, air_qm_assignments.get(marker))):
                    raise ValueError("Continuing E2 support must use the recipient's previous live Air Quartermaster route.")
            for marker, leg in payload.get("air_qm_legs", {}).items():
                if to_fraction(leg.get("interdiction", 0)) != remaining_interdiction(entries[:index], payload["window"], marker):
                    raise ValueError("Use the recorded unspent Air Quartermaster interdiction against this delivery.")
            profiled_deliveries[entry["action_id"]] = payload
            latest_supply_delivery[uid] = entry["action_id"]
            if payload["status"] != "Offensive":
                current_general_delivery[uid, tuple(payload["window"][:2])] = payload
        if kind in (SUPPLY_USE, "supply_logistics"):
            for change in payload.get("counter_changes", ()):
                supplied = (change.get("after") or {}).get("ground_supply", {})
                if supplied.get("status") == "Offensive":
                    stamp = tuple(supplied["player_turn"])
                    if offensive_supply_snapshots(entry, stamp):
                        offensive_commitments[change["unit_id"], stamp] = entry["action_id"], change
        if kind in AIR_QM_COMBAT:
            marker, stamp = payload["marker"], tuple(payload["window"][:2])
            assignment = air_qm_assignments.get(marker)
            if (not assignment or assignment["operation"] != "form" or assignment["window"][0] >= stamp[0]
                    or set(payload["aircraft"]) != assignment["lift"].keys() - air_qm_losses[marker]):
                raise ValueError("Interdiction requires the current assigned Air Quartermaster roster.")
            shot_keys = {(stamp, uid) for uid in payload.get("sources", payload.get("flights", {}))}
            if shot_keys & air_qm_shots:
                raise ValueError("An AA counter or fighter can only interdict once per Player Turn.")
            anchor = profiled_deliveries.get(payload["delivery_id"], {})
            attacking_leg = anchor.get("air_qm_legs", {}).get(marker, {})
            if kind == AIR_QM_FIGHTERS:
                endpoints = attacking_leg.get("endpoints")
                if (not endpoints or endpoints[0] != assignment["site"] or payload["contact"] in endpoints
                        or sum(payload["leg_distances"]) != attacking_leg.get("distance")):
                    raise ValueError("The fighter contact must be between the endpoints on the recorded shortest air leg.")
            for delivery_id in (payload["delivery_id"], *(row["id"] for row in payload["recipients"].values())):
                delivery = profiled_deliveries.get(delivery_id)
                if (not delivery or tuple(delivery["window"][:2]) != stamp or delivery["side"] != payload["side"]
                        or marker not in delivery.get("air_qm_legs", {})
                        or (delivery["status"] != "Offensive" and delivery["status"] not in AA_INTERRUPTED_SUPPLY)
                        or list(delivery["counter_changes"][0]["after"]["hex_key"]) != payload["site"]):
                    raise ValueError("Interdict only a recorded current Air Quartermaster delivery at this hex.")
                if kind == AIR_QM_FIGHTERS and delivery["air_qm_legs"][marker].get("endpoints") != endpoints:
                    raise ValueError("Fighter interdiction must hit recipients of the contacted flight leg.")
            snapshots = {change["unit_id"]: change for change in payload["counter_changes"]}
            for uid, outcome in payload["recipients"].items():
                delivery = profiled_deliveries[outcome["id"]]
                if (outcome["id"] in air_qm_affected or delivery["unit_id"] != uid
                        or to_fraction(delivery["sp"]) != to_fraction(outcome["sp"])):
                    raise ValueError("Each recipient can lose its recorded delivery only once.")
                if outcome["before"] == "Offensive":
                    commitment_id, commitment = offensive_commitments.get((uid, stamp), (None, None))
                    affected = snapshots[uid]
                    if not commitment or not current_supply_matches(affected["before"], commitment["after"]):
                        raise ValueError("Identify the live Offensive Supply expenditure before interdiction.")
                    if basis_id := outcome.get("offensive_id"):
                        if (basis_id != commitment_id or delivery["status"] not in ("General", "E1")
                                or not current_supply_matches(commitment["before"], delivery["counter_changes"][0]["after"])):
                            raise ValueError("The attacked Air Quartermaster must have supplied the Offensive commitment's General basis.")
                    else:
                        ordinary = current_general_delivery.get((uid, stamp), {})
                        if (commitment_id != outcome["id"] or delivery["status"] != "Offensive"
                                or not current_supply_matches(affected["after"], commitment["before"])
                                or (ordinary and current_supply_matches(commitment["before"], ordinary["counter_changes"][0]["after"])
                                    and same_air_qm_flight(delivery, ordinary, marker))):
                            raise ValueError("Restore the earlier supply only when a distinct Offensive flight is interdicted.")
                elif delivery["status"] != outcome["before"]:
                    raise ValueError("Match the recipient's supply status to the attacked delivery.")
                air_qm_affected.add(outcome["id"])
            air_qm_shots.update(shot_keys)
            air_qm_losses[marker].update(uid for uid, result in payload["losses"].items() if not to_fraction(result["lift"]))
        if kind == DEFECTION_PRIZE:
            validate_prize_source(entries[:index], payload)
        elif kind == DEFECTION_TRANSPORT_RELEASE:
            validate_defection_transport_source(entries[:index], payload)
        elif kind == DEFECTION_ESCAPE:
            row = payload
            gid = row["group_id"]
            expected = ("allied", row["before_group"]) if row["before_group"] is not None else None
            orders = pending_defection_escapes(entries[:index])
            if (groups.get(gid) != expected or gid in engagements
                    or any(anchors.get(tuple(row[key])) != row["zone"] for key in ("site", "anchor"))
                    or any((decision := orders.get(change["unit_id"])) is None or decision["action_id"] != row["source_id"]
                           or tuple(decision["payload"]["window"][:2]) > tuple(row["window"][:2])
                           for change in row["counter_changes"])):
                raise ValueError("Escape must follow the unresolved defection result at the reviewed port and sea zone.")
            if gid is not None:
                groups[gid] = "allied", row["after_group"]
                sailing_legs.pop(gid, None)
        if kind == NAVAL_AIR_ASSIGNMENT:
            key = payload["window"][0], payload["unit_id"]
            if key in convoy_air_assignments:
                raise ValueError("Convoy protection is fixed until the next Game Turn.")
            if payload["role"] == "convoy_protection":
                if not any(side == payload["side"] and payload["carrier"] in group["members"]
                           for side, group in groups.values()):
                    raise ValueError("Assign convoy protection from the recorded friendly escort carrier group.")
                convoy_air_assignments[key] = payload
        if kind in ("naval_task_group", "weather_roll"):
            storms = payload.get("offshore_storms" if kind == "naval_task_group" else "storm_barges", {})
            for group, storm in storms.items():
                prior = groups.get(group)
                if prior is None or prior[1] != storm["before_group"] or group in engagements:
                    raise ValueError("Storm losses require the recorded offshore convoy.")
                if any(cost["side"] != prior[0] for cost in storm.get("civilian_barges", {}).values()):
                    raise ValueError("Civilian replacement belongs to the offshore convoy's side.")
                groups[group] = prior[0], storm["after_group"]
        if kind == OB_NAVAL_READINESS:
            order_key = (payload["opening_id"], tuple(payload["due"]))
            if order_key in readiness_orders:
                raise ValueError("Each published readiness order may be recorded only once.")
            readiness_orders.add(order_key)
        if kind in ("combat_losses", "combat_retreat", "combat_decisive", "ground_overrun") and (organic := payload.get("organic_defence")):
            limit = organic_recovery_limit(entries[:index], tuple(organic["site"]), organic["side"],
                                           payload["before_turn"]["game_turn"])
            if limit != organic["recovery_limit"]:
                raise ValueError("Organic AA ground strength must use the recorded destruction and recapture history.")
        coastal_supply.apply(kind, entry.get("payload"))
        watchers.apply(entry)
        if kind not in ("nim_contact", SUBMARINE_PATROL, AIR_ASW):
            nim.apply(entry)
        if kind == AIR_RECOVERY and (ferry := payload.get("overseas_ferry")):
            water = WaterLedger(entries[:index])
            service = water.services.get(ferry)
            source = tuple(payload["supply_source"])
            route = tuple(map(tuple, payload["overseas_msr"]))
            if (not service or service["kind"] != "open_general" or service["side"] != payload["side"]
                    or source not in set(map(tuple, service["ends"])) or water.hits(service)
                    or route[:len(service["path"])] != ferry_hex_path(service, source)):
                raise ValueError("An Overseas diversion must use its recorded friendly and operational ferry service.")
        if kind == CARRIER_AIR or kind == AIR_RECOVERY and entry["payload"].get("deck"):
            row = entry["payload"]
            evidence = row.get("deck", row)
            gid = evidence["group_id"]
            if groups.get(gid) != (row["side"], evidence["before_group"]) or gid in engagements:
                raise ValueError("Carrier operations must use the ship's live task group outside surface combat.")
            if kind == CARRIER_AIR and row.get("ship_launch_facility"):
                from rules.engineering import naval_facility_works

                if (row["operation"] != "board" or (tuple(row["site"]), row["ship_launch_facility"])
                        not in naval_facility_works(entries[:index])):
                    raise ValueError("Load ship-launched aircraft at their verified Naval Base or Dockyard.")
            if kind == CARRIER_AIR and row["operation"] != "review" and (
                    row["window"][0], row["aircraft"]) in convoy_air_assignments:
                raise ValueError("Convoy protection aircraft cannot fly another mission this Game Turn.")
            if kind == CARRIER_AIR and row.get("shore_ready"):
                prior = next((item["payload"] for item in reversed(entries[:index])
                              if item["kind"] == "air_readiness" and item["payload"]["player_turn"] == row["window"][:2]
                              and item["payload"]["side"] == row["side"]
                              and item["payload"]["site"] == row["shore"]["hex_key"]), {})
                if not any(item["unit_id"] == row["aircraft"] and to_fraction(item["wings"]) == to_fraction(row["wings"])
                           for item in prior.get("aircraft", ())):
                    raise ValueError("Only the current shore readiness review can transfer to the deck.")
            if kind == CARRIER_AIR and row["operation"] == "turnaround":
                from rules.naval_air_spotting import BANDS

                stamp = tuple(row["window"][:2]), row["aircraft"]
                sortie = carrier_sorties.get(stamp)
                flight = naval_flights(sortie["payload"])[row["aircraft"]] if sortie else None
                if (not sortie or sortie["action_id"] != row["sortie"] or stamp in carrier_turnarounds
                        or flight["carrier"]["ship"] != row["ship"]):
                    raise ValueError("Recover once from the most recent recorded carrier strike.")
                plane = flight["aircraft"]
                if (plane["type"] not in ("A", "D") or to_fraction(row["range"]) !=
                        to_fraction(plane["range"]) * to_fraction(BANDS[plane["band"]][0])):
                    raise ValueError("Only a qualifying Type A or D sortie can turn around at this operating range.")
                carrier_turnarounds[stamp] = entry["action_id"]
            groups[gid] = row["side"], evidence["after_group"]
        elif kind == ARCTIC_TURNAROUND:
            row = entry["payload"]
            prior = entries[:index]
            used = guided_aircraft_used(prior, row["window"])
            cleared = cleared_turnarounds(prior, row["window"])
            for change in row["counter_changes"]:
                uid, aircraft = change["unit_id"], change["before"]
                last = aircraft.get("last_air_mission") or {}
                this_turn = last.get("player_turn") == row["window"][:2]
                other_sortie = this_turn and last.get("kind") != "interception"
                if (uid in cleared or this_turn and last.get("kind") == "transfer"
                        or int(other_sortie or uid in used) + interception_count(prior, row["window"], uid) != 1):
                    raise ValueError("Fund only one extra sortie after exactly one completed operation.")
        elif kind == PORT_SHIPPING:
            row = entry["payload"]
            site, side = tuple(row["site"]), row["side"]
            if row["operation"] == "resolve":
                capture = port_capture(entries[:index], site)
                token = site, row["capture_id"]
                if (not capture or capture[:2] != (row["capture_id"], side) or capture[2] > tuple(row["window"][:2])
                        or token in shipping_captures or anchors.get(site) != row["zone"]
                        or anchors.get(tuple(row["anchor"])) != row["zone"]):
                    raise ValueError("Resolve shipping once for its current capture and reviewed sea zone.")
                opponent = "allied" if side == "axis" else "axis"
                before, after = row["before_groups"], row["after_groups"]
                if (any(groups.get(gid) != (opponent, state) or gid in engagements for gid, state in before.items())
                        or any(gid in groups for gid in after.keys() - before.keys())):
                    raise ValueError("Captured shipping must leave its recorded enemy manifests.")
                for gid in before:
                    groups.pop(gid)
                    sailing_legs.pop(gid, None)
                groups.update((gid, (opponent, state)) for gid, state in after.items())
                shipping_captures[token] = entry["action_id"], capture[2][0], row
            else:
                recorded = shipping_captures.get((site, row["capture_id"]))
                if (not recorded or recorded[0] != row["source_id"] or recorded[0] in shipping_releases
                        or recorded[2]["side"] != side or row["window"][0] < recorded[1] + 6):
                    raise ValueError("Release each transport prize once, at least six Game Turns after capture.")
                _, _, prizes, _, _ = shipping_outcomes(recorded[2])
                changes = row["counter_changes"]
                if (list(prizes) != [change["unit_id"] for change in changes]
                        or any(change["after"] != released_shipping(prize, tuple(row["destination"]),
                                                                    change["after"]["stack_order"])
                               for change, prize in zip(changes, prizes.values()))):
                    raise ValueError("Released ships must match the captured transport prizes.")
                shipping_releases.add(recorded[0])
        elif kind == PORT_RESTORATION:
            row = entry["payload"]
            site = tuple(row["site"])
            capture = port_capture(entries[:index], site)
            token = site, row["capture_id"], row["operation"]
            if (not capture or capture[:2] != (row["capture_id"], row["side"]) or capture[2] >= tuple(row["window"][:2])
                    or row["operation"] != "supply" and token in port_restorations):
                raise ValueError("Each captured-port roll and damage allocation belongs to its current capture.")
            if "rail_path" in row:
                known = {tuple(change["key"]): change["after"] for prior in entries[:index]
                         for change in ownership_changes(prior)}
                if any(known.get(tuple(key), row["side"]) != row["side"] for key in row["rail_path"]):
                    raise ValueError("The captured-port railway must lie in friendly territory.")
            if delivery := row.get("delivery_id"):
                if not captured_port_delivery(entries[:index], capture[0], site, row["side"], row["method"], source_id=delivery):
                    raise ValueError("The captured port needs a matching delivery under its current owner.")
            if commandos := row.get("commando_support"):
                source = next(record for record in entries[:index] if record["action_id"] == row["capture_id"])
                arrived = {change["unit_id"] for change in counter_changes(source)
                           if change["before"] and tuple(change["before"].get("hex_key") or ()) != site
                           and change["after"] and tuple(change["after"].get("hex_key") or ()) == site}
                if not set(commandos) <= arrived:
                    raise ValueError("Recorded commandos must have accompanied the capture of this port.")
            if row["operation"] == "demolition" and row["outcome"] == "destroyed":
                port_damage.record_destruction(site, row.get("hits"))
            elif row["operation"] == "allocate_demolition":
                rolled = port_restorations.get((site, row["capture_id"], "demolition"), {})
                amount = sum(row["allocations"].values())
                if row.get("reviewed_destroyed"):
                    printed = PORT_BASING_CAPACITY.get(rolled.get("port_type"), 0)
                    if (rolled.get("outcome") != "destroyed" or rolled.get("hits") is not None or set(row["allocations"]) != {"Port"}
                            or amount < Fraction(printed * 9, 10)):
                        raise ValueError("Record a reviewed repair-hit count that leaves a destroyed port at residual capacity.")
                    port_damage.destroyed.discard(site)
                elif rolled.get("outcome") != "hits" or rolled["hits"] != amount:
                    raise ValueError("Allocate exactly the hits rolled for this port and its facilities.")
                port_damage.apply_ordinary(site, row["allocations"].get("Port", 0))
            port_restorations[token] = row
        elif kind == "naval_task_group":
            row = entry["payload"]
            for variation in row.get("sea_variations", ()):
                stamp = tuple(row["window"]), variation["subzone"]
                if stamp in sea_variation_windows:
                    raise ValueError("Roll each sea subzone only once per naval movement segment.")
                sea_variation_windows.add(stamp)
        if kind == "regional_ice_roll":
            row = entry["payload"]
            regional_timing(entries[:index], row["turn"], row["region"], row["direction"], row["climate"],
                            row["arctic_entry_confirmed"], boundary_weather=row.get("boundary_weather"),
                            arctic_entry=row.get("arctic_entry"))
        elif kind == "regional_ice_apply":
            row = entry["payload"]
            roll = pending_regional_rolls(entries[:index], row["game_turn"]).get(row["region"])
            if (roll is None or row["roll_id"] != roll["roll"]["roll_id"]
                    or any(row[field] != roll[field] for field in ("direction", "allowance", "unit"))):
                raise ValueError("Regional ice resolution must match its unspent roll.")
            active = regional_markers(entries[:index])
            coverage = {tuple(site["site"]) for markers in active.values() for marker in markers.values() for site in marker["sites"]}
            for marker in row["markers"]:
                recorded = active[row["region"]].get(marker["name"])
                if row["direction"] == "retreat" and recorded != marker:
                    raise ValueError("Remove only the matching recorded regional marker.")
                if row["direction"] == "advance" and (recorded or any(tuple(site["site"]) in coverage for site in marker["sites"])):
                    raise ValueError("Regional ice advance cannot reuse an active marker or its hexes.")
            projected = regional_conditions(row)
            persistent_ice.update(projected)
            ice_by_site.update({site: (row["game_turn"], condition) for site, condition in projected.items()})
        elif kind in ("sea_ice_review", "sea_ice_thaw"):
            row = entry["payload"]
            site = tuple(row["site"])
            if kind == "sea_ice_thaw" and ice_by_site.get(site, (None, None))[1] not in FULL_ICE:
                raise ValueError("Thaw losses must follow a reviewed full-ice condition.")
            ice_by_site[site] = row["game_turn"], row["condition"]
        elif kind == "sea_ice_survival":
            row = entry["payload"]
            for check in row["checks"]:
                stamp = tuple(row["window"]), check["unit_id"]
                when, condition = ice_by_site.get(tuple(check["site"]), (None, None))
                persistent = tuple(check["site"]) in persistent_ice and when is not None and when <= row["window"][0]
                if stamp in ice_checks or (when != row["window"][0] and not persistent) or condition not in FULL_ICE:
                    raise ValueError("Check survival only once each movement window on recorded full ice.")
                ice_checks.add(stamp)
        elif kind == "airborne_plan":
            validate_airborne_plan_registration(entries[:index], entry["payload"])
        elif kind == "reinforcement_arrival" and "naval_commission" in (row := entry["payload"]):
            type_id = arrival_counter(row, row["counter_changes"][0])["type_id"]
            if type_id in naval_commissioned:
                raise ValueError(f"{LENINGRAD_COMMISSIONS[type_id][0]} can only be commissioned once.")
            naval_commissioned.add(type_id)
        elif kind == "reinforcement_arrival" and "ground_schedule" in entry["payload"]:
            schedule = entry["payload"]["ground_schedule"]
            stamp = schedule["nation"], tuple(schedule["due"]), " ".join(schedule["reference"].casefold().split())
            if stamp in ground_arrivals:
                raise ValueError("This ground OB slot has already arrived.")
            ground_arrivals.add(stamp)
        elif kind == "reinforcement_arrival" and "airborne_arrival" in entry["payload"]:
            row = entry["payload"]
            prepared = row["arrival_supply"]["prepared"]
            if not any(option["reference"] == row["airborne_arrival"] and option["face"] == prepared["active_face"]
                       for option in reinforcement_options(entries[:index], row["side"], row["window"][0], prepared["type_id"])):
                raise ValueError("The arrival must match one unused airborne reinforcement of this type and turn.")
        elif kind == "airborne_drop":
            row = entry["payload"]
            if supply := row.get("tug_supply"):
                if supply["amount"] > air_supply_available(entries[:index], row["side"], supply["nation"], "",
                                                             tuple(supply["origin"]), row["window"][:2], "gsp"):
                    raise ValueError("A glider tug cannot spend GSPs unavailable at the start of its turn.")
            if crash := row.get("crash_capture"):
                previous = entries[index - 1] if index else {}
                if previous.get("action_id") != crash or not airborne_crash_capture(previous, row["site"], row["side"]):
                    raise ValueError("A crash landing must immediately follow its recorded airbase capture.")
            if (glider := row.get("glider")) and not row.get("tug_lost"):
                due = glider_recovery_slots(glider_flights, row["side"], row["window"][0],
                                            to_fraction(glider["glider_wings"]))
                if due != row["glider_recovery_turn"] or row["counter_changes"][2]["before"].get(
                        "glider_recovery_turn", 0) > row["window"][0]:
                    raise ValueError("The glider must be recovered at the recorded Game Turn rate before it can fly again.")
                glider_flights.append(entry)
            change = row["counter_changes"][0]
            uid = change["unit_id"]
            airborne_landings[uid] = row["side"], (change["after"] or {}).get("airborne_landing")
            if row["planned"]:
                batch = row.get("batch", {})
                prefix = entries[:index - batch.get("index", 0)]
                planned_at, plan = active_plans(prefix, row["side"], row["window"][0]).get(
                    row.get("plan_id") or uid, (None, {}))
                if (not plan or bool(formation_identity(plan)) != bool(batch)
                        or assigned_drop_sites(prefix, plan, row["window"][:2]).get(uid) != tuple(row["site"])):
                    raise ValueError("Hostile parachute landings must use their preceding friendly Initial Phase plan.")
                from game.airborne import assigned_airborne_attacked

                if assigned_airborne_attacked(entries[:index], planned_at, plan, uid, tuple(change["before"]["hex_key"]), row["window"]):
                    raise ValueError("Enemy ground combat cancelled this airborne plan before the recorded landing.")
        elif kind == RIVER_CARGO and entry["payload"]["operation"] == "land":
            row = entry["payload"]
            change = row["counter_changes"][0]
            river_landings[change["unit_id"]] = row["side"], change["after"]["river_landing"]
        elif kind == "combat_declaration":
            state = entry["payload"]["after_turn"]
            player_turn = [state["game_turn"], state["player_turn_index"]]
            declared_attacks.update((attack["attack_id"], (attack, player_turn, phasing_side(state)))
                                    for attack in state["declared_attacks"])
        elif kind in ("airborne_surprise", "ground_surprise"):
            row = entry["payload"]
            attack_id = row["attack_id"]
            attack, turn, side = declared_attacks.get(attack_id, ({}, None, None))
            if (attack_id in surprise_attacks or attack.get("target_hex") != row["site"]
                    or turn != row["window"][:2] or side != row["side"]):
                raise ValueError("Tactical surprise must match its declaration and can be rolled only once per attack.")
            if kind == "airborne_surprise":
                uid = row["unit_id"]
                if row.get("basis") == "reviewed_amphibious":
                    if uid not in attack["attacker_ids"] or AMPHIBIOUS_SURPRISE.get(row.get("landing_kind")) != row["modifier"]:
                        raise ValueError("Reviewed amphibious surprise must identify a participating landing force.")
                elif row.get("basis") == "amphibious":
                    landing_side, landing = river_landings.get(uid, (None, {}))
                    expected = (4 if landing.get("follow_through") == row["site"] else
                                3 if uid in attack["attacker_ids"] and landing.get("target") == row["site"] else None)
                    if landing_side != side or landing.get("player_turn") != turn or row["modifier"] != expected:
                        raise ValueError("Amphibious surprise must match its recorded landing and attack.")
                else:
                    landing_side, landing = airborne_landings.get(uid, (None, None))
                    if (landing_side != side or uid not in attack["attacker_ids"]
                            or surprise_modifier(landing, row["window"]) != row["modifier"]):
                        raise ValueError("Airborne surprise must match a participating airborne landing.")
            else:
                participants = row["commando_sp"].keys()
                attackers = set(attack["attacker_ids"])
                if not participants <= attackers or row["alone"] != (participants == attackers):
                    raise ValueError("Commandos contributing to surprise must belong to the declared attack.")
            surprise_attacks.add(attack_id)
        elif kind == CARPET:
            row = entry["payload"]
            attack, turn, side = declared_attacks.get(row["attack_id"], ({}, None, None))
            if (attack.get("target_hex") != row["site"] or turn != row["window"][:2] or side != row["side"]
                    or any(change["unit_id"] not in attack["attacker_ids"] for change in row["friendly_losses"])):
                raise ValueError("Carpet effects must match the declared ground attack and its attacking counters.")
        elif kind == "close_air_support":
            row = entry["payload"]
            seen = cas_sides.setdefault((tuple(row["window"][:2]), row["attack_id"]), set())
            designation = (row["side"], night_formation(row.get("defense"), resolved=True))
            if designation in seen or (not row.get("combat_mission") and row["side"] == row["phasing"]
                                      and any(side != row["phasing"] for side, _ in seen)):
                raise ValueError("Each side records separate daylight and night CAS pools, with the phasing side first.")
            seen.add(designation)
        elif kind == RIVER_SUPPORT:
            row = entry["payload"]
            attack, turn, side = declared_attacks.get(row["attack_id"], ({}, None, None))
            if (attack.get("target_hex") != row["target"] or turn != row["window"][:2] or side != row["side"]
                    or not set(row["support_ids"]) <= set(attack["attacker_ids"])):
                raise ValueError("River support must match an existing declaration and its participating ground counters.")
        elif kind == RIVER_OPERATION and entry["payload"]["operation"] == "coastal":
            row = entry["payload"]
            group = row["group_id"]
            opponent = "allied" if row["side"] == "axis" else "axis"
            if group in engagements or groups.get(group) != (opponent, row["before_group"]):
                raise ValueError("The coastal salvo must follow the current opposing task-group state.")
            groups[group] = opponent, row["after_group"]
        elif kind in ("airbase_operation", "airbase_strike") or kind == ENGINEERING_EVENT and "after_base" in entry["payload"]:
            if kind == ENGINEERING_EVENT and (landing := entry["payload"].get("glider_landing")):
                work = entry["payload"]
                uid = work["counter_changes"][0]["unit_id"]
                source = next((item["payload"] for item in entries[:index]
                               if item["action_id"] == landing and item["kind"] == "airborne_drop"), None)
                if (not source or not source.get("glider") or source["result"] != "normal" or source["occupied"]
                        or source["site"] != work["site"] or source["window"] != work["window"]
                        or source["side"] != work["side"] or source["counter_changes"][0]["unit_id"] != uid):
                    raise ValueError("An immediate airstrip requires the same engineer's successful glider landing at this site.")
            row = entry["payload"]
            site = tuple(row["site"])
            if row.get("operation") in ("commando_capture", "commando_sabotage"):
                arrival = (row["after_base"]["commando_seizure"] if row["operation"] == "commando_capture"
                           else row["commando"])
                source = next((record for record in entries[:index] if record["action_id"] == arrival["movement_action"]), {})
                if source.get("kind") not in ("move", "stack_move") or not any(
                        change["unit_id"] == arrival["unit_id"] and change["after"] and change["before"]
                        and tuple(change["after"]["hex_key"] or ()) == site and tuple(change["before"]["hex_key"] or ()) != site
                        and change["after"].get("ground_movement", {}).get("window") == row["window"]
                        for change in counter_changes(source)):
                    raise ValueError("The commando operation must follow that counter's recorded entry into the hex.")
                if row["operation"] == "commando_sabotage":
                    attempt = (tuple(row["window"]), arrival["unit_id"])
                    if attempt in commando_sabotage:
                        raise ValueError("Each commando can attempt airbase sabotage once in the movement phase.")
                    commando_sabotage.add(attempt)
            if site in bases and row["before_base"] != bases[site]:
                raise ValueError("Airbase condition changes must match the preceding recorded condition.")
            bases[site] = row["after_base"]
        elif kind == "sea_route_review":
            apply_sea_route_review(anchors, edges, entry["payload"], water=zone_water)
        elif kind == NAVAL_ICE_REVIEW:
            row = entry["payload"]
            if row["operation"] == "winter_line":
                site, zone = tuple(row["site"]), row["zone"]
                reviews = winter_lines[row["window"][0]]
                if anchors.get(site) != zone or zone in reviews:
                    raise ValueError("Review each W-line zone once per Game Turn at its recorded anchor.")
                reviews[zone] = site
            else:
                icebreaker_review(icebreakers, row)
        elif kind == AIR_ASW:
            row = entry["payload"]
            uid, aircraft = row["uid"], row["aircraft"]
            before = row["before_patrol"]
            partner = row.get("partner")
            if (submarine_states.get(uid) != before or uid in submarine_pairs.values()
                    or submarine_pairs.get(uid) != (partner["uid"] if partner else None)
                    or partner and submarine_states.get(partner["uid"]) != partner["before"]
                    or row["zone"].upper() not in submarine_coverage({**before, "reduced": False} if partner else before, edges)):
                raise ValueError("The air mission must match the currently reviewed submarine patrol.")
            if "winter_line" in row:
                game_turn = row["window"][0]
                if row["winter_line"] is not (row["zone"].upper() in winter_lines[game_turn]):
                    raise ValueError("Air ASW must use the recorded W-line zone for this Game Turn.")
            if reduced := row.get("reduced_station"):
                if (anchors.get(tuple(reduced["site"])) != reduced["zone"]
                        or reduced["zone"] not in submarine_coverage(before, edges)):
                    raise ValueError("The new reduced station must lie in the flotilla's original patrol area.")
            group_id = row.get("group_id")
            if group_id:
                side, group = groups.get(group_id, (None, None))
                if (not group or side != row["side"] or group["port"] or not group["members"] or
                        "Convoy" not in group["kind"] or group["zone"] != row["zone"] or group["site"] != row["site"]):
                    raise ValueError("The air escort must join its recorded convoy in the patrol zone.")
                if any(prior["operation"] == "attack" and patrol_members(prior) & patrol_members(row) and prior.get("group_id") == group_id
                       and prior["window"] == row["window"] and prior.get("mover") == row["mover"] for prior in submarine_rows):
                    raise ValueError("Air escort ASW resolves before the submarine fires.")
            elif row["zone"] != before["zone"] or row["site"] != before["site"]:
                raise ValueError("An air sweep must use the reviewed submarine station.")
            prior_air = [prior for prior in submarine_rows if prior["operation"] == AIR_ASW
                         and prior["aircraft"] == aircraft and prior["window"][:2] == row["window"][:2]]
            deck = row.get("carrier")
            if prior_air and bool(prior_air[0].get("carrier")) != bool(deck):
                raise ValueError("Keep the original launch source for the ongoing ASW sortie.")
            if deck:
                carrier_group = deck["group_id"]
                initial = prior_air[0]["carrier"]["launch"] if prior_air else deck["origin"]
                start = prior_air[-1]["carrier"]["station"] if prior_air else initial
                prior_distance = prior_air[-1]["distance"] if prior_air else 0
                if (groups.get(carrier_group) != (row["side"], deck["before_group"]) or carrier_group in engagements
                        or deck["launch"] != initial or prior_air and deck["ship"] != prior_air[0]["carrier"]["ship"]
                        or deck.get("launch_cost", 1) != int(not prior_air)
                        or row["distance"] != prior_distance + deck["leg_distance"]
                        or (deck["leg_distance"] == 0) != (start == deck["station"])
                        or tuple(deck["station"]) in anchors and anchors[tuple(deck["station"])] != row["zone"].upper()):
                    raise ValueError("Use the live carrier, one launch debit, and the recorded ASW flight path.")
                groups[carrier_group] = row["side"], deck["after_group"]
            if prior_air:
                last = prior_air[-1]
                if (last["group_id"] != group_id or last["band"] != row["band"]
                        or any(prior["zone"] == row["zone"] and (not group_id or patrol_members(prior) & patrol_members(row)) for prior in prior_air)
                        or not group_id and not edges.get(frozenset((last["zone"], row["zone"])))):
                    raise ValueError("Keep the same ASW sortie and review each new sea zone once.")
            survivor = survivor_patrol(row)
            if row.get("survivor_leg") != (patrol_group_leg(entries[:index], group_id, survivor, edges) if survivor else None):
                raise ValueError("The surviving flotilla must keep the same contact through the current transit.")
            update_pair(submarine_pairs, submarine_states, row)
            submarine_rows.append(row)
            nim.apply(entry)
        elif kind == SUBMARINE_PATROL:
            from game.sea_ice import _conditions as submarine_ice_conditions

            row = entry["payload"]
            uid, operation = row["uid"], row["operation"]
            before, after = row["before_patrol"], row["after_patrol"]
            if submarine_states.get(uid) != before:
                raise ValueError("The submarine operation must follow the recorded patrol state.")
            if operation == "coordinate":
                peer = row["partner"]
                members = patrol_members(row)
                ice = submarine_ice_conditions(entries[:index], row["window"][0])
                if (members & (submarine_pairs.keys() | set(submarine_pairs.values()))
                        or submarine_states.get(peer["uid"]) != peer["before"]
                        or not coordination_open(submarine_rows, members, row["window"])
                        or any(ice.get(tuple(state["home"])) == "coastal" for state in (before, peer["before"]))):
                    raise ValueError("Coordinate eligible reduced flotillas when they first share a patrol zone.")
            elif operation == "consolidate":
                loss, lost_patrol = next(((prior, old) for prior in reversed(submarine_rows)
                                          if prior["operation"] in ("asw", AIR_ASW)
                                          for member, old, new in patrol_updates(prior) if member == uid and new is None),
                                         (None, None))
                if (not loss or row["lost"] != loss["window"] or row["side"] != lost_patrol["side"]
                        or any(prior["uid"] == uid and prior["operation"] == "consolidate" for prior in submarine_rows)):
                    raise ValueError("Consolidate only the first recorded loss of a flotilla.")
                lost = next(change["before"] for change in loss["counter_changes"] if change["unit_id"] == uid)
                returned = row["counter_changes"][0]["after"]
                may_change = {"hex_key", "stack_order"}
                if not lost_patrol["reduced"]:
                    may_change.update(("active_face", "face_assignment", "image_path"))
                    if lost["active_face"] == returned["active_face"]:
                        raise ValueError("A consolidated full-strength loss returns on its reduced face.")
                if any(lost.get(key) != returned.get(key) for key in lost.keys() | returned.keys() if key not in may_change):
                    raise ValueError("The surviving submarines return on their recorded reduced face.")
            elif operation == "recover_escape":
                from rules.port_capture import pending_submarine_escape, submarine_escape_side

                previous = pending_submarine_escape(entries[:index], uid)
                source = previous["payload"] if previous else {}
                change = row["counter_changes"][0]
                origin, destination = change["before"]["hex_key"], change["after"]["hex_key"]
                route = row["return_route"]
                ice = submarine_ice_conditions(entries[:index], row["window"][0])
                if (not previous or row["escape_id"] != previous["action_id"] or tuple(source["anchor"]) != origin
                        or row["side"] != submarine_escape_side(previous) or source["zone"].upper() != route[0]
                        or anchors.get(origin) != route[0] or anchors.get(destination) != route[-1]
                        or ice.get(destination) == "coastal"):
                    raise ValueError("Recover the flotilla from its original unused escape into an unfrozen port.")
                require_reviewed_route(origin, destination, route, anchors, edges)
            elif operation in ("deploy", "return"):
                if operation == "deploy" and before and (before["active"] or row["window"][:2] < before["refit_release"]):
                    raise ValueError("Complete refit before redeploying an SSF.")
                origin = tuple(after["home"] if operation == "deploy" else before["site"])
                destination = tuple(after["site"])
                route = after["route"] if operation == "deploy" else row["return_route"]
                ice = submarine_ice_conditions(entries[:index], row["window"][0])
                if (operation == "deploy" and ice.get(origin) == "coastal"
                        or operation == "return" and ice.get(tuple(before["home"])) == "coastal"
                        and destination != tuple(before["home"])):
                    raise ValueError("A frozen home port closes submarine departures and requires recall to that port.")
                if anchors.get(origin) != route[0] or anchors.get(destination) != route[-1]:
                    raise ValueError("A submarine route requires reviewed sea-zone anchors.")
                require_reviewed_route(origin, destination, route, anchors, edges)
            else:
                group_id = row["group_id"]
                side, group = groups.get(group_id, (None, None))
                friendly = operation == "replenish"
                partner = row.get("partner")
                if not friendly and (uid in submarine_pairs.values()
                        or submarine_pairs.get(uid) != (partner["uid"] if partner else None)
                        or partner and submarine_states.get(partner["uid"]) != partner["before"]):
                    raise ValueError("Resolve the encounter against the active coordinated patrol.")
                coverage_patrol = {**before, "reduced": False} if partner else before
                if (not group or (side == before["side"]) != friendly or group != row["before_group"]
                        or row["zone"].upper() not in submarine_coverage(coverage_patrol, edges) or group_id in engagements):
                    raise ValueError("The submarine encounter must match the opposing group and reviewed patrol coverage.")
                for aircraft, profile in row.get("convoy_air_asw", {}).items():
                    commitment = convoy_air_assignments.get((row["window"][0], aircraft), {})
                    assigned = commitment.get("protection", {})
                    if (commitment.get("carrier") != profile["ship"] or commitment.get("side") != side
                            or any(profile[key] != assigned.get(key) for key in ("type", "codes"))
                            or to_fraction(profile["wings"]) > to_fraction(assigned["wings"])):
                        raise ValueError("Convoy ASW must use an active Game Turn commitment on its escort carrier.")
                if "winter_line" in row:
                    game_turn = row["window"][0]
                    if row["winter_line"] is not (row["zone"].upper() in winter_lines[game_turn]):
                        raise ValueError("The submarine encounter must use the recorded W-line zone for this Game Turn.")
                    if operation == "attack":
                        ice = submarine_ice_conditions(entries[:index], game_turn)
                        if ice.get(tuple(group["site"])) in (*FULL_ICE, "coastal"):
                            raise ValueError("A submarine cannot attack iced-up ships.")
                if friendly and has_contact(tuple(row["window"][:2]), "allied" if side == "axis" else "axis", group_id):
                    raise ValueError("The replenishing ship's group must be unspotted.")
                if operation == "asw" and after and after["site"] != before["site"] and (
                        before["mode"] == "forward" or anchors.get(tuple(after["site"])) != after["zone"]
                        or after["zone"] not in submarine_coverage(before, edges)):
                    raise ValueError("Choose the reduced flotilla's new station inside its original patrol zone.")
                survivor = survivor_patrol(row)
                if row.get("survivor_leg") != (patrol_group_leg(entries[:index], group_id, survivor, edges) if survivor else None):
                    raise ValueError("The surviving flotilla must keep the same contact through the current transit.")
                legs = contact_legs(submarine_rows, uid, group_id, row["window"], row["mover"], row.get("leg"))
                if any(patrol_members(prior) & patrol_members(row) and prior.get("group_id") == group_id and prior["window"] == row["window"]
                       and prior["operation"] == operation and prior.get("mover") == row["mover"]
                       and (operation == "attack" or prior.get("leg") in legs) for prior in submarine_rows):
                    raise ValueError("A submarine contact or attack has already been resolved for this movement.")
                if not friendly:
                    matching = {prior["operation"]: prior for prior in submarine_rows if patrol_members(prior) & patrol_members(row)
                                and prior.get("group_id") == group_id and prior["window"] == row["window"]
                                and prior.get("mover") == row["mover"] and prior.get("leg") in legs}
                    intel = nim.submarine_contact(row["window"], side, patrol_members(row)) if row["zone"].upper() == before["zone"] else None
                    if row.get("nim_contact") != intel or intel and operation == "detect":
                        raise ValueError("Apply the live submarine intelligence contact only at its reviewed station.")
                    detected = matching.get("detect", {}).get("result") == "S" or bool(intel)
                    asw = matching.get("asw", {}).get("result")
                    if ("evade" in matching or operation in ("evade", "asw") and not detected
                            or operation == "spot" and detected or operation == "shadow" and (detected or "attack" in matching)
                            or operation == "attack" and ("shadow" in matching or detected and asw not in ("F", "F*"))):
                        raise ValueError("Submarine contact decisions must follow the recorded detection and ASW order.")
                    if operation == "attack":
                        multiplier = min((to_fraction(prior["effect"]["torpedo_multiplier"]) for prior in submarine_rows
                                          if prior["operation"] == AIR_ASW and patrol_members(prior) & patrol_members(row)
                                          and prior["window"] == row["window"] and prior["mover"] == row["mover"]
                                          and (prior["group_id"] == group_id
                                               or prior["group_id"] is None and prior["zone"].upper() == row["zone"].upper())),
                                         default=1)
                        if not multiplier or to_fraction(row.get("air_asw_multiplier", 1)) != multiplier:
                            raise ValueError("Submarine fire must retain the applicable Air ASW suppression.")
                groups[group_id] = side, row["after_group"]
            update_pair(submarine_pairs, submarine_states, row)
            submarine_rows.append(row)
            nim.apply(entry)
        elif kind == STRATEGIC_REVIEW:
            review = entry["payload"]
            if anchor := port_anchor(review):
                anchors[anchor[0]] = anchor[1]
                strategic_ports[review["base"]["id"]] = anchor[0]
            elif review["operation"] == "approach":
                base_id = review["base_id"]
                site = strategic_ports.get(base_id)
                if site is None:
                    raise ValueError("Register the tactical naval port before reviewing its approach.")
                strategic_approaches[site] = base_id
        elif kind == STRATEGIC_SWITCH and (loss := entry["payload"].get("naval_group_loss")):
            group, side = loss["group_id"], entry["payload"]["side"]
            if group in engagements or groups.get(group) != (side, loss["before"]):
                raise ValueError("The unnotified switch must match the recorded docked task group.")
            groups[group] = side, loss["after"]
        elif kind == "naval_task_group":
            row = entry["payload"]
            approach = row.get("strategic_approach", {}).get("base_id", row.get("unreviewed_strategic_approach"))
            arrival = row["after_group"]
            marked_port = strategic_approaches.get(tuple(arrival["site"])) if (
                row["before_group"] and row["zones"] and arrival["port"] and not row.get("hold")
            ) else None
            if marked_port != approach:
                raise ValueError("Strategic navigation damage requires the previously reviewed port approach.")
            check_dkm_departure(dkm_departures, row.get("dkm"), row["window"][0])
            record_dkm_departure(dkm_departures, row.get("dkm"), row["window"][0])
            if not row.get("dkm") and (row.get("before_group") or {}).get("port") and not row.get("hold"):
                dkm_departures.update(dict.fromkeys(row["after_group"]["members"], row["window"][0]))
            group = row["group_id"]
            previous = groups.get(group)
            joint = row.get("joint_sailing")
            if joint and joint["index"] == 0:
                allied_groups = [groups.get(uid) for uid in joint["groups"]]
                if any(state is None or state[0] != row["side"] for state in allied_groups):
                    raise ValueError("Only an intact friendly task group may join the shared leg.")
                if not previous[1]["port"] and any(state["fuel"] == 0 for _, state in allied_groups):
                    raise ValueError("Fuel-depleted emergency returns require a separate direct leg.")
                # Review the full planned route, then replay where the shared leg stopped.
                destination = tuple(joint["destination"])
                for _, state in allied_groups:
                    require_reviewed_route(tuple(state["site"]), destination, joint["zones"], anchors, edges)
                hostile = {state["zone"].upper() for side, state in groups.values()
                           if side != row["side"] and not state["port"] and state["members"]}
                if any("Convoy" in state["kind"] for _, state in allied_groups):
                    for uid, patrol in submarine_states.items():
                        if patrol and patrol["active"] and patrol["side"] != row["side"] and uid not in submarine_pairs.values():
                            effective = {**patrol, "reduced": False} if uid in submarine_pairs else patrol
                            hostile.update(submarine_coverage(effective, edges))
                stop = joint_contact_stop(joint["zones"], not previous[1]["port"], joint["arrive"], hostile)
                if (joint["interrupted"] != (stop is not None)
                        or stop is not None and (len(row["zones"]) != stop + 1
                        or anchors.get(tuple(row["after_group"]["site"])) != joint["zones"][stop])):
                    raise ValueError("All groups must stop together at the first contact on the shared route.")
            if group in engagements:
                raise ValueError("Resolve the active transit combat before moving its task groups.")
            if row["before_group"] != (previous[1] if previous else None) or previous and row["side"] != previous[0]:
                raise ValueError("A sailing or station record must match the preceding task-group state.")
            if row.get("beach_base") and not recorded_engineer_support(
                    entries[:index], row["beach_base"], row["window"], row["side"], "base_beach_craft"):
                raise ValueError("A beach station requires continuing support from its assigned engineers.")
            if previous and not row.get("hold"):
                if any((tuple(row["window"][:2]), member) in beach_committed for member in previous[1]["members"]):
                    raise ValueError("Craft that landed supplies must stay at their beach this Player Turn.")
                require_reviewed_route(tuple(previous[1]["site"]), tuple(row["after_group"]["site"]), row["zones"], anchors, edges)
                if row.get("landing_barges"):
                    require_barge_route(row["zones"][int(not previous[1]["port"]):], zone_water)
                    if ports := row.get("barge_ports"):
                        departed = tuple(previous[1]["site"])
                        destination = tuple(row["after_group"]["site"])
                        permitted = dict(anchors)
                        if previous[1]["port"]:
                            permitted.setdefault(departed, row["zones"][0].strip().upper())
                        if row["after_group"]["port"]:
                            permitted.setdefault(destination, row["zones"][-1].strip().upper())
                        if any(permitted.get(tuple(port["site"])) != port["zone"] for port in ports):
                            raise ValueError("Supporting ports must match their reviewed sea zones.")
                        require_barge_range(row["zones"][int(not previous[1]["port"]):],
                                            {port["zone"] for port in ports}, edges, zone_water)
                if floats := row.get("floatplane_search"):
                    paid = floatplane_rows[tuple(row["window"]), group]
                    prior = sum(naval_zone_cost(leg["zones"], not leg["before_group"]["port"], leg["before_group"]["zone"])
                                for leg in paid)
                    if floats["previous_entries"] != prior:
                        raise ValueError("Floatplane scouting pays for each block of four entered sea zones once.")
                    paid.append(row)
                when = row["window"][0]
                condition = row.get("naval_ice", {})
                winter = winter_lines[when]
                crossed = winter_route_zones(row["zones"], not previous[1]["port"], winter)
                if condition.get("winter_zones", []) != crossed:
                    raise ValueError("The sailing leg must pay the surcharge for each entered W-line zone.")
                if condition.get("icebreaker"):
                    source = tuple(previous[1]["site"])
                    ice_turn, ice = ice_by_site.get(source, (None, None))
                    if (ice != "coastal" or ice_turn != when and source not in persistent_ice
                            or tuple(condition.get("anchor", ())) not in {winter[zone] for zone in crossed}):
                        raise ValueError("An escorted port departure needs reviewed coastal ice and a W-line in the route.")
                    icebreaker_use(icebreakers, row)
                visited.setdefault((tuple(row["window"]), group), set()).update(zone.upper() for zone in row["zones"])
                sailing_legs[group] = entry
                if row["window"][2] == "movement_naval_segments" and not row["after_group"]["port"]:
                    evacuation_legs.add((tuple(row["window"][:2]), group, tuple(row["after_group"]["site"])))
            else:
                sailing_legs.pop(group, None)
            if search := row.get("search"):
                for zone in search["zones"]:
                    key = tuple(row["window"]), group, zone
                    search_by_zone[key] = max(search_by_zone.get(key, 0), search["modifier"])
            groups[group] = row["side"], row["after_group"]
        elif kind in DEFECTION_NAMES and entry["payload"]["operation"] == "peace":
            row = entry["payload"]
            prior, updated = row["before_groups"], row["after_groups"]
            if (any(groups.get(uid) != ("axis", state) or uid in engagements for uid, state in prior.items())
                    or any(uid in groups for uid in updated.keys() - prior.keys())):
                raise ValueError("The national fleet disposition must follow the recorded Axis manifests.")
            for uid in prior:
                groups.pop(uid)
                sailing_legs.pop(uid, None)
            groups.update((uid, (row["group_sides"][uid], state)) for uid, state in updated.items())
        elif kind == PARTISAN_ALLOCATION or (kind == NATIONAL_SURRENDER and entry["payload"]["operation"] in
                                              ("fleet_arrival", "national_terms", "finnish_internment")):
            row = entry["payload"]
            prior, updated = row["before_groups"], row["after_groups"]
            side = "axis" if kind == PARTISAN_ALLOCATION else ("axis" if row["side"] == "allied" else "allied")
            if any(groups.get(uid) != (side, state) or uid in engagements for uid, state in prior.items()):
                raise ValueError("Port losses must match the recorded docked groups.")
            for uid in prior:
                groups.pop(uid)
                sailing_legs.pop(uid, None)
            groups.update((uid, (side, state)) for uid, state in updated.items())
        elif kind in ("naval_reorganize", "naval_ras"):
            row = entry["payload"]
            prior, updated = row["before_groups"], row["after_groups"]
            if (any(groups.get(uid) != (row["side"], state) or uid in engagements for uid, state in prior.items())
                    or any(uid in groups for uid in updated.keys() - prior.keys())):
                raise ValueError("This naval operation needs the recorded friendly task groups outside transit combat.")
            for uid in prior:
                groups.pop(uid)
                sailing_legs.pop(uid, None)
            groups.update((uid, (row["side"], state)) for uid, state in updated.items())
            if kind == "naval_reorganize":
                turn = tuple(row["window"][:2])
                observers = {side for when, side, uid in spotted_groups if when == turn and uid in prior}
                for side in observers:
                    spotted_groups.difference_update((turn, side, uid) for uid in prior)
                    spotted_groups.update((turn, side, uid) for uid in updated)
        elif kind == RIVER_QM_INTERDICTION:
            row = entry["payload"]
            group = row["group_id"]
            if groups.get(group) != (row["side"], row["before_group"]) or group in engagements:
                raise ValueError("River Quartermaster interdiction must follow the current free naval task group.")
            known_zone = anchors.get(tuple(row["exposed"]))
            if known_zone and known_zone != row["zone"]:
                raise ValueError("The exposed River Quartermaster route must be in the searching group's sea zone.")
            if any(event["kind"] == RIVER_QM_INTERDICTION
                   and all(event["payload"][key] == row[key] for key in ("group_id", "window", "target"))
                   for event in entries[:index]):
                raise ValueError("A task group can search each River Quartermaster once per naval segment.")
            if contact_id := row.get("prior_contact"):
                previous = next((event["payload"] for event in entries[:index]
                                 if event["action_id"] == contact_id and event["kind"] == RIVER_QM_INTERDICTION), None)
                fields = ("zone", "side", "target", "target_site", "destination", "water_link", "spotted", "result", "adjusted")
                if (not previous or previous["window"][:2] != row["window"][:2]
                        or any(previous[key] != row[key] for key in fields)):
                    raise ValueError("Reused spotting requires a previous friendly convoy contact on the same route this turn.")
            if row["spotted"]:
                sailing_legs.pop(group, None)
                groups[group] = row["side"], row["after_group"]
                if not row["damage_sp"] or row["counter_changes"][-1]["after"] is not None:
                    opponent = "allied" if row["side"] == "axis" else "axis"
                    spotted_groups.add((tuple(row["window"][:2]), opponent, group))
        elif kind == "naval_gunfire":
            row = entry["payload"]
            group = row["group_id"]
            sailing_legs.pop(group, None)
            if groups.get(group) != (row["side"], row["before_group"]) or group in engagements:
                raise ValueError("Gunfire support must follow the recorded task group while it is free of combat.")
            groups[group] = row["side"], row["after_group"]
            opponent = "allied" if row["side"] == "axis" else "axis"
            for gid, defending in row.get("defending_groups", {}).items():
                if groups.get(gid) != (opponent, defending) or gid in engagements:
                    raise ValueError("Ships in port must follow the current defending groups outside combat.")
                groups[gid] = opponent, row["after_defending_groups"][gid]
            detected = has_contact(tuple(row["window"][:2]), opponent, group)
            if "pre_spotted" in row and row["pre_spotted"] is not detected:
                raise ValueError("Prior detection must match the recorded naval spotting.")
            naval_support[entry["action_id"]] = row
            spotted_groups.add((tuple(row["window"][:2]), opponent, group))
            if evidence := row.get("port_firing"):
                from rules.engineering import naval_facility_works

                base, route = tuple(evidence["base"]), evidence["route"]
                if ((base, "Naval base") not in naval_facility_works(entries[:index])
                        or anchors.get(base) != route[0]
                        or any(edges.get(frozenset(pair)) is not True for pair in zip(route, route[1:]))):
                    raise ValueError("Port bombardment requires a reviewed naval base and its open sea-zone route.")
            for attack in recorded_bombardments(row):
                if attack["target"] == "port" and attack["hits"]:
                    port_damage.apply_ordinary(tuple(attack["site"]), attack["hits"])
                elif attack["target"] == "airbase":
                    site = tuple(attack["site"])
                    if bases.get(site) != attack["before_base"]:
                        raise ValueError("Naval shelling must follow the airbase's preceding recorded condition.")
                    bases[site] = attack["after_base"]
                elif attack["target"] == "ship_in_port":
                    if anchors.get(tuple(attack["site"])) != row["before_group"]["zone"].upper():
                        raise ValueError("The bombarded port must be in the firing group's reviewed sea zone.")
                    if attack.get("spotting") == "contact" and not has_contact(
                            tuple(row["window"][:2]), row["side"], attack["ship_before"].get("naval_task_group")):
                        raise ValueError("Port bombardment needs floatplane spotting or an active contact.")
        elif kind == "coastal_fire":
            row = entry["payload"]
            group = row["group_id"]
            stamp = row["mission_id"], row["battery_id"]
            if row.get("transit"):
                leg = sailing_legs.get(group)
                mission = leg["payload"] if leg and leg["action_id"] == row["mission_id"] else None
                opponent = "allied" if row["side"] == "axis" else "axis"
                eligible = (has_contact(tuple(row["window"][:2]), opponent, group)
                            and mission and {**mission["after_group"], "members": row["before_group"]["members"]}
                            == row["before_group"] and not row["simultaneous"])
            else:
                mission = naval_support.get(row["mission_id"])
                eligible = mission and row["simultaneous"] == (
                    tuple(row["site"]) in gunfire_targets(mission) or mission.get("pre_spotted", False))
            if (not mission or mission["window"] != row["window"] or mission["group_id"] != group
                    or groups.get(group) != (row["side"], row["before_group"]) or group in engagements
                    or mission["after_group"]["site"] != row["before_group"]["site"] or stamp in coastal_responses
                    or not eligible):
                raise ValueError("Resolve coastal fire once per battery against its recorded mission or spotted sailing leg.")
            coastal_responses.add(stamp)
            groups[group] = row["side"], row["after_group"]
        elif kind == "infrastructure_strike":
            row = entry["payload"]
            if row["target_kind"] == "port":
                site = tuple(row["site"])
                if row["before_hits"] != port_damage.hits(site, row["window"][0]):
                    raise ValueError("Port bombing must use the recorded damage at the time of the strike.")
                port_damage.strike(site, row["window"][0], row["after_hits"])
            elif row["target_kind"] == "yard":
                applied = yard_impact(yard_strikes, tuple(row["site"]), row["window"], row["yard_city"], row["hits"])
                if applied != (row["yard_hits"], row["yard_break"]):
                    raise ValueError("The marshalling-yard hits must match the existing damage and repair schedule.")
                yard_strikes.append(row)
            elif row["target_kind"] == "naval_facility" and "ship_checks" in row["facility_strike"]:
                strike = row["facility_strike"]
                checks = strike["ship_checks"]
                bookings = facility_repair_bookings(entries[:index], tuple(row["site"]), strike["facility"])
                if set(checks) != set(bookings):
                    raise ValueError("Check every booked repair ship at the bombed facility.")
                ships = {change["unit_id"]: change["before"] for change in row["counter_changes"] if change["unit_id"] in checks}
                for uid, repair_booking in bookings.items():
                    booking = repair_booking["payload"]
                    check = checks[uid]
                    if (booking["side"] == row["side"] or booking["operation"] != ships[uid]["naval_port_work"]["kind"]
                            or (check["booking"], check["code"], check["protection"]) != (
                                repair_booking["action_id"], booking["ship_code"], booking["protection"])):
                        raise ValueError("The exposed warship must match the recorded repair booking.")
                for gid, state in strike.get("before_groups", {}).items():
                    opponent = "allied" if row["side"] == "axis" else "axis"
                    if groups.get(gid) != (opponent, state) or gid in engagements:
                        raise ValueError("Repair losses must use the opponent's recorded docked task group.")
                    groups[gid] = opponent, strike["after_groups"][gid]
        elif kind == ENGINEERING_EVENT and entry["payload"]["operation"] == "demolish_port":
            port_damage.apply_demolition(tuple(entry["payload"]["site"]))
        elif kind == ENGINEERING_EVENT and entry["payload"]["operation"] == "record_port_hits":
            row = entry["payload"]
            port_damage.apply_ordinary(tuple(row["site"]), row["port_hits"])
        elif kind == "port_repair":
            row = entry["payload"]
            port_damage.repair(tuple(row["site"]), row["window"], to_fraction(row["mp"]) / to_fraction(row["rate"]))
        elif kind == "yard_repair":
            row = entry["payload"]
            site = tuple(row["site"])
            if not yard_hits_remaining(yard_strikes, site, row["window"]):
                raise ValueError("The marshalling yard has no unrepaired damage at the time of this work.")
            yard_strikes.append(row)
        elif kind == EVACUATION:
            row = entry["payload"]
            side, operation = row["side"], row["operation"]
            turn = tuple(row["window"][:2])
            beach = turn, side, tuple(row["site"])
            reference = row.get("reference")
            if operation == "declare":
                if beach in evacuation_beaches:
                    raise ValueError("This evacuation beach was already declared for the Player Turn.")
                evacuation_beaches.add(beach)
                continue
            if operation == "capture":
                source = evacuation_loads.get(reference)
                if not source or source["side"] == side or tuple(source["window"][:2]) >= turn:
                    raise ValueError("Review abandoned equipment after the opposing evacuation.")
                key = evacuation_beach_key(source)
                batch = [load for load in evacuation_loads.values() if evacuation_beach_key(load) == key]
                if key in evacuation_captures or source["site"] != row["site"] or abandoned_equipment(batch) != row["left"]:
                    raise ValueError("Roll once for all equipment abandoned at this beach in the evacuation.")
                evacuation_captures.add(key)
                continue
            group = row["group_id"]
            if groups.get(group) != (side, row["before_group"]) or group in engagements:
                raise ValueError("The evacuation must use the convoy's recorded position and cargo state.")
            if operation == "embark":
                station = tuple(row["before_group"]["site"])
                uid = row["counter_changes"][0]["unit_id"]
                stamp = turn, group
                lc_used = evacuation_lc.get(stamp, 0) + row["landing_craft"]
                if (beach not in evacuation_beaches or (*stamp, station) not in evacuation_legs
                        or reference in evacuation_loads or (turn, uid) in evacuation_units
                        or lc_used > sum(points for code, points in row["lift"].values() if code == "LC")):
                    raise ValueError("Embark once from a declared beach with a convoy sent there in the first naval segment and available LC lift.")
                evacuation_lc[stamp] = lc_used
                evacuation_loads[reference] = row
                evacuation_units.add((turn, uid))
                evacuation_contacts[(turn, "allied" if side == "axis" else "axis", group)] = row["before_group"]["site"]
            else:
                key = tuple(row["site"]), row["window"][0]
                load = port_cargo.get(key, 0) + convoy_load(row["cargo"])[1]
                if reference not in evacuation_loads or load > port_damage.military_capacity(*key, PORT_BASING_CAPACITY[row["port_type"]]):
                    raise ValueError("The receiving port lacks military throughput for this evacuation load.")
                port_cargo[key] = load
            groups[group] = side, row["after_group"]
        elif kind == ORDER and (row := entry["payload"])["operation"] == "naval_raid":
            from game.naval_air_spotting import contacts

            side, target = groups.get(row["target"], (None, {}))
            station = tuple(row["station"])
            turn = tuple(row["window"][:2])
            if (side is None or side == row["side"] or target.get("port") or target.get("zone") != row["zone"]
                    or not target.get("members") or row["target"] in engagements
                    or station in anchors and anchors[station] != row["zone"].upper()
                    or not (has_contact(turn, row["side"], row["target"])
                            or row["target"] in contacts(entries[:index], row["window"][:2], row["side"]))):
                raise ValueError("Declare all attacking forces against the spotted, live opposing task group at sea.")
        elif (kind == ORDER and (row := entry["payload"])["operation"] == "finish"
              and (row["window"][2] == PURSUIT or row.get("naval_station_reviewed") is True)):
            segment = naval_segment(row["window"])
            window = tuple(row["window"])
            if (any(when == window for when, _ in pending_screens)
                    or any("engagement" in battle and battle["window"] == row["window"] for battle in engagements.values())):
                raise ValueError("Complete active divisional battles and screened scattering before handing over.")
            if any(side == row["side"] and not group["port"] and group["members"] and group["segment"] != segment
                   for side, group in groups.values()):
                raise ValueError("Naval handoff requires recorded sailing or station fuel for every at-sea group.")
        elif kind == NAVAL_AIR_STRIKE:
            from game.naval_air_spotting import contacts
            from rules.naval_ice import air_strike_ice_modifiers

            row = entry["payload"]
            side, target = groups.get(row["target"], (None, {}))
            if (side is None or side == row["side"] or target.get("port") != row["target_port"]
                    or not target.get("members") and not row.get("naval_raid")
                    or "target_zone" in row and (row["target_port"] or row["target_zone"] != target["zone"])
                    or not (has_contact(tuple(row["window"][:2]), row["side"], row["target"])
                            or row["target"] in contacts(entries[:index], row["window"][:2], row["side"]))):
                raise ValueError("The naval attack must match a spotted opposing group.")
            if cap := (row.get("defense") or {}).get("cap"):
                active = cap_orders(entries[:index], row["window"][:2])
                for uid, patrol in cap.items():
                    owner, fleet = groups.get(patrol["group"], (None, {}))
                    if (active.get(uid) != {field: patrol[field] for field in ("source", "ship", "side")}
                            or owner != side or patrol["side"] != side or fleet.get("port")
                            or patrol["ship"] not in fleet.get("members", ())
                            or patrol["site"] != fleet.get("site") or patrol["zone"] != fleet.get("zone")
                            or patrol["zone"].upper() != target["zone"].upper()):
                        raise ValueError("The CAP must follow its live carrier in the contacted sea zone and still be active.")
            for carrier in naval_deck_launches(row):
                source = carrier["group_id"]
                station = tuple(carrier["target_site"])
                if (groups.get(source) != (row["side"], carrier["before_group"]) or source in engagements
                        or (row["target_port"] and list(station) != target["site"])
                        or (not row["target_port"] and station in anchors and anchors[station] != target["zone"].upper())):
                    raise ValueError("Use the live carrier, its opposing target and the relevant printed sea-zone centre.")
                groups[source] = row["side"], carrier["after_group"]
            for uid, flight in naval_flights(row).items():
                repeat = require_attempt_slot(entries[:index], uid, row["window"], row["mover"], flight["aircraft"]["type"])
                if deck := flight.get("carrier"):
                    stamp = tuple(row["window"][:2]), uid
                    if (deck.get("turnaround") != carrier_turnarounds.pop(stamp, None)
                            or stamp in carrier_sorties and not deck.get("turnaround")):
                        raise ValueError("A repeated launch needs a recorded recovery from the preceding carrier strike.")
                    carrier_sorties[stamp] = entry
                if shore := flight.get("shore_sortie"):
                    station = tuple(shore["station"])
                    if (shore["repeat"] != repeat or row["target_port"] and list(station) != target["site"]
                            or not row["target_port"] and station in anchors and anchors[station] != target["zone"].upper()):
                        raise ValueError("Use the pending shore sortie and the relevant printed sea-zone centre.")
            if gid := row["group_id"]:
                defender, group = groups.get(gid, (None, None))
                if group != row["before_group"] or gid in engagements or group["zone"] != target["zone"]:
                    raise ValueError("Air damage must match the located group's current state.")
                if gid == row.get("friendly") and defender != row["side"]:
                    raise ValueError("A friendly contact must belong to the aircraft's side.")
                when = row["window"][0]
                site = tuple(group["site"])
                ice_turn, ice = ice_by_site.get(site, (None, None))
                current = {site: ice} if ice_turn == when or site in persistent_ice else {}
                if (row.get("ice_drms") != air_strike_ice_modifiers(group, winter_lines[when], current)
                        and ("ice_drms" in row or winter_lines[when])):
                    raise ValueError("Naval bombing ice modifiers must match the reviewed target conditions.")
                if access := ((row.get("defense") or {}).get("aa_fire") or {}).get("icebreaker_access"):
                    marker = icebreakers.get(access["marker"], {})
                    if (not group["port"] or current.get(site) != "coastal"
                            or marker.get("site") != list(site) or marker.get("side") != defender or marker.get("depleted")
                            or winter_lines[when].get(access["zone"]) != tuple(access["anchor"])):
                        raise ValueError("The AA icebreaker exception needs a ready marker and the recorded W-line.")
                groups[gid] = defender, row["after_group"]
        elif kind == "naval_cargo":
            row = entry["payload"]
            if row.get("out_of_phase"):
                from game.pursuit import reserve_for

                handling = row["out_of_phase"]
                source, balance = reserve_for(entries[:index], row["side"], row["cargo"]["unit_id"])
                if source != handling["source"] or balance != to_fraction(handling["remaining_before"]):
                    raise ValueError("Out-of-phase handling exceeds or mismatches the saved owning Pursuit ledger.")
            uid = row["group_id"]
            if groups.get(uid) != (row["side"], row["before_group"]) or uid in engagements:
                raise ValueError("Cargo work must follow the convoy's recorded port state.")
            if row["cargo"]["kind"] == "unit":
                stamp = tuple(row["window"]), row["cargo"]["unit_id"]
                if row["operation"] == "unload":
                    landed_cargo.add(stamp)
                elif stamp in landed_cargo:
                    raise ValueError("An embarked unit must have been ashore at the start of the naval segment.")
            if row.get("beach_support"):
                validate_beach_delivery(entries[:index], row)
                craft_turns = {(tuple(row["window"][:2]), member) for member in row["beach_support"]["craft"]}
                if craft_turns & beach_lc_used:
                    raise ValueError("Supply craft must remain dedicated to supply work for the Player Turn.")
                beach_committed.update(craft_turns)
            elif row.get("beach_landing") or row["operation"] == "tranship":
                lc = row.get("beach_landing", {}).get("lc")
                stamp = (tuple(row["window"][:2]), lc or row["cargo"]["landing_barge"])
                if stamp in beach_committed:
                    raise ValueError("A craft committed to supply cannot unload ground cargo this Player Turn.")
                if lc:
                    beach_lc_used.add(stamp)
            else:
                key = tuple(row["site"]), row["window"][0]
                load = port_cargo.get(key, 0) + to_fraction(row["port_load"])
                if load > port_damage.military_capacity(*key, PORT_BASING_CAPACITY[row["port_type"]]):
                    raise ValueError("The operation exceeds this port's remaining military cargo capacity after any damage.")
                port_cargo[key] = load
            groups[uid] = row["side"], row["after_group"]
        elif kind == "naval_refuel":
            row = entry["payload"]
            group = row["group_id"]
            if groups.get(group) != (row["side"], row["before_group"]) or group in engagements:
                raise ValueError("Refueling must follow the task group's recorded port state.")
            if row["operation"] == "start" and row.get("small_nsp"):
                key = tuple(row["site"]), row["after_group"]["refueling"]["segment"]
                if key in small_port_nsp:
                    raise ValueError("One NSP has already booked refueling at this Small Port for that segment.")
                small_port_nsp.add(key)
            elif row["operation"] == "start":
                work = row["after_group"]["refueling"]
                # R16a 4.C.5 meters the chart's transfer volume per Game Turn.
                key = tuple(row["site"]), work["segment"] // 4
                limit = port_fuel_limit(row["port_type"], row["codes"], row["facility"], from_stock=bool(row.get("fuel_nation")),
                                        restriction=row.get("fuel_restriction"))
                if limit is not None:
                    points, previous_limit = port_fuel.get(key, (0, limit))
                    required = to_fraction(work["points"])
                    if row.get("fuel_budget") == "game_turn":
                        if previous_limit != limit or points + required > limit:
                            raise ValueError("The port's reviewed fuel-transfer capacity is already booked for that Game Turn.")
                    else:
                        legacy_key = key[0], work["segment"]
                        old_points, old_limit = legacy_port_fuel.get(legacy_key, (0, limit))
                        if old_limit != limit or old_points + required > limit:
                            raise ValueError("Invalid legacy port fuel-transfer reservations.")
                        legacy_port_fuel[legacy_key] = old_points + required, limit
                    port_fuel[key] = points + required, min(previous_limit, limit)
            groups[group] = row["side"], row["after_group"]
        elif kind == "coastal_watch":
            row = entry["payload"]
            site = tuple(row["site"])
            if site in anchors and anchors[site] != row["zone"]:
                raise ValueError("Coastal Watchers must use a coast in the recorded sea zone.")
        elif kind == "nim_contact":
            row = entry["payload"]
            if row["operation"] == "submarine":
                from game.sea_ice import _conditions as submarine_ice_conditions

                lead = row["patrol"][0]
                partner = submarine_pairs.get(lead)
                members = [lead, partner] if partner else [lead]
                ice = submarine_ice_conditions(entries[:index], row["window"][0])
                if (lead in submarine_pairs.values() or row["patrol"] != members or any(
                        not (state := submarine_states.get(uid)) or not state["active"] or state["side"] == row["side"]
                        or state["zone"] != row["zone"] or ice.get(tuple(state["home"])) == "coastal" for uid in members)):
                    raise ValueError("A submarine intelligence contact must identify the current opposing patrol on station.")
            elif row["operation"] == "port":
                if any(side != row["side"] and state["members"] and nim_kind(state) == row["category"]
                       and not has_contact(row["window"], row["side"], uid) for uid, (side, state) in groups.items()):
                    raise ValueError("Assign a port watch only when no suitable opposing group is available.")
            else:
                side, state = groups.get(row["group_id"], (None, None))
                if not state or not state["members"] or side == row["side"] or nim_kind(state) != row["category"]:
                    raise ValueError("An intelligence contact must identify an intact opposing group of the allotted type.")
            nim.apply(entry)
        elif kind == "naval_spotting":
            row = entry["payload"]
            source, target = groups.get(row["spotter"]), groups.get(row["target"])
            attempt = tuple(row["window"]), row["spotter"], row["target"]
            zones = visited.get(attempt[:2], set())
            source_zone = source[1]["zone"].upper() if source and not source[1]["port"] else ""
            reciprocal = row.get("reciprocal")
            window, zone = tuple(row["window"]), row["zone"].upper()
            extended = row.get("extended_search")
            used_zones = zones | {source_zone}
            if extended is not None:
                search_key = (window, row["spotter"])
                if (not isinstance(extended, dict) or not source or source[1]["port"] or "Task Force" not in source[1]["kind"]
                        or set(extended) != set(source[1]["members"]) or sum(code in SURFACE_SHIPS for code in extended.values()) < 10
                        or reciprocal or zone in used_zones
                        or not any(opened and zone in edge and edge & used_zones for edge, opened in edges.items())
                        or extended_by_segment.get(search_key, zone) != zone):
                    raise ValueError("Extended Search needs ten surface combatants and one reviewed adjacent sea zone.")
                extended_by_segment[search_key] = zone
            if ("winter_line_weather" in row) != (zone in winter_lines[window[0]]):
                raise ValueError("Review spotting weather in each active W-line sea zone.")
            if (row.get("search_modifier", 0) != (0 if extended else search_by_zone.get((window, row["spotter"], zone), 0))
                    or reciprocal and reciprocal.get("search_modifier", 0) != search_by_zone.get((window, row["target"], zone), 0)):
                raise ValueError("Apply Search Mode bonuses only in sea zones searched this segment.")
            if (not source or not target or source[0] != row["side"] or target[0] == row["side"]
                    or source[1]["kind"] != row["kind"] or target[1]["port"] or target[1]["zone"] != row["zone"]
                    or not extended and zone not in used_zones
                    or reciprocal and ("Task Force" not in row["kind"] or reciprocal["kind"] != target[1]["kind"]
                                       or reciprocal["failed_transit"] and (row["spotted"] or row["zone"].upper() not in zones
                                                                          or "Task Force" not in reciprocal["kind"]))
                    or attempt in spotted_attempts):
                raise ValueError("Spotting requires opposing task groups and one attempt per target in a segment.")
            for shot, group in ((row, source), (reciprocal, target)):
                if shot and "chart" in shot and set(shot["chart"]["ships"]) != set(group[1]["members"]):
                    raise ValueError("Spotting chart evidence must match the participating task-group manifest.")
            for shot, gid, group in ((row, row["spotter"], source), (reciprocal, row["target"], target)):
                if shot is not None:
                    paid = floatplane_rows[window, gid]
                    expected = floatplane_coverage(paid, gid, row["window"], zone, group[1]["members"])
                    if shot.get("floatplane_ships", []) != expected:
                        raise ValueError("Use Code F spotting bonuses only from the paid floatplane search legs.")
            spotted_attempts.add(attempt)
            if row["spotted"]:
                spotted_groups.add((tuple(row["window"][:2]), source[0], row["target"]))
                actual_spotters[window, row["target"]].add(row["spotter"])
            else:
                failed_spotters.add(attempt)
            if reciprocal and reciprocal["spotted"]:
                spotted_groups.add((tuple(row["window"][:2]), target[0], row["spotter"]))
        elif kind == "convoy_engagement":
            row = entry["payload"]
            attacker, defender = row["groups"]
            stamp = tuple(row["window"]), attacker, defender
            if key := row.get("screen_engagement"):
                screen = division_engagements.get(key)
                note = (screen or {}).get("scattering")
                if (not note or screen["status"] != "resolved" or screen["anchors"][0] != attacker
                        or screen["window"] != row["window"] or note["convoy"] != defender
                        or row["gunnery"] != note["gunnery"] or row["rounds"] != screen["screened_rounds"]
                        or row["radar"] != note["exempt"] or row["night"] != bool((screen["night"] or {}).get("active"))):
                    raise ValueError("Use the completed convoy screen's recorded rounds, opening strength and lighting.")
                pending_screens.discard((stamp[0], key))
            if bool(row.get("winter_line")) != (row["before_groups"][1]["zone"].upper() in winter_lines[row["window"][0]]):
                raise ValueError("Convoy scatter must use the current W-line review.")
            if (stamp in scattered or stamp in failed_spotters or row.get("contact_rules") == 1 and stamp in evaded_attacks
                    or any(uid not in groups or uid in engagements for uid in row["groups"])
                    or groups[attacker][0] == groups[defender][0]
                    or row["before_groups"] != [groups[uid][1] for uid in row["groups"]]
                    or not has_contact(tuple(row["window"][:2]), groups[attacker][0], defender)):
                raise ValueError("Scattering must follow a valid engagement against a spotted opposing convoy.")
            scattered.add(stamp)
            for uid, state in zip(row["groups"], row["after_groups"]):
                groups[uid] = groups[uid][0], state
            if groups[defender][1]["members"]:
                spotted_groups.add((tuple(row["window"][:2]), groups[defender][0], attacker))
        elif kind == NAVAL_DISPERSAL:
            row = entry["payload"]
            attacker, defender = row["groups"]
            stamp = tuple(row["window"]), attacker, defender
            reverse = tuple(row["window"]), defender, attacker
            if (stamp in dispersals or reverse in dispersals
                    or any(uid not in groups or uid in engagements for uid in row["groups"])
                    or groups[attacker][0] == groups[defender][0]
                    or any(groups[uid][1]["port"] for uid in row["groups"])
                    or groups[attacker][1]["zone"] != groups[defender][1]["zone"]
                    or row["members"] != [groups[uid][1]["members"] for uid in row["groups"]]):
                raise ValueError("One opening dispersal draw belongs to the reviewed opposing manifests at sea.")
            if any((stamp[0], uid) in extended_by_segment and allocation is None
                   for uid, allocation in zip(row["groups"], row["allocations"])):
                raise ValueError("Draw a reserve for each group with a recorded Extended Search.")
            dispersals[stamp] = row
        elif kind == DIVISION_SPLIT:
            row = entry["payload"]
            source, new = row["primary"], row["division"]
            prior = division_engagements.get(row["engagement"])
            if (not prior or engagements.get(source) is not prior or new in groups
                    or groups.get(source) != (row["side"], row["before_groups"][source])):
                raise ValueError("Split a live division in its own battle and use a fresh division ID.")
            recorded = prior["ratings"].get(source, {})
            if any(uid not in recorded or rating["code"] != recorded[uid]["code"]
                   for uid, rating in row["ratings"].items()):
                raise ValueError("The split must use the ship classes recorded in the battle.")
            updated = after_division_split(prior, row)
            for gid, state in row["after_groups"].items():
                groups[gid] = row["side"], state
            engagements.update(dict.fromkeys(updated["active"], updated))
            sailing_legs.pop(source, None)
            enemy = "allied" if row["side"] == "axis" else "axis"
            if has_contact(tuple(row["window"][:2]), enemy, source):
                spotted_groups.add((tuple(row["window"][:2]), enemy, new))
            division_engagements[row["engagement"]] = updated
        elif kind == DIVISION_ROUND:
            row = entry["payload"]
            attacker, defender = row["anchors"]
            window = tuple(row["window"])
            turn = window[:2]
            stamp = window, attacker, defender
            prior = division_engagements.get(row["engagement"])
            sides = prior["sides"] if prior else [groups.get(gid, (None, {}))[0] for gid in row["anchors"]]
            side_of = {gid: sides[i] for i, lineup in enumerate(row["lineup"]) for gid in lineup}
            if (None in sides or sides[0] == sides[1] or row.get("sides") != sides
                    or any(groups.get(gid) != (side_of[gid], state) for gid, state in row["before_groups"].items())
                    or any((window, gid) in extended_by_segment for gid in side_of)
                    or any(gid in engagements and engagements[gid] is not prior for gid in side_of)):
                raise ValueError("Divisional combat requires the recorded opposing task groups and available reinforcements.")
            if row["winter"] != [gid for gid in row["lineup"][1]
                                 if row["before_groups"][gid]["zone"].upper() in winter_lines[window[0]]]:
                raise ValueError("Review the current winter line for defensive divisions.")
            if row.get("prior_floatplanes", []) != (prior or {}).get("floatplane_paid", []):
                raise ValueError("Keep the previous Code F launches from this divisional engagement.")
            if row.get("escort_links", {}) != (prior or {}).get("escort_links", {}):
                raise ValueError("Keep the capital-ship escort restrictions recorded during the split.")
            if prior:
                if (prior["status"] != "engaged" or any(row[field] != prior[field] for field in
                        ("anchors", "window", "date", "weather_zone", "night", "night_order", "opening", "conditions",
                         "full_secondary", "counterspot"))
                        or row["prior_fired"] != prior["fired"] or row["prior_screens"] != prior["screens"]):
                    raise ValueError("Continue the existing engagement and carry its disposition and ammunition forward.")
                screen = prior.get("scattering")
                expected_screen = {**screen, "prior_rounds": prior["screened_rounds"]} if screen else None
                if row.get("scattering") != expected_screen:
                    raise ValueError("Keep the original convoy and carry forward the rounds already screened.")
            elif (stamp in failed_spotters | scattered | evaded_attacks or stamp in dispersals
                  or row["prior_fired"] or row["prior_screens"] or "Task Force" not in groups[attacker][1]["kind"]
                  or groups[attacker][1]["fuel"] <= 0 or not has_contact(turn, sides[0], defender)
                  or actual_spotters[window, defender] and attacker not in actual_spotters[window, defender]
                  or row["counterspot"] is not has_contact(turn, sides[1], attacker)):
                raise ValueError("Open divisional combat with the eligible spotter and existing naval contacts.")
            if not prior and (screen := row.get("scattering")):
                convoy = screen["convoy"]
                convoy_side, transport = groups.get(convoy, (None, {}))
                if (convoy_side != sides[1] or "Task Force" not in groups[defender][1]["kind"]
                        or "Convoy" not in transport.get("kind", "") or transport["port"] or not transport["members"]
                        or transport["zone"].upper() != row["before_groups"][attacker]["zone"].upper()
                        or (window, attacker, convoy) in failed_spotters | scattered | evaded_attacks
                        or not has_contact(turn, sides[0], convoy)):
                    raise ValueError("A convoy screen needs a spotted friendly convoy in the same sea zone.")
                scattered.add(stamp)
                pending_screens.add((window, row["engagement"]))
            expected_bands = divisions_for_round(row["before_groups"], row["lineup"], row["anchors"], row["round"],
                                                prior, row["joins"], "Short" if row.get("scattering") else
                                                (row["night"] or {}).get("range", row["opening"]),
                                                row["counterspot"])
            participants = list(dict.fromkeys([*(prior["participants"] if prior else ()),
                                               *(gid for lineup in row["lineup"] for gid in lineup)]))
            if row["bands"] != expected_bands or row["participants"] != participants:
                raise ValueError("Carry the active tactical ranges forward and add each reinforcement at its joining range.")
            for gid, state in row["after_groups"].items():
                groups[gid] = side_of[gid], state
                if gid in row["active"]:
                    engagements[gid] = row
                else:
                    engagements.pop(gid, None)
                if gid in row["fighting"] or gid in row["gone"] and row["round"] > 1:
                    spotted_groups.add((turn, sides[1 - sides.index(side_of[gid])], gid))
            for gid in row["gone"] if row["round"] == 1 else ():
                enemy = 1 - sides.index(side_of[gid])
                evaded_attacks.update((window, peer, gid) for peer in row["lineup"][enemy])
            division_engagements[row["engagement"]] = row
        elif kind == "naval_transit":
            row = entry["payload"]
            attacker, defender = row["groups"]
            prior = engagements.get(attacker)
            if prior and "engagement" in prior:
                raise ValueError("Continue the current battle in Divisional Transit Combat.")
            if bool(row.get("winter_line")) != (row["before_groups"][1]["zone"].upper() in winter_lines[row["window"][0]]):
                raise ValueError("Transit combat must use the current W-line review.")
            if (any(uid not in groups for uid in row["groups"]) or groups[attacker][0] == groups[defender][0]
                    or row["before_groups"] != [groups[uid][1] for uid in row["groups"]]):
                raise ValueError("Transit combat must match the two opposing task groups' recorded states.")
            turn = tuple(row["window"][:2])
            stamp = tuple(row["window"]), attacker, defender
            opening_draw = None if prior else dispersals.get(stamp)
            dispersal = row.get("dispersal")
            previous = (prior or {}).get("dispersal")
            if not prior and not opening_draw and any((stamp[0], uid) in extended_by_segment for uid in row["groups"]):
                raise ValueError("The recorded Extended Search requires opening dispersal.")
            if bool(dispersal) != bool(opening_draw or previous):
                raise ValueError("Transit must carry forward its recorded dispersed divisions.")
            if opening_draw and (opening_draw["members"] != [item["members"] for item in row["before_groups"]]
                    or dispersal["excluded"] != [allocation["excluded"] if allocation else []
                                                for allocation in opening_draw["allocations"]]):
                raise ValueError("Opening ordnance must exclude the randomly selected division.")
            if previous and dispersal["escaped"] != previous["escaped"]:
                raise ValueError("An escaped reserve remains outside this engagement.")
            if previous and dispersal.get("prior_manual_fired") != previous.get("manual_fired"):
                raise ValueError("Keep the fighting and rejoining ships' previous ammunition expenditure.")
            if row.get("prior_floatplanes", []) != (prior or {}).get("floatplane_paid", []):
                raise ValueError("Keep the previous Code F launches from this transit engagement.")
            if prior:
                if (prior["groups"] != row["groups"] or prior["window"] != row["window"]
                        or row["round"] != prior["round"] + 1 or row["range"] != prior["range"]):
                    raise ValueError("Resolve the next round of the current transit combat.")
                if row.get("bands", [row["range"]] * 2) != prior.get("next_bands", [prior["range"]] * 2):
                    raise ValueError("Keep both divisions' range bands from the previous round.")
                if row.get("conditions") != prior.get("conditions"):
                    raise ValueError("Keep the weather and sea conditions recorded for the engagement.")
                if row.get("night_combat") != prior.get("night_combat"):
                    raise ValueError("Keep the night combat result recorded in the opening round.")
                if row.get("gunnery_rules") != prior.get("gunnery_rules"):
                    raise ValueError("Keep the gunnery rules recorded for the engagement.")
                if (("calculated_fire" in row) != ("calculated_fire" in prior)
                        or ("group_fire" in row) != ("group_fire" in prior)
                        or row.get("prior_fired_ships") != prior.get("fired_ships")):
                    raise ValueError("Calculated fire must retain the engagement's previous ammunition use.")
            elif (defender in engagements or row["round"] != 1 or "Task Force" not in groups[attacker][1]["kind"]
                  or groups[attacker][1]["fuel"] <= 0 or stamp in failed_spotters | scattered
                  or row.get("contact_rules") == 1 and stamp in evaded_attacks
                  or not has_contact(turn, groups[attacker][0], defender)):
                raise ValueError("Start transit combat with a spotted enemy group in the same sea zone.")
            if "ordnance" in row:
                unavailable = [set(held) | set(gone) for held, gone in zip(dispersal["excluded"], dispersal["escaped"])] if dispersal else [set(), set()]
                _, active = combat_manifests(row["before_groups"], row["ordnance"], unavailable)
                expected_armed = dispersed_arms(active, prior)
                if any(set(actual) != set(wanted) for actual, wanted in zip(row["armed"], expected_armed)):
                    raise ValueError("Only ships armed when transit combat begins can fire in its rounds.")
            for uid, state in zip(row["groups"], row["after_groups"]):
                groups[uid] = groups[uid][0], state
                if row["status"] == "engaged":
                    engagements[uid] = row
                else:
                    engagements.pop(uid, None)
            if row["status"] == "engaged" or row["shots"]:
                for spotter, target in ((attacker, defender), (defender, attacker)):
                    if groups[spotter][1]["members"]:
                        spotted_groups.add((turn, groups[spotter][0], target))
            evaded_attacks.update((tuple(row["window"]), opponent, evader)
                                  for opponent, evader in evaded_attack_pairs(row))
        elif kind == "naval_port_service":
            row = entry["payload"]
            dockyard_capacity_check(entries[:index], row)
            if row["operation"] == "dockyard" and row["side"] == "axis":
                balances, activated, _ = naval_repair_accounts(entries[:index])
                if any(pool[0] == row["side"] for pool in balances) or "nrp_activation" in row:
                    key = row["side"], tuple(row["site"]), row["facility"], tuple(row.get("nrp_month", ()))
                    if not activated.get(key) or activated[key] != row.get("nrp_activation"):
                        raise ValueError("The new dockyard repair must use its recorded paid facility activation.")
            old = row["counter_changes"][0]["before"]
            group_id = old.get("naval_task_group")
            arrived = False
            recovery = 0
            if group_id is not None:
                side, state = groups.get(group_id, (None, {}))
                if (side != row["side"] or group_id in engagements or not state.get("port")
                        or state.get("site") != row["site"] or old["unit_id"] not in state.get("members", ())):
                    raise ValueError("Only an intact task group in port can carry out ship service.")
                arrived = row["operation"] in ("rearm", "rearm_aa", "seaworthy") and state["segment"] == naval_segment(row["window"])
                if row["operation"] == "rearm_aa":
                    recovery = state.get("recovery_until", 0)
            if arrived != row["arrived_now"] or recovery != row.get("recovery_until", 0):
                raise ValueError("A ship arriving during a segment needs the next whole segment in port.")


PHASE_CLEANUP_ACTIONS = ("airborne_assault_result", RIVER_ASSAULT_RESULT, "sea_ice_survival", SPECIAL_FORCES_STRANDED,
                         QM_WEATHER_LOSSES)


def is_phase_cleanup(entry):
    return entry["kind"] in PHASE_CLEANUP_ACTIONS or (
        entry["kind"] == TERMINAL_TRANSIT and entry["payload"]["operation"] == "lost") or (
        entry["kind"] == "airbase_operation" and entry["payload"]["operation"] == "expire_strip")


def phase_cleanup_entries(entries, transition_index):
    payload = entries[transition_index]["payload"]
    ids = payload["phase_cleanup"]
    first = transition_index - len(ids)
    previous = entries[first:transition_index] if first >= 0 else []
    window = reminder_window(payload["before_turn"])
    if ([entry["action_id"] for entry in previous] != ids
            or any(not is_phase_cleanup(entry) or entry["payload"]["window"] != window
                   or entry["kind"] == QM_WEATHER_LOSSES and phasing_side(payload["before_turn"]) != "axis"
                   for entry in previous)):
        raise ValueError("Phase cleanup must immediately precede its recorded phase advance.")
    return previous


def history_action_index(history, redo):
    cursor, entries = history["cursor"], history["entries"]
    if not redo:
        return cursor - 1
    index = cursor
    while index < len(entries) and is_phase_cleanup(entries[index]):
        index += 1
    if index != cursor and index < len(entries) and entries[index]["kind"] == "turn_advance":
        ids = entries[index]["payload"].get("phase_cleanup", ())
        if len(ids) == index - cursor:
            return index
    return cursor


def restore_history(saved, units, canonical_key, hexes):
    if saved is None:
        return empty_history()
    if (not isinstance(saved, dict) or saved.get("version") != 1
            or not isinstance(saved.get("entries"), list)
            or type(saved.get("cursor")) is not int
            or not 0 <= saved["cursor"] <= len(saved["entries"])):
        raise ValueError("Invalid campaign action history.")
    history = deepcopy(saved)
    ids = set()
    for entry in history["entries"]:
        if not isinstance(entry, dict) or entry.get("kind") not in COUNTER_ACTIONS + EVENT_ACTIONS:
            raise ValueError("Invalid history action.")
        for field in ("action_id", "timestamp", "description"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                raise ValueError(f"Invalid history {field}.")
        if entry["action_id"] in ids:
            raise ValueError("Duplicate history action ID.")
        ids.add(entry["action_id"])
        if entry["kind"] in EVENT_ACTIONS:
            if entry.get("before", "missing") is not None or entry.get("after", "missing") is not None:
                raise ValueError("Result-only history events cannot change counters.")
            validator = {
                RESOURCE_EVENT: lambda row: validate_resource_event(row, lambda site: field_site(site, canonical_key, hexes)),
                "dice_roll": validate_roll,
                "attack_result": validate_attack_result,
                "combat_losses": lambda payload: validate_combat_losses_event(payload, canonical_key, hexes),
                "combat_retreat": lambda payload: validate_combat_retreat_event(payload, canonical_key, hexes),
                "combat_decisive": lambda payload: validate_combat_decisive_event(payload, canonical_key, hexes),
                "combat_stavka": lambda payload: validate_stavka_combat(payload, canonical_key, hexes),
                "combat_advance": lambda payload: validate_combat_advance_event(payload, canonical_key, hexes),
                "supply_collapse": lambda payload: validate_supply_event(payload, "supply_collapse", canonical_key, hexes),
                "supply_batch": lambda payload: validate_supply_event(payload, "supply_batch", canonical_key, hexes),
                "reinforcement_arrival": lambda row: validate_reinforcement_arrival(row, canonical_key, hexes),
                FOREIGN_AID: lambda row: validate_foreign_aid(row, canonical_key, hexes),
                ORANIENBAUM_SUPPLY: lambda payload: validate_supply_event(payload, ORANIENBAUM_SUPPLY, canonical_key, hexes),
                ROAD_OF_LIFE_REVIEW: lambda payload: validate_road_of_life_review(payload, canonical_key, hexes),
                "supply_logistics": lambda payload: validate_logistics_event(payload, canonical_key, hexes),
                "soviet_attack_on_finland": validate_soviet_attack_on_finland,
                IDENTITY_REVIEW: lambda row: validate_campaign_identity_event(row, canonical_key),
                "swedish_transit": lambda row: validate_swedish_transit(row, canonical_key, hexes),
                "swedish_dominance": validate_swedish_dominance,
                "national_operation": lambda row: validate_national_operation(row, canonical_key, hexes),
                ORDER_227: lambda row: validate_soviet_order_event(ORDER_227, row, canonical_key, hexes),
                ORDER_270: lambda row: validate_soviet_order_event(ORDER_270, row, canonical_key, hexes),
                STAVKA_WITHDRAWAL: lambda row: validate_soviet_order_event(STAVKA_WITHDRAWAL, row, canonical_key, hexes),
                **{event: lambda row, event=event: validate_baku_event(event, row, canonical_key, hexes) for event in BAKU_EVENTS},
                SWEDISH_RAIL_CONCESSION: validate_swedish_concession,
                "axis_rail_boundary": lambda row: validate_axis_rail_boundary(row, canonical_key, hexes),
                "turn_advance": lambda payload: validate_turn_advance_event(payload, canonical_key, hexes),
                OPTIONAL_RULES_CHANGE: validate_optional_rules_change,
                NAVAL_AIR_ASSIGNMENT: validate_naval_air_assignment,
                ORDER: lambda row: validate_order(row, canonical_key, hexes),
                COMBAT_ORDER: lambda row: validate_combat_order(row, canonical_key),
                CARPET: lambda row: validate_carpet(row, canonical_key, hexes),
                CARPET_REVIEW: validate_carpet_review,
                AIR_SPOTTING: lambda row: validate_air_spotting(row, canonical_key, hexes),
                NAVAL_AIR_STRIKE: lambda row: validate_naval_air_strike(row, canonical_key, hexes),
                AIR_RECOVERY: lambda row: validate_air_recovery(row, canonical_key, hexes),
                AIR_QM_ASSIGNMENT: lambda row: validate_air_qm_assignment(row, canonical_key, hexes),
                AIR_QM_INTERDICTION: lambda row: validate_air_qm_interdiction(row, canonical_key, hexes),
                AIR_QM_FIGHTERS: lambda row: validate_air_qm_interdiction(row, canonical_key, hexes, fighters=True),
                CARRIER_AIR: lambda row: validate_carrier_air(row, canonical_key, hexes),
                TURN_END_REVIEW: validate_end_review,
                TURN_REMINDER: validate_reminder,
                SOURCE_ROSTER: lambda row: validate_source_roster(row, lambda site: field_site(site, canonical_key)),
                **{kind: lambda row, kind=kind: validate_system_action(kind, row, canonical_key, hexes)
                   for kind in (SUPPLY_PROFILE, SUPPLY_FUND, SUPPLY_RAIL, SUPPLY_USE, SUPPLY_AQM)},
                HANDOFF_OPENED: lambda row: validate_opened(row, lambda site: field_site(site, canonical_key)),
                "reaction_overrun": lambda payload: validate_reaction_overrun(payload, canonical_key, hexes),
                "ground_overrun": lambda payload: validate_ground_overrun(payload, canonical_key, hexes),
                **dict.fromkeys(COMBAT_TURN_ACTIONS, validate_turn_transition),
                "weather_roll": lambda row: validate_weather_roll_event(row, canonical_key, hexes),
                "subzone_weather": validate_subzone_weather_event,
                "regional_ice_roll": validate_regional_ice_roll,
                "regional_ice_apply": lambda row: validate_regional_ice_apply(row, canonical_key, hexes),
                "initiative_check": validate_initiative_event,
                "hex_ownership": lambda changes: validate_ownership_changes(changes, canonical_key, hexes, allow_neutral=True),
                "sea_ice_review": lambda row: validate_sea_ice_review(row, canonical_key, hexes),
                "sea_ice_survival": lambda row: validate_ice_exposure(row, canonical_key, hexes),
                "sea_ice_thaw": lambda row: validate_ice_exposure(row, canonical_key, hexes, thaw=True),
                "air_readiness": lambda row: validate_air_readiness(row, canonical_key, hexes),
                "air_transfer": lambda row: validate_air_transfer(row, canonical_key, hexes),
                "air_transport": lambda row: validate_air_transport(row, canonical_key, hexes),
                "airbase_operation": lambda row: validate_airbase_operation(row, canonical_key, hexes),
                PORT_RESTORATION: lambda row: validate_port_restoration(row, canonical_key, hexes),
                PORT_SHIPPING: lambda row: validate_port_shipping(row, canonical_key, hexes),
                "naval_task_group": lambda row: validate_naval_task_group(row, canonical_key, hexes),
                "naval_transit": lambda row: validate_naval_transit(row, canonical_key, hexes),
                DIVISION_ROUND: lambda row: validate_division_round(row, canonical_key, hexes),
                DIVISION_SPLIT: lambda row: validate_division_split(row, canonical_key, hexes),
                NAVAL_DISPERSAL: validate_naval_dispersal,
                "naval_port_service": lambda row: validate_naval_port_service(row, canonical_key, hexes),
                NRP_EVENT: lambda row: validate_naval_repair_points(row, canonical_key, hexes),
                OB_NAVAL_READINESS: lambda row: validate_ob_naval_readiness(row, canonical_key, hexes),
                NORWAY_SSF_LOSS: lambda row: validate_norway_ssf_loss(row, canonical_key, hexes),
                SOVIET_FACTORY_COMMISSION: lambda row: validate_factory_commission(row, canonical_key, hexes),
                SOVIET_FACTORY_CAPTURE: lambda row: validate_factory_capture(row, canonical_key, hexes),
                FACTORY_RECONSTRUCTION: lambda row: validate_factory_reconstruction(row, canonical_key, hexes),
                SOVIET_NAVAL_MAINTENANCE: lambda row: validate_soviet_naval_maintenance(row, canonical_key, hexes),
                SOVIET_POCKET_SURRENDER: lambda row: validate_opening_pocket_surrender(row, canonical_key, hexes),
                SOVIET_CAMPAIGN_REVIEW: lambda row: validate_soviet_campaign_review(row, canonical_key, hexes),
                SOVIET_RECOVERY: lambda row: validate_soviet_recovery(row, canonical_key, hexes),
                SOVIET_MANPOWER: lambda row: validate_soviet_manpower(row, canonical_key, hexes),
                GUARDS_CONVERSION: lambda row: validate_guards_conversion(row, canonical_key, hexes),
                GUARDS_FORMATION: lambda row: validate_guards_formation(row, canonical_key, hexes),
                PARTISAN_ACTION: lambda row: validate_partisan_action(row, canonical_key, hexes),
                PARTISAN_ALLOCATION: lambda row: validate_partisan_allocation(row, canonical_key, hexes),
                NATIONAL_SURRENDER: lambda row: validate_national_surrender(row, canonical_key, hexes),
                ROMANIAN_DEFECTION: lambda row: validate_minor_peace(row, canonical_key, hexes),
                FINNISH_DECISION: lambda row: validate_minor_peace(row, canonical_key, hexes, finnish=True),
                FINNISH_RETREAT: lambda row: validate_finnish_retreat(row, canonical_key, hexes),
                STRATEGIC_STRIKE: lambda row: validate_strategic_strike(row, canonical_key, hexes),
                **{event: lambda row, event=event: validate_strategic_map_action(event, row, canonical_key, hexes)
                   for event in STRATEGIC_EVENTS},
                GROUND_NIM: validate_ground_nim,
                GROUND_NIM_CONTACT: lambda row: validate_ground_nim_contact(row, canonical_key, hexes),
                VICTORY_EVENT: lambda row: validate_victory_event(row, canonical_key, hexes),
                SUPPLY_TERMINAL_CAPTURE: lambda row: validate_supply_terminal_capture(row, canonical_key, hexes),
                DEFECTION_PRIZE: lambda row: validate_defection_prize(row, canonical_key, hexes),
                DEFECTION_ESCAPE: lambda row: validate_defection_escape(row, canonical_key, hexes),
                DEFECTION_TRANSPORT_RELEASE: lambda row: validate_defection_transport_release(row, canonical_key, hexes),
                STACK_REVEAL: lambda row: validate_stack_marker(row, canonical_key, hexes),
                SOVIET_SPECIAL_ACTION: lambda row: validate_soviet_special_action(row, canonical_key, hexes),
                SPECIAL_FORCES_STRANDED: lambda row: validate_stranded_special_forces(row, canonical_key, hexes),
                QM_WEATHER_LOSSES: lambda row: validate_qm_weather(row, canonical_key, hexes),
                RIVER_MOVE: lambda row: validate_river_move(row, canonical_key, hexes),
                RIVER_FERRY: lambda row: validate_river_ferry(row, canonical_key, hexes),
                RIVER_SUPPORT: lambda row: validate_river_support(row, canonical_key, hexes),
                RIVER_CARGO: lambda row: validate_river_cargo(row, canonical_key, hexes),
                EVACUATION: lambda row: validate_amphibious_evacuation(row, canonical_key, hexes),
                RIVER_ASSAULT_RESULT: lambda row: validate_river_assault_result(row, canonical_key, hexes),
                RIVER_DAMAGE: lambda row: validate_river_hull(row, canonical_key, hexes, damage=True),
                RIVER_REPAIR: lambda row: validate_river_hull(row, canonical_key, hexes),
                RIVER_OPERATION: lambda row: validate_river_operation(row, canonical_key, hexes),
                SOVIET_SKI_CONVERSION: lambda row: validate_ski_conversion(row, canonical_key, hexes),
                GROUND_RECCE: lambda row: validate_ground_recce(row, canonical_key, hexes),
                OPENING_AIR_REVIEW: lambda row: validate_opening_air_review(row, canonical_key, hexes),
                "naval_refuel": lambda row: validate_naval_refuel(row, canonical_key, hexes),
                "naval_cargo": lambda row: validate_naval_cargo(row, canonical_key, hexes),
                "convoy_engagement": lambda row: validate_convoy_scatter(row, canonical_key, hexes),
                "sea_route_review": lambda row: validate_sea_route(row, canonical_key, hexes),
                NAVAL_ICE_REVIEW: lambda row: validate_naval_ice_review(row, canonical_key, hexes),
                ARCTIC_TURNAROUND: lambda row: validate_arctic_turnaround(row, canonical_key, hexes),
                SUBMARINE_PATROL: lambda row: validate_submarine_patrol(row, canonical_key, hexes),
                AIR_ASW: lambda row: validate_air_asw(row, canonical_key, hexes),
                "naval_spotting": validate_naval_spotting,
                "coastal_watch": lambda row: validate_coastal_watch(row, canonical_key, hexes),
                "naval_nim": validate_naval_nim,
                "nim_contact": lambda row: validate_nim_contact(row, canonical_key, hexes),
                "close_air_support": lambda row: validate_cas(row, canonical_key, hexes),
                "airbase_strike": lambda row: validate_airbase_strike(row, canonical_key, hexes),
                "infrastructure_strike": lambda row: validate_infrastructure_strike(row, canonical_key, hexes),
                "yard_repair": lambda row: validate_yard_repair(row, canonical_key, hexes),
                "port_repair": lambda row: validate_port_repair(row, canonical_key, hexes),
                "airborne_surprise": lambda row: validate_airborne_surprise(row, canonical_key, hexes),
                "ground_surprise": lambda row: validate_ground_surprise(row, canonical_key, hexes),
                "airborne_plan": lambda row: validate_airborne(row, canonical_key, hexes, planning=True),
                "airborne_drop": lambda row: validate_airborne(row, canonical_key, hexes),
                "airborne_assault_result": lambda row: validate_airborne_assault_result(row, canonical_key, hexes),
                "naval_gunfire": lambda row: validate_naval_gunfire(row, canonical_key, hexes),
                RIVER_QM_INTERDICTION: lambda row: validate_river_qm_interdiction(row, canonical_key, hexes),
                "coastal_fire": lambda row: validate_coastal_fire(row, canonical_key, hexes),
                "coastal_supply": lambda row: validate_coastal_supply(row, canonical_key, hexes),
                FORT_STATUS: lambda row: validate_fortification_status(row, canonical_key, hexes),
                "coastal_emplacement": lambda row: validate_coastal_emplacement(row, canonical_key, hexes),
                TERMINAL_EMPLACEMENT: lambda row: validate_terminal_emplacement(row, canonical_key, hexes),
                TERMINAL_REPLACEMENT: lambda row: validate_terminal_replacement(row, canonical_key, hexes),
                QM_REPLACEMENT: lambda row: validate_terminal_replacement(row, canonical_key, hexes, quartermaster=True),
                QM_EMPLACEMENT: lambda row: validate_terminal_emplacement(row, canonical_key, hexes, quartermaster=True),
                TERMINAL_QM_CARRIAGE: lambda row: validate_terminal_qm_carriage(row, canonical_key, hexes),
                TERMINAL_TRANSIT: lambda row: validate_terminal_transit(row, canonical_key, hexes),
                "naval_reorganize": lambda row: validate_naval_reorganize(row, canonical_key, hexes),
                "naval_ras": lambda row: validate_naval_ras(row, canonical_key, hexes),
                **{event: lambda row, event=event: validate_air_replacement(event, row, canonical_key, hexes)
                   for event in AIR_REPLACEMENT_EVENTS},
                "air_supply": lambda row: validate_air_supply(row, canonical_key, hexes),
                "infantry_air_stock": lambda row: validate_infantry_air_stock(row, canonical_key, hexes),
                "air_aa_review": lambda row: validate_air_defense_review(row, canonical_key, hexes),
                HEAVY_AA_MODE: lambda row: validate_heavy_aa_mode(row, canonical_key, hexes),
                POSITIONAL_AA_TRANSFER: lambda row: validate_positional_aa_transfer(row, canonical_key, hexes),
                ORGANIC_AA_DESTROYED: lambda row: validate_organic_aa_destruction(row, canonical_key, hexes),
                "air_atac_review": lambda row: validate_air_defense_review(row, canonical_key, hexes, air_to_air=True),
                "ownership_ruling": lambda row: validate_ownership_ruling(row, canonical_key, hexes),
                "opening_ur": validate_fortified_region_event,
                **{event: lambda value, event=event: validate_ground_movement_event(event, value, canonical_key, hexes)
                   for event in GROUND_MOVEMENT_EVENTS},
                **{event: lambda value, event=event: validate_replacement_event(event, value, canonical_key, hexes)
                   for event in REPLACEMENT_ACTIONS},
                **{event: lambda value, event=event: validate_rail_event(event, value, canonical_key, hexes)
                   for event in RAIL_EVENTS},
                **{event: lambda value, event=event: validate_water_event(event, value, canonical_key, hexes)
                   for event in WATER_EVENTS},
                FIELD_EVENT: lambda value: validate_field_event(value, canonical_key, hexes),
                FORMATION_EVENT: lambda value: validate_formation_change(value, canonical_key, hexes),
                ENGINEERING_EVENT: lambda value: validate_engineering_work(value, canonical_key, hexes),
            }[entry["kind"]]
            payload = entry.get("payload")
            entry["payload"] = validate_event_chart(entry["kind"], payload, validator(payload))
            if entry["kind"] == "attack_result":
                key = canonical_key(entry["payload"]["target_hex"])
                if key not in hexes:
                    raise ValueError("History attack target is missing from campaign.")
                entry["payload"]["target_hex"] = list(key)
            continue
        if entry["kind"] == "move" and "ownership_changes" in entry:
            validate_ownership_changes(entry["ownership_changes"], canonical_key, hexes)
        if not isinstance(entry.get("unit_id"), str) or not entry["unit_id"].strip():
            raise ValueError("Invalid history unit_id.")
        for field in ("before", "after"):
            if field not in entry:
                raise ValueError("History action is missing its snapshots.")
            value = entry[field]
            if value is not None:
                restored = restore_units([value], canonical_key, hexes)
                if entry["unit_id"] not in restored:
                    raise ValueError("History snapshot instance ID mismatch.")
                entry[field] = restored[entry["unit_id"]]
        if (entry["after"] is None or (entry["kind"] == "place") != (entry["before"] is None)
                or entry["before"] == entry["after"]):
            raise ValueError("Invalid action snapshots.")
        if entry["kind"] == "move" and "movement_route" in entry:
            entry["movement_route"] = validate_move_route(
                entry["movement_route"], entry["before"], entry["after"], canonical_key, hexes,
            )
        for field in ("quartermaster_losses", "transport_losses"):
            if field in entry:
                entry[field] = validate_ground_entry_move(entry, entry[field], field, canonical_key, hexes)
        if entry["kind"] == "detrain":
            expected = {**entry["before"], "entrained": False}
            expected.pop("rail_travel", None)
            if entry["before"].get("entrained") is not True or entry["after"] != expected:
                raise ValueError("Invalid detraining snapshots.")

    supply_balances(history["entries"])
    SupplyProfileLedger(history["entries"])
    swedish_concession_state(history["entries"])
    infantry_air_stock(history["entries"])
    replacement_history(history["entries"])
    FactoryReconstructionLedger(history["entries"])
    validate_facility_history(history["entries"])
    validate_strategic_map_history(history["entries"])
    validate_airborne_batches(history["entries"], history["cursor"])
    validate_joint_sailings(history["entries"], history["cursor"])
    validate_formation_history(history["entries"])
    norway_ssf_pending(history["entries"])
    validate_national_operation_history(history["entries"])
    validate_soviet_order_history(history["entries"])
    SovietNavalMaintenanceLedger(history["entries"])
    opening_shock_usage(history["entries"])
    validate_baku_history(history["entries"])
    campaign_ledger(history["entries"])
    SovietRecoveryLedger(history["entries"])
    validate_soviet_special_history(history["entries"])
    river_movement_history(history["entries"])
    river_support_history(history["entries"])
    cargo_manifest(history["entries"])
    validate_ground_recce_history(history["entries"])
    validate_partisan_history(history["entries"])
    validate_ground_nim_history(history["entries"])
    validate_victory_history(history["entries"])
    validate_government_history(history["entries"])
    romanian_campaign_state(history["entries"])
    validate_finnish_decision_history(history["entries"])
    validate_strategic_history(history["entries"])
    validate_movement_history(history["entries"])
    validate_combat_history(history["entries"])
    from game.target_aa import validate_mode_history

    validate_mode_history(history["entries"])
    validate_handoff_history(history["entries"])
    for index, entry in enumerate(history["entries"]):
        if entry["kind"] == "turn_advance" and "phase_cleanup" in entry["payload"]:
            cleanup = phase_cleanup_entries(history["entries"], index)
            if index - len(cleanup) < history["cursor"] <= index:
                raise ValueError("The saved history cursor splits a phase advance from its cleanup.")
    carpet_incidents(history["entries"])
    validate_stack_marker_history(history["entries"])
    hq_supply_lanes(history["entries"])
    northern_supply_history(history["entries"])
    air_replacement_history(history["entries"])
    naval_repair_accounts(history["entries"])
    CapacityLedger(history["entries"])
    WaterLedger(history["entries"])
    field_fortifications(history["entries"])
    # Validate the ownership track against the saved cursor in both directions.
    for entries, expected, target in (
        (reversed(history["entries"][:history["cursor"]]), "after", "before"),
        (history["entries"][history["cursor"]:], "before", "after"),
    ):
        owners = {}
        for entry in entries:
            for change in ownership_changes(entry):
                key = tuple(change["key"])
                if owners.get(key, hexes[key].get("owner_side")) != change[expected]:
                    raise ValueError("History does not match saved hex ownership.")
                owners[key] = change[target]

    # Derive the starting state, then replay the entire chain, including redo.
    state = deepcopy(units)
    for entry in reversed(history["entries"][:history["cursor"]]):
        for change in counter_changes(entry):
            uid = change["unit_id"]
            if state.get(uid) != change["after"]:
                raise ValueError("History does not match saved counter state.")
            if change["before"] is None:
                state.pop(uid, None)
            else:
                state[uid] = deepcopy(change["before"])
    for index, entry in enumerate(history["entries"]):
        if entry["kind"] == SPECIAL_FORCES_STRANDED:
            row = entry["payload"]
            for change in row["counter_changes"]:
                site = change["before"]["hex_key"]
                if any(state.get(uid, {}).get("hex_key") != site for uid in row["contacts"][change["unit_id"]]):
                    raise ValueError("A stranded commando must share its recorded hex with the opposing counters.")
        if entry["kind"] == QM_WEATHER_LOSSES:
            for check in entry["payload"]["checks"]:
                if state.get(check["unit_id"], {}).get("hex_key") != tuple(check["site"]):
                    raise ValueError("A Quartermaster weather check must match its on-map location.")
        if entry["kind"] == "naval_gunfire":
            for attack in recorded_bombardments(entry["payload"]):
                if attack["target"] == "coastal_battery":
                    battery = state.get(attack["battery_id"], {})
                    if tuple(battery.get("hex_key") or ()) != tuple(attack["site"]):
                        raise ValueError("The bombarded battery must be at its recorded target hex.")
                if attack["target"] == "ship_in_port" and state.get(attack["ship_id"]) != attack["ship_before"]:
                    raise ValueError("The ship bombarded in port must match its recorded counter state.")
        if entry["kind"] == "coastal_fire" and (type_id := entry["payload"].get("ob_battery")):
            row = entry["payload"]
            battery = state.get(row["battery_id"], {})
            if (battery.get("type_id") != type_id or battery.get("active_face", "front") == "back"
                    or tuple(battery.get("hex_key") or ()) != tuple(row["site"])):
                raise ValueError("The coastal range exception must match the recorded battery and face.")
        for change in counter_changes(entry):
            uid = change["unit_id"]
            if state.get(uid) != change["before"]:
                raise ValueError("Inconsistent history action sequence.")
            if change["after"] is None:
                state.pop(uid, None)
            else:
                state[uid] = deepcopy(change["after"])
        if index + 1 == history["cursor"] and state != units:
            raise ValueError("History cursor does not match campaign state.")
    return history
