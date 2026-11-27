"""Campaign counter records, independent of catalog definitions and Qt graphics."""
from fractions import Fraction
from rules.supply import validate_collapse_check, validate_supply_marker
from rules.turn_sequence import GROUND_SUPPLY_STATES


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
        if (not isinstance(key, (list, tuple)) or len(key) != 4
                or not all(isinstance(x, str) for x in key[:2])
                or any(type(x) is not int for x in key[2:])):
            raise ValueError("Invalid counter hex key.")
        key = canonical_key(key)
        if key not in hexes:
            raise ValueError("Counter hex is missing from the campaign save.")
        unit["hex_key"] = key
        unit.setdefault("active_face", "unassigned")
        if unit["active_face"] not in ("front", "back", "unassigned"):
            raise ValueError("Invalid counter active face.")
        unit.setdefault("stack_order", len(units))
        if type(unit["stack_order"]) is not int or unit["stack_order"] < 0:
            raise ValueError("Invalid counter stack order.")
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
    return sorted((uid for uid, unit in units.items() if unit["hex_key"] == key),
                  key=lambda uid: (units[uid]["stack_order"], uid))
