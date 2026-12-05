"""Opening roster evidence and placement progress."""
from collections import defaultdict
from fractions import Fraction
from itertools import chain

from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import printed_hex_number
from rules.dice import validate_roll
from rules.coastal_artillery import emplacement_movement_reason
from rules.turn_sequence import phasing_side


AIRFIELD_MARKER_ID = "vassal:93413"
AIRFIELD_MARKER_DEFINITION = {
    "counter_category": "Marker", "unit_type": "Airfield", "unit_size": "Not applicable",
    "designation": "Airbase", "nationality": "Not applicable", "service": "Not applicable",
    "review_status": "Verified", "front_image": "assets/counters/airbase_marker.png",
    "faces": {"front": {"status": "Other", "printed_size_status": ""}},
}
PORT_BASING_CAPACITY = {"Great Port": 56, "Large Port": 23, "General Port": 12, "Small Port": 6}
NAVAL_BASING_SIZES = {"CA": 1, "CL": 1, "CLM": 1, "CVE": 1, "CVF": 1, "CVS": 1, "AO": 1,
                     "ASR": 1, "ASO": 1, "AD": 1, "ST": 1,
                     "SSF": 2, "BD": 2, "CVL": 2, "SL": 2, "BB": 3, "BC": 3, "CV": 3,
                     "LC": Fraction(1, 10), "LB": Fraction(1, 10),
                     **dict.fromkeys(("DD", "DE", "DAV", "DEF", "FAS", "GBF", "ML", "MSF", "TBF"), Fraction(1, 6))}
RIVER_UNIT_TYPES = {"River Flotilla": "RF", "River Shipping Points": "RSP"}
NAVAL_SHIPPING_POINTS = "Naval Shipping Points"
NAVAL_READINESS_LABELS = {
    "refit": "In refit",
    "refit_and_repair": "In refit and repair",
    "work_up": "In work-up",
}
MANUAL_RELEASE_RESTRICTIONS = {
    "hungarian_home_reserve": "Hungarian home reserve movement is locked pending manual adjudication of release.",
    "rastenburg_garrison": "The Rastenburg garrison cannot move unless the OB releases it or Soviet forces are within three hexes after Aug I 1941. Release is adjudicated manually (German OB v1.7, printed p. 7 / PDF p. 8).",
}

OPENING_STAGES = {
    2: "Fortifications",
    3: "Fixed Allied deployment",
    4: "Fixed Axis deployment",
    5: "Remaining Allied ground and air",
    6: "Remaining Axis deployment",
    "ur": "Soviet fortified regions",
    7: "Allied naval deployment",
    "complete": "Setup reviewed",
}


def opening_step(row):
    if row.get("fortified_region"):
        return "ur"
    if "setup_step" in row:
        return row["setup_step"]
    if row.get("counter_spec", {}).get("category") == "Naval unit":
        return 6 if row.get("side") == "axis" else 7
    return 4 if row.get("side") == "axis" else 3


def fortified_region_result(roll, group):
    """Soviet OB v1.7 p. 10 and Charts v1.6 p. 11."""
    roll = validate_roll(roll)
    if roll["roll_type"] != "1D10" or group not in ("A", "B", "C"):
        raise ValueError("A fortified region requires a 1D10 roll and a reviewed location group.")
    modifier = {"A": 3, "B": -2, "C": 1}[group]
    total = roll["value"] + modifier
    outcome = "removed" if total < 4 else "weaker" if total <= 6 else "stronger"
    return {"roll": roll, "group": group, "modifier": modifier, "total": total,
            "outcome": outcome, "infantry_srp": "1/4" if outcome == "removed" else "0"}


def validate_fortified_region_event(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("entry_id"), str) or not payload["entry_id"]:
        raise ValueError("Invalid fortified-region opening entry.")
    expected = fortified_region_result(payload.get("roll"), payload.get("group"))
    if any(payload.get(field) != value for field, value in expected.items()):
        raise ValueError("The recorded fortified-region result does not match the roll.")
    return payload


def validate_opening_state(state):
    if (not isinstance(state, dict) or state.get("stage") not in OPENING_STAGES
            or not isinstance(state.get("fortified_regions"), dict)):
        raise ValueError("Invalid campaign opening setup progress.")
    count = state.get("opening_control_hexes", 0)
    if type(count) is not int or count < 0:
        raise ValueError("Invalid opening control hex count.")
    for entry_id, result in state["fortified_regions"].items():
        if validate_fortified_region_event(result)["entry_id"] != entry_id:
            raise ValueError("A fortified-region result is assigned to the wrong opening entry.")
    return state


def opening_movement_lock_active(unit, turn):
    lock = unit.get("opening_movement_lock")
    return bool(lock and all(turn[field] == lock[field] for field in ("year", "month", "half"))
                and phasing_side(turn) == lock["side"])


def opening_movement_restriction(unit, turn, *, by_rail=False):
    if reason := emplacement_movement_reason(unit):
        return reason
    if unit.get("airfield"):
        return "An airfield stays in its setup hex."
    release = unit.get("opening_manual_release")
    if isinstance(release, str) and release in MANUAL_RELEASE_RESTRICTIONS:
        return MANUAL_RELEASE_RESTRICTIONS[release]
    if opening_movement_lock_active(unit, turn):
        return "This counter cannot move during the Soviet June II 1941 player-turn (Soviet OB v1.7, printed p. 15 / PDF p. 16)."
    if unit.get("entrained") and not by_rail:
        return "This counter is entrained. Use Railway Operations or record detraining before using ground movement."
    return ""


def opening_destinations(row):
    if row.get("fixed_hex"):
        option = {"hex": row["fixed_hex"], "reference": row["printed_hex"], "label": row.get("place", ""),
                  "require_verified_land": row.get("require_verified_land", False)}
        if "map_reference" in row:
            option["map_reference"] = row["map_reference"]
        return [option]
    return row.get("destinations", [])


def opening_destination_key(option):
    return tuple(option["hex"]) if "hex" in option else option["off_map_id"]


def on_map_location_id(kind, key):
    return f"{kind}:" + ":".join(map(str, key))


def opening_location(row, option, opening):
    """Describe a source-backed opening location."""
    category = row.get("counter_spec", {}).get("category")
    capacity = row.get("airfield_capacity")
    key = option.get("hex")
    off_map_kind = option.get("off_map_kind")
    named_ground_location = (key is None and off_map_kind in ("holding", "strategic")
                             and category in ("Ground unit", "Marker"))
    if capacity is None and category not in ("Air unit", "Naval unit") and not named_ground_location:
        return None
    if named_ground_location:
        kind = off_map_kind
    else:
        kind = "port" if category == "Naval unit" or option.get("seaplane_port") else "airbase"
    source = opening["sources"][row["source"]]
    identity = f"{kind}:{option['off_map_id']}" if key is None else on_map_location_id(kind, key)
    location = {"id": identity, "kind": kind, "name": option["label"],
                "reference": option["reference"], "hex_key": list(key) if key else None,
                "source": {"file": source["file"], "edition": source["edition"],
                           "printed_page": row["printed_page"], "pdf_page": row["pdf_page"]}}
    if capacity is not None:
        location.update(capacity=capacity, side=row.get("side", "allied"))
    return location


def opening_icon_links(opening):
    """Associate artwork hit boxes with the same on-map locations as the roster."""
    locations = set()
    for row in opening["placements"]:
        for option in opening_destinations(row):
            location = opening_location(row, option, opening)
            if location and location["hex_key"]:
                locations.add(location["id"])
    links = []
    for icon in opening.get("map_icons", []):
        key, rect = icon["hex_key"], icon["rect"]
        identity = on_map_location_id(icon["kind"], key)
        if (identity in locations and len(rect) == 4 and all(type(value) is int for value in rect)
                and min(rect[:2]) >= 0 and min(rect[2:]) > 0):
            links.append((identity, key[0], tuple(rect)))
    return links


def opening_counter(row, definitions):
    """Recheck the reviewed face of the explicit artwork candidate."""
    type_id = row.get("counter_type_id")
    definition = AIRFIELD_MARKER_DEFINITION if type_id == AIRFIELD_MARKER_ID else definitions.get(type_id, {})
    active_face = row.get("starting_face", "front")
    image_path = definition.get(f"{active_face}_image")
    if not image_path:
        return None, "The candidate counter definition or starting-face image is missing."
    counter = {"type_id": type_id, "name": row["unit"], "image_path": image_path,
               "active_face": active_face, "category": definition.get("counter_category")}
    if not opening_destinations(row):
        return counter, ""
    conditions = row.get("starting_conditions") or {}
    if "opening_manual_release" in conditions:
        release = conditions["opening_manual_release"]
        hungarian_home_reserve = (release == "hungarian_home_reserve" and row.get("source") == "minor_axis"
                                  and definition.get("nationality") == "Hungary")
        rastenburg_garrison = (release == "rastenburg_garrison" and row.get("source") == "axis"
                               and type_id == "vassal:133:237413")
        if counter["category"] != "Ground unit" or not (hungarian_home_reserve or rastenburg_garrison):
            return counter, "The manual movement release must match a supported opening garrison or reserve."
    if "naval_readiness" in conditions:
        readiness = conditions["naval_readiness"]
        if (counter["category"] != "Naval unit" or not isinstance(readiness, str)
                or readiness not in NAVAL_READINESS_LABELS):
            return counter, "The opening naval condition needs a supported status on a naval counter."
    capacity = row.get("airfield_capacity")
    if type_id == AIRFIELD_MARKER_ID or capacity is not None:
        if (type_id != AIRFIELD_MARKER_ID or active_face != "front" or type(capacity) is not int
                or capacity <= 0 or not row.get("fixed_hex")):
            return counter, "The airfield needs the reviewed marker and a fixed hex with a printed capacity."

    spec = row.get("counter_spec") or {}
    category = spec.get("category", "Ground unit")
    service = spec.get("service", "Red Army")
    face = definition.get("faces", {}).get(active_face, {})
    ratings_group = {"Naval unit": "naval", "Air unit": "aircraft"}.get(category, "ground")
    ratings = definition.get(ratings_group, {}).get(active_face, {})
    unit_type = face.get("unit_type_override") or definition.get("unit_type")
    unit_size = face.get("unit_size_override") or definition.get("unit_size")
    designation = face.get("printed_designation") or definition.get("designation", "")
    designation = designation.removeprefix(f"{unit_type} {unit_size} ")
    identity = (unit_type, unit_size, designation, face.get("printed_size_status"), face.get("status"))
    expected_descriptors = ()
    if spec:
        expected_identity = (spec["type"], spec["size"], row["designation"], spec["printed_size"], spec["status"])
        expected_ratings = spec.get("ratings", {})
        expected_descriptors = spec.get("descriptors", ())
    elif row.get("unit_kind") == "corps_hq":
        expected_identity = ("Corps HQ", "Corps", row["designation"], "XXX", "Other")
        expected_ratings = {"format": "Movement only", "movement": "6", "printed_rating": "6"}
    else:
        expected_identity = ("Infantry", "Division", row["designation"], "XX", "Full strength")
        expected_ratings = {"format": "Combined combat strength / movement", "combat_strength": row["strength"],
                            "movement": "6", "printed_symbol_rating": row.get("symbol_rating", "")}
    front_review = row.get("reviewed_starting_front") or {}
    reviewed_front = (active_face == "front" and definition.get("review_status") == "In progress"
                      and front_review.get("image") == image_path and bool(front_review.get("evidence")))
    if ((definition.get("review_status") != "Verified" and not reviewed_front)
            or definition.get("nationality") != spec.get("nationality", "Soviet Union")
            or definition.get("service") != service
            or definition.get("counter_category") != category
            or (active_face == "back" and definition.get("back_appearance") != "Printed image")
            or identity != expected_identity
            or set(face.get("descriptors", ())) != set(expected_descriptors)
            or any(ratings.get(field, "") != expected for field, expected in expected_ratings.items())):
        return counter, f"The reviewed {active_face} face no longer agrees with the printed unit and ratings."
    if type_id != AIRFIELD_MARKER_ID and not reviewed_front:
        counter["face_assignment"] = {field: definition.get(field) for field in (
            "front_image", "back_image", "back_appearance", "blank_back_color",
        )}
    return counter, ""


def opening_airbase_capacity(option, occupants):
    capacity = option.get("air_capacity")
    if type(capacity) is not int or capacity <= 0:
        return None, "The airbase needs a capacity established by the setup source."
    if airfield_id := option.get("airfield_entry_id"):
        if not any(unit.get("opening_entry_id") == airfield_id and unit["type_id"] == AIRFIELD_MARKER_ID
                   and unit.get("airfield", {}).get("capacity") == capacity for unit in occupants):
            return None, "Place the fixed opening airfield counter here before assigning its aircraft."
    return capacity, ""


def setup_location_instances(location, units, definitions):
    if location["kind"] in ("holding", "strategic"):
        return [unit for unit in units.values()
                if (unit.get("off_map_location") or {}).get("id") == location["id"]]
    occupants = []
    category = "Air unit" if location["kind"] == "airbase" else "Naval unit"
    for unit in units.values():
        saved_category = ("Air unit" if "air_base" in unit else
                          "Naval unit" if "naval_home_port" in unit else None)
        unit_category = definitions.get(unit["type_id"], {}).get("counter_category", saved_category)
        base = unit.get("air_base")
        if location["kind"] == "port" and unit_category == "Air unit":
            if base and base["id"] == location["id"]:
                occupants.append(unit)
            continue
        if unit_category != category:
            continue
        if location["kind"] == "airbase":
            if base is not None and base["id"] == location["id"]:
                occupants.append(unit)
            elif base is None and location["hex_key"] and unit["hex_key"] == tuple(location["hex_key"]):
                occupants.append(unit)
        elif location["hex_key"]:
            if unit["hex_key"] == tuple(location["hex_key"]):
                occupants.append(unit)
        elif (unit.get("off_map_location") or {}).get("id") == location["id"]:
            occupants.append(unit)
    return occupants


def opening_seaplane_basing(properties, definition, active_face):
    """Check the naval-facility port route for a reviewed flying boat or amphibian."""
    code = definition.get("aircraft", {}).get(active_face, {}).get("capacity_code") or ""
    if definition.get("counter_category") != "Air unit" or not {"F", "Q"}.intersection(code):
        return "Review", "This port assignment requires a reviewed Code F or Code Q aircraft."
    port = properties.get("port") or {}
    if (not properties.get("port_component_verification_source") or port.get("type") not in PORT_BASING_CAPACITY
            or port.get("facilities") != "Present"):
        return "Review", "This assignment requires a map-verified port with a naval facility."
    return "Ready", "This aircraft uses the port facility and leaves city airbase capacity available (R16a 5.B.4.f, n)."


def opening_river_basing(properties, entries):
    """Apply the separate river stacking limit to an OB-assigned opening port."""
    port = properties.get("port") or {}
    if port.get("type") not in PORT_BASING_CAPACITY or not properties.get("port_component_verification_source"):
        return "Review", "This river-unit placement needs a port confirmed against the map artwork."

    total = 0
    for entry in entries:
        definition = entry["definition"]
        river_code = RIVER_UNIT_TYPES.get(definition.get("unit_type"))
        if river_code is None:
            continue
        face = definition.get("naval", {}).get(entry["active_face"], {})
        if face.get("ship_type") != river_code:
            return "Review", "A river counter in this hex needs a matching river-unit face."
        if river_code == "RF":
            total += 1
        else:
            capacity = face.get("capacity_code")
            if capacity not in ("1", "2", "3", "4", "5"):
                return "Review", "An RSP counter in this hex needs a confirmed number of shipping points."
            total += int(capacity)

    reason = (f"River stacking after placement is {total} of 5 flotillas and RSPs combined. "
              "They use no ground stacking points (R16a 14.H.4, printed p. 106 / PDF p. 108).")
    return ("Ready" if total <= 5 else "Review"), reason


def port_basing_entry(definition, active_face, unit):
    return {"definition": definition, "active_face": active_face,
            "work_kind": (unit.get("naval_port_work") or {}).get("kind"),
            "naval_readiness": unit.get("naval_readiness")}


def opening_port_basing(properties, entries, *, capacity_override=None):
    """Check normal in-port naval setup under R16a 4.C.8 and C16 printed/PDF p10."""
    port = properties.get("port") or {}
    capacity = PORT_BASING_CAPACITY.get(port.get("type"))
    if capacity is None or not properties.get("port_component_verification_source"):
        return "Review", "This placement needs a port confirmed against the map artwork."
    if capacity_override is not None:
        capacity = capacity_override

    total = Fraction()
    for entry in entries:
        definition = entry["definition"]
        if (definition.get("counter_category") != "Naval unit"
                or definition.get("unit_type") in RIVER_UNIT_TYPES):
            continue
        if (entry.get("work_kind") in {"dockyard", "fuel_damage", "emergency_dockyard", "seaworthy"}
                or entry.get("naval_readiness") in {"refit", "refit_and_repair"}):
            continue
        face = definition.get("naval", {}).get(entry["active_face"], {})
        if definition.get("unit_type") == NAVAL_SHIPPING_POINTS:
            count = face.get("capacity_code")
            count = count.removesuffix("D") if isinstance(count, str) else ""
            if (face.get("ship_type") != "NSP" or not count.isascii() or not count.isdecimal() or int(count) <= 0):
                return "Review", "An NSP counter in this port needs a confirmed number of shipping points."
            total += Fraction(int(count), 10)
            continue
        points = NAVAL_BASING_SIZES.get(face.get("ship_type"))
        if definition.get("review_status") != "Verified" or points is None:
            return "Review", "A naval counter in this port needs a reviewed basing size."
        total += points

    if port.get("anchorage") == "Present":
        return "Ready", "The printed anchorage has unlimited basing (R16a 4.C.8, printed p. 22 / PDF p. 24)."
    reason = f"Basing after placement is {total} of {capacity} SP (C16 Port Capacity Chart, printed/PDF p. 10)."
    return ("Ready" if total <= capacity else "Prohibited"), reason


def opening_progress(row, units, history):
    """Applied place snapshots also cover counters subsequently moved or removed."""
    placements = (entry["after"] for entry in history["entries"][:history["cursor"]]
                  if entry["kind"] == "place")
    types = {row.get("counter_type_id"), *row.get("alternate_type_ids", ())}
    other_opening_hexes = {tuple(key) for key in row.get("same_type_other_hexes", ())}
    legacy_instance = False
    for unit in chain(units.values(), placements):
        if unit.get("opening_entry_id") == row["id"]:
            return "Placed"
        if unit["type_id"] in types and not unit.get("opening_entry_id"):
            base = (unit.get("air_base") or {}).get("hex_key") or unit.get("hex_key")
            if tuple(base or ()) not in other_opening_hexes:
                legacy_instance = True
    if legacy_instance:
        return "This unit already has a campaign instance or applied placement. Review it in History."
    return ""


def review_opening(opening, records):
    by_name, by_reference = defaultdict(list), defaultdict(list)
    verified = set()
    for record in records:
        props = record["properties"]
        key = record["key"]
        if props.get("review_status") == "Verified":
            verified.add(tuple(key))
        settlement = props.get("settlement") or {}
        name = settlement.get("name", "").strip().casefold()
        if name:
            by_name[name].append(key)
        region = next((r for r in barbarossa_grids.get(key[0], {}).get("regions", [])
                       if r["name"] == key[1]), None)
        if region:
            sector = key[1].split("-")[-1]
            reference = f"{sector}:{printed_hex_number(region, key[2], key[3])}"
            by_reference[reference.casefold()].append(key)

    report = []
    for row in opening["placements"]:
        name = row.get("place", "").strip().casefold()
        by_place = by_name.get(name, []) if name else []
        by_hex = by_reference.get(row.get("printed_hex", "").casefold(), [])
        common = [key for key in by_place if key in by_hex]
        if name and row.get("printed_hex"):
            status = "matched" if len(common) == 1 else "review"
        else:
            common = by_place or by_hex
            status = "matched" if len(common) == 1 else "review"
        if status == "matched" and tuple(common[0]) not in verified:
            status = "review"
        if row.get("approximate") or row.get("placement_choice"):
            status = "review"
        report.append({"id": row["id"], "location_status": status,
                       "name_candidates": by_place, "reference_candidates": by_hex,
                       "matched_hex": common[0] if status == "matched" else None})
    return report
