"""Campaign counter records, independent of catalog definitions and Qt graphics."""
from fractions import Fraction
from rules.coastal_artillery import validate_emplacement_state
from rules.foundations import to_fraction
from rules.naval_combat import valid_hull_hits
from rules.naval_ras import fuel_stock_limit
from rules.naval_service import (DOCKYARD_INITIAL, EMERGENCY_SUPPORT, GAME_TURN_SERVICE, MAGAZINE_CHARGES,
                                 REPAIR_FACILITIES, SERVICE_KINDS, valid_dockyard_date)
from rules.naval_task_groups import naval_segment
from rules.carrier_air import CARRIER_AIR
from rules.opening_setup import AIRFIELD_MARKER_ID, on_map_location_id
from rules.rail_capacity import compact_networks, valid_network
from rules.soviet_hq import hq_supply_record
from rules.supply import validate_collapse_check, validate_supply_marker
from rules.turn_sequence import GROUND_SUPPLY_STATES


def valid_setup_location(location):
    if not isinstance(location, dict) or location.get("kind") not in ("airbase", "port", "holding", "strategic"):
        return False
    if any(not isinstance(location.get(field), str) or not location[field].strip()
           for field in ("id", "name", "reference")):
        return False
    source = location.get("source")
    return (isinstance(source, dict)
            and all(isinstance(source.get(field), str) and source[field].strip() for field in ("file", "edition"))
            and all(type(source.get(field)) is int and source[field] > 0 for field in ("printed_page", "pdf_page")))


def validate_barge_passengers(units):
    from rules.naval_cargo import barge_shipment

    embarked = {}
    for uid, unit in units.items():
        cargo = unit.get("landing_barge_cargo", {}).get("cargo", {})
        if cargo.get("kind") == "unit":
            passenger = cargo["unit_id"]
            if passenger in embarked:
                raise ValueError("A ground counter cannot be aboard two landing barges.")
            embarked[passenger] = barge_shipment(uid)
    assignments = {uid: shipment for uid, unit in units.items()
                   if (shipment := unit.get("naval_cargo") or "").startswith("barge:")}
    if embarked != assignments:
        raise ValueError("Embarked ground counters do not match their landing barge manifests.")


def restore_units(records, canonical_key, hexes):
    if not isinstance(records, list):
        raise ValueError("Invalid campaign counters list.")
    units = {}
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Invalid campaign counter record.")
        unit = record.copy()
        for field in ("unit_id", "type_id", "name", "image_path"):
            if not isinstance(unit.get(field), str) or not unit[field].strip():
                raise ValueError(f"Invalid counter {field}.")
        if unit["unit_id"] in units:
            raise ValueError("Duplicate counter instance ID.")
        key = unit.get("hex_key")
        home = unit.get("naval_air_home")
        if home is not None and (not isinstance(home, str) or not home.strip()):
            raise ValueError("Embarked aircraft need a carrier counter identifier.")
        if "deck_transport" in unit and (type(unit["deck_transport"]) is not bool or not home or key is not None):
            raise ValueError("A deck assignment belongs to an embarked aircraft.")
        if "deck_partner" in unit and (not isinstance(unit["deck_partner"], str) or not unit["deck_partner"]
                                        or not home or unit["deck_partner"] == home or key is not None
                                        or unit.get("deck_transport")):
            raise ValueError("A shared deck needs two distinct carrier counters.")
        if "deck_ready" in unit:
            readiness = unit["deck_ready"]
            if (not isinstance(readiness, dict) or key is not None or not home or readiness.get("ship") != home
                    or to_fraction(readiness.get("wings")) not in (Fraction(1, 2), Fraction(1))):
                raise ValueError("Deck readiness belongs to a carrier and a reviewed aircraft face.")
            validate_collapse_check({"player_turn": readiness.get("player_turn"), "u3_rolls": 0})
        if key is None and "hex_key" in unit:
            location = unit.get("off_map_location")
            shipment = unit.get("naval_cargo")
            if home is not None:
                if location is not None or shipment is not None or unit.get("air_base"):
                    raise ValueError("Deck aircraft occupy only their assigned ship.")
            elif shipment is not None:
                if not isinstance(shipment, str) or not shipment.strip() or location is not None:
                    raise ValueError("Embarked cargo needs a convoy identifier.")
            elif not valid_setup_location(location) or location.get("hex_key") is not None:
                raise ValueError("The off-map counter needs a named campaign location and source.")
        else:
            if "naval_cargo" in unit:
                raise ValueError("Embarked naval cargo cannot also occupy a map hex.")
            if (not isinstance(key, (list, tuple)) or len(key) != 4
                    or not all(isinstance(x, str) for x in key[:2])
                    or any(type(x) is not int for x in key[2:])):
                raise ValueError("Invalid counter hex key.")
            key = canonical_key(key)
            if key not in hexes:
                raise ValueError("Counter hex is missing from the campaign save.")
        unit["hex_key"] = key
        if "strategic_display" in unit and (not isinstance(unit["strategic_display"], str)
                                             or not unit["strategic_display"].strip() or key is None):
            raise ValueError("A strategic display needs a named corresponding tactical base.")
        if "terminal_transit" in unit:
            from rules.rail import GAUGES

            state = unit["terminal_transit"]
            if (not isinstance(state, dict) or type(state.get("start_turn")) is not int or state["start_turn"] < 1
                    or state.get("side") not in ("axis", "allied") or state.get("gauge") not in GAUGES or key is None):
                raise ValueError("Invalid two-turn terminal relocation.")
            state = dict(state)
            for field in ("origin", "destination"):
                site = state.get(field)
                if (not isinstance(site, (tuple, list)) or len(site) != 4 or not all(isinstance(p, str) for p in site[:2])
                        or not all(type(p) is int for p in site[2:]) or (mapped := canonical_key(site)) not in hexes):
                    raise ValueError("Invalid terminal relocation destination or origin.")
                state[field] = list(mapped)
            if tuple(state["origin"]) != key or state["destination"] == state["origin"]:
                raise ValueError("The terminal remains staged at the starting hex until arrival.")
            unit["terminal_transit"] = state
        if "airfield" in unit:
            field = unit["airfield"]
            saved_key = field.get("hex_key") if isinstance(field, dict) else None
            if (unit["type_id"] != AIRFIELD_MARKER_ID or key is None or not valid_setup_location(field)
                    or field["kind"] != "airbase" or not isinstance(saved_key, (list, tuple))
                    or len(saved_key) != 4 or not all(isinstance(part, str) for part in saved_key[:2])
                    or any(type(part) is not int for part in saved_key[2:])
                    or canonical_key(saved_key) != key or field["id"] != on_map_location_id("airbase", key)
                    or type(field.get("capacity")) is not int or field["capacity"] <= 0
                    or field.get("side") not in ("axis", "allied")):
                raise ValueError("Invalid opening airfield record.")
            unit["airfield"] = {**field, "hex_key": list(key)}
        unit.setdefault("active_face", "unassigned")
        if unit["active_face"] not in ("front", "back", "unassigned"):
            raise ValueError("Invalid counter active face.")
        if ("positional_aa_points" in unit
                and (type(unit["positional_aa_points"]) is not int or unit["positional_aa_points"] < 1)):
            raise ValueError("Invalid positional AA point total.")
        unit.setdefault("stack_order", len(units))
        if type(unit["stack_order"]) is not int or unit["stack_order"] < 0:
            raise ValueError("Invalid counter stack order.")
        if "entrained" in unit and (type(unit["entrained"]) is not bool or key is None):
            raise ValueError("Invalid counter entrained state.")
        if "rail_travel" in unit:
            travel = unit["rail_travel"]
            window = travel.get("window") if isinstance(travel, dict) else None
            if (not unit.get("entrained") or not isinstance(window, list) or len(window) != 3
                    or type(window[0]) is not int or window[0] < 1 or type(window[1]) is not int
                    or window[1] not in (0, 1) or window[2] != "movement_ground_and_air"
                    or travel.get("gauge") not in ("standard", "broad", "narrow", "meter", "cape")
                    or type(travel.get("bank")) is not int or not 0 <= travel["bank"] < 400):
                raise ValueError("Invalid recorded rail journey.")
            if "networks" in travel or "load_sp" in travel:
                networks, load = travel.get("networks"), travel.get("load_sp")
                if (not isinstance(networks, list) or not networks or not all(valid_network(value) for value in networks)
                        or networks != compact_networks(networks) or not isinstance(load, str)):
                    raise ValueError("Invalid recorded rail capacity journey.")
                try:
                    load = Fraction(load)
                except (ValueError, ZeroDivisionError) as exc:
                    raise ValueError("Invalid recorded rail capacity load.") from exc
                if load < 0:
                    raise ValueError("Invalid recorded rail capacity load.")
        if "opening_movement_lock" in unit:
            lock = unit["opening_movement_lock"]
            if (not isinstance(lock, dict) or type(lock.get("year")) is not int or lock["year"] < 1
                    or type(lock.get("month")) is not int or not 1 <= lock["month"] <= 12
                    or lock.get("half") not in ("I", "II") or lock.get("side") not in ("axis", "allied")):
                raise ValueError("Invalid opening movement restriction.")
        if "overrun_effects" in unit:
            effects = unit["overrun_effects"]
            turn = effects.get("player_turn") if isinstance(effects, dict) else None
            if (not isinstance(turn, list) or len(turn) != 2 or type(turn[0]) is not int or turn[0] < 1
                    or type(turn[1]) is not int or turn[1] not in (0, 1)
                    or any(field in effects and type(effects[field]) is not bool for field in ("pursuit_half", "airborne_stop"))
                    or not isinstance(effects.get("ended", []), list)
                    or any(window not in ("movement_ground_and_air", "combat_resolution", "pursuit_movement")
                           for window in effects.get("ended", []))):
                raise ValueError("Invalid saved overrun movement effects.")
        if "demotorised" in unit:
            record = unit["demotorised"]
            try:
                if not isinstance(record, dict) or not isinstance(record.get("infantry_ma"), str) or Fraction(record["infantry_ma"]) <= 0:
                    raise ValueError("Invalid de-motorised infantry movement allowance.")
            except (ValueError, ZeroDivisionError) as exc:
                raise ValueError("Invalid de-motorised infantry movement allowance.") from exc
        if "motor_breakdown_check" in unit:
            check = unit["motor_breakdown_check"]
            window = check.get("window") if isinstance(check, dict) else None
            key = check.get("hex") if isinstance(check, dict) else None
            if (not isinstance(window, list) or len(window) != 3 or type(window[0]) is not int or window[0] < 1
                    or type(window[1]) is not int or window[1] not in (0, 1)
                    or window[2] not in ("movement_ground_and_air", "reaction_movement", "pursuit_movement")
                    or not isinstance(key, (list, tuple)) or len(key) != 4
                    or not all(isinstance(x, str) for x in key[:2]) or any(type(x) is not int for x in key[2:])
                    or canonical_key(key) not in hexes
                    or type(check.get("value")) is not int or not 1 <= check["value"] <= 10):
                raise ValueError("Invalid saved motor breakdown check.")
            unit["motor_breakdown_check"] = {**check, "hex": list(canonical_key(key))}
        if "semi_mot_symbol_window" in unit:
            window = unit["semi_mot_symbol_window"]
            if (not isinstance(window, list) or len(window) != 3 or type(window[0]) is not int or window[0] < 1
                    or type(window[1]) is not int or window[1] not in (0, 1)
                    or window[2] not in ("movement_ground_and_air", "reaction_movement")):
                raise ValueError("Invalid semi-motorised movement profile window.")
        if "ground_movement" in unit:
            movement = unit["ground_movement"]
            if not isinstance(movement, dict):
                raise ValueError("Invalid counter ground movement record.")
            window = movement.get("window")
            if (
                not isinstance(window, list) or len(window) != 3
                or type(window[0]) is not int or window[0] < 1
                or type(window[1]) is not int or window[1] not in (0, 1)
                or not isinstance(window[2], str) or not window[2]
                or movement.get("mode") not in ("Tactical", "Operational", "Administrative", "Reaction", "Pursuit", "Road Pursuit")
                or not isinstance(movement.get("spent"), str)
            ):
                raise ValueError("Invalid counter ground movement record.")
            try:
                spent = Fraction(movement["spent"])
            except (ValueError, ZeroDivisionError) as exc:
                raise ValueError("Invalid counter movement points spent.") from exc
            if spent < 0:
                raise ValueError("Counter movement points spent cannot be negative.")
            if "reaction_origin" in movement:
                origin = movement["reaction_origin"]
                if (movement["mode"] != "Reaction" or not isinstance(origin, (list, tuple)) or len(origin) != 4
                        or not all(isinstance(x, str) for x in origin[:2]) or any(type(x) is not int for x in origin[2:])
                        or canonical_key(origin) not in hexes):
                    raise ValueError("Invalid Reaction starting hex.")
                unit["ground_movement"] = {**movement, "reaction_origin": list(canonical_key(origin))}
            if "reaction_target" in movement or "reaction_unisolated" in movement:
                target = movement.get("reaction_target")
                if ("reaction_origin" not in movement or movement.get("reaction_unisolated") is not True
                        or not isinstance(target, (list, tuple)) or len(target) != 4
                        or not all(isinstance(x, str) for x in target[:2])
                        or any(type(x) is not int for x in target[2:]) or canonical_key(target) not in hexes):
                    raise ValueError("Invalid confirmed Reaction target or isolation finding.")
                unit["ground_movement"]["reaction_target"] = list(canonical_key(target))
        if "ground_supply" in unit:
            supply = unit["ground_supply"]
            window = supply.get("player_turn") if isinstance(supply, dict) else None
            if (not isinstance(window, list) or len(window) != 2
                    or type(window[0]) is not int or window[0] < 1
                    or type(window[1]) is not int or window[1] not in (0, 1)
                    or supply.get("status") not in GROUND_SUPPLY_STATES
                    or type(supply.get("aircraft", False)) is not bool):
                raise ValueError("Invalid counter ground supply record.")
            if "soviet_hq" in supply:
                if supply["status"] != "Offensive":
                    raise ValueError("A Soviet HQ assignment belongs to Offensive Supply.")
                supply["soviet_hq"] = hq_supply_record(supply["soviet_hq"], canonical_key, hexes)
            if "rail_networks" in supply:

                networks = supply["rail_networks"]
                if (not isinstance(networks, list) or not networks or any(not valid_network(item) for item in networks)
                        or len(networks) != len(set(networks))):
                    raise ValueError("Invalid rail networks in the counter's supply trace.")
            if "bai_route" in supply:
                route = supply["bai_route"]
                if (not isinstance(route, list) or not route or any(
                        not isinstance(site, (list, tuple)) or len(site) != 4
                        or not all(isinstance(part, str) for part in site[:2])
                        or any(type(part) is not int for part in site[2:]) for site in route)):
                    raise ValueError("Invalid mapped hexes in the counter's supply trace.")
                supply["bai_route"] = [list(canonical_key(site)) for site in route]
            route = supply.get("distribution_source")
            if route is not None and (not isinstance(route, dict)
                    or not isinstance(route.get("terminal_id"), str) or not route["terminal_id"]
                    or route.get("army_group_id") is not None and not isinstance(route["army_group_id"], str)):
                raise ValueError("Invalid terminal distribution source.")
        if "terminal_emplacement" in unit:
            state = unit["terminal_emplacement"]
            if (not isinstance(state, dict) or type(state.get("started")) is not int or state["started"] < 1
                    or key is None or unit.get("entrained")):
                raise ValueError("Invalid terminal emplacement in progress.")
        river_terminal = unit.get("terminal_qm_river", False)
        if type(river_terminal) is not bool or "terminal_qm_river" in unit and (
                not river_terminal or "terminal_qm_carriage" not in unit):
            raise ValueError("River Quartermaster carriage belongs to a loaded Supply Terminal.")
        if "terminal_qm_carriage" in unit:
            from rules.terminal_supply import terminal_carrier_load

            manifest = unit["terminal_qm_carriage"]
            if (terminal_carrier_load(manifest, river=river_terminal) < 1 or unit["unit_id"] in manifest or key is None
                    or unit.get("entrained") or unit.get("terminal_emplacement") or unit.get("terminal_transit")):
                raise ValueError("A carried Supply Terminal needs a distinct group of Quartermasters at its hex.")
        if "soviet_factory_capture" in unit:
            capture = unit["soviet_factory_capture"]
            if (not isinstance(capture, dict) or capture.get("owner") not in ("axis", "allied")
                    or type(capture.get("turn")) is not int or capture["turn"] < 1
                    or type(capture.get("ready")) is not int or capture["ready"] - capture["turn"] not in (12, 18)):
                raise ValueError("Invalid Soviet factory capture date or recovery period.")
        if "airborne_landing" in unit:
            landing = unit["airborne_landing"]
            if (not isinstance(landing, dict) or landing.get("result") not in ("normal", "disrupted", "cannot_attack")
                    or type(landing.get("planned")) is not bool):
                raise ValueError("Invalid parachute landing status.")
            validate_collapse_check({"player_turn": landing.get("player_turn"), "u3_rolls": 0})
            if "assault_hex" in landing:
                site = landing["assault_hex"]
                if (not isinstance(site, (list, tuple)) or len(site) != 4
                        or not all(isinstance(value, str) for value in site[:2])
                        or any(type(value) is not int for value in site[2:]) or canonical_key(site) not in hexes
                        or landing["result"] == "cannot_attack"):
                    raise ValueError("Invalid occupied-hex parachute assault marker.")
                unit["airborne_landing"] = {**landing, "assault_hex": list(canonical_key(site))}
        if "glider_recovery_turn" in unit and (
                type(unit["glider_recovery_turn"]) is not int or unit["glider_recovery_turn"] < 1):
            raise ValueError("Invalid recorded glider recovery turn.")
        if "river_landing" in unit:
            landing = unit["river_landing"]
            site = landing.get("target") if isinstance(landing, dict) else None
            if (not isinstance(site, (list, tuple)) or len(site) != 4
                    or not all(isinstance(value, str) for value in site[:2])
                    or any(type(value) is not int for value in site[2:]) or canonical_key(site) not in hexes
                    or any(type(landing.get(field)) is not bool for field in ("occupied", "no_pursuit", "bonus"))
                    or "settled" in landing and landing["settled"] is not True):
                raise ValueError("Invalid river assault landing marker.")
            validate_collapse_check({"player_turn": landing.get("player_turn"), "u3_rolls": 0})
            unit["river_landing"] = {**landing, "target": list(canonical_key(site))}
        if "last_air_mission" in unit:
            mission = unit["last_air_mission"]
            if not isinstance(mission, dict) or mission.get("kind") not in ("transfer", "airlift", "airdrop", "interception", "escort", "cas", "airbase_attack", "infrastructure_bombing", "airborne_drop", "strategic_bombing", "naval_unit_bombing", "air_asw", CARRIER_AIR):
                raise ValueError("Invalid saved air mission record.")
            validate_collapse_check({"player_turn": mission.get("player_turn"), "u3_rolls": 0})
        if "naval_task_group" in unit and (not isinstance(unit["naval_task_group"], str) or not unit["naval_task_group"].strip()):
            raise ValueError("Invalid saved naval task-group identifier.")
        if "naval_owner" in unit and unit["naval_owner"] not in ("axis", "allied"):
            raise ValueError("Invalid saved captured-ship allegiance.")
        if "naval_hits" in unit and (not valid_hull_hits(unit["naval_hits"]) or unit["naval_hits"] == 0):
            raise ValueError("Invalid saved naval damage.")
        if "partisan_half_hit" in unit and unit["partisan_half_hit"] != "1/2":
            raise ValueError("Invalid saved fractional partisan shipping damage.")
        if "nsp_losses" in unit and (type(unit["nsp_losses"]) is not int or unit["nsp_losses"] < 1):
            raise ValueError("Invalid recorded shipping losses.")
        if "naval_ngs_spent" in unit and (unit["naval_ngs_spent"] is not True or not unit.get("naval_ammo_spent")):
            raise ValueError("Invalid recorded naval gunfire expenditure.")
        if "naval_ammo_spent" in unit and (
                type(unit["naval_ammo_spent"]) is not int or not 1 <= unit["naval_ammo_spent"] <= MAGAZINE_CHARGES):
            raise ValueError("Invalid saved surface ammunition expenditure.")
        if "naval_torpedo_spent" in unit and (
                type(unit["naval_torpedo_spent"]) is not int or unit["naval_torpedo_spent"] < 1):
            raise ValueError("Invalid saved torpedo expenditure.")
        if "naval_asw_spent" in unit and (type(unit["naval_asw_spent"]) is not int or not 1 <= unit["naval_asw_spent"] <= 4):
            raise ValueError("Invalid saved ASW ammunition expenditure.")
        if "naval_aa_spent" in unit and (type(unit["naval_aa_spent"]) is not int or not 1 <= unit["naval_aa_spent"] <= MAGAZINE_CHARGES):
            raise ValueError("Invalid saved naval AA ammunition expenditure.")
        if "naval_emergency_required" in unit and unit["naval_emergency_required"] is not True:
            raise ValueError("Invalid saved seaworthiness requirement.")
        if "naval_fuel_repair_turns" in unit and (
                type(unit["naval_fuel_repair_turns"]) is not int or unit["naval_fuel_repair_turns"] < 1):
            raise ValueError("Invalid saved repair duration for fuel-depleted sailing.")
        if "landing_barge_cargo" in unit:
            from rules.naval_cargo import barge_load

            shipment = unit["landing_barge_cargo"]
            if (key is None or not isinstance(shipment, dict) or not isinstance(shipment.get("cargo_id"), str)
                    or not shipment["cargo_id"]):
                raise ValueError("Invalid saved landing barge consignment.")
            barge_load(shipment.get("cargo"), unit["unit_id"])
        if "tanker_fuel" in unit:
            shipment = unit["tanker_fuel"]
            cargo = shipment.get("cargo") if isinstance(shipment, dict) else None
            if (not isinstance(cargo, dict) or cargo.get("kind") != "fuel" or cargo.get("tender") != unit["unit_id"]
                    or not isinstance(shipment.get("cargo_id"), str) or not shipment["cargo_id"]
                    or not isinstance(cargo.get("nation"), str) or not cargo["nation"].strip()
                    or not 0 < to_fraction(cargo.get("fuel_points")) <= 15):
                raise ValueError("Invalid type ST tanker consignment.")
        if "naval_seaworthy_hits" in unit and (
                not valid_hull_hits(unit["naval_seaworthy_hits"]) or unit["naval_seaworthy_hits"] != unit.get("naval_hits")):
            raise ValueError("Emergency work must match the ship's recorded hull damage.")
        if "river_qm_hits" in unit and (type(unit["river_qm_hits"]) is not int or unit["river_qm_hits"] <= 0):
            raise ValueError("Invalid saved River Quartermaster damage.")
        if "coastal_emplacement" in unit:
            validate_emplacement_state(unit["coastal_emplacement"])
        if "naval_emergency_repair" in unit:
            repair = unit["naval_emergency_repair"]
            if (not isinstance(repair, dict) or not valid_hull_hits(repair.get("original_hits"))
                    or repair["original_hits"] == 0 or type(repair.get("return_by")) is not int or repair["return_by"] < 1):
                raise ValueError("Invalid saved emergency dockyard repair.")
        if "naval_port_work" in unit:
            work = unit["naval_port_work"]
            start = work.get("start") if isinstance(work, dict) else None
            if (not isinstance(start, list) or len(start) != 3 or work.get("kind") not in SERVICE_KINDS
                    or type(work.get("ready")) is not int):
                raise ValueError("Invalid saved naval port work.")
            validate_collapse_check({"player_turn": start[:2], "u3_rolls": 0})
            if work["kind"] == "emergency_dockyard":
                if start[2] != DOCKYARD_INITIAL or work["ready"] != start[0] + 1:
                    raise ValueError("Emergency dockyard work is available in the next owning Initial Phase.")
                segment = start[0]
            else:
                segment = naval_segment(start)
            if work["ready"] <= (start[0] if work["kind"] in GAME_TURN_SERVICE else segment):
                raise ValueError("Ship work must finish after its starting segment.")
            if "paid_calendar" in work:
                calendar = work["paid_calendar"]
                if (work["kind"] != "dockyard" or not isinstance(calendar, dict)
                        or not isinstance(calendar.get("facility"), str) or calendar["facility"] not in REPAIR_FACILITIES
                        or not valid_dockyard_date(calendar.get("start_date"))):
                    raise ValueError("Invalid saved calendar for paid dockyard work.")
            if "support" in work:
                support = work["support"]
                if (work["kind"] != "seaworthy" or not isinstance(support, dict)
                        or support.get("code") not in EMERGENCY_SUPPORT or not isinstance(support.get("unit_id"), str)
                        or not support["unit_id"] or support["unit_id"] == unit["unit_id"]):
                    raise ValueError("Invalid emergency work support ship.")
        if "naval_oiler" in unit:
            stock = unit["naval_oiler"]
            if not isinstance(stock, dict) or not 0 <= to_fraction(stock.get("fuel")) <= fuel_stock_limit(
                    stock.get("kind", "AO"), stock.get("named"), stock.get("capacity")):
                raise ValueError("Invalid saved oiler Fuel Points.")
        if "supply_marker" in unit:
            validate_supply_marker(unit["supply_marker"])
        if "collapse_check" in unit:
            validate_collapse_check(unit["collapse_check"])
        units[unit["unit_id"]] = unit
    return units


def stack_ids(units, key):
    if key is None:
        return []
    return sorted((uid for uid, unit in units.items() if unit["hex_key"] == key),
                  key=lambda uid: (units[uid]["stack_order"], uid))
