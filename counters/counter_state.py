"""Campaign counter records, independent of catalog definitions and Qt graphics."""
from fractions import Fraction
from rules.coastal_artillery import validate_emplacement_state
from rules.foundations import to_fraction
from rules.naval_ras import fuel_stock_limit
from rules.naval_service import DOCKYARD_INITIAL, EMERGENCY_SUPPORT, GAME_TURN_SERVICE, MAGAZINE_CHARGES, SERVICE_KINDS
from rules.naval_task_groups import naval_segment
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
        if key is None and "hex_key" in unit:
            location = unit.get("off_map_location")
            shipment = unit.get("naval_cargo")
            if shipment is not None:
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
                    or supply.get("status") not in GROUND_SUPPLY_STATES):
                raise ValueError("Invalid counter ground supply record.")
            if "soviet_hq" in supply:
                if supply["status"] != "Offensive":
                    raise ValueError("A Soviet HQ assignment belongs to Offensive Supply.")
                supply["soviet_hq"] = hq_supply_record(supply["soviet_hq"], canonical_key, hexes)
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
            if not isinstance(mission, dict) or mission.get("kind") not in ("transfer", "airlift", "airdrop", "interception", "escort", "cas", "airbase_attack", "infrastructure_bombing", "airborne_drop", "strategic_bombing"):
                raise ValueError("Invalid saved air mission record.")
            validate_collapse_check({"player_turn": mission.get("player_turn"), "u3_rolls": 0})
        if "naval_task_group" in unit and (not isinstance(unit["naval_task_group"], str) or not unit["naval_task_group"].strip()):
            raise ValueError("Invalid saved naval task-group identifier.")
        if "naval_hits" in unit and (type(unit["naval_hits"]) is not int or unit["naval_hits"] < 1):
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
        if "naval_emergency_required" in unit and unit["naval_emergency_required"] is not True:
            raise ValueError("Invalid saved seaworthiness requirement.")
        if "naval_fuel_repair_turns" in unit and (
                type(unit["naval_fuel_repair_turns"]) is not int or unit["naval_fuel_repair_turns"] < 1):
            raise ValueError("Invalid saved repair duration for fuel-depleted sailing.")
        if "naval_seaworthy_hits" in unit and (
                type(unit["naval_seaworthy_hits"]) is not int or unit["naval_seaworthy_hits"] != unit.get("naval_hits")):
            raise ValueError("Emergency work must match the ship's recorded hull damage.")
        if "coastal_emplacement" in unit:
            validate_emplacement_state(unit["coastal_emplacement"])
        if "naval_emergency_repair" in unit:
            repair = unit["naval_emergency_repair"]
            if (not isinstance(repair, dict) or any(type(repair.get(key)) is not int or repair[key] < 1
                                                    for key in ("original_hits", "return_by"))):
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
