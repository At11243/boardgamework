"""R16a 8.K.3–4.c and 9.I.10 land-based Naval Spotting."""
from rules.dice import validate_roll
from rules.foundations import to_fraction
from rules.movement_sequence import NAVAL_ORDER_WINDOWS, SIDES, SPOTTING
from rules.naval_combat import naval_success

AIR_SPOTTING = "naval_air_spotting"
BANDS = {"normal": (1, 0), "extended": ("3/2", -1), "long": (2, -2)}


def validate_patrol(row):
    center, zones, band = row.get("center"), row.get("zones"), row.get("band")
    if (not isinstance(row.get("aircraft"), str) or not row["aircraft"]
            or not isinstance(center, str) or not center or not isinstance(zones, list)
            or any(not isinstance(zone, str) or not zone for zone in zones)
            or center not in zones or len(zones) != len(set(zones)) or band not in BANDS
            or type(row.get("distance")) is not int or row["distance"] < 0
            or row["distance"] + 4 > to_fraction(row.get("range")) * to_fraction(BANDS[band][0])):
        raise ValueError("Choose a sea zone with four movement points remaining for this patrol.")


def validate_air_spotting(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict):
        raise ValueError("Invalid Naval Spotting record.")
    window, site = row.get("window"), row.get("site")
    if (not isinstance(window, list) or len(window) != 3 or window[2] not in (SPOTTING, *NAVAL_ORDER_WINDOWS)
            or any(type(value) is not int or value < 0 for value in window[:2])
            or row.get("side") not in SIDES or not isinstance(site, (list, tuple))
            or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()
            or any(not isinstance(row.get(key), str) or not row[key] for key in ("aircraft", "zone", "target"))):
        raise ValueError("Record the spotting side, target, reviewed zone and operating evidence.")
    site = canonical_key(tuple(site))
    if not site or hexes is not None and site not in hexes:
        raise ValueError("The contact target must be mapped.")
    groups = row.get("groups")
    if not isinstance(groups, list) or not groups or any(not isinstance(group, str) or not group for group in groups):
        raise ValueError("Record the group IDs covered by the spotting attempt.")
    distances = row.get("distances")
    band = row.get("band")
    size = to_fraction(row.get("size"))
    reach = to_fraction(row.get("range"))
    if (band not in BANDS or size not in (to_fraction("1/2"), to_fraction(1)) or reach <= 0
            or not isinstance(distances, dict) or any(not isinstance(zone, str) or not zone or
                      type(distance) is not int or distance < 0 for zone, distance in distances.items())):
        raise ValueError("Record reviewed nonnegative sea-zone center distances and the aircraft's range and strength.")
    maximum = reach * to_fraction(BANDS[band][0])
    eligible = {zone for zone, distance in distances.items() if distance + 2 <= maximum}
    patrol = row.get("patrol")
    port, defense = row.get("port"), row.get("defense")
    if type(port) is not bool or type(defense) is not int or defense not in (0, -1, -2):
        raise ValueError("Review port status and applicable CAP/fighter or radar adjustment.")
    if patrol:
        if not isinstance(patrol, dict):
            raise ValueError("Invalid Naval Spotting patrol.")
        zone, zones = patrol.get("center"), patrol.get("zones")
        if (type(patrol.get("cleared")) is not bool or zone not in distances or distances[zone] + 4 > maximum
                or not isinstance(zones, list) or any(not isinstance(item, str) for item in zones)
                or zone not in zones or len(zones) != len(set(zones))
                or row["zone"] not in zones or port and row["zone"] not in eligible or defense):
            raise ValueError("Use a reviewed patrol zone with four movement points remaining and resolve Air Cover before spotting.")
        eligible = set(zones) if port else eligible | set(zones)
    elif patrol is not None or row["zone"] not in eligible:
        raise ValueError("Naval Area Spotting requires two hexes of range beyond the target sea-zone center.")
    roll = validate_roll(row["roll"]) if row.get("roll") is not None else None
    if (roll is None) != bool(patrol and not patrol["cleared"]) or roll is not None and roll["roll_type"] != "1D10":
        raise ValueError("Roll one die for spotting unless reviewed Air Cover stopped the patrol.")
    modifier = BANDS[band][1] + (0 if patrol else int(size == 1) + defense)
    result = naval_success(roll["value"], modifier) if roll else None
    return {**row, "site": list(site), "roll": roll, "modifier": modifier, "result": result,
            "coverage": sorted(eligible), "spotted": result == "S" or bool(patrol and result == "F*" and (not port or size == 1))}


def require_attempt(prior, row):
    patrol = row.get("patrol")
    for old in prior:
        if old["side"] != row["side"] or old["aircraft"] != row["aircraft"]:
            continue
        before = old.get("patrol")
        if bool(before) != bool(patrol) or patrol and before["center"] != patrol["center"]:
            raise ValueError("An aircraft keeps the same Naval Spotting method and patrol center throughout the Player Turn.")
        if patrol and old["port"] and before.get("cleared") is False and row["port"]:
            raise ValueError("A returned patrol cannot make additional port spotting attempts.")
        if row["port"] and old["port"] and not patrol:
            raise ValueError("Each Naval Area Spotting mission may attempt one port only.")
        if old["target"] != row["target"]:
            continue
        if not patrol or row["port"] or to_fraction(row["size"]) < 1 or old["zone"] == row["zone"]:
            raise ValueError("That aircraft has already made its permitted attempt against this target.")
