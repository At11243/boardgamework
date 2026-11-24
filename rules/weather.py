"""TSWW Weather Determination & Climate Progression (G01).

Sources:
- R16a 3.A-B (printed pp13-17 / PDF pp15-19)
- C16 pp29-31 (Weather Charts Part 1-2, Turn & Weather Display)
- Note: R16a 3.A.6.a says variable sea condition Calm/Stormy -> Rough on 1 or 10,
  while C16 p31 says 9 or 10. R16a governs per SRC-01.
"""
from copy import deepcopy
import re

from .foundations import decision_result, source_locator

WEATHER_SOURCE = source_locator("R16a", "3.A", printed_page=13, pdf_page=15)
FREEZING_SOURCE = source_locator("R16a", "3.A.8.b", printed_page=14, pdf_page=16)
ARCTIC_SOURCE = source_locator("R16a", "3.B", printed_page=15, pdf_page=17)
CHART_29_SOURCE = source_locator("C16", "Weather Charts Part 1", printed_page=29, pdf_page=29)
CHART_30_SOURCE = source_locator("C16", "Weather Charts Part 2", printed_page=30, pdf_page=30)

CLIMATE_ZONES = {
    "A": "Arctic",
    "SA": "Sub Arctic",
    "CC": "Continental Cold",
    "GP": "German Plain",
    "ST": "Steppe",
    "HC": "High Continental",
    "CD": "Cold Desert",
    "MW": "Mediterranean Wet",
    "NW": "North Africa Wet",
}

# R16a 3.A.8.b.i: terrain freezing applies in CC, ST, A, and SA.
FREEZING_TERRAIN_ZONES = ("CC", "ST", "A", "SA")
ARCTIC_ZONES = ("A", "SA")

# C16 p29 Temperature Chart: rows 1 (<=1) .. 10 (>=10), columns Jan..Dec.
TEMPERATURE_TABLE = {
    1: ("F", "F", "F", "F", "F", "F", "F", "F", "F", "F", "F", "F"),
    2: ("F", "F", "F", "F", "F", "C", "C", "C", "C", "F", "F", "F"),
    3: ("F", "F", "F", "F", "C", "C", "C", "C", "C", "C", "F", "F"),
    4: ("F", "F", "C", "C", "C", "C", "H", "C", "C", "C", "C", "F"),
    5: ("F", "C", "C", "C", "C", "H", "H", "H", "H", "C", "C", "C"),
    6: ("C", "C", "C", "C", "H", "H", "H", "H", "H", "H", "C", "C"),
    7: ("C", "C", "C", "C", "H", "H", "H", "H", "H", "H", "C", "C"),
    8: ("C", "C", "C", "H", "H", "H", "H", "H", "H", "H", "H", "C"),
    9: ("C", "C", "H", "H", "H", "H", "H", "H", "H", "H", "H", "C"),
    10: ("H", "H", "H", "H", "H", "H", "H", "H", "H", "H", "H", "H"),
}

# C16 p29 Temperature Climate Zone DRM.
TEMPERATURE_ZONE_DRM = {
    "HC": 1,
    "NW": 3,
    "MW": 2,
    "CD": -1,
    "GP": 0,
    "ST": -1,
    "CC": -2,
    "SA": -3,
    "A": -4,
}

# C16 p30 Weather Conditions Chart: rows 1 (<=1) .. 10 (>=10), columns Jan..Dec.
WEATHER_TABLE = {
    1: ("G", "G", "G", "G", "G", "G", "G", "G", "G", "G", "G", "G"),
    2: ("G", "G", "G", "G", "G", "G", "G", "G", "G", "G", "G", "G"),
    3: ("P", "G", "G", "G", "G", "G", "G", "G", "G", "G", "G", "P"),
    4: ("P", "P", "P", "G", "G", "G", "G", "G", "G", "G", "P", "P"),
    5: ("P", "P", "P", "P", "G", "G", "G", "G", "G", "P", "P", "P"),
    6: ("P", "P", "P", "P", "P", "P", "G", "G", "P", "P", "P", "P"),
    7: ("P", "P", "P", "P", "P", "P", "P", "P", "P", "P", "P", "P"),
    8: ("P", "P", "P", "P", "P", "P", "P", "P", "P", "P", "P", "P"),
    9: ("S", "S", "P", "P", "P", "P", "P", "P", "P", "P", "S", "S"),
    10: ("S", "S", "S", "S", "S", "S", "S", "S", "S", "S", "S", "S"),
}

# C16 p30 Weather Chart Climate Zone DRM (Jan..Dec).
WEATHER_ZONE_DRM = {
    "HC": (1, 0, 1, 1, 1, -3, -3, -3, -2, 0, 0, 1),
    "NW": (0, 1, 1, -1, -1, 0, 0, -1, -1, 0, 0, 0),
    "MW": (0, 2, 2, 1, 0, 2, 0, 0, 0, 0, 1, 1),
    "CD": (1, 2, 2, 1, 0, -1, -2, -2, -1, 0, 0, 0),
    "GP": (-2, 0, -1, -3, -3, -3, -4, -4, -4, -1, -1, 0),
    "ST": (0, 2, 2, 2, 0, 0, 0, 0, 0, 0, 0, 0),
    "CC": (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    "SA": (0, -1, 1, -2, -1, 0, 0, -1, 0, 0, 0, 0),
    "A": (2, 3, 4, 3, 2, 3, 3, 1, 1, 1, 1, 2),
}

# C16 p29 Sea Conditions Chart.
SEA_CONDITIONS_TABLE = {
    ("G", "H"): "Calm",
    ("P", "H"): "Rough",
    ("S", "H"): "Stormy",
    ("G", "C"): "Calm",
    ("P", "C"): "Rough",
    ("S", "C"): "Stormy",
    ("G", "F"): "Rough",
    ("P", "F"): "Rough",
    ("S", "F"): "Stormy",
}

WEATHER_LABELS = {"G": "Good", "P": "Poor", "S": "Severe"}
TEMPERATURE_LABELS = {"H": "Hot", "C": "Cool", "F": "Freezing"}


def _validate_die_face(face):
    if type(face) is not int or not 0 <= face <= 9:
        raise ValueError("Die face must be an integer digit from 0 to 9.")
    return face or 10


def _validate_month(month):
    if type(month) is not int or not 1 <= month <= 12:
        raise ValueError("Month must be an integer from 1 to 12.")


def parse_climate_zone_parts(zone_text):
    """Return (parent_code, subzone_code) e.g. 'SA18' -> ('SA', 'SA18'), 'CC' -> ('CC', None)."""
    if not isinstance(zone_text, str):
        return None, None
    cleaned = zone_text.strip().upper()
    if not cleaned:
        return None, None
    match = re.fullmatch(r"(SA|CC|GP|ST|HC|CD|MW|NW|A)(\d+)?", cleaned)
    if not match:
        return None, None
    parent = match.group(1)
    subzone = cleaned if match.group(2) is not None else None
    return parent, subzone


def parse_climate_zone(zone_text):
    """Extract the parent Climate Zone code (e.g. 'SA18' -> 'SA') or return None."""
    return parse_climate_zone_parts(zone_text)[0]


def lookup_temperature(month, die_face, zone_code):
    _validate_month(month)
    if zone_code not in CLIMATE_ZONES:
        raise ValueError(f"Unknown Climate Zone: {zone_code}")
    raw = _validate_die_face(die_face)
    modified = max(1, min(10, raw + TEMPERATURE_ZONE_DRM[zone_code]))
    return TEMPERATURE_TABLE[modified][month - 1]


def lookup_weather_condition(month, die_face, zone_code):
    _validate_month(month)
    if zone_code not in CLIMATE_ZONES:
        raise ValueError(f"Unknown Climate Zone: {zone_code}")
    raw = _validate_die_face(die_face)
    drm = WEATHER_ZONE_DRM[zone_code][month - 1]
    modified = max(1, min(10, raw + drm))
    return WEATHER_TABLE[modified][month - 1]


def lookup_sea_condition(weather, temperature):
    if (weather, temperature) not in SEA_CONDITIONS_TABLE:
        raise ValueError(f"Invalid weather/temperature pair: {(weather, temperature)}")
    return SEA_CONDITIONS_TABLE[(weather, temperature)]

def subzone_weather_variation(parent_weather, die_face):
    """R16a 3.A.7: 1D10 local subzone weather condition check (not temperature).

    - Good or Severe becomes Poor on 1 or 10.
    - Poor becomes Good on 1, or Severe on 10.
    """
    if parent_weather not in WEATHER_LABELS:
        raise ValueError(f"Invalid parent weather condition: {parent_weather}")
    die = _validate_die_face(die_face)
    if parent_weather in ("G", "S"):
        return "P" if die in (1, 10) else parent_weather
    if die == 1:
        return "G"
    if die == 10:
        return "S"
    return "P"

def subzone_sea_variation(parent_sea_condition, die_face):
    """R16a 3.A.6: 1D10 local subzone sea condition check for first entering NTG.

    Note: R16a 3.A.6.a uses 1 or 10 for Calm/Stormy -> Rough (C16 p31 says 9 or 10).
    """
    if parent_sea_condition not in ("Calm", "Rough", "Stormy"):
        raise ValueError(f"Invalid parent sea condition: {parent_sea_condition}")
    die = _validate_die_face(die_face)
    if parent_sea_condition in ("Calm", "Stormy"):
        return "Rough" if die in (1, 10) else parent_sea_condition
    if die == 1:
        return "Calm"
    if die == 10:
        return "Stormy"
    return "Rough"


def _empty_zone_record():
    return {
        "weather": None,
        "temperature": None,
        "sea_condition": None,
        "snow": False,
        "mud": False,
        "flooding": False,
        "flood_turns_remaining": 0,
        "frozen_tier": 0,
        "consecutive_freezing": 0,
        "consecutive_non_freezing": 0,
        "consecutive_severe_unfrozen": 0,
        "consecutive_wet_after_good": 0,
        "prev_weather": None,
        "prev_had_snow": False,
    }


def default_weather_state():
    return {
        "version": 1,
        "last_roll": None,
        "zones": {},
        "subzones" : {},
    }


def validate_weather_state(state):
    if not isinstance(state, dict) or state.get("version") != 1:
        raise ValueError("Invalid weather state.")
    zones = state.get("zones")
    if not isinstance(zones, dict):
        raise ValueError("Weather state zones must be a dictionary.")
    for code, rec in zones.items():
        if code not in CLIMATE_ZONES or not isinstance(rec, dict):
            raise ValueError(f"Invalid weather zone record: {code}")
        if rec.get("weather") not in (None, "G", "P", "S"):
            raise ValueError(f"Invalid weather condition for {code}.")
        if rec.get("temperature") not in (None, "H", "C", "F"):
            raise ValueError(f"Invalid temperature for {code}.")
        if rec.get("sea_condition") not in (None, "Calm", "Rough", "Stormy"):
            raise ValueError(f"Invalid sea condition for {code}.")
        for flag in ("snow", "mud", "flooding", "prev_had_snow"):
            if type(rec.get(flag)) is not bool:
                raise ValueError(f"Invalid boolean flag '{flag}' for {code}.")
        for count_field in (
            "flood_turns_remaining",
            "frozen_tier",
            "consecutive_freezing",
            "consecutive_non_freezing",
            "consecutive_severe_unfrozen",
            "consecutive_wet_after_good",
        ):
            val = rec.get(count_field)
            if type(val) is not int or val < 0:
                raise ValueError(f"Invalid counter '{count_field}' for {code}.")

    subzones = state.get("subzones", {})
    if not isinstance(subzones, dict):
        raise ValueError("Weather state subzones must be a dictionary.")
    for sub_code, srec in subzones.items():
        parent, parsed_sub = parse_climate_zone_parts(sub_code)
        if parent is None or parsed_sub != sub_code or not isinstance(srec, dict):
            raise ValueError(f"Invalid weather subzone record: {sub_code}")
        if srec.get("weather") not in ("G", "P", "S"):
            raise ValueError(f"Invalid weather condition for subzone {sub_code}.")
        if srec.get("sea_condition") not in ("Calm", "Rough", "Stormy"):
            raise ValueError(f"Invalid sea condition for subzone {sub_code}.")
    result = deepcopy(state)
    result.setdefault("subzones", {})
    return result


def advance_weather_state(prev_state, month, *, faces, roll_id=None):
    """Apply R16a 3.A.4 & 3.A.8 weather determination across all 9 Climate Zones.

    faces: [tens_die, ones_die], each digit 0..9 (0 = 10).
    Per 3.A.4: 'tens' die determines Temperature; 'ones' die determines Weather Condition.
    """
    _validate_month(month)
    prev_state = validate_weather_state(prev_state)
    if not isinstance(faces, (list, tuple)) or len(faces) != 2:
        raise ValueError("Weather determination requires 2D10 faces [tens, ones].")
    temp_face, weather_face = faces[0], faces[1]
    _validate_die_face(temp_face)
    _validate_die_face(weather_face)

    next_zones = {}
    for code in CLIMATE_ZONES:
        old = prev_state["zones"].get(code, _empty_zone_record())
        weather = lookup_weather_condition(month, weather_face, code)
        temperature = lookup_temperature(month, temp_face, code)
        sea_condition = lookup_sea_condition(weather, temperature)

        prev_frozen_tier = old["frozen_tier"]
        prev_had_snow = old["snow"]
        prev_weather = old["weather"]

        # 3.A.8.b Freezing & Thawing
        thawed_this_turn = False
        if temperature == "F":
            consec_f = old["consecutive_freezing"] + 1
            consec_nf = 0
            if code in FREEZING_TERRAIN_ZONES:
                if consec_f >= 3:
                    frozen_tier = 2
                elif consec_f == 2:
                    frozen_tier = max(prev_frozen_tier, 1)
                else:
                    frozen_tier = prev_frozen_tier
            else:
                frozen_tier = prev_frozen_tier
        else:
            consec_f = 0
            consec_nf = old["consecutive_non_freezing"] + 1
            if prev_frozen_tier > 0 and consec_nf >= 2:
                frozen_tier = 0
                thawed_this_turn = True
            else:
                frozen_tier = prev_frozen_tier

        # 3.A.8.a Snow
        if temperature == "F" and weather in ("P", "S"):
            snow = True
        elif prev_had_snow and (temperature == "F" or frozen_tier > 0):
            snow = True
        else:
            snow = False

        # 3.A.8.c Flooding
        remaining_flood = max(0, old["flood_turns_remaining"] - 1)
        if frozen_tier == 0 and weather == "S":
            consec_severe_unfrozen = old["consecutive_severe_unfrozen"] + 1
        else:
            consec_severe_unfrozen = 0
        if consec_severe_unfrozen >= 3:
            remaining_flood = max(remaining_flood, 2)
        if prev_had_snow and not snow and not thawed_this_turn:
            # 3.A.8.c.ii Melting snow (unfrozen ground) floods for 1 game turn
            remaining_flood = max(remaining_flood, 1)
        if thawed_this_turn:
            # 3.A.8.c.iii Thawing floods for 2 game turns
            remaining_flood = max(remaining_flood, 2)
        flooding = remaining_flood > 0

        # 3.A.8.d Mud
        if weather == "G" or temperature == "F":
            consec_wet_after_good = 0
            mud_from_rain = False
        else:
            if prev_weather == "G" or old["consecutive_wet_after_good"] > 0:
                consec_wet_after_good = old["consecutive_wet_after_good"] + 1
            else:
                consec_wet_after_good = 0
            mud_from_rain = consec_wet_after_good >= 2
        mud = mud_from_rain or flooding

        next_zones[code] = {
            "weather": weather,
            "temperature": temperature,
            "sea_condition": sea_condition,
            "snow": snow,
            "mud": mud,
            "flooding": flooding,
            "flood_turns_remaining": remaining_flood,
            "frozen_tier": frozen_tier,
            "consecutive_freezing": consec_f,
            "consecutive_non_freezing": consec_nf,
            "consecutive_severe_unfrozen": consec_severe_unfrozen,
            "consecutive_wet_after_good": consec_wet_after_good,
            "prev_weather": prev_weather,
            "prev_had_snow": prev_had_snow,
        }

    return {
        "version": 1,
        "last_roll": {
            "roll_id": roll_id,
            "month": month,
            "temperature_die": temp_face or 10,
            "weather_die": weather_face or 10,
            "faces": [temp_face, weather_face],
            "subzones" : {},
        },
        "zones": next_zones,
        "subzones" : {},
    }


def hex_weather_status(hex_properties, weather_state):
    """Evaluate current-turn weather effects for one hex (returns insufficient_information if unmapped)."""
    sources = [WEATHER_SOURCE, FREEZING_SOURCE, ARCTIC_SOURCE, CHART_29_SOURCE, CHART_30_SOURCE]
    if not isinstance(hex_properties, dict):
        return decision_result(
            "insufficient_information",
            "Hex metadata is not recorded; cannot determine Climate Zone.",
            sources=sources,
        )
    zone_raw = hex_properties.get("weather_zone", "")
    zone_code = parse_climate_zone(zone_raw)
    if zone_code is None:
        return decision_result(
            "insufficient_information",
            f"Hex Climate Zone is unknown or unmapped ({zone_raw or 'blank'}).",
            inputs={"weather_zone": zone_raw},
            sources=sources,
        )
    weather_state = validate_weather_state(weather_state)
    zone_rec = weather_state["zones"].get(zone_code)
    if not zone_rec or zone_rec["weather"] is None:
        return decision_result(
            "insufficient_information",
            f"Weather has not been rolled yet for this Game Turn (Zone {zone_code}).",
            inputs={"weather_zone": zone_code},
            sources=sources,
        )

    w_label = WEATHER_LABELS[zone_rec["weather"]]
    t_label = TEMPERATURE_LABELS[zone_rec["temperature"]]
    flags = []
    if zone_rec["snow"]:
        flags.append("Snow")
    if zone_rec["mud"]:
        flags.append("Mud")
    if zone_rec["flooding"]:
        flags.append(f"Flooding ({zone_rec['flood_turns_remaining']} turn(s))")
    if zone_rec["frozen_tier"] == 1:
        flags.append("Swamps/Waterways Frozen")
    elif zone_rec["frozen_tier"] >= 2:
        flags.append("Rivers/Lakes/Swamps Frozen")

    combat_drm = -2 if zone_rec["temperature"] == "F" else 0
    arctic = zone_code in ARCTIC_ZONES
    summary = f"Zone {zone_code} ({CLIMATE_ZONES[zone_code]}): {w_label}, {t_label}, Sea: {zone_rec['sea_condition']}"
    if flags:
        summary += " | " + ", ".join(flags)

    return decision_result(
        "allowed",
        summary,
        value={
            "zone": zone_code,
            "weather": zone_rec["weather"],
            "temperature": zone_rec["temperature"],
            "sea_condition": zone_rec["sea_condition"],
            "snow": zone_rec["snow"],
            "mud": zone_rec["mud"],
            "flooding": zone_rec["flooding"],
            "frozen_tier": zone_rec["frozen_tier"],
            "combat_drm": combat_drm,
            "arctic_restrictions": arctic,
        },
        inputs={"weather_zone": zone_raw},
        sources=sources,
    )

def roll_subzone_weather(weather_state, subzone_code, *, die_face, roll_id=None):
    """Apply R16a 3.A.7 1D10 local weather variation for one numbered subzone this turn."""
    weather_state = validate_weather_state(weather_state)
    parent_code, parsed_sub = parse_climate_zone_parts(subzone_code)
    if parent_code is None or parsed_sub is None:
        raise ValueError(f"'{subzone_code}' is not a valid numbered subzone (e.g. CC1, SA18).")
    parent_rec = weather_state["zones"].get(parent_code)
    if not parent_rec or parent_rec["weather"] is None:
        raise ValueError("Roll Game Turn Weather before rolling subzone variations.")
    if parsed_sub in weather_state["subzones"]:
        raise ValueError(f"Subzone {parsed_sub} weather was already rolled for this Game Turn.")

    varied_weather = subzone_weather_variation(parent_rec["weather"], die_face)
    varied_sea = lookup_sea_condition(varied_weather, parent_rec["temperature"])

    updated = deepcopy(weather_state)
    updated["subzones"][parsed_sub] = {
        "parent": parent_code,
        "weather": varied_weather,
        "sea_condition": varied_sea,
        "die_value": _validate_die_face(die_face),
        "roll_id": roll_id,
    }
    return updated


def hex_weather_status(hex_properties, weather_state):
    """Evaluate current-turn weather effects for one hex (supports parent zones and subzones)."""
    sources = [WEATHER_SOURCE, FREEZING_SOURCE, ARCTIC_SOURCE, CHART_29_SOURCE, CHART_30_SOURCE]
    if not isinstance(hex_properties, dict):
        return decision_result(
            "insufficient_information",
            "Hex metadata is not recorded; cannot determine Climate Zone.",
            sources=sources,
        )
    zone_raw = hex_properties.get("weather_zone", "")
    zone_code, subzone_code = parse_climate_zone_parts(zone_raw)
    if zone_code is None:
        return decision_result(
            "insufficient_information",
            f"Hex Climate Zone is unknown or unmapped ({zone_raw or 'blank'}).",
            inputs={"weather_zone": zone_raw},
            sources=sources,
        )
    weather_state = validate_weather_state(weather_state)
    zone_rec = weather_state["zones"].get(zone_code)
    if not zone_rec or zone_rec["weather"] is None:
        return decision_result(
            "insufficient_information",
            f"Weather has not been rolled yet for this Game Turn (Zone {zone_raw}).",
            inputs={"weather_zone": zone_raw},
            sources=sources,
        )

    sub_rec = weather_state.get("subzones", {}).get(subzone_code) if subzone_code else None
    effective_weather = sub_rec["weather"] if sub_rec else zone_rec["weather"]
    effective_sea = sub_rec["sea_condition"] if sub_rec else zone_rec["sea_condition"]

    w_label = WEATHER_LABELS[effective_weather]
    t_label = TEMPERATURE_LABELS[zone_rec["temperature"]]
    flags = []
    if zone_rec["snow"]:
        flags.append("Snow")
    if zone_rec["mud"]:
        flags.append("Mud")
    if zone_rec["flooding"]:
        flags.append(f"Flooding ({zone_rec['flood_turns_remaining']} turn(s))")
    if zone_rec["frozen_tier"] == 1:
        flags.append("Swamps/Waterways Frozen")
    elif zone_rec["frozen_tier"] >= 2:
        flags.append("Rivers/Lakes/Swamps Frozen")

    manual_checks = []
    zone_display = f"Subzone {subzone_code} ({CLIMATE_ZONES[zone_code]})" if subzone_code else f"Zone {zone_code} ({CLIMATE_ZONES[zone_code]})"
    if sub_rec:
        flags.append(f"Subzone 1D10={sub_rec['die_value']}")
    elif subzone_code:
        manual_checks.append(
            f"Subzone {subzone_code}: optional 1D10 local weather check (R16a 3.A.7) not rolled (using parent {zone_code})."
        )

    combat_drm = -2 if zone_rec["temperature"] == "F" else 0
    arctic = zone_code in ARCTIC_ZONES
    summary = f"{zone_display}: {w_label}, {t_label}, Sea: {effective_sea}"
    if flags:
        summary += " | " + ", ".join(flags)

    return decision_result(
        "allowed",
        summary,
        value={
            "zone": zone_code,
            "subzone": subzone_code,
            "subzone_rolled": bool(sub_rec),
            "weather": effective_weather,
            "temperature": zone_rec["temperature"],
            "sea_condition": effective_sea,
            "snow": zone_rec["snow"],
            "mud": zone_rec["mud"],
            "flooding": zone_rec["flooding"],
            "frozen_tier": zone_rec["frozen_tier"],
            "combat_drm": combat_drm,
            "arctic_restrictions": arctic,
        },
        inputs={"weather_zone": zone_raw},
        sources=sources,
        manual_checks=manual_checks,
    )