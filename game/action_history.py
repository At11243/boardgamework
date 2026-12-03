"""Versioned counter actions with complete instance snapshots and a replay cursor."""
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
from fractions import Fraction
from uuid import uuid4
from counters.counter_faces import validate_assignment
from counters.counter_state import restore_units, valid_setup_location
from rules import to_fraction, validate_roll, validate_attack_result, validate_turn_state
from rules.combat_odds import (
    DECISIVE_GROUND_RESULTS, GROUND_CRT_COLUMNS, decisive_loss_side, exchange_loss,
    ground_combat_losses, ground_combat_result, ground_combat_row,
)
from rules.hex_control import SIDES
from rules.field_fortifications import FIELD_EVENT, FIELD_PHASE, FieldFortificationLedger, field_contribution
from rules.logistics import air_supply_available, infantry_air_stock, logistics_delta, supply_balances
from rules.amphibious_evacuation import (EVACUATION, EVACUATION_INITIAL, abandoned_equipment, capture_equipment,
                                          evacuation_beach_key, evacuation_booking, evacuation_equipment, evacuation_freight)
from rules.national_operations import (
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
    GUARDS_AIR, GUARDS_AIR_COSTS, GUARDS_CONVERSION, GUARDS_FORMATION, GUARDS_FORMATIONS, GUARDS_JANUARY,
    GUARDS_PHASES, GUARDS_RIFLE, MOSKVA_GUARDS, guards_due, soviet_type_id,
)
from rules.ground_reconnaissance import GROUND_RECCE, recce_outcome
from rules.partisans import PARTISAN_ACTION, PARTISAN_ALLOCATION, SOVIET_PARTISAN_IDS, partisan_shipping_damage, raid_outcome
from rules.national_surrender import (NATIONAL_SURRENDER, SURRENDER_RESULTS, closed_replacement_nation,
                                      national_terms, naval_disposition, validate_government_history)
from rules.strategic_strike import (OTHER_ENGINEERING_EVENTS, STRATEGIC_STRIKE, flight_factors, oil_damage,
                                    oil_strike_hits, strategic_after_defense, targeted_factors, validate_strategic_history)
from rules.romanian_defection import (ROMANIAN_DEFECTION, ROMANIAN_NAMES, replacement_blackout,
                                      romanian_campaign_state, romanian_conditions, romanian_result, romanian_roll)
from rules.ground_intelligence import GROUND_NIM, GROUND_NIM_CONTACT, GROUND_NIM_ROWS, NIM_PHASE as GROUND_NIM_PHASE, ground_nim_allowance
from rules.barbarossa_victory import VICTORY_EVENT, VICTORY_FIRST, VICTORY_LAST, victory_award, victory_date, victory_level
from rules.stack_reveals import STACK_REVEAL
from rules.soviet_special_units import SKI_CONVERSION_CITIES, SKI_CONVERSION_PAIRS, SOVIET_SKI_CONVERSION, SOVIET_SPECIAL_ACTION
from rules.soviet_recovery import FoodEffects, SOVIET_MANPOWER, SOVIET_RECOVERY, WEATHER_STAGES, SovietRecoveryLedger, manpower_credit
from rules.soviet_hq import hq_supply_lanes
from rules.soviet_factory_reconstruction import FACTORY_RECONSTRUCTION, FactoryReconstructionLedger, factory_duration
from rules.soviet_naval_maintenance import (
    FLEET_ROUTES, MAINTENANCE_ACTIVITY, SOVIET_NAVAL_MAINTENANCE, SovietNavalMaintenanceLedger, naval_refit_duration,
    naval_wear_limit,
)
from rules.norway_ssf import NORWAY_SSF_LOSS, norway_ssf_pending, norway_ssf_replacement
from rules.national_politics import (
    SWEDISH_RAIL_CONCESSION, campaign_month, swedish_concession_state, swedish_transit_charge,
    validate_swedish_concession,
)
from game.swedish_supply_data import TORNIO
from rules.air_supply import air_supply_capacity, drop_groups
from rules.air_replacements import SOVIET_AIR_PRODUCTION, arp_spend, loss_credit, soviet_air_factory_credit
from rules.close_air_support import CAS_PHASE, cas_after_defense, cas_ceiling, cas_factors
from rules.airbase_strike import AIRBASE_ATTACK_PHASE, strike_factors, strike_hits
from rules.airborne import AIRBORNE_PLANNING, AIRBORNE_WINDOW, disruption_result, occupied_airborne_site, parachute_capacity
from rules.airborne import surprise_combat_drm, surprise_modifier
from rules.tactical_surprise import commando_modifier, ground_surprise_drm
from rules.infrastructure_strike import (
    INFRASTRUCTURE_PHASES, PortDamage, infrastructure_hits, port_capacity, port_hit_total, port_repair_rate,
)
from rules.rail_marshalling import YARD_CITY_LIMITS, yard_hits_remaining, yard_impact, yard_repair_cost
from rules.naval_task_groups import (apply_sea_route_review, naval_segment, naval_zone_cost, require_reviewed_route,
                                     cruising_allowance, finish_cruising_leg, group_station_cost, reorganized_groups, require_depleted_return,
                                     fuel_available, search_sailing, sea_time_available, surface_group_type, with_fuel)
from rules.naval_ras import capital_ras_transfer, oiler_stock, replenish_receiver, replenish_torpedoes
from rules.naval_night import contingent_day_torpedoes, night_effects, night_opening, polar_night_check
from rules.naval_gunfire import support_position, support_strength
from rules.coastal_defence import (
    COASTAL_SUPPLY_OPERATIONS, COASTAL_SUPPLY_STATES, CoastalSupplyLedger, coastal_fire_result, coastal_gunnery_drms,
    coastal_torpedo_result, validate_coastal_torpedo_orders,
)
from rules.coastal_artillery import COASTAL_EMPLACEMENT_PHASE, emplacement_transition
from rules.naval_cargo import convoy_booking, convoy_load, embarked_points, surviving_srp
from rules.convoy_scatter import escort_evasion, scatter_gunnery, scatter_losses, scatter_manifest, scattering_light
from rules.naval_spotting import CoastalWatchContacts, coastal_watcher_result, spotting_chart_modifiers, surface_spotting
from rules.naval_intelligence import NIM_KINDS, NIM_PHASE, NavalIntelligenceContacts, nim_kind, nim_result
from rules.naval_combat import (
    HIT_POINTS, RANGE_BANDS, SURFACE_SHIPS, change_range, critical_hits, evaded_attack_pairs, gunnery_columns, gunnery_critical_required,
    gunnery_range, gunnery_result, maneuver_efficiencies, maneuver_efficiency_drm,
    naval_success, planned_group_salvos, planned_surface_salvos, surface_gunnery_drms, torpedo_allocation,
    torpedo_damage, transit_round_status,
    transit_weather_effects,
)
from rules.naval_service import (DOCKYARD_INITIAL, EMERGENCY_SUPPORT, GAME_TURN_SERVICE, MAGAZINE_CHARGES,
                                 MAJOR_DOCKYARD_OWNERS, SERVICE_FACILITIES, SERVICE_KINDS, complete_service,
                                 dockyard_capacity_check, dockyard_repair_hits, emergency_capability, emergency_return_due,
                                   fuel_damage_duration, refuel_duration,
                                 needs_emergency_service, ordnance_ships, port_fuel_limit, service_mature, service_port_allowed,
                                   prepare_cruising_leg, require_full_departure_ammunition, service_ready, transit_counter_result)
from rules.movement import MOVEMENT_MODE_MULTIPLIERS
from rules.sea_ice import FULL_ICE, ICE_CONDITIONS, ICE_MOVEMENT_PHASES, ice_survives
from rules.air_operations import AIR_TRANSFER_PHASE, WING_SIZES, operational_air_capacity
from rules.air_defense import air_to_air_result, antiaircraft_result
from rules.air_transport import airlift_group_cost
from rules.opening_setup import PORT_BASING_CAPACITY, validate_fortified_region_event
from rules.overrun import OVERRUN_WINDOWS, july_shock_review, opening_shock_odds, opening_shock_usage, overrun_loss, overrun_odds
from rules.rail import BRIDGE_RULINGS, GAUGES, RAIL_EVENTS, RAIL_POINTS, RAIL_TYPES, rail_trip_cost
from rules.river_movement import (FERRY_COSTS, RIVER_ALLOWANCE, RIVER_FERRY, RIVER_MOVE, RIVER_MOVEMENT_PHASE,
                                  RIVER_SUPPORT, RIVER_SUPPORT_PHASE, RIVER_SUPPORT_FACTORS, WATER_REACHES,
                                  river_edge_cost, river_movement_history, river_support_history)
from rules.river_cargo import (ASSAULT_HANDLING_MP, RIVER_ASSAULT_RESULT, RIVER_CARGO, cargo_manifest, cargo_weight,
                               river_landing, shipment_id)
from rules.river_battle import (RIVER_DAMAGE, RIVER_GROUND_HITS, RIVER_REPAIR, RIVER_REPAIR_PHASE,
                                flotilla_after_hits, flotilla_capacity)
from rules.river_operations import (RIVER_OPERATION, RSP_POOL, remaining_river_craft, river_gunnery,
                                   surface_after_river_fire)
from rules.rail_capacity import (CAPACITY_EVENT, CHART_NETWORKS, SOVIET_FACTORY_EVACUATION, SOVIET_RAIL_CAPTURE,
                                 SOVIET_FACTORY_CAPTURE, SOVIET_RAIL_TRANSFER, CapacityLedger, compact_networks,
                                 extend_journey, valid_network)
from rules.replacements import (BRANCHES, CARRIED_REDUCED, FACTORY_SRP_PRODUCTION, LOSS_ACTIONS, REPLACEMENT_ACTIONS,
                                SOVIET_SRP_FACTORIES, cargo_replacement_losses, casualty_window, combat_credit, donation_amounts, loss_disposition, rebuild_cost,
                                soviet_factory_credit)
from rules.replacements import amounts as replacement_amounts
from rules.water_transport import (OPEN_WATER, RAIL_FERRIES, WATERWAYS, WATER_EVENTS, WATER_SERVICE, WATER_DAMAGE, WATER_MOVE,
                                   WATER_CARGO, WATER_KINDS, WaterLedger, ferry_load, river_mp)
from rules.supply import collapse_modifiers, pending_collapse, supply_marker_status, validate_collapse_check
from rules.turn_sequence import (
    PHASE_END_STACKING_SUBSTEPS, advance_turn_state, apply_initiative_check, current_substep, initiative_required,
    initiative_rule, pending_ground_attacks, phasing_side, record_cleared_overrun, record_ground_combat_complete,
)

COUNTER_ACTIONS = ("place", "flip", "move", "ground_supply", "detrain")
GROUND_MOVEMENT_EVENTS = ("stack_move", "motor_breakdown")
AIR_MOVEMENT_EVENTS = ("air_transfer", "air_transport", "air_supply")
FACILITY_COUNTER_EVENTS = ("airbase_operation", "naval_task_group", "naval_transit", "naval_port_service", "naval_refuel",
                           "air_rebuild", "close_air_support", "naval_reorganize", "naval_ras", "naval_cargo",
                           "airbase_strike", "convoy_engagement", "infrastructure_strike", "airborne_plan", "airborne_drop",
                           "naval_gunfire", "yard_repair", "port_repair", "coastal_fire", "coastal_emplacement", "coastal_supply",
                           "airborne_assault_result", "airborne_surprise", "ground_surprise", "sea_ice_survival", "sea_ice_thaw",
                           NORWAY_SSF_LOSS, SOVIET_FACTORY_COMMISSION, SOVIET_FACTORY_CAPTURE, SOVIET_POCKET_SURRENDER,
                           FACTORY_RECONSTRUCTION, SOVIET_MANPOWER, GUARDS_CONVERSION, SOVIET_SPECIAL_ACTION,
                           SOVIET_SKI_CONVERSION, GROUND_RECCE, GUARDS_FORMATION, PARTISAN_ACTION, PARTISAN_ALLOCATION, STACK_REVEAL,
                           NATIONAL_SURRENDER, STRATEGIC_STRIKE, ROMANIAN_DEFECTION, RIVER_MOVE, RIVER_SUPPORT, RIVER_FERRY,
                           RIVER_CARGO, RIVER_ASSAULT_RESULT, RIVER_DAMAGE, RIVER_REPAIR, RIVER_OPERATION, EVACUATION)
AIR_REPLACEMENT_EVENTS = ("air_arp_post", "air_arp_receipt", "air_rebuild", "air_arp_schedule", "air_wing_allowance",
                          SOVIET_AIR_PRODUCTION)
COMBAT_TURN_ACTIONS = ("combat_declaration", "combat_completion")
EVENT_ACTIONS = (
    "dice_roll", "attack_result", "turn_advance", "weather_roll", "initiative_check",
    "hex_ownership", "combat_losses", "combat_retreat", "supply_collapse", "supply_batch",
    "supply_logistics", "soviet_attack_on_finland", "swedish_transit", "swedish_dominance", "national_operation", SWEDISH_RAIL_CONCESSION,
    ORANIENBAUM_SUPPLY, ROAD_OF_LIFE_REVIEW,
    OPENING_AIR_REVIEW, ORDER_227, ORDER_270, STAVKA_WITHDRAWAL, *BAKU_EVENTS, SOVIET_NAVAL_MAINTENANCE,
    SOVIET_CAMPAIGN_REVIEW, SOVIET_RECOVERY,
    "axis_rail_boundary", "combat_advance", "opening_ur", *COMBAT_TURN_ACTIONS,
    "reaction_overrun", "combat_decisive", "combat_stavka", "ground_overrun", FIELD_EVENT, *REPLACEMENT_ACTIONS, *RAIL_EVENTS, *WATER_EVENTS,
    *GROUND_MOVEMENT_EVENTS, *AIR_MOVEMENT_EVENTS, "ownership_ruling", "sea_ice_review", "air_readiness",
    "air_aa_review", "air_atac_review", "infantry_air_stock", "air_arp_post", "air_arp_receipt",
    "air_arp_schedule", "air_wing_allowance", SOVIET_AIR_PRODUCTION,
    "sea_route_review", "naval_spotting", "coastal_watch", "naval_nim", "nim_contact",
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
        change["key"] = list(key)
    return changes


def ownership_changes(entry):
    if entry["kind"] == "hex_ownership":
        return entry["payload"]
    if entry["kind"] in ("combat_advance", "combat_retreat", "combat_decisive", "combat_stavka", "ground_overrun", "stack_move",
                         "ownership_ruling", "airborne_drop", "airborne_assault_result", NATIONAL_SURRENDER, ROMANIAN_DEFECTION,
                         RIVER_CARGO, RIVER_ASSAULT_RESULT):
        return entry["payload"].get("ownership_changes", [])
    return entry.get("ownership_changes", []) if entry["kind"] == "move" else []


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
            if (charge <= 0 or movement.get("mode") not in modes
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
        if row.get("ownership_changes"):
            result["ownership_changes"] = validate_ownership_changes(row["ownership_changes"], canonical_key, hexes)
            if any(tuple(change["key"]) != destination for change in result["ownership_changes"]):
                raise ValueError("A stack step can only change ownership of its destination.")
    else:
        result["roll"] = roll
    return result


def field_site(raw, canonical_key=tuple, hexes=None):
    if (not isinstance(raw, (list, tuple)) or len(raw) != 4
            or not all(isinstance(part, str) for part in raw[:2])
            or not all(type(part) is int for part in raw[2:])):
        raise ValueError("Invalid field fortification hex.")
    key = canonical_key(raw)
    if hexes is not None and key not in hexes:
        raise ValueError("Field fortification hex is missing from the campaign.")
    return key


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
    capacity = operational_air_capacity(row.get("capacity"), row.get("hits"))
    selected, total = set(), to_fraction(0)
    for aircraft in row["aircraft"]:
        if not isinstance(aircraft, dict) or not isinstance(uid := aircraft.get("unit_id"), str) or not uid or uid in selected:
            raise ValueError("Availability must refer to distinct aircraft counters.")
        wings = to_fraction(aircraft.get("wings"))
        if wings not in WING_SIZES.values():
            raise ValueError("Record a reviewed Wing or Squadron for each available aircraft counter.")
        selected.add(uid)
        total += wings
    if total > capacity:
        raise ValueError("The aircraft exceed the airbase's launch capacity.")
    return {**row, "site": list(field_site(row.get("site"), canonical_key, hexes))}


def validate_air_transfer(row, canonical_key=tuple, hexes=None):
    if (not isinstance(row, dict) or row.get("side") not in ("axis", "allied")
            or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()):
        raise ValueError("Record the transfer side and operating evidence.")
    window = row.get("window")
    if not isinstance(window, list) or len(window) != 3 or window[2] != AIR_TRANSFER_PHASE:
        raise ValueError("Invalid air transfer phase.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    distance = row.get("distance")
    if type(distance) is not int or not 0 < distance <= 6 * to_fraction(row.get("printed_range")):
        raise ValueError("The transfer distance exceeds the recorded aircraft range.")
    change = row.get("counter_change")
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
    return {**row, "counter_change": {**change, "before": before, "after": after}}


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
    if not isinstance(changes, list) or len(changes) != len(loads) + 1:
        raise ValueError("An airlift must record the cargo counter and each participating aircraft.")
    checked = []
    for change in changes:
        if not isinstance(change, dict) or not isinstance(uid := change.get("unit_id"), str):
            raise ValueError("Invalid airlift counter record.")
        before, after = change.get("before"), change.get("after")
        if any(not isinstance(unit, dict) or unit.get("unit_id") != uid for unit in (before, after)):
            raise ValueError("Airlift snapshots must reference matching counters.")
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[uid]
            after = restore_units([after], canonical_key, hexes)[uid]
        checked.append({**change, "before": before, "after": after})
    cargo, *aircraft = checked
    ids = [change["unit_id"] for change in checked]
    if len(set(ids)) != len(ids) or ("aircraft_loads" in row and [load.get("unit_id") for load in loads] != ids[1:]):
        raise ValueError("An airlift must record distinct aircraft and their individual loads.")
    before, after = cargo["before"], cargo["after"]
    origin = field_site(before.get("hex_key"), canonical_key, hexes)
    destination = field_site(after.get("hex_key"), canonical_key, hexes)
    if origin == destination or type(after.get("stack_order")) is not int or after["stack_order"] < 0:
        raise ValueError("The airlift must land the cargo at a different base.")
    prior = before.get("ground_movement", {})
    if not isinstance(prior, dict):
        raise ValueError("The airlift cargo has an invalid movement ledger.")
    if prior.get("window") != window:
        prior = {}
    if prior and prior.get("mode") != mode:
        raise ValueError("The cargo must retain its committed movement mode.")
    movement = {**prior, "window": window, "mode": mode, "spent": str(to_fraction(prior.get("spent", 0)) + mode_mp)}
    if before.get("entrained") or after != {**before, "hex_key": after["hex_key"],
                                             "stack_order": after["stack_order"], "ground_movement": movement}:
        raise ValueError("Airlift changes only the cargo's position and MP spending.")
    for change in aircraft:
        plane = change["before"]
        base = plane.get("air_base")
        prior_flight = plane.get("last_air_mission") or {}
        if (field_site(plane.get("hex_key"), canonical_key, hexes) != origin or not valid_setup_location(base)
                or base["kind"] != "airbase" or field_site(base.get("hex_key"), canonical_key, hexes) != origin
                or plane.get("mission") or not isinstance(prior_flight, dict) or prior_flight.get("player_turn") == window[:2]
                or change["after"] != {**plane, "last_air_mission": {"kind": "airlift", "player_turn": window[:2]}}):
            raise ValueError("Each aircraft must depart and return to the cargo's original base and spend its mission.")
    return {**row, "counter_changes": checked}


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


def validate_facility_snapshots(changes, canonical_key, hexes, *, allow_unchanged=False):
    if not isinstance(changes, list):
        raise ValueError("Expected reviewed counter changes.")
    result, seen = [], set()
    for change in changes:
        if not isinstance(change, dict) or not isinstance(uid := change.get("unit_id"), str) or uid in seen:
            raise ValueError("Facility actions must affect distinct counters.")
        seen.add(uid)
        before, after = change.get("before"), change.get("after")
        if (not isinstance(before, dict) or before.get("unit_id") != uid or before == after and not allow_unchanged
                or after is not None and (not isinstance(after, dict) or after.get("unit_id") != uid)):
            raise ValueError("Invalid facility counter snapshots.")
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[uid]
            after = restore_units([after], canonical_key, hexes)[uid] if after is not None else None
        result.append({**change, "before": before, "after": after})
    return result


def validate_facility_review(row, canonical_key=tuple, hexes=None, *, allow_unchanged=False):
    if not isinstance(row, dict) or not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
        raise ValueError("Record facility or route evidence.")
    window = row.get("window")
    if not isinstance(window, list) or len(window) != 3 or not isinstance(window[2], str):
        raise ValueError("Invalid facility action phase.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    return window, validate_facility_snapshots(row.get("counter_changes"), canonical_key, hexes,
                                               allow_unchanged=allow_unchanged)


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
        cost = river_edge_cost(bank, end, levels, water=water)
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
        if expected != after:
            raise ValueError("New-build lift must preserve the counter and restore only the authorized capacity.")
        return {**row, "counter_changes": changes}
    hulls = row.get("hulls", {})
    if not isinstance(hulls, dict):
        raise ValueError("Record the checked river hull effects.")
    touched = set()
    for affected, effect in hulls.items():
        change = by_id.get(affected)
        code, printed, hits = effect.get("code"), effect.get("printed"), effect.get("hits")
        if not change or code not in ("RF", "RSP") or type(printed) is not int or not 1 <= printed <= 5 or type(hits) is not int or hits < 1:
            raise ValueError("Invalid river hull, shipping capacity or damage.")
        original, after = change["before"], change["after"]
        capacity = printed - original.get("nsp_losses", 0) if code == "RSP" else flotilla_capacity(original.get("naval_hits", 0))
        remaining = max(0, capacity - hits)
        rolls = [validate_roll(roll) for roll in effect.get("cargo_rolls", ())]
        losses = effect.get("cargo_losses")
        if (after != remaining_river_craft(original, code, printed, hits) or effect.get("before_capacity") != capacity
                or effect.get("after_capacity") != remaining or any(roll["roll_type"] != "1D10" for roll in rolls)
                or not isinstance(losses, list) or len(set(losses)) != len(losses)):
            raise ValueError("The river hull and cargo effects do not match the lost lift.")
        for passenger in losses:
            removal = by_id.get(passenger)
            if (not removal or removal["after"] is not None or removal["before"].get("naval_cargo") != shipment_id(affected)
                    or passenger in touched):
                raise ValueError("A river cargo loss must remove the affected embarked counter once.")
            touched.add(passenger)
        touched.add(affected)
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
        elif target in GUARDS_JANUARY:
            expected = GUARDS_JANUARY[target][:3]
            if (before["type_id"], after["type_id"], after.get("active_face")) != expected or debits != []:
                raise ValueError("Use the reviewed January source and Guards replacement.")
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
    spec = GUARDS_FORMATIONS.get(recipe) if isinstance(recipe, str) else None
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
        if index < len(spec["sources"]) and before.get("type_id") != soviet_type_id(spec["sources"][index]):
            raise ValueError("The Guards formation needs its named source counter.")
        if index < len(spec["targets"]):
            if (not after or after.get("type_id") != soviet_type_id(spec["targets"][index])
                    or field_site(after.get("hex_key"), canonical_key, hexes) != site or after.get("active_face") != "front"):
                raise ValueError("The Guards replacement enters on its full-strength face at the source hex.")
        elif after is not None:
            raise ValueError("A source absorbed into the Guards formation must leave play.")
    if spec["extra_cavalry"] and (len(sites) != 1 or next(iter(sites))[1] not in ("FB-QF", "FB-RF")):
        raise ValueError("Form the corps where its source units assemble on QF or RF.")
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
    for entry in entries:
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


def validate_romanian_defection(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    romanian_conditions(row)
    ownership = row.get("ownership_changes")
    if not isinstance(ownership, list):
        raise ValueError("Record the Romanian political ownership changes.")
    if row["operation"] == "instability":
        if changes or ownership:
            raise ValueError("Instability has no immediate disposition or ownership effect.")
        return row
    outcome = romanian_result(row.get("decision"), row.get("roll"))
    if row.get("result") != outcome:
        raise ValueError("The Romanian peace outcome must match its decision and D10.")
    if ownership:
        ownership = validate_ownership_changes(ownership, canonical_key, hexes)
        if any(change["before"] != "axis" or change["after"] != "allied" for change in ownership):
            raise ValueError("The Romanian event can transfer only Axis-owned territory to the Allies.")
    for field in ("sites", "pending_sites"):
        sites = row.get(field)
        if not isinstance(sites, list):
            raise ValueError("Identify the reviewed and pending Romanian territory.")
        keys = [field_site(site, canonical_key, None) for site in sites]
        if len(set(keys)) != len(keys):
            raise ValueError("List each reviewed Romanian hex once.")
        row[field] = [list(site) for site in keys]
    dispositions, port_rolls = row.get("dispositions"), row.get("port_rolls")
    before, after, sides = (row.get(field) for field in ("before_groups", "after_groups", "group_sides"))
    pending = row.get("pending_separation")
    if (not all(isinstance(item, dict) for item in (dispositions, before, after, sides, pending))
            or not isinstance(port_rolls, list) or set(after) != set(sides)
            or any(result not in ("retreat", "air_escape", "naval_escape") for result in pending.values())):
        raise ValueError("Record the Romanian counter and group dispositions and pending separation.")
    if outcome == "stays_axis":
        if any((changes, ownership, dispositions, port_rolls, before, after, pending, row["pending_sites"])):
            raise ValueError("A failed demand leaves Romania in the Axis with no changes.")
        return row
    shipping = {}
    for port in port_rolls:
        field_site(port.get("site"), canonical_key, None)
        units = port.get("units")
        if (port.get("code") not in ("NSP", "LC") or not isinstance(units, list) or not units
                or len(set(units)) != len(units) or shipping.keys() & set(units)):
            raise ValueError("Roll once per port and category for Romanian shipping.")
        count = len(units) * romanian_roll(port.get("roll")) // 10
        shipping.update((uid, "captured" if index < count else "escape") for index, uid in enumerate(units))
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
            raise ValueError("Review the Romanian unit's applicable disposition procedure.")
        if not expected or order.get("result") != expected or (mode == "shipping" and expected == "captured"
                                                               and order.get("available_turn") != window[0] + 6):
            raise ValueError("A Romanian unit's disposition must match the recorded roll and capture delay.")
        if expected in ("removed", "captured", "scuttled"):
            gone.add(uid)
    if shipping or gone != {change["unit_id"] for change in changes if change["after"] is None} or gone & pending.keys():
        raise ValueError("Remove exactly the Romanian units lost or captured and preserve pending survivors.")
    members = {}
    for group, state in before.items():
        for uid in state.get("members", ()):
            if uid in members:
                raise ValueError("A Romanian fleet member cannot start in two groups.")
            members[uid] = group
    for group, state in after.items():
        for uid in state.get("members", ()):
            previous = members.pop(uid, None)
            expected = "allied" if uid in dispositions and outcome == "defected" else "axis"
            if previous is None or uid in gone or sides[group] != expected or state.get("site") != before[previous].get("site"):
                raise ValueError("Keep surviving ships at their anchor and in groups of the correct allegiance.")
            change = next((item for item in changes if item["unit_id"] == uid), None)
            if group != previous and (not change or change["after"] != {**change["before"], "naval_task_group": group}):
                raise ValueError("A split group must update its Romanian counter snapshots.")
    if set(members) - gone or any(change["after"] is not None and (change["unit_id"] not in dispositions
            or change["after"].get("naval_task_group") not in after) for change in changes):
        raise ValueError("The peace order must preserve every unaffected member and record any group split.")
    return {**row, "counter_changes": changes, "ownership_changes": ownership}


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
        if (not isinstance(row.get("name"), str) or not row["name"].strip() or row.get("class") not in ("named", "city_port")
                or not isinstance(row.get("sites"), list) or not row["sites"]):
            raise ValueError("Record a named city or reviewed major city or qualifying port.")
        sites = [field_site(site, canonical_key, None) for site in row["sites"]]
        if len(set(sites)) != len(sites):
            raise ValueError("A victory objective must use distinct city or port hexes.")
        return {**row, "sites": [list(site) for site in sites]}
    if operation == "award":
        if not isinstance(row.get("reference"), str) or not row["reference"].strip() or row.get("category") == "government_move":
            raise ValueError("Record a unique source for the reviewed VP award.")
        expected = victory_award(row.get("category"), row.get("side"), row["date"], row.get("quantity"))
        if expected != to_fraction(row.get("points")):
            raise ValueError("The VP award must match the printed side and date.")
    elif operation == "final":
        axis, allied = to_fraction(row.get("axis")), to_fraction(row.get("allied"))
        if date <= VICTORY_LAST or min(axis, allied) < 0 or victory_level(axis, allied)[0] != row.get("result"):
            raise ValueError("Only a completed campaign can record its matching final victory level.")
    else:
        raise ValueError("Unknown Barbarossa victory event.")
    return row


def validate_victory_history(entries):
    used, final = set(), False
    for entry in entries:
        if entry["kind"] != VICTORY_EVENT:
            continue
        row = entry["payload"]
        if final:
            raise ValueError("The final score is the last victory ledger entry.")
        if row["operation"] == "final":
            final = True
        elif row["operation"] == "award":
            key = row["reference"].strip().casefold(), row["category"], row["side"]
            if key in used:
                raise ValueError("This source and VP category already posted for that side.")
            used.add(key)


def validate_national_surrender(row, canonical_key=tuple, hexes=None):
    _, changes = validate_facility_review(row, canonical_key, hexes)
    operation, side = row.get("operation"), row.get("side")
    if (operation not in {"seat", "evade", "transfer", "fleet_arrival", *SURRENDER_RESULTS} or side not in ("axis", "allied")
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
    if operation not in ("seat", "transfer", "armistice", "national_terms") and row.get("origin") is None:
        raise ValueError("Register the government's current seat first.")
    ownership = row.get("ownership_changes")
    if not isinstance(ownership, list):
        raise ValueError("Invalid national territorial consequences.")
    if operation == "transfer":
        ownership = validate_ownership_changes(ownership, canonical_key, hexes, allow_neutral=True)
        if not ownership or not row.get("cause") or any(item["after"] != side for item in ownership):
            raise ValueError("Transfer eligible homeland hexes to the recorded victor.")
    elif ownership:
        raise ValueError("Territory transfer is recorded separately on the following Game Turn.")
    if (operation not in (*SURRENDER_RESULTS, "fleet_arrival") and changes
            or any(item["before"] is None or item["after"] is not None for item in changes)):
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
            raise ValueError("The fleet change must remove only the captured or scuttled ship.")
    if operation == "national_terms":
        evidence, date = row.get("terms"), row.get("date")
        if not isinstance(evidence, dict) or not isinstance(row.get("nation_name"), str) or side != "allied":
            raise ValueError("Identify the Axis nation, the printed provision and its reviewed evidence.")
        national_terms(row["nation_name"].casefold(), evidence, date)
        sites = [field_site(site, canonical_key, hexes) for site in evidence["sites"]]
        if len(sites) != len(set(sites)):
            raise ValueError("National surrender objectives must be distinct.")
        row["terms"] = {**evidence, "sites": [list(site) for site in sites]}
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
            or turn["rules_profile"]["options"]["fog_of_war"] == "off" or not isinstance(groups, list) or len(groups) != 2):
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


def validate_airbase_operation(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    before, after = row.get("before_base"), row.get("after_base")
    operation, amount = row.get("operation"), row.get("amount")
    if (not isinstance(after, dict) or after.get("side") not in ("axis", "allied")
            or not valid_setup_location(base := after.get("base")) or base["kind"] != "airbase"
            or field_site(base.get("hex_key"), canonical_key, hexes) != site or type(amount) is not int or amount < 0):
        raise ValueError("Invalid airbase operation.")
    operational_air_capacity(after.get("capacity"), after.get("hits"))
    if operation == "register":
        if before is not None or after["hits"] != amount or changes:
            raise ValueError("Initial registration records a base and its starting damage.")
    elif not isinstance(before, dict) or before.get("capacity") != after["capacity"] or before.get("side") not in ("axis", "allied"):
        raise ValueError("Review the airbase's prior condition.")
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
        if (after["side"] == before["side"] or after != {**before, "side": after["side"], "capture_turn": window[:2], "base": base}
                or any(change["after"] is not None or not change["before"].get("air_base") for change in changes)):
            raise ValueError("Capture transfers the base and removes reviewed opposing aircraft.")
    else:
        raise ValueError("Unknown airbase operation.")
    if any(tuple(change["before"].get("hex_key") or ()) != site for change in changes):
        raise ValueError("The affected counters must be at the airbase.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_naval_task_group(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    segment = naval_segment(window)
    group_id = row.get("group_id")
    before, after = row.get("before_group"), row.get("after_group")
    search = row.get("search")
    emergency = row.get("fuel_emergency")
    if emergency is not None and (before is None or row.get("hold") or not isinstance(emergency, dict)):
        raise ValueError("Record fuel emergency rolls on a sailing leg to port.")
    full_supply, extended_codes = row.get("full_supply", False), row.get("extended_codes")
    cruise_fields = ("departure_fuel", "extended_supply", "recovery_until", "depleted_refuel_segments", "fuel_fraction")
    repair_turns = 0
    if type(full_supply) is not bool or (full_supply or extended_codes is not None) and (before is None or row.get("hold")):
        raise ValueError("Review Extended Supply when sailing a formed task group.")
    if search is not None and (before is None or row.get("hold")):
        raise ValueError("Search Mode requires sailing into a sea zone.")
    if "dkm" in row:
        if not isinstance(before, dict) or before.get("port") is not True or row.get("hold") or row.get("side") != "axis":
            raise ValueError("Record the DKM fuel restriction on an Axis departure from port.")
        validate_dkm_departure(row["dkm"], before.get("members", ()))
    if row.get("hold") is True:
        if (not isinstance(group_id, str) or not group_id or row.get("side") not in ("axis", "allied") or changes
                or not isinstance(before, dict) or before.get("port") or before.get("segment") == segment):
            raise ValueError("Holding station requires a task group at sea in a fresh segment.")
        field_site(before.get("site"), canonical_key, hexes)
        cost = group_station_cost(before)
        idle_fuel = max(0, segment - before["segment"] - 1) * cost
        if (before["fuel"] < cost + idle_fuel or not sea_time_available(before, segment) or row.get("cost") != cost
                or row.get("idle_fuel", 0) != idle_fuel or after != {**before, "fuel": before["fuel"] - cost - idle_fuel,
                     "segment": segment, "spent": cost, "held_segment": segment}):
            raise ValueError("Holding station exceeds the task group's sea time or fuel.")
        return row
    if (not isinstance(group_id, str) or not group_id or row.get("side") not in ("axis", "allied")
            or not isinstance(after, dict) or not changes or any(change["after"] is None for change in changes)
            or after.get("members") != [change["unit_id"] for change in changes] or type(after.get("fuel")) is not int
            or after["fuel"] < 0 or type(after.get("port")) is not bool):
        raise ValueError("Invalid task-group state or manifest.")
    site = field_site(after.get("site"), canonical_key, hexes)
    if before is None:
        ratings = row.get("ratings")
        if not isinstance(ratings, list) or len(ratings) != len(changes):
            raise ValueError("The formation needs each ship's reviewed tactical rating.")
        kind, allowance = surface_group_type([(rating["code"], to_fraction(rating["speed"])) for rating in ratings])
        if ((after.get("kind"), after.get("allowance")) != (kind, allowance) or not after["port"]
                or any(field in after for field in cruise_fields)
                or row.get("cost") != 0 or row.get("zones") != [] or after.get("spent") != 0 or after.get("at_sea_since") is not None):
            raise ValueError("Invalid task-group formation or cruising class.")
    else:
        if not isinstance(before, dict) or any(before.get(field) != after.get(field) for field in ("members", "kind", "allowance", "name", "cargo")):
            raise ValueError("A sailing leg preserves the task-group manifest and cruising class.")
        prior_site = field_site(before.get("site"), canonical_key, hexes)
        cost = naval_zone_cost(row.get("zones"), not before["port"], before["zone"])
        spent = cost + (before["spent"] if before["segment"] == segment else 0)
        if full_supply:
            require_full_departure_ammunition(change["before"] for change in changes)
        cruising = prepare_cruising_leg(before, segment, full_supply=full_supply, extended_codes=extended_codes)
        idle_fuel = 0 if before["port"] else max(0, segment - before["segment"] - 1) * group_station_cost(before)
        search_fuel = 0
        if search is not None:
            if (not isinstance(search, dict) or not isinstance(search.get("codes"), list)
                    or len(search["codes"]) != len(changes)
                    or search != search_sailing(before["kind"], search["codes"], row["zones"], not before["port"])):
                raise ValueError("Search Mode must match the destroyer manifest, entered zones, and fuel cost.")
            search_fuel = search["fuel"]
        fuel_spent = cost + idle_fuel + search_fuel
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
                or any(after.get(field) != expected_cruise.get(field) for field in cruise_fields)
                or row.get("idle_fuel", 0) != idle_fuel or fuel_spent > cruising["fuel"] or after.get("fuel") != expected_cruise["fuel"]
                or after.get("spent") != spent
                or emergency is None and spent > cruising_allowance(cruising) * min(
                    emergency_capability(change["before"]) for change in changes)
                or after.get("segment") != segment
                or after.get("at_sea_since") != (None if after["port"] else cruising["at_sea_since"])
                or after.get("zone") != ("" if after["port"] else row["zones"][-1])
                or not after["port"] and (cost < 1 or not sea_time_available(cruising, segment))):
            raise ValueError("The task-group leg disagrees with movement, fuel, or sea time.")
    for change in changes:
        old, new = change["before"], change["after"]
        origin = site if before is None else prior_site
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
    return {**row, "after_group": {**after, "site": list(site)}, "counter_changes": changes}


def validate_sea_route(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
        raise ValueError("Record the printed sea-route evidence.")
    if row.get("operation") == "anchor":
        if not isinstance(row.get("zone"), str) or not row["zone"].strip():
            raise ValueError("Enter the printed sea-zone identifier.")
    elif row.get("operation") == "edge":
        zones = row.get("zones")
        if (not isinstance(zones, list) or len(zones) != 2 or any(not isinstance(zone, str) or not zone.strip() for zone in zones)
                or zones[0] == zones[1] or type(row.get("open")) is not bool):
            raise ValueError("Review a connection between two distinct printed sea zones.")
    else:
        raise ValueError("Unknown sea-route review operation.")
    return {**row, "site": list(field_site(row.get("site"), canonical_key, hexes))}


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
            success = naval_success(roll["value"], attempt["modifier"] + to_fraction(attempt.get("speed_drm"))
                                    + weather_bonus + (efficiency or 0) + night_drm)
        if attempt.get("result") != success:
            raise ValueError("Withdrawal must match the Naval Success Table.")
    initial = transit_round_status(number, withdrawals, [], before)
    entitled = {0, 1} if initial == "engaged" else {1 - withdrawals[0]["group"]} if (
        number > 1 and len(withdrawals) == 1 and withdrawals[0]["result"] == "F*") else set()
    ordnance, armed = row.get("ordnance"), row.get("armed")
    firing = entitled
    expending = set()
    if ordnance is not None:
        if (not isinstance(ordnance, list) or len(ordnance) != 2 or not isinstance(armed, list) or len(armed) != 2):
            raise ValueError("Record both groups' available surface ammunition.")
        for group, manifest, active in zip(before, ordnance, armed):
            if (not isinstance(manifest, dict) or set(manifest) != set(group["members"])
                    or not isinstance(active, list) or any(not isinstance(uid, str) or uid not in manifest for uid in active)
                    or len(set(active)) != len(active)):
                raise ValueError("Ammunition records must match surviving task-group members.")
            for ship in manifest.values():
                if (not isinstance(ship, dict) or ship.get("code") not in SURFACE_SHIPS
                        or type(ship.get("protection")) is not int or not 1 <= ship["protection"] <= len(HIT_POINTS)
                        or type(ship.get("ammo")) is not int or not 0 <= ship["ammo"] <= MAGAZINE_CHARGES
                        or to_fraction(ship.get("speed")) < 0):
                    raise ValueError("Invalid reviewed surface ammunition or ship ratings.")
        if len(withdrawals) == 1:
            speeds = [min(to_fraction(ship["speed"]) for ship in manifest.values()) / (4 if group["fuel"] == 0 else 1)
                      for group, manifest in zip(before, ordnance)]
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
    fired = set()
    if calculated:
        fire_plan = row["calculated_fire"]
        salvos = planned_surface_salvos(fire_plan, ordnance, armed, shot_range,
                                       full_secondary=bool(gunnery_rules and gunnery_rules["full_secondary"]))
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
                                            full_secondary=gunnery_rules["full_secondary"])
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
        if target not in before[target_group]["members"] or type(shot.get("modifier")) is not int or type(shot.get("critical_drm")) is not int:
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
        modifier = shot["modifier"] + (4 if before[target_group]["fuel"] == 0 else 0)
        modifier += night_by_side[shot["group"]]["gunnery"]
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
                if (type(ship.get("hull_hits")) is not int or not 0 <= ship["hull_hits"] < HIT_POINTS[ship["protection"] - 1]
                        or type(ship.get("torpedo_spent")) is not int or ship["torpedo_spent"] < 0
                        or rating is not None and (type(rating) is not int or rating < 0)
                        or not isinstance(ship.get("nation"), str)):
                    raise ValueError("Invalid reviewed hull or torpedo ratings.")
        gun_hits = {uid: hits for uid, (hits, _) in damage.items()}
        for index, (order, actual) in enumerate(zip(orders, torpedoes)):
            allocation = torpedo_allocation(order, index, bands, ordnance, gun_hits, tuple(date)) if (
                order is not None and initial == "engaged" and not contingent_day_torpedoes(night, number)) else None
            if allocation is None:
                if actual is not None:
                    raise ValueError("Only eligible surviving ships may fire torpedoes.")
                continue
            attack, target, defect = allocation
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
                damage[attack["target"]] = gun_hits.get(attack["target"], 0) + result["hits"], target["protection"]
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
    if after != expected or row.get("status") != transit_round_status(number, withdrawals, shots, after):
        raise ValueError("Transit results must match the recorded fire, withdrawal, and fuel costs.")
    if detailed:
        checks = row.get("range_checks")
        if not isinstance(checks, list) or any(not isinstance(check, dict) for check in checks):
            raise ValueError("Record any contested range changes.")
        dice = iter(check.get("roll") for check in checks)
        next_bands, expected_checks = change_range(
            bands, row.get("range_orders") if row["status"] == "engaged" else [None, None], after, ordnance,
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


def validate_naval_port_service(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    operation, facility, port_type = (row.get(key) for key in ("operation", "facility", "port_type"))
    code, protection = row.get("ship_code"), row.get("protection")
    if (operation not in (*SERVICE_KINDS, "complete") or facility not in SERVICE_FACILITIES or port_type not in PORT_BASING_CAPACITY
            or code not in SURFACE_SHIPS or type(protection) is not int or not 1 <= protection <= len(HIT_POINTS)
            or row.get("side") not in ("axis", "allied") or type(row.get("supplied")) is not bool or type(row.get("arrived_now")) is not bool
            or len(changes) != 1 or changes[0]["after"] is None):
        raise ValueError("Invalid ship or facility in naval port work.")
    before, after = changes[0]["before"], changes[0]["after"]
    if field_site(before.get("hex_key"), canonical_key, hexes) != site:
        raise ValueError("Naval work must take place in the ship's recorded port.")
    work = before.get("naval_port_work")
    kind = work["kind"] if operation == "complete" and work else operation
    if kind == "emergency_dockyard":
        if window[2] != DOCKYARD_INITIAL:
            raise ValueError("Use the owning Initial Phase for emergency dockyard repair.")
    else:
        naval_segment(window)
    if operation == "emergency_dockyard":
        if (row.get("major_owner") not in MAJOR_DOCKYARD_OWNERS or type(row.get("fp_spent")) is not int
                or row["fp_spent"] != 1 or before.get("naval_emergency_repair")):
            raise ValueError("Emergency dockyard repairs require a major-power dockyard and 1 FP.")
    elif "major_owner" in row or "fp_spent" in row:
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
        if (work or type(hits) is not int or not 0 <= hits < HIT_POINTS[protection - 1]
                or kind == "dockyard" and not dockyard_repair_hits(before) or kind == "emergency_dockyard" and not hits
                or kind == "fuel_damage" and not before.get("naval_fuel_repair_turns")
                or kind in GAME_TURN_SERVICE and row["arrived_now"] or kind == "rearm" and not (
                    before.get("naval_ammo_spent") or before.get("naval_torpedo_spent"))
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
                              fuel_damage=before.get("naval_fuel_repair_turns", 0))
        new_work = {"kind": kind, "start": window, "ready": ready}
        if support:
            new_work["support"] = support
        if after != {**before, "naval_port_work": new_work}:
            raise ValueError("Naval work duration must match the source rule.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_naval_refuel(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    segment = naval_segment(window)
    site = field_site(row.get("site"), canonical_key, hexes)
    before, after = row.get("before_group"), row.get("after_group")
    if (changes or row.get("side") not in ("axis", "allied") or not isinstance(row.get("group_id"), str)
            or not isinstance(before, dict) or not isinstance(after, dict) or not before.get("port")
            or field_site(before.get("site"), canonical_key, hexes) != site or row.get("supplied") is not True
            or not isinstance(row.get("codes"), list) or len(row["codes"]) != len(before.get("members", ()))
            or row.get("fuel_budget") not in (None, "game_turn")):
        raise ValueError("Refueling requires a recorded task group at a supplied friendly port.")
    limit = port_fuel_limit(row.get("port_type"), row["codes"], row.get("facility"))
    work = before.get("refueling")
    if row.get("operation") == "start":
        order = after.get("refueling")
        if (work or not isinstance(order, dict) or after != {**before, "refueling": order}
                or type(order.get("full_fuel")) is not int or order["full_fuel"] <= before["fuel"]
                or order.get("segment") != segment + (before["segment"] == segment)
                or order.get("facility") != row["facility"]
                or not 0 < to_fraction(order.get("points")) <= limit):
            raise ValueError("Refueling must reserve Fuel Points for a full segment in port.")
    elif row.get("operation") == "complete":
        if (not work or segment < work["segment"] + refuel_duration(before) or row["facility"] != work["facility"]):
            raise ValueError("Complete refueling after the recorded full segment at the same facility.")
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
            saved, left = evacuation_equipment(row.get("basis"), row.get("ground_sp"), row.get("landing_craft"))
            if (len(changes) != 1 or changes[0]["after"] is not None or changes[0]["before"].get("naval_cargo")
                    or field_site(changes[0]["before"].get("hex_key"), canonical_key, hexes) != site
                    or any(not isinstance(row.get(field), str) or not row[field].strip() for field in ("nation", "service"))
                    or row.get("left") != {key: str(value) for key, value in left.items()}
                    or cargo != evacuation_freight(saved, row["nation"], row["service"], row["reference"])):
                raise ValueError("Embarkation removes the ground unit and separates recovered from abandoned equipment.")
        elif (changes or field_site(before.get("site"), canonical_key, hexes) != site
              or not cargo or cargo.get("evacuation") != row["reference"]
              or row.get("port_type") not in PORT_BASING_CAPACITY
              or cargo["heavy"] and row["port_type"] == "Small Port"
              or not isinstance(row.get("theatre"), str) or not row["theatre"].strip()):
            raise ValueError("Discharge evacuation SRPs in a suitable friendly port to a named theatre pool.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_naval_cargo(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    before, after, cargo = (row.get(field) for field in ("before_group", "after_group", "cargo"))
    group, reference, operation, capacity = (row.get(field) for field in ("group_id", "cargo_id", "operation", "capacity"))
    if (row.get("side") not in SIDES or not isinstance(group, str) or not isinstance(reference, str)
            or not isinstance(before, dict) or tuple(before.get("site", ())) != site
            or not isinstance(cargo, dict) or cargo.get("kind") not in ("stock", "unit", "srp") or type(cargo.get("heavy")) is not bool
            or type(capacity) is not int or capacity < 1 or operation not in ("load", "unload")):
        raise ValueError("Record the convoy, cargo and verified port evidence.")
    expected, port_load, smp = convoy_booking(before, window, row.get("port_type"), operation, reference, cargo, capacity)
    if expected != after or to_fraction(row.get("port_load")) != port_load or row.get("smp") != smp:
        raise ValueError("Convoy cargo reservation must match the ship and port capacities.")
    if cargo["kind"] == "srp":
        validate_srp_cargo(cargo)
        if (changes or cargo.get("evacuation") or operation != "unload"
                or not isinstance(row.get("theatre"), str) or not row["theatre"].strip()):
            raise ValueError("Disembark surviving SRPs to a named theatre replacement pool.")
    elif cargo["kind"] == "stock":
        if changes or not isinstance(cargo.get("nation"), str) or not cargo["nation"]:
            raise ValueError("Record the nation owning the shipment.")
    else:
        if len(changes) != 1 or changes[0]["unit_id"] != cargo.get("unit_id") or changes[0]["after"] is None:
            raise ValueError("Cargo must preserve the ground counter's identity.")
        old, new = changes[0]["before"], changes[0]["after"]
        sailing = operation == "load"
        afloat, ashore = (new, old) if sailing else (old, new)
        movement = new.get("ground_movement")
        required_phase = "movement_ground_and_air" if window[2] == "movement_naval_segments" else "pursuit_movement"
        if (afloat.get("hex_key") is not None or afloat.get("naval_cargo") != group or ashore.get("naval_cargo") is not None
                or tuple(ashore["hex_key"]) != site or not isinstance(movement, dict) or movement.get("window") != [*window[:2], required_phase]
                or any(old.get(field) != new.get(field) for field in old.keys() | new.keys()
                       if field not in ("hex_key", "naval_cargo", "ground_movement", "stack_order"))):
            raise ValueError("The unit must move between this port and its convoy and record handling MPs.")
        prior = old.get("ground_movement", {})
        spent = to_fraction(prior["spent"]) if prior.get("window") == movement["window"] else 0
        price = MOVEMENT_MODE_MULTIPLIERS.get(movement.get("mode")) if required_phase == "movement_ground_and_air" else 1
        if price is None or to_fraction(movement.get("spent")) != spent + price:
            raise ValueError("Port handling must charge one tactical movement point.")
    return {**row, "site": list(site), "counter_changes": changes}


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
                                   evasion.get("modifier"), roll["value"])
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
    if source["fuel"] <= 0 or row["rounds"] > source["fuel"] or not armed and to_fraction(row["gunnery"]) > 0:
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
    after = [{**source, "fuel": source["fuel"] - row["rounds"]},
             {**target, "cargo": cargo, "members": [uid for uid in target["members"] if remaining.get(uid, 1)]}]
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
        result = surface_spotting(shot.get("kind"), roll["value"], shot["modifier"] + search + chart_bonus, reciprocal=shot is not row,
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
    if any(row.get(key) != value for key, value in result.items()):
        raise ValueError("Naval intelligence allowances must match the recorded roll and chart row.")
    return row


def validate_nim_contact(row, canonical_key=tuple, hexes=None):
    window = intelligence_window(row)
    operation, category = row.get("operation"), row.get("category")
    if (operation not in ("group", "port", "departing") or not isinstance(category, str) or category not in NIM_KINDS
            or not isinstance(row.get("search_id"), str) or not row["search_id"].strip()):
        raise ValueError("Choose a recorded search and an allotted type of naval contact.")
    if operation == "departing":
        naval_segment(window)
        if not isinstance(row.get("watch_id"), str) or not row["watch_id"].strip():
            raise ValueError("Record the port watch assigned to the departure.")
    elif window[2] != NIM_PHASE:
        raise ValueError("Allocate naval intelligence during Initial Administration.")
    group = row.get("group_id")
    if (operation == "port" and group is not None
            or operation != "port" and (not isinstance(group, str) or not group.strip())):
        raise ValueError("Choose the eligible task group or the port to watch.")
    if operation != "group":
        return {**row, "site": list(field_site(row.get("site"), canonical_key, hexes))}
    return row


def validate_cas(row, canonical_key=tuple, hexes=None, *, bombing=False, infrastructure=False, strategic=False):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    side, phasing, loads = row.get("side"), row.get("phasing"), row.get("loads")
    terrain = to_fraction(row.get("terrain_multiplier", 1))
    phases = (("movement_ground_and_air",) if strategic else INFRASTRUCTURE_PHASES.get(row.get("target_kind"), ()) if infrastructure else
              (AIRBASE_ATTACK_PHASE,) if bombing else (CAS_PHASE,))
    if (window[2] not in phases or side not in SIDES
            or not bombing and (phasing not in SIDES or terrain < 0 or side != phasing and terrain != 1
                                or not isinstance(row.get("attack_id"), str) or not row["attack_id"])
            or not isinstance(loads, list) or not loads or len(loads) > len(changes)):
        raise ValueError("CAS must belong to one side of a declared attack during the CAS substep.")
    air, aa, replies, returned, fighter_ids, atac_returns = {}, {}, {}, set(), set(), set()
    cas_ids = {change["unit_id"] for change in changes[:len(loads)]}
    defense = row.get("defense")
    if strategic and not isinstance(defense, dict):
        raise ValueError("Record the strategic flight's interception and Heavy AA results.")
    if defense is not None:
        if (not isinstance(defense, dict) or not isinstance(defense.get("shots"), list)
                or not isinstance(defense.get("secondary_returns"), list)):
            raise ValueError("Record the CAS defense rolls and any secondary returns.")
        paired = {}
        for shot in defense["shots"]:
            kind, target, source = (shot.get(key) for key in ("kind", "target", "source"))
            roll = validate_roll(shot.get("roll"))
            if kind == "interception" and target in cas_ids and target not in air and source not in cas_ids | fighter_ids and source:
                paired[target] = source
                fighter_ids.add(source)
                result_map = air
            elif kind == "return_fire" and paired.get(source) == target and target not in replies:
                result_map = replies
            elif kind == "aa" and source is None and target in cas_ids and target not in aa:
                result_map = aa
            else:
                raise ValueError("Invalid CAS defense engagement order or aircraft pairing.")
            chart = antiaircraft_result if kind == "aa" else air_to_air_result
            result = chart(shot.get("strength"), roll["value"], shot.get("modifier"))["result"]
            if roll["roll_type"] != "1D10" or shot.get("result") != result:
                raise ValueError("CAS defense result must match the recorded chart roll.")
            result_map[target] = result
        types = defense.get("aircraft_types", {})
        causes = set()
        for allocation in defense.get("interception_returns", ()):
            target, cause = allocation.get("target"), allocation.get("cause")
            results = air if cause in cas_ids else replies
            if (results.get(cause) != "2R" or cause in causes or target in atac_returns
                    or target not in (cas_ids if cause in cas_ids else fighter_ids)
                    or not types.get(cause) or types.get(cause) != types.get(target)
                    or results.get(target, "-") in ("R", "R*", "2", "2R") or not allocation.get("rolls")
                    or any(validate_roll(die)["roll_type"] != "percentile" for die in allocation["rolls"])):
                raise ValueError("An additional interception return needs a 2R result and an eligible matching aircraft.")
            causes.add(cause)
            atac_returns.add(target)
        for allocation in defense["secondary_returns"]:
            target = allocation.get("target")
            if target not in cas_ids - returned - atac_returns or air.get(target, "-") != "-" or aa.get(target, "-") != "-":
                raise ValueError("AA can return only a surviving, previously unaffected aircraft.")
            if not allocation.get("rolls") or any(validate_roll(die)["roll_type"] != "percentile" for die in allocation["rolls"]):
                raise ValueError("Record the percentile dice for secondary CAS returns.")
            returned.add(target)
        if len(returned) > sum(result == "1R" and air.get(uid) not in ("R", "R*") and uid not in atac_returns
                               for uid, result in aa.items()):
            raise ValueError("Secondary CAS returns require matching 1R results.")
    if len(changes) != len(loads) + len(fighter_ids) or {c["unit_id"] for c in changes[len(loads):]} != fighter_ids:
        raise ValueError("Record the aircraft snapshots for each CAS interceptor.")
    for change, load in zip(changes, loads):
        before = change["before"]
        if (not isinstance(load, dict) or load.get("unit_id") != change["unit_id"] or not before.get("air_base")
                or before.get("mission") or (before.get("last_air_mission") or {}).get("player_turn") == window[:2]
                or any(type(load.get(key)) is not bool for key in ("code_t", "extended"))
                or type(load.get("distance")) is not int):
            raise ValueError("CAS snapshots must match ready aircraft and expend each mission.")
        maximum = cas_ceiling(to_fraction(load.get("printed")), load["distance"],
                              to_fraction(load.get("range")), load["extended"], load["code_t"])
        if to_fraction(load.get("ceiling")) != maximum or not 0 <= to_fraction(load.get("delivered")) <= maximum:
            raise ValueError("CAS bombing factors must match the recorded range ceiling.")
        if defense is not None:
            uid = change["unit_id"]
            launch, surviving = to_fraction(load.get("sent")), to_fraction(load.get("after_interception"))
            air_result = "R" if uid in atac_returns else air.get(uid, "-")
            aa_result = aa.get(uid, "-")
            if strategic:
                if load.get("bomber_group") not in ("western_hb", "other_bombers") or load["code_t"]:
                    raise ValueError("Record the printed strategic accuracy group for each aircraft.")
                delivery_matches = (to_fraction(load["delivered"]), to_fraction(load.get("dispersed"))) == strategic_after_defense(
                    surviving, air_result, aa_result, extra_return=uid in returned)
            else:
                delivery_matches = to_fraction(load["delivered"]) == cas_after_defense(surviving, air_result, aa_result, extra_return=uid in returned)
            if (not 0 <= surviving <= launch <= maximum or air.get(uid, "-") in ("-", "R", "R*") and surviving != launch
                    or not delivery_matches):
                raise ValueError("CAS delivery must reflect interception and AA dispersal.")
    for change in changes:
        uid, before, after = change["unit_id"], change["before"], change["after"]
        air_result = air.get(uid, "-")
        outcomes = (air_result, aa.get(uid, "-") if air_result not in ("R", "R*") and uid not in atac_returns else "-", replies.get(uid, "-"))
        loss = sum(int(result[0]) for result in outcomes if result[0].isdigit())
        strike = "strategic_bombing" if strategic else "infrastructure_bombing" if infrastructure else "airbase_attack" if bombing else "cas"
        mission = {"kind": strike if uid in cas_ids else "interception",
                   "player_turn": window[:2]}
        fields = {"active_face", "face_assignment", "image_path"} if loss else set()
        expected = {**before, "last_air_mission": mission}
        if (not before.get("air_base") or before.get("mission") or (before.get("last_air_mission") or {}).get("player_turn") == window[:2]
                or after is None and not loss or after is not None and (loss >= 2 or loss and after.get("active_face") == before.get("active_face")
                    or any(after.get(key) != expected.get(key) for key in after.keys() | expected.keys() if key not in fields))):
            raise ValueError("CAS aircraft losses and mission use must match the recorded defenses.")
    if not bombing:
        roll = validate_roll(row["roll"]) if row.get("roll") else None
        if ((roll and roll["roll_type"] != "1D10") or row.get("factors") != cas_factors(loads, roll["value"] if roll else None)):
            raise ValueError("CAS factors must match the pooled strength and fractional die.")
    return {**row, "site": list(site), "counter_changes": changes}


def validate_infrastructure_strike(row, canonical_key=tuple, hexes=None):
    checked = validate_cas(row, canonical_key, hexes, bombing=True, infrastructure=True)
    kind = row["target_kind"]
    if any(type(load.get("dive")) is not bool or load["code_t"] for load in row["loads"]):
        raise ValueError("Only operational bombing factors contribute to an infrastructure strike.")
    points = strike_factors(row["loads"])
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
    return checked


def validate_yard_repair(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key, hexes)
    if (window[2] != "movement_ground_and_air" or row.get("side") not in SIDES
            or row.get("repair_yard") is not True or len(changes) != 1):
        raise ValueError("Record one hit repaired in a friendly yard during Ground Movement.")
    before, after = changes[0]["before"], changes[0]["after"]
    allowance = to_fraction(row.get("allowance"))
    cost = yard_repair_cost(row.get("engineer"), row.get("rail_only"), allowance)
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
    rate = port_repair_rate(row.get("engineer"), row.get("size"), row.get("weather"))
    mp = row.get("mp")
    if (window[2] != AIRBORNE_WINDOW or row.get("side") not in SIDES or len(changes) != 1
            or type(mp) is not int or not 1 <= mp <= rate or row.get("rate") != rate):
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
            or any(not isinstance(row.get(key), str) or not row[key] for key in ("attack_id", "unit_id"))
            or roll["roll_type"] != "1D10"
            or row.get("combat_drm") != surprise_combat_drm(roll["value"], row.get("modifier"))):
        raise ValueError("Record one valid tactical surprise roll for the airborne attack.")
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
        if window[2] not in AIRBORNE_PLANNING or changes or not isinstance(row.get("unit_id"), str) or not row["unit_id"]:
            raise ValueError("Record a planned unit and target in the preceding Initial Phase.")
        return {**row, "site": list(site), "counter_changes": changes}
    if window[2] != AIRBORNE_WINDOW or len(changes) < 2 or type(row.get("planned")) is not bool:
        raise ValueError("Parachute assaults need ground cargo and ready aircraft in Ground Movement.")
    ratings = row.get("ratings")
    if not isinstance(ratings, list) or len(ratings) != len(changes) - 1:
        raise ValueError("Record lift ratings for every transport.")
    capacity = parachute_capacity(row.get("distance"), ratings)
    die = validate_roll(row.get("roll"))
    occupied = row.get("occupied", False)
    result = disruption_result(die["value"], row.get("modifier"), occupied=occupied)
    if (die["roll_type"] != "1D10" or row.get("result") != result
            or not 0 < to_fraction(row.get("load")) <= capacity == to_fraction(row.get("capacity"))):
        raise ValueError("Cargo capacity and disruption must match the recorded flight.")
    cargo, after = changes[0]["before"], changes[0]["after"]
    if cargo.get("hex_key") is None or tuple(cargo["hex_key"]) == site:
        raise ValueError("The airdrop needs a separate departure hex.")
    landing = {"player_turn": window[:2], "result": result, "planned": row["planned"]}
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
    for change, rating in zip(changes[1:], ratings):
        old = change["before"]
        if (rating.get("unit_id") != change["unit_id"] or not old.get("air_base") or old["hex_key"] != cargo["hex_key"]
                or old.get("mission") or (old.get("last_air_mission") or {}).get("player_turn") == window[:2]
                or change["after"] != {**old, "last_air_mission": mission}):
            raise ValueError("Each surviving ready transport returns to its departure base after the flight.")
    owners = row.get("ownership_changes", [])
    if owners:
        owners = validate_ownership_changes(owners, canonical_key, hexes)
        if (not row["planned"] or occupied or result != "normal" or len(owners) != 1
                or tuple(owners[0]["key"]) != site or owners[0]["after"] != row["side"]):
            raise ValueError("Only a successful hostile landing may claim its target.")
    return {**row, "site": list(site), "counter_changes": changes, "ownership_changes": owners}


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


def validate_naval_gunfire(row, canonical_key=tuple, hexes=None):
    window, changes = validate_facility_review(row, canonical_key, hexes)
    site = field_site(row.get("site"), canonical_key)
    before, after = row.get("before_group"), row.get("after_group")
    if (row.get("side") not in SIDES or not isinstance(row.get("group_id"), str)
            or not isinstance(before, dict) or after != support_position(before, window) or not changes
            or to_fraction(row.get("strength")) != support_strength(row.get("gunnery"), row.get("spotted_gunnery"))):
        raise ValueError("Gunfire strength and costs must match the task group's recorded firing position.")
    for item in changes:
        unit = item["before"]
        if (item["unit_id"] not in before["members"] or unit.get("naval_task_group") != row["group_id"]
                or unit.get("naval_ammo_spent") or unit.get("naval_ngs_spent")
                or tuple(unit["hex_key"]) != tuple(before["site"])
                or item["after"] != {**unit, "naval_ammo_spent": 1, "naval_ngs_spent": True}):
            raise ValueError("Gunfire requires fully munitioned ships in the supporting task group.")
    return {**row, "site": list(site), "counter_changes": changes}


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
    chart_drm = coastal_gunnery_drms(fire_context, before.get("fuel")) if fire_context is not None else None
    supply = "Full"
    if "supply" in row:
        evidence = row["supply"]
        if (not isinstance(evidence, dict) or evidence.get("status") not in COASTAL_SUPPLY_STATES[:2]
                or type(evidence.get("isolated")) is not bool):
            raise ValueError("Record the coastal battery's available ammunition and reviewed isolation.")
        supply = evidence["status"]
    expected_shots, surviving = coastal_fire_result(row.get("level"), row.get("long_range"), row.get("weather"),
                                                    row.get("drm"), row.get("critical_drm"), fleet, counters, roll,
                                                    transit=transit, chart_drm=chart_drm, supply=supply)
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
        validate_coastal_torpedo_orders(torpedoes.get("indicator"), orders, fleet, supply=supply)
        pools = {purpose: iter([die for shot in torpedo_shots for die in shot[key]])
                 for purpose, key in pools_by_purpose.items()}
        expected_torpedoes, surviving = coastal_torpedo_result(
            orders, fleet, surviving, lambda purpose: naval_combat_die(next(pools[purpose], None)))
        if torpedo_shots != expected_torpedoes or any(next(pool, None) is not None for pool in pools.values()):
            raise ValueError("Coastal torpedo damage must match the recorded rolls.")
    after = {**before, "members": [uid for uid in before["members"] if surviving[uid] is not None]}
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


def validate_airbase_strike(row, canonical_key=tuple, hexes=None):
    _, final = validate_facility_review(row, canonical_key, hexes)
    air = validate_cas({**row, "counter_changes": row.get("air_changes")}, canonical_key, hexes, bombing=True)
    base, after = row.get("before_base"), row.get("after_base")
    if (not isinstance(base, dict) or base.get("side") not in SIDES or base["side"] == row["side"]
            or not valid_setup_location(base.get("base")) or field_site(base["base"].get("hex_key"), canonical_key, hexes) != tuple(air["site"])
            or any(type(load.get("dive")) is not bool or load["code_t"] for load in air["loads"])):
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
    scored = strike_hits(air["loads"], roll["value"] if roll else None)
    hits = min(scored, base["capacity"] + 1 - base["hits"])
    if (roll and roll["roll_type"] != "percentile" or row.get("hits") != hits
            or to_fraction(row.get("points")) != strike_factors(air["loads"])
            or after != {**base, "hits": base["hits"] + hits}):
        raise ValueError("Airbase damage must match the delivered bombing factors.")
    candidates, losses = row.get("ground_candidates"), row.get("ground_changes")
    if (not isinstance(candidates, list) or len(candidates) != len(set(candidates))
            or any(not isinstance(uid, str) for uid in candidates) or not isinstance(losses, list) or len(losses) > hits):
        raise ValueError("Record the based aircraft and their random loss allocations.")
    combined = {change["unit_id"]: change for change in air["counter_changes"]}
    pool, normalized = list(candidates), []
    for casualty in losses:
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
        if (tuple(before["hex_key"]) != tuple(air["site"]) or not before.get("air_base")
                or uid in combined and combined[uid]["after"] != before
                or new and (before["active_face"] == new["active_face"] or any(
                    before.get(k) != new.get(k) for k in before.keys() | new.keys() if k not in ("active_face", "face_assignment", "image_path")))):
            raise ValueError("Apply a based aircraft step loss to its recorded instance.")
        combined[uid] = {"unit_id": uid, "before": combined.get(uid, change)["before"], "after": new}
        if new is None:
            pool.remove(uid)
        normalized.append(change)
    if (len(losses) != hits and pool) or list(combined.values()) != final:
        raise ValueError("The airbase and aircraft changes must commit together.")
    return {**row, "site": air["site"], "air_changes": air["counter_changes"], "ground_changes": normalized,
            "counter_changes": final}


def validate_naval_group_change(row, canonical_key, hexes, *, group_only=False):
    window, changes = validate_facility_review(row, canonical_key, hexes)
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
    _, changes, before, after = validate_naval_group_change(row, canonical_key, hexes)
    primary, ratings = row.get("primary"), row.get("ratings")
    old_ids = {uid: key for key, group in before.items() for uid in group["members"]}
    new_ids = {uid: key for key, group in after.items() for uid in group["members"]}
    if (primary not in before or primary not in after or not isinstance(ratings, dict) or set(ratings) != set(old_ids)
            or any(not isinstance(info, dict) or not isinstance(info.get("code"), str) for info in ratings.values())):
        raise ValueError("Reorganization requires complete reviewed ship ratings and a surviving primary group.")
    ordered = {primary: before[primary], **{uid: group for uid, group in before.items() if uid != primary}}
    if after != reorganized_groups(ordered, after, ratings):
        raise ValueError("Reorganization must preserve reviewed fuel, segment spending, and time at sea.")
    moved = {uid for uid in old_ids if old_ids[uid] != new_ids[uid]}
    if moved != {change["unit_id"] for change in changes}:
        raise ValueError("Reorganization must reassign every transferred ship.")
    for change in changes:
        uid, old, new = change["unit_id"], change["before"], change["after"]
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
    if (source not in before or before.keys() != after.keys() or not changes or navy not in ("japan", "allied")
            or supply_kind not in ("AO", "ASR")):
        raise ValueError("Record the replenishing oiler and participating group states.")
    change = changes[0]
    unit, updated = change["before"], change["after"]
    if (updated is None or unit.get("naval_task_group") != source or change["unit_id"] not in before[source]["members"]
            or tuple(unit["hex_key"]) != tuple(before[source]["site"])):
        raise ValueError("The fuel stock must belong to the source task group's oiler.")
    if row.get("operation") == "load":
        if (len(before) != 1 or len(changes) != 1 or "torpedoes" in row or not before[source]["port"]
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
        receiver, cost, idle = replenish_receiver(before[target], window, navy, stock["named"], row.get("target_fuel"))
        if (row.get("smp"), row.get("idle")) != (cost, idle):
            raise ValueError("The transfer must use the applicable maneuver and fuel costs.")
        expected_stock = {**stock, "fuel": str(to_fraction(stock["fuel"]) - amount)}
        expected_groups = {**before, target: receiver}
        torpedoes = row.get("torpedoes", [])
        if (not isinstance(torpedoes, list) or torpedoes != [item["unit_id"] for item in changes[1:]]
                or ("torpedoes" in row and (supply_kind != "ASR" or not torpedoes))):
            raise ValueError("Only ASR fuel transfers can include torpedo replenishment.")
        for change in changes[1:]:
            ship = change["before"]
            if (change["unit_id"] not in before[target]["members"] or ship.get("naval_task_group") != target
                    or tuple(ship["hex_key"]) != tuple(before[target]["site"])
                    or change["after"] != replenish_torpedoes(ship)):
                raise ValueError("Torpedo replenishment must preserve the receiving ship's other state.")
    else:
        raise ValueError("Unknown oiler operation.")
    if updated != {**unit, "naval_oiler": expected_stock} or after != expected_groups:
        raise ValueError("Recorded group fuel and oiler stock must match the transfer.")
    return {**row, "counter_changes": changes}


def validate_air_replacement(kind, row, canonical_key=tuple, hexes=None):
    if (not isinstance(row, dict) or row.get("side") not in ("axis", "allied")
            or any(not isinstance(row.get(key), str) or not row[key].strip()
                   for key in ("nation", "service", "theatre", "ruling") + (() if kind == "air_wing_allowance" else ("model",)))):
        raise ValueError("Air replacements require a reviewed nation, service, theatre, model and ruling.")
    if kind in ("air_arp_post", "air_rebuild") and any(
            not isinstance(row.get(key), str) or not row[key].strip() for key in ("source_id", "unit_id")):
        raise ValueError("Claim a recorded aircraft loss.")
    if kind == "air_rebuild":
        window = row.get("window")
        if not isinstance(window, list) or len(window) != 3 or window[2] != "initial_air_and_naval_coop":
            raise ValueError("Aircraft rebuilding belongs in Initial Air Pool Balancing.")
        validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
        changes = row.get("counter_changes")
        if (not isinstance(changes, list) or len(changes) != 1 or not isinstance(change := changes[0], dict)
                or change.get("unit_id") != row.get("unit_id") or not isinstance(change.get("after"), dict)):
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
        before, after = change.get("before"), change["after"]
        if (after.get("unit_id") != row["unit_id"] or field_site(after.get("hex_key"), canonical_key, hexes) != site
                or not valid_setup_location(base := after.get("air_base")) or base["kind"] != "airbase"
                or field_site(base.get("hex_key"), canonical_key, hexes) != site):
            raise ValueError("A rebuilt aircraft must be based at the recorded airfield.")
        if before is not None and (not isinstance(before, dict) or before.get("unit_id") != row["unit_id"]
                                   or before.get("type_id") != after.get("type_id") or before.get("hex_key") != after.get("hex_key")
                                   or before.get("active_face") == after.get("active_face")):
            raise ValueError("A surviving squadron rebuilds at its existing location with the same counter type.")
        if hexes is not None:
            before = restore_units([before], canonical_key, hexes)[row["unit_id"]] if before else None
            after = restore_units([after], canonical_key, hexes)[row["unit_id"]]
        return {**row, "site": list(site), "counter_changes": [{**change, "before": before, "after": after}]}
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
        if row.get("site") is not None:
            row = {**row, "site": list(field_site(row["site"], canonical_key, None))}
        credit = soviet_air_factory_credit(row["player_turn"], date, engines=row.get("engines"),
                                           half_capacity=row.get("half_capacity"), don_shortfall=row.get("don_shortfall", False))
        if credit != to_fraction(row.get("amount")):
            raise ValueError("Aircraft production must use the recorded engine availability and capacity.")
    elif kind == "air_arp_post":
        loss_credit(row.get("steps"), row.get("disposition"))
    elif kind == "air_wing_allowance":
        if type(row.get("limit_steps")) is not int or row["limit_steps"] < 0:
            raise ValueError("Enter the Wing Allowance in whole or half wings.")
    elif to_fraction(row.get("amount")) <= 0 or type(row.get("specialist", False)) is not bool:
        raise ValueError("Record a positive ARP receipt.")
    if kind == "air_arp_schedule":
        validate_collapse_check({"player_turn": row.get("due"), "u3_rolls": 0})
        if row["due"] < row["player_turn"] or not isinstance(row.get("source_ref"), str) or not row["source_ref"].strip():
            raise ValueError("Record a unique Order of Appearance reference and a current or future Player Turn.")
    return row


def air_replacement_history(entries, player_turn=None):
    balances, posted, restored, sources = {}, {}, {}, {}
    specialist, scheduled, paid, allowances, schedule_refs = {}, [], set(), {}, set()
    factory_turns, engine_reviews = set(), {}
    guards_slots = set()
    closed_nations = set()
    romanian_turn = None
    soviet_ledger = SovietCampaignLedger()

    def receive(scope, row):
        if scope[1] in closed_nations:
            return
        ledger = specialist if row.get("specialist") else balances
        ledger[scope] = ledger.get(scope, 0) + to_fraction(row["amount"])

    def mature(turn):
        for scope, row in scheduled:
            key = (*scope, row["source_ref"].casefold())
            if key not in paid and row["due"] <= turn:
                if not replacement_blackout(scope[1], row["due"][0], romanian_turn):
                    receive(scope, row)
                paid.add(key)

    for entry in entries:
        kind, row = entry["kind"], entry.get("payload", {})
        if kind == ROMANIAN_DEFECTION and row.get("result") == "defected":
            mature(row["window"][:2])
            romanian_turn = row["window"][0]
            for ledger in (balances, specialist, allowances):
                for scope in [scope for scope in ledger if scope[1] in ROMANIAN_NAMES]:
                    del ledger[scope]
            scheduled = [(scope, receipt) for scope, receipt in scheduled if scope[1] not in ROMANIAN_NAMES or scope[0] != "axis"]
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
        if kind in ("air_supply", "airbase_operation", "close_air_support", "airbase_strike", "infrastructure_strike", STRATEGIC_STRIKE):
            sources[entry["action_id"]] = entry
        if kind not in AIR_REPLACEMENT_EVENTS:
            continue
        service = tuple(row[field] for field in ("side", "nation", "service", "theatre"))
        if romanian_turn is not None and service[1] in ROMANIAN_NAMES:
            turn = (row.get("due") or row.get("player_turn") or row.get("window") or [romanian_turn])[0]
            if service[0] == "axis" or replacement_blackout(service[1], turn, romanian_turn):
                raise ValueError("Romanian replacements are unavailable for the six Game Turns following defection and on the Axis side thereafter.")
        if service[1] in closed_nations:
            raise ValueError("Finnish air replacements cease after the mutual armistice.")
        if kind == "air_wing_allowance":
            allowances[service] = row["limit_steps"]
            continue
        scope = (*service, row["model"])
        if kind == "air_arp_schedule":
            ref = (*scope, row["source_ref"].casefold())
            if ref in schedule_refs:
                raise ValueError("This Order of Appearance receipt has already been scheduled.")
            schedule_refs.add(ref)
            scheduled.append((scope, row))
            continue
        if kind == "air_rebuild":
            mature(row["window"][:2])
        balance = balances.get(scope, 0)
        if kind == SOVIET_AIR_PRODUCTION:
            validate_soviet_production_context(row, soviet_ledger)
            turn = row["player_turn"][0]
            stamp = row["unit_id"], turn
            if stamp in factory_turns:
                raise ValueError("This aircraft factory's production was already posted for the Game Turn.")
            if engine_reviews.setdefault(turn, row["engines"]) != row["engines"]:
                raise ValueError("Soviet aircraft production must use the same engine-factory review throughout the Game Turn.")
            factory_turns.add(stamp)
            receive(scope, row)
            continue
        if kind == "air_arp_receipt":
            receive(scope, row)
            continue
        key = row["source_id"], row["unit_id"]
        source = sources.get(key[0])
        loss = next((change for change in counter_changes(source) if change["unit_id"] == key[1]), None) if source else None
        if (not loss or not (loss["before"] or {}).get("air_base") or loss["after"] is not None
                and loss["before"].get("active_face") == loss["after"].get("active_face")):
            raise ValueError("The ARP record must reference a recorded aircraft casualty.")
        if kind == "air_arp_post":
            if (key in posted or source["payload"]["window"][:2] >= row["player_turn"]
                    or source["kind"] == "airbase_operation" and row["disposition"] != "EFT"):
                raise ValueError("An aircraft loss can post once in a later Initial Phase with the applicable territory rate.")
            posted[key] = row
            balances[scope] = balance + loss_credit(row["steps"], row["disposition"])
        else:
            credit = posted.get(key)
            prior_steps = restored.get(key, 0)
            spent = to_fraction(row.get("specialist_used", 0))
            ordinary = to_fraction(row["cost"]) - spent
            if "specialist_used" in row and (spent, ordinary) != arp_spend(row["steps"], row["rate"], specialist.get(scope, 0)):
                raise ValueError("The rebuild must draw from matching specialist stock before ordinary ARPs.")
            if service in allowances and ("wing_steps_before" not in row
                    or row["wing_steps_before"] + row["steps"] > allowances[service]):
                raise ValueError("The rebuild would exceed the recorded Wing Allowance.")
            if (credit is None or prior_steps + row["steps"] > credit["steps"] or tuple(credit[field] for field in
                    ("side", "nation", "service", "theatre", "model")) != scope or balance < ordinary
                    or credit["player_turn"] > row["window"][:2]
                    or (loss["after"] is None and prior_steps == 0) != (row["counter_changes"][0]["before"] is None)
                    or row["counter_changes"][0]["after"]["type_id"] != loss["before"]["type_id"]):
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
    if "soviet_acev" in row:
        acev = row["soviet_acev"]
        if (not air_to_air or not isinstance(acev, dict)
                or (row["side"], acev.get("role")) not in (("allied", "firing"), ("axis", "opposing"))
                or any(type(acev.get(key)) is not int for key in ("printed", "effective", "relief", "original_modifier"))
                or not 0 <= acev["relief"] < 6 or FoodEffects(famine=True, relief=acev["relief"]).acev(acev["printed"]) != acev["effective"]):
            raise ValueError("Invalid Soviet famine ACEV adjustment.")
        delta = acev["effective"] - acev["printed"]
        if row.get("modifier") != acev["original_modifier"] + delta * (1 if row["side"] == "allied" else -1):
            raise ValueError("Air combat must use the adjusted Soviet ACEV difference.")
    evaluator, strength_key = (air_to_air_result, "differential") if air_to_air else (antiaircraft_result, "aa")
    result = evaluator(row.get(strength_key), roll["value"], row.get("modifier"))
    if roll["roll_type"] != "1D10" or any(row.get(field) != value for field, value in result.items()):
        raise ValueError("The recorded air combat result does not match the roll and chart column.")
    return {**row, "site": list(field_site(row.get("site"), canonical_key, hexes)), "roll": roll}


def validate_field_event(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or row.get("side") not in ("axis", "allied"):
        raise ValueError("Invalid field fortification record.")
    if not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
        raise ValueError("Record the construction or field fortification evidence.")
    window = row.get("window")
    if not isinstance(window, list) or len(window) != 3:
        raise ValueError("Invalid field fortification phase.")
    validate_collapse_check({"player_turn": window[:2], "u3_rolls": 0})
    site = field_site(row.get("site"), canonical_key, hexes)
    operation = row.get("operation")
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
        uid, amount = change.get("unit_id"), change.get("mp")
        rate = to_fraction(change.get("rate"))
        before, after = change.get("before"), change.get("after")
        if (not isinstance(uid, str) or uid in seen or type(amount) is not int or amount <= 0 or rate <= 0
                or any(not isinstance(unit, dict) or unit.get("unit_id") != uid for unit in (before, after))):
            raise ValueError("Each engineer contributes whole MPs once.")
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


def validate_turn_advance_event(payload, canonical_key=tuple, hexes=None):
    transition = validate_turn_transition(payload)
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
        if (not isinstance(ids, list) or not ids or any(not isinstance(uid, str) for uid in ids)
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
    odds = overrun_odds(*factors, operational="Operational" in modes.values())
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
    return {**payload, "before_turn": before, "after_turn": after, "target": list(target),
            "counter_changes": checked, "ownership_changes": owners, "roll": roll}


def validate_weather_roll_event(payload):
    if not isinstance(payload, dict):
        raise ValueError("Invalid weather roll payload.")
    roll = validate_roll(payload.get("roll"))
    if roll.get("roll_type") != "percentile":
        raise ValueError("Weather determination must use a 2D10 (tens/ones) roll.")
    before = validate_turn_state(payload.get("before_turn"))
    after = validate_turn_state(payload.get("after_turn"))
    if before == after:
        raise ValueError("Weather roll before and after turn states cannot be identical.")
    return {"roll": roll, "before_turn": before, "after_turn": after}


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
    if entry["kind"] == STRATEGIC_STRIKE:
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
    if entry["kind"] in (*GROUND_MOVEMENT_EVENTS, *FACILITY_COUNTER_EVENTS, "air_transport", "air_supply"):
        return entry["payload"]["counter_changes"]
    if entry["kind"] == FIELD_EVENT:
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
    if entry["kind"] in ("replacement_rebuild", "motor_restore", "air_transfer"):
        return [entry["payload"]["counter_change"]]
    if entry["kind"] in RAIL_EVENTS + WATER_EVENTS:
        change = entry["payload"].get("counter_change")
        return [change] if change else []
    return [entry] if entry["kind"] in COUNTER_ACTIONS else []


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
    ground_window = [*window[:2], "movement_ground_and_air"]
    prior = before.get("ground_movement", {})
    mode = after.get("ground_movement", {}).get("mode")
    if (row.get("ground_window") != ground_window or mode not in ("Tactical", "Operational", "Administrative")
            or prior.get("window") == ground_window and mode != prior["mode"]
            or bool(before.get("entrained")) != (service_kind in RAIL_FERRIES)):
        raise ValueError("The ferry does not match the counter's movement or entrainment state.")
    if row.get("positional_aa") is True:
        if (service_kind in RAIL_FERRIES or price != 0 or to_fraction(row["ferry_sp"]) != to_fraction("1/4")
                or service_kind == "river_general" and (
                    type(row.get("river_sides")) is not int or not 1 <= row["river_sides"] <= 120
                    or row.get("printed_ma") != "1"
                )):
            raise ValueError("Invalid positional AA ferry load or R-row movement.")
    elif service_kind == "river_general":
        sides = row.get("river_sides")
        if type(sides) is not int or sides < 1 or price != 2 + river_mp(sides, row.get("printed_ma")):
            raise ValueError("Incorrect port or river movement cost.")
    elif (service_kind == "river_rail" and price not in (1, 2)) or (service_kind in OPEN_WATER and price != 2):
        raise ValueError("Incorrect ferry MP charge.")
    spent = to_fraction(prior["spent"]) if prior.get("window") == ground_window else 0
    mode_mp = price
    if "mode_mp" in row:
        mode_mp = to_fraction(row["mode_mp"])
        if mode_mp != price * MOVEMENT_MODE_MULTIPLIERS[mode]:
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
    if price < 0 or (current and mode != prior.get("mode")) or mode not in ("Tactical", "Operational", "Administrative"):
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
        if (not isinstance(raw_path, (tuple, list)) or len(raw_path) < 2
                or not isinstance(links, (tuple, list)) or not isinstance(points, (tuple, list))
                or len(links) != len(raw_path) - 1 or len(points) != len(links)
                or any(kind not in RAIL_TYPES for kind in links) or any(type(p) is not int or p not in (1, 4) for p in points)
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
        if (operation == "break" and (price != 1 or site != payload["hex"])
                or operation == "repair" and (price != to_fraction("1/2") or site != payload["hex"])
                or operation == "regauge" and (not price or site not in payload["segment"][:2])
                or operation == "bridge" or window[2] != "movement_ground_and_air"):
            raise ValueError("Invalid work site, phase or MP charge for railway work.")
    if after != expected:
        raise ValueError("The rail action changed unrelated counter state.")
    return {**payload, "counter_change": {**change, "before": before, "after": after}}


def validate_replacement_event(kind, payload, canonical_key=tuple, hexes=None):
    if not isinstance(payload, dict):
        raise ValueError("Invalid ground replacement record.")
    fields = ("nation", "service", "theatre", "ruling")
    if kind == "replacement_donation":
        fields += ("recipient_nation", "recipient_service")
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
    if kind == FACTORY_SRP_PRODUCTION:
        date = payload.get("date")
        if (payload["side"] != "allied" or payload["nation"] != "soviet union"
                or payload.get("factory_type") not in SOVIET_SRP_FACTORIES
                or not isinstance(date, list) or len(date) != 3 or type(date[0]) is not int or date[0] < 1941
                or type(date[1]) is not int or not 1 <= date[1] <= 12 or date[2] not in ("I", "II")
                or type(payload.get("don_shortfall", False)) is not bool
                or to_fraction(payload.get("basis")) <= 0 or to_fraction(payload.get("credit")) <= 0):
            raise ValueError("Record a Soviet ground factory, calendar date, and verified production capacity.")
        if payload.get("site") is not None:
            payload = {**payload, "site": list(field_site(payload["site"], canonical_key, None))}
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
    before, after = change.get("before"), change.get("after")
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
    if hexes is not None:
        uid = change["unit_id"]
        before = restore_units([before], canonical_key, hexes)[uid] if before else None
        after = restore_units([after], canonical_key, hexes)[uid]
    return {**payload, "counter_change": {**change, "before": before, "after": after}}


def replacement_history(entries):
    """Reconstruct exact theatre balances and the reviewed dead/reduced records."""
    balances, posts, rebuilt = {}, {}, {}
    sources = {}
    factory_turns = set()
    baku_capture = None
    soviet_ledger = SovietCampaignLedger()
    ownership_sources, manpower_claims, formations = {}, set(), set()
    closed_nations = set()
    romanian_turn = None
    captured_equipment, evacuation_sources = [], {}

    def evacuation_credit(scope, values, game_turn):
        if (scope[1] in closed_nations or replacement_blackout(scope[1], game_turn, romanian_turn)
                or romanian_turn is not None and scope[1] in ROMANIAN_NAMES and scope[0] == "axis"):
            return False
        pool = balances.setdefault(scope, dict.fromkeys(BRANCHES, to_fraction(0)))
        for branch, amount in values.items():
            pool[branch] += to_fraction(amount)
        return True

    def pay(pool, row):
        cost = rebuild_cost(row["basis"], row["step"], row["heavy"], row["heavy_class"], row["nation"])
        if any(cost[branch] > pool[branch] for branch in BRANCHES):
            raise ValueError("This theatre pool has insufficient SRPs in the required branches.")
        for branch in BRANCHES:
            pool[branch] -= cost[branch]

    for entry in entries:
        kind = entry["kind"]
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
        if kind == ROMANIAN_DEFECTION and entry["payload"].get("result") == "defected":
            romanian_turn = entry["payload"]["window"][0]
            for scope in [scope for scope in balances if scope[1] in ROMANIAN_NAMES]:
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
                if (replacement_blackout(cargo["nation"], row["window"][0], romanian_turn)
                        or romanian_turn is not None and cargo["nation"] in ROMANIAN_NAMES and row["side"] == "axis"):
                    raise ValueError("That Romanian replacement pool is suspended after defection.")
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
            cost = to_fraction(GUARDS_FORMATIONS[recipe]["artillery"])
            if cost:
                scope = ("allied", "soviet union", "red army", row["theatre"])
                pool = balances.setdefault(scope, dict.fromkeys(BRANCHES, to_fraction(0)))
                if pool["artillery"] < cost:
                    raise ValueError("The selected Red Army pool needs half an Artillery SRP.")
                pool["artillery"] -= cost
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
        if kind in LOSS_ACTIONS or cargo_replacement_losses(entry):
            sources[entry["action_id"]] = entry
        if kind not in (*REPLACEMENT_ACTIONS, "infantry_air_stock"):
            continue
        row = entry["payload"]
        scope = tuple(row[field] for field in ("side", "nation", "service", "theatre"))
        if romanian_turn is not None and (scope[1] in ROMANIAN_NAMES or row.get("recipient_nation") in ROMANIAN_NAMES):
            if scope[0] == "axis" or row["player_turn"][0] < romanian_turn + 7:
                raise ValueError("Romanian replacements are unavailable until the six-Game-Turn defection suspension ends.")
        if scope[1] in closed_nations or row.get("recipient_nation") in closed_nations:
            raise ValueError("Finnish ground replacements cease after the mutual armistice.")
        pool = balances.setdefault(scope, dict.fromkeys(BRANCHES, to_fraction(0)))
        if kind == FACTORY_SRP_PRODUCTION:
            stamp = row["unit_id"], row["player_turn"][0]
            if stamp in factory_turns:
                raise ValueError("This factory's production was already posted for the Game Turn.")
            shortfall = validate_soviet_production_context(row, soviet_ledger)
            credit = soviet_factory_credit(row["basis"], row["player_turn"], row["date"], baku_capture=baku_capture,
                                           don_shortfall=shortfall and row["factory_type"] == "Armour Factory")
            if credit != to_fraction(row["credit"]):
                raise ValueError("Factory production must match the recorded Soviet production modifiers.")
            factory_turns.add(stamp)
            pool[SOVIET_SRP_FACTORIES[row["factory_type"]]] += credit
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
                        for entry in sources.values() for change in counter_changes(entry))):
                raise ValueError("A carried reduced rebuild requires an existing German counter without a logged casualty.")
            pay(pool, row)
            rebuilt[loss_id] = row
            continue
        source = sources.get(row["source_id"])
        change = next((change for change in counter_changes(source) if change["unit_id"] == row["unit_id"]), None
                      ) if source else None
        if (not change or not change["before"]
                or (source["kind"] in (PARTISAN_ALLOCATION, "convoy_engagement") and row["unit_id"] not in cargo_replacement_losses(source))
                or (change["after"] is not None
                and all(change["before"].get(field) == change["after"].get(field)
                        for field in ("active_face", "image_path")))):
            raise ValueError("Ground replacements must reference an actual earlier combat casualty.")
        loss_turn = casualty_window(source)
        if loss_turn >= row["player_turn"]:
            raise ValueError("Ground replacements are available from the next owning Initial Phase.")
        if kind == "replacement_post":
            if loss_id in posts or row["disposition"] != loss_disposition(source, row["unit_id"]):
                raise ValueError("This casualty has already been reviewed or the combat disposition has changed.")
            credit = combat_credit(row["basis"], row["mode"], row["divisor"], row["share"], row["disposition"])
            posts[loss_id] = (row, change)
            for branch in BRANCHES:
                pool[branch] += credit[branch]
            continue
        posted = posts.get(loss_id)
        step = row["step"]
        previous = rebuilt.get(loss_id)
        topping_up = (previous and previous["step"] == "dead_to_reduced" and step == "reduced_to_full"
                      and row["player_turn"] > previous["player_turn"])
        if (not posted or (previous and not topping_up) or not posted[0]["replaceable"]
                or any(row[field] != posted[0][field] for field in ("side", "nation", "service", "theatre"))
                or row["player_turn"] < posted[0]["player_turn"]
                or (step == "reduced_to_full") != (change["after"] is not None or bool(topping_up))
                or row["counter_change"]["after"]["type_id"] != change["before"]["type_id"]):
            raise ValueError("This loss cannot be rebuilt from the selected replacement pool.")
        penal = posted[0]["penal"] and change["after"] is None
        if step == "penal_return":
            if not penal or row["player_turn"][0] < loss_turn[0] + 2:
                raise ValueError("An eliminated Penal unit returns after one month.")
        else:
            if penal:
                raise ValueError("An eliminated Penal unit belongs on the one-month return track.")
            pay(pool, row)
        rebuilt[loss_id] = row
    return balances, posts, rebuilt


def validate_logistics_event(payload, canonical_key=tuple, hexes=None):
    if not isinstance(payload, dict):
        raise ValueError("Invalid supply ledger entry.")
    operation = payload.get("operation")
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
    if operation in ("army_lp", "hq_offensive") and (
        not isinstance(payload.get("terminal_id"), str) or not payload["terminal_id"]
    ):
        raise ValueError("An LP allocation needs a supply terminal.")
    if operation == "hq_offensive" and payload.get("corps_id") is not None and not isinstance(payload["corps_id"], str):
        raise ValueError("Invalid Corps HQ assignment.")
    changes = payload.get("counter_changes", [])
    is_gsp = operation in ("gsp_general", "gsp_offensive")
    supplies_unit = is_gsp or operation == "hq_offensive"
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
        new_status = "General" if operation == "gsp_general" else "Offensive"
        assessment = after.get("ground_supply", {})
        was_general = before.get("ground_supply", {}).get("status") == "General" and (
            before["ground_supply"].get("player_turn") == window
        )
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
        if (operation not in ("army_lp", "hq_offensive") or not isinstance(source, (list, tuple)) or len(source) != 4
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
            threshold, modifiers = collapse_modifiers(status, prior, payload.get("city"), payload.get("freezing"))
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
    if defending <= 0 or required != expected or actual < required or (not required and actual):
        raise ValueError("Recorded combat casualties do not satisfy the required losses.")
    return {**payload, **transition, "defending_sp": str(defending), "retreated_sp": str(retreated),
            "required_sp": str(required), "counter_changes": checked}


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
    return {**payload, **transition, **checked}


def validate_combat_retreat_event(payload, canonical_key=tuple, hexes=None):
    transition = validate_turn_transition(payload)
    before = transition["before_turn"]
    attack_id = payload.get("attack_id")
    if not isinstance(attack_id, str) or record_ground_combat_complete(before, attack_id) != transition["after_turn"]:
        raise ValueError("Recorded retreat does not match its declared attack.")
    attack = next(item for item in before["declared_attacks"] if item["attack_id"] == attack_id)
    target = tuple(attack["target_hex"])
    result = payload.get("result", "DR")
    hold = payload.get("hold", False)
    if type(hold) is not bool or (hold and (result != "HQ" or payload.get("advances"))):
        raise ValueError("Invalid HQ hold record.")
    changes = payload.get("counter_changes")
    if not isinstance(changes, list) or (not changes and not hold):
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
        known = ("retreat", "commando retreat", "stacking reduction", "enemy ZOI reduction", "enemy ZOI elimination",
                 "no legal retreat")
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
        eliminated = effects[-1] in ("enemy ZOI elimination", "no legal retreat", "combat loss elimination")
        allowed_changes = {"hex_key", "stack_order"}
        if any(effect.endswith("reduction") for effect in effects):
            allowed_changes.update(("active_face", "face_assignment", "image_path"))
        if tuple(old.get("hex_key", ())) != path[0] or eliminated != (new is None) or (
            new is not None and (
                not isinstance(new, dict) or tuple(new.get("hex_key", ())) != path[-1]
                or any(new.get(k) != old.get(k) for k in old.keys() | new.keys() if k not in allowed_changes)
            )
        ):
            raise ValueError("Recorded retreat snapshots do not match the retreat path.")
        checked.append({**change, "before": old, "after": new, "path": path})
    advance = validate_advance_changes(payload, attack, canonical_key, hexes)
    extra = {}
    if result in ("QR", "HR", "QH", "HQ", "DQ", "DH"):
        losses = payload.get("attacker_losses")
        if not isinstance(losses, dict):
            raise ValueError("A combined result requires attacker loss records.")
        validated = validate_combat_losses_event(
            {**losses, **transition, "attack_id": attack_id, "result": result},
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
            _, minimum, _ = ground_combat_losses(result, validated["defending_sp"], validated["retreated_sp"], hold=hold)
            capacity = to_fraction(ice_losses.get("capacity"))
            paid = sum(to_fraction(value) / 2 for value in physical.values())
            if capacity < 0 or paid > capacity or paid < min(capacity, minimum):
                raise ValueError("Defending sea-ice casualties do not satisfy their doubled losses.")
    elif result != "DR" or "attacker_losses" in payload:
        raise ValueError("Invalid recorded retreat result.")
    return {**payload, **transition, "counter_changes": checked, **advance, **extra}


def validate_combat_decisive_event(payload, canonical_key=tuple, hexes=None, *, stand_firm=False):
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
    if (not attackers or decision.get("attacker_ids") != expected_attackers or not isinstance(defenders, list) or not defenders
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
        valid_retreat_effects = ("retreat", "commando retreat", "stacking reduction", "enemy ZOI reduction",
                                 "enemy ZOI elimination", "no legal retreat")
        eliminated = effects[-1] in ("combat loss elimination", "enemy ZOI elimination", "no legal retreat")
        allowed_fields = {"hex_key", "stack_order"}
        reduced = any(effect in ("combat loss reduction", "stacking reduction", "enemy ZOI reduction") for effect in effects)
        if reduced:
            allowed_fields.update(("active_face", "face_assignment", "image_path"))
        if (path[0] != tuple(old["hex_key"]) or len(set(path)) != len(path)
                or (uid in defenders) != (path[0] == target)
                or (casualty and effects[0] not in ("combat loss elimination", "combat loss reduction"))
                or (uid in initial and uid in ice_ids and effects[0] != "combat loss elimination")
                or (retreat and uid not in retreat_force)
                or any(effect not in valid_retreat_effects for effect in retreat)
                or (effects[0] == "combat loss elimination" and retreat)
                or len(path) != 1 + sum(effect != "no legal retreat" for effect in retreat)
                or eliminated != (new is None) or (result == "DA" and new is not None)
                or (new is not None and (
                    tuple(new["hex_key"]) != path[-1] or
                    (reduced and (new.get("active_face") not in ("front", "back")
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
        if (uid not in checked or uid in seen or row.get("side") != side or row.get("disposition") != disposition
                or row.get("name") != checked[uid]["before"]["name"] or to_fraction(row.get("sp")) < 0):
            raise ValueError("Decisive combat replacement evidence does not match the result.")
        seen.add(uid)
    if seen != losses_with_effect:
        raise ValueError("Replacement evidence must account for each actual decisive loss.")
    return {**payload, **transition, **advance, "counter_changes": list(checked.values())}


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
    prior_spent = prior["spent"] if prior.get("window") == movement["window"] else 0
    if spent != to_fraction(movement["spent"]) - to_fraction(prior_spent):
        raise ValueError("Movement step costs do not match the counter's MP ledger.")
    return {**route, "path": [list(key) for key in keys]}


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
    return {**checked, "chart": deepcopy(chart)}


def append_action(history, kind, before, after, description, *, ownership=None, route=None):
    if before == after:
        return
    entry = {"action_id": uuid4().hex, "timestamp": datetime.now(timezone.utc).isoformat(),
             "kind": kind, "unit_id": (after or before)["unit_id"],
             "description": description, "before": deepcopy(before), "after": deepcopy(after)}
    if ownership:
        entry["ownership_changes"] = validate_ownership_changes(deepcopy(ownership))
    if route is not None:
        entry["movement_route"] = validate_move_route(deepcopy(route), before, after)
    # A new action after Undo replaces the abandoned redo branch.
    history["entries"][history["cursor"]:] = [entry]
    history["cursor"] += 1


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
        "dice_roll": validate_roll,
        "attack_result": validate_attack_result,
        "combat_losses": lambda payload: validate_combat_losses_event(deepcopy(payload)),
        "combat_retreat": lambda payload: validate_combat_retreat_event(deepcopy(payload)),
        "combat_decisive": lambda payload: validate_combat_decisive_event(deepcopy(payload)),
        "combat_stavka": validate_stavka_combat,
        "combat_advance": lambda payload: validate_combat_advance_event(deepcopy(payload)),
        "supply_collapse": lambda payload: validate_supply_event(deepcopy(payload), "supply_collapse"),
        "supply_batch": lambda payload: validate_supply_event(deepcopy(payload), "supply_batch"),
        ORANIENBAUM_SUPPLY: lambda payload: validate_supply_event(deepcopy(payload), ORANIENBAUM_SUPPLY),
        ROAD_OF_LIFE_REVIEW: validate_road_of_life_review,
        "supply_logistics": lambda payload: validate_logistics_event(deepcopy(payload)),
        "soviet_attack_on_finland": validate_soviet_attack_on_finland,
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
        "reaction_overrun": validate_reaction_overrun,
        "ground_overrun": lambda payload: validate_ground_overrun(deepcopy(payload)),
        **dict.fromkeys(COMBAT_TURN_ACTIONS, validate_turn_transition),
        "weather_roll": validate_weather_roll_event,
        "initiative_check": validate_initiative_event,
        "hex_ownership": validate_ownership_changes,
        "sea_ice_review": validate_sea_ice_review,
        "sea_ice_survival": validate_ice_exposure,
        "sea_ice_thaw": lambda row: validate_ice_exposure(row, thaw=True),
        "air_readiness": validate_air_readiness,
        "air_transfer": validate_air_transfer,
        "air_transport": validate_air_transport,
        "airbase_operation": validate_airbase_operation,
        "naval_task_group": validate_naval_task_group,
        "naval_transit": validate_naval_transit,
        "naval_port_service": validate_naval_port_service,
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
        ROMANIAN_DEFECTION: validate_romanian_defection,
        STRATEGIC_STRIKE: validate_strategic_strike,
        GROUND_NIM: validate_ground_nim,
        GROUND_NIM_CONTACT: validate_ground_nim_contact,
        VICTORY_EVENT: validate_victory_event,
        STACK_REVEAL: validate_stack_marker,
        SOVIET_SPECIAL_ACTION: validate_soviet_special_action,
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
        "coastal_fire": validate_coastal_fire,
        "coastal_supply": validate_coastal_supply,
        "coastal_emplacement": validate_coastal_emplacement,
        "naval_reorganize": validate_naval_reorganize,
        "naval_ras": validate_naval_ras,
        **{event: lambda row, event=event: validate_air_replacement(event, row) for event in AIR_REPLACEMENT_EVENTS},
        "air_supply": validate_air_supply,
        "infantry_air_stock": validate_infantry_air_stock,
        "air_aa_review": validate_air_defense_review,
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
    }.get(kind)
    if validator is None:
        raise ValueError("Unsupported history event.")
    entry = {"action_id": uuid4().hex, "timestamp": datetime.now(timezone.utc).isoformat(),
             "kind": kind, "description": description,
             "payload": validate_event_chart(kind, payload, validator(payload)),
             "before": None, "after": None}
    if kind in REPLACEMENT_ACTIONS:
        replacement_history([*history["entries"][:history["cursor"]], entry])
    if kind in (EVACUATION, "turn_advance") and any(
            row["kind"] == EVACUATION for row in [*history["entries"][:history["cursor"]], entry]):
        replacement_history([*history["entries"][:history["cursor"]], entry])
    if kind == FACTORY_RECONSTRUCTION:
        FactoryReconstructionLedger([*history["entries"][:history["cursor"]], entry])
    if kind in (*MAINTENANCE_ACTIVITY, SOVIET_NAVAL_MAINTENANCE, "naval_task_group"):
        SovietNavalMaintenanceLedger([*history["entries"][:history["cursor"]], entry])
    if kind == "ground_overrun" and {"opening_shock_ase", "july_shock"} & entry["payload"]["review"].keys():
        opening_shock_usage([*history["entries"][:history["cursor"]], entry])
    if kind in (*FACILITY_COUNTER_EVENTS, "naval_spotting", "coastal_watch", "naval_nim", "nim_contact"):
        validate_facility_history([*history["entries"][:history["cursor"]], entry])
    if kind in (NORWAY_SSF_LOSS, "turn_advance"):
        norway_ssf_pending([*history["entries"][:history["cursor"]], entry])
    if kind == "coastal_supply" and entry["payload"]["operation"] == "gsp":
        supply_balances([*history["entries"][:history["cursor"]], entry])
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
    if kind in (RIVER_CARGO, RIVER_DAMAGE, RIVER_OPERATION):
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
    if kind == VICTORY_EVENT:
        validate_victory_history([*history["entries"][:history["cursor"]], entry])
    if kind == NATIONAL_SURRENDER:
        records = [*history["entries"][:history["cursor"]], entry]
        validate_government_history(records)
        if closed_replacement_nation(entry["payload"]):
            replacement_history(records)
            air_replacement_history(records)
    if kind == ROMANIAN_DEFECTION:
        records = [*history["entries"][:history["cursor"]], entry]
        romanian_campaign_state(records)
        if entry["payload"].get("result") == "defected":
            replacement_history(records)
            air_replacement_history(records)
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
    if kind in (CAPACITY_EVENT, SOVIET_RAIL_CAPTURE, SOVIET_RAIL_TRANSFER, SOVIET_FACTORY_EVACUATION,
                SOVIET_FACTORY_CAPTURE, "rail_move", WATER_MOVE, WATER_CARGO):
        CapacityLedger([*history["entries"][:history["cursor"]], entry])
    if kind in WATER_EVENTS:
        records = [*history["entries"][:history["cursor"]], entry]
        WaterLedger(records)
        if kind == WATER_CARGO:
            supply_balances(records)
    if kind == FIELD_EVENT or kind == "turn_advance" and "field_decay" in entry["payload"]:
        field_fortifications([*history["entries"][:history["cursor"]], entry])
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
    if any(entry["kind"] in (RIVER_DAMAGE, RIVER_REPAIR, RIVER_OPERATION) for entry in entries):
        river_hull_history(entries)
    bases, groups = {}, {}
    evacuation_beaches, evacuation_legs, evacuation_loads = set(), set(), {}
    evacuation_captures, evacuation_units, evacuation_lc, evacuation_contacts = set(), set(), {}, {}
    coastal_supply = CoastalSupplyLedger()
    watchers = CoastalWatchContacts()
    nim = NavalIntelligenceContacts()
    port_damage = PortDamage()
    yard_strikes = []
    airborne_plans, airborne_landings, declared_attacks = {}, {}, {}
    surprise_attacks = set()
    anchors, edges, visited = {}, {}, {}
    spotted_attempts = set()
    spotted_groups, failed_spotters, engagements = set(), set(), {}
    evaded_attacks = set()
    naval_support, sailing_legs, coastal_responses = {}, {}, set()
    search_by_zone, port_fuel, legacy_port_fuel, port_cargo = {}, {}, {}, {}
    landed_cargo = set()
    scattered = set()
    cas_sides = {}
    ice_by_site, ice_checks = {}, set()
    port_work = []
    dkm_departures = {}

    def has_contact(turn, side, group):
        key = turn, side, group
        state = groups.get(group, (None, {}))[1]
        return (key in spotted_groups or key in evacuation_contacts and evacuation_contacts[key] == state.get("site")
                or watchers.spotted(side, group) or nim.spotted(turn, side, group))

    for entry in entries:
        kind = entry["kind"]
        coastal_supply.apply(kind, entry.get("payload"))
        watchers.apply(entry)
        if kind != "nim_contact":
            nim.apply(entry)
        if kind in ("sea_ice_review", "sea_ice_thaw"):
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
                if stamp in ice_checks or when != row["window"][0] or condition not in FULL_ICE:
                    raise ValueError("Check survival only once each movement window on recorded full ice.")
                ice_checks.add(stamp)
        elif kind == "airborne_plan":
            row = entry["payload"]
            airborne_plans[row["unit_id"]] = row
        elif kind == "airborne_drop":
            row = entry["payload"]
            change = row["counter_changes"][0]
            uid = change["unit_id"]
            airborne_landings[uid] = row["side"], (change["after"] or {}).get("airborne_landing")
            if row["planned"]:
                plan = airborne_plans.pop(uid, {})
                if (not plan or plan["side"] != row["side"] or plan["site"] != row["site"]
                        or plan["window"][0] != row["window"][0] - 1):
                    raise ValueError("Hostile parachute landings must use their preceding friendly Initial Phase plan.")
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
        elif kind == "close_air_support":
            row = entry["payload"]
            seen = cas_sides.setdefault((tuple(row["window"][:2]), row["attack_id"]), set())
            if row["side"] in seen or row["side"] == row["phasing"] and seen:
                raise ValueError("CAS pools are recorded once per side, with the phasing side first.")
            seen.add(row["side"])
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
        elif kind in ("airbase_operation", "airbase_strike"):
            row = entry["payload"]
            site = tuple(row["site"])
            if site in bases and row["before_base"] != bases[site]:
                raise ValueError("Airbase condition changes must match the preceding recorded condition.")
            bases[site] = row["after_base"]
        elif kind == "sea_route_review":
            apply_sea_route_review(anchors, edges, entry["payload"])
        elif kind == "naval_task_group":
            row = entry["payload"]
            check_dkm_departure(dkm_departures, row.get("dkm"), row["window"][0])
            record_dkm_departure(dkm_departures, row.get("dkm"), row["window"][0])
            if not row.get("dkm") and (row.get("before_group") or {}).get("port") and not row.get("hold"):
                dkm_departures.update(dict.fromkeys(row["after_group"]["members"], row["window"][0]))
            group = row["group_id"]
            previous = groups.get(group)
            if group in engagements:
                raise ValueError("Resolve the active transit combat before moving its task groups.")
            if row["before_group"] != (previous[1] if previous else None) or previous and row["side"] != previous[0]:
                raise ValueError("A sailing or station record must match the preceding task-group state.")
            if previous and not row.get("hold"):
                require_reviewed_route(tuple(previous[1]["site"]), tuple(row["after_group"]["site"]), row["zones"], anchors, edges)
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
        elif kind == ROMANIAN_DEFECTION and entry["payload"]["operation"] == "peace":
            row = entry["payload"]
            prior, updated = row["before_groups"], row["after_groups"]
            if (any(groups.get(uid) != ("axis", state) or uid in engagements for uid, state in prior.items())
                    or any(uid in groups for uid in updated.keys() - prior.keys())):
                raise ValueError("The Romanian fleet disposition must follow the recorded Axis manifests.")
            for uid in prior:
                groups.pop(uid)
                sailing_legs.pop(uid, None)
            groups.update((uid, (row["group_sides"][uid], state)) for uid, state in updated.items())
        elif kind == PARTISAN_ALLOCATION or (kind == NATIONAL_SURRENDER and entry["payload"]["operation"] in ("fleet_arrival", "national_terms")):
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
        elif kind == "naval_gunfire":
            row = entry["payload"]
            group = row["group_id"]
            sailing_legs.pop(group, None)
            if groups.get(group) != (row["side"], row["before_group"]) or group in engagements:
                raise ValueError("Gunfire support must follow the recorded task group while it is free of combat.")
            groups[group] = row["side"], row["after_group"]
            opponent = "allied" if row["side"] == "axis" else "axis"
            detected = has_contact(tuple(row["window"][:2]), opponent, group)
            if "pre_spotted" in row and row["pre_spotted"] is not detected:
                raise ValueError("Prior detection must match the recorded naval spotting.")
            naval_support[entry["action_id"]] = row
            spotted_groups.add((tuple(row["window"][:2]), opponent, group))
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
                eligible = mission and row["simultaneous"] == (mission["site"] == row["site"] or mission.get("pre_spotted", False))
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
        elif kind == "port_repair":
            row = entry["payload"]
            port_damage.repair(tuple(row["site"]), row["window"], Fraction(row["mp"], row["rate"]))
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
                if reference not in evacuation_loads or load > port_capacity(PORT_BASING_CAPACITY[row["port_type"]], port_damage.hits(*key)):
                    raise ValueError("The receiving port lacks military throughput for this evacuation load.")
                port_cargo[key] = load
            groups[group] = side, row["after_group"]
        elif kind == "naval_cargo":
            row = entry["payload"]
            uid = row["group_id"]
            if groups.get(uid) != (row["side"], row["before_group"]) or uid in engagements:
                raise ValueError("Cargo work must follow the convoy's recorded port state.")
            if row["cargo"]["kind"] == "unit":
                stamp = tuple(row["window"]), row["cargo"]["unit_id"]
                if row["operation"] == "unload":
                    landed_cargo.add(stamp)
                elif stamp in landed_cargo:
                    raise ValueError("An embarked unit must have been ashore at the start of the naval segment.")
            key = tuple(row["site"]), row["window"][0]
            load = port_cargo.get(key, 0) + to_fraction(row["port_load"])
            if load > port_capacity(PORT_BASING_CAPACITY[row["port_type"]], port_damage.hits(*key)):
                raise ValueError("The operation exceeds this port's remaining military cargo capacity after any damage.")
            port_cargo[key] = load
            groups[uid] = row["side"], row["after_group"]
        elif kind == "naval_refuel":
            row = entry["payload"]
            group = row["group_id"]
            if groups.get(group) != (row["side"], row["before_group"]) or group in engagements:
                raise ValueError("Refueling must follow the task group's recorded port state.")
            if row["operation"] == "start":
                work = row["after_group"]["refueling"]
                # R16a 4.C.5 meters the chart's transfer volume per Game Turn.
                key = tuple(row["site"]), work["segment"] // 4
                limit = port_fuel_limit(row["port_type"], row["codes"], row["facility"])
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
            if row["operation"] == "port":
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
            if (row.get("search_modifier", 0) != search_by_zone.get((window, row["spotter"], zone), 0)
                    or reciprocal and reciprocal.get("search_modifier", 0) != search_by_zone.get((window, row["target"], zone), 0)):
                raise ValueError("Apply Search Mode bonuses only in sea zones searched this segment.")
            if (not source or not target or source[0] != row["side"] or target[0] == row["side"]
                    or source[1]["kind"] != row["kind"] or target[1]["port"] or target[1]["zone"] != row["zone"]
                    or row["zone"].upper() not in zones | {source_zone}
                    or reciprocal and ("Task Force" not in row["kind"] or reciprocal["kind"] != target[1]["kind"]
                                       or reciprocal["failed_transit"] and (row["spotted"] or row["zone"].upper() not in zones
                                                                          or "Task Force" not in reciprocal["kind"]))
                    or attempt in spotted_attempts):
                raise ValueError("Spotting requires opposing task groups and one attempt per target in a segment.")
            for shot, group in ((row, source), (reciprocal, target)):
                if shot and "chart" in shot and set(shot["chart"]["ships"]) != set(group[1]["members"]):
                    raise ValueError("Spotting chart evidence must match the participating task-group manifest.")
            spotted_attempts.add(attempt)
            if row["spotted"]:
                spotted_groups.add((tuple(row["window"][:2]), source[0], row["target"]))
            else:
                failed_spotters.add(attempt)
            if reciprocal and reciprocal["spotted"]:
                spotted_groups.add((tuple(row["window"][:2]), target[0], row["spotter"]))
        elif kind == "convoy_engagement":
            row = entry["payload"]
            attacker, defender = row["groups"]
            stamp = tuple(row["window"]), attacker, defender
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
        elif kind == "naval_transit":
            row = entry["payload"]
            attacker, defender = row["groups"]
            prior = engagements.get(attacker)
            if (any(uid not in groups for uid in row["groups"]) or groups[attacker][0] == groups[defender][0]
                    or row["before_groups"] != [groups[uid][1] for uid in row["groups"]]):
                raise ValueError("Transit combat must match the two opposing task groups' recorded states.")
            turn = tuple(row["window"][:2])
            stamp = tuple(row["window"]), attacker, defender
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
                expected_armed = ordnance_ships(row["ordnance"], prior.get("armed") if prior else None)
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
            dockyard_capacity_check(port_work, row)
            port_work.append(entry)
            old = row["counter_changes"][0]["before"]
            group_id = old.get("naval_task_group")
            arrived = False
            if group_id is not None:
                side, state = groups.get(group_id, (None, {}))
                if (side != row["side"] or group_id in engagements or not state.get("port")
                        or state.get("site") != row["site"] or old["unit_id"] not in state.get("members", ())):
                    raise ValueError("Only an intact task group in port can carry out ship service.")
                arrived = row["operation"] in ("rearm", "seaworthy") and state["segment"] == naval_segment(row["window"])
            if arrived != row["arrived_now"]:
                raise ValueError("A ship arriving during a segment needs the next whole segment in port.")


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
                "dice_roll": validate_roll,
                "attack_result": validate_attack_result,
                "combat_losses": lambda payload: validate_combat_losses_event(payload, canonical_key, hexes),
                "combat_retreat": lambda payload: validate_combat_retreat_event(payload, canonical_key, hexes),
                "combat_decisive": lambda payload: validate_combat_decisive_event(payload, canonical_key, hexes),
                "combat_stavka": lambda payload: validate_stavka_combat(payload, canonical_key, hexes),
                "combat_advance": lambda payload: validate_combat_advance_event(payload, canonical_key, hexes),
                "supply_collapse": lambda payload: validate_supply_event(payload, "supply_collapse", canonical_key, hexes),
                "supply_batch": lambda payload: validate_supply_event(payload, "supply_batch", canonical_key, hexes),
                ORANIENBAUM_SUPPLY: lambda payload: validate_supply_event(payload, ORANIENBAUM_SUPPLY, canonical_key, hexes),
                ROAD_OF_LIFE_REVIEW: lambda payload: validate_road_of_life_review(payload, canonical_key, hexes),
                "supply_logistics": lambda payload: validate_logistics_event(payload, canonical_key, hexes),
                "soviet_attack_on_finland": validate_soviet_attack_on_finland,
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
                "reaction_overrun": lambda payload: validate_reaction_overrun(payload, canonical_key, hexes),
                "ground_overrun": lambda payload: validate_ground_overrun(payload, canonical_key, hexes),
                **dict.fromkeys(COMBAT_TURN_ACTIONS, validate_turn_transition),
                "weather_roll": validate_weather_roll_event,
                "initiative_check": validate_initiative_event,
                "hex_ownership": lambda changes: validate_ownership_changes(changes, canonical_key, hexes),
                "sea_ice_review": lambda row: validate_sea_ice_review(row, canonical_key, hexes),
                "sea_ice_survival": lambda row: validate_ice_exposure(row, canonical_key, hexes),
                "sea_ice_thaw": lambda row: validate_ice_exposure(row, canonical_key, hexes, thaw=True),
                "air_readiness": lambda row: validate_air_readiness(row, canonical_key, hexes),
                "air_transfer": lambda row: validate_air_transfer(row, canonical_key, hexes),
                "air_transport": lambda row: validate_air_transport(row, canonical_key, hexes),
                "airbase_operation": lambda row: validate_airbase_operation(row, canonical_key, hexes),
                "naval_task_group": lambda row: validate_naval_task_group(row, canonical_key, hexes),
                "naval_transit": lambda row: validate_naval_transit(row, canonical_key, hexes),
                "naval_port_service": lambda row: validate_naval_port_service(row, canonical_key, hexes),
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
                ROMANIAN_DEFECTION: lambda row: validate_romanian_defection(row, canonical_key, hexes),
                STRATEGIC_STRIKE: lambda row: validate_strategic_strike(row, canonical_key, hexes),
                GROUND_NIM: validate_ground_nim,
                GROUND_NIM_CONTACT: lambda row: validate_ground_nim_contact(row, canonical_key, hexes),
                VICTORY_EVENT: lambda row: validate_victory_event(row, canonical_key, hexes),
                STACK_REVEAL: lambda row: validate_stack_marker(row, canonical_key, hexes),
                SOVIET_SPECIAL_ACTION: lambda row: validate_soviet_special_action(row, canonical_key, hexes),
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
                "coastal_fire": lambda row: validate_coastal_fire(row, canonical_key, hexes),
                "coastal_supply": lambda row: validate_coastal_supply(row, canonical_key, hexes),
                "coastal_emplacement": lambda row: validate_coastal_emplacement(row, canonical_key, hexes),
                "naval_reorganize": lambda row: validate_naval_reorganize(row, canonical_key, hexes),
                "naval_ras": lambda row: validate_naval_ras(row, canonical_key, hexes),
                **{event: lambda row, event=event: validate_air_replacement(event, row, canonical_key, hexes)
                   for event in AIR_REPLACEMENT_EVENTS},
                "air_supply": lambda row: validate_air_supply(row, canonical_key, hexes),
                "infantry_air_stock": lambda row: validate_infantry_air_stock(row, canonical_key, hexes),
                "air_aa_review": lambda row: validate_air_defense_review(row, canonical_key, hexes),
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
        if entry["kind"] == "detrain":
            expected = {**entry["before"], "entrained": False}
            expected.pop("rail_travel", None)
            if entry["before"].get("entrained") is not True or entry["after"] != expected:
                raise ValueError("Invalid detraining snapshots.")

    supply_balances(history["entries"])
    swedish_concession_state(history["entries"])
    infantry_air_stock(history["entries"])
    replacement_history(history["entries"])
    FactoryReconstructionLedger(history["entries"])
    validate_facility_history(history["entries"])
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
    validate_strategic_history(history["entries"])
    validate_stack_marker_history(history["entries"])
    hq_supply_lanes(history["entries"])
    northern_supply_history(history["entries"])
    air_replacement_history(history["entries"])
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
                state.pop(uid)
            else:
                state[uid] = deepcopy(change["before"])
    for index, entry in enumerate(history["entries"]):
        for change in counter_changes(entry):
            uid = change["unit_id"]
            if state.get(uid) != change["before"]:
                raise ValueError("Inconsistent history action sequence.")
            if change["after"] is None:
                state.pop(uid)
            else:
                state[uid] = deepcopy(change["after"])
        if index + 1 == history["cursor"] and state != units:
            raise ValueError("History cursor does not match campaign state.")
    return history
