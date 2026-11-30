"""Campaign counter records, independent of catalog definitions and Qt graphics."""
from fractions import Fraction
from rules.opening_setup import AIRFIELD_MARKER_ID, on_map_location_id
from rules.rail_capacity import compact_networks, valid_network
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
            if not valid_setup_location(location) or location.get("hex_key") is not None:
                raise ValueError("The off-map counter needs a named campaign location and source.")
        else:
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
