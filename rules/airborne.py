"""Parachute assault capacity and disruption under R16a 10.N, pp79–80."""
from fractions import Fraction

from rules.foundations import floor_whole, to_fraction
from rules.grand_campaign_arrivals import SEPARATE_PARA_RIFLE_BRIGADES
from rules.movement import classify_ground_unit_movement, ground_unit_is_commando

AIRBORNE_PLANNING = ("initial_administration", "initial_air_and_naval_coop")
AIRBORNE_WINDOW = "movement_ground_and_air"
CRASH_WINDOWS = (AIRBORNE_WINDOW, "combat_resolution", "pursuit_movement")
AMPHIBIOUS_SURPRISE = {"assault": 3, "raid": 4, "tactical": 4}


def ground_airborne_markings(definition, face):
    """Return the verified active-face icon and markings (R16a 7.G.9)."""
    if definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit":
        return None, set()
    ground = (definition.get("ground") or {}).get(face) or {}
    details = (definition.get("faces") or {}).get(face) or {}
    return ground.get("unit_type_override") or definition.get("unit_type"), set(details.get("descriptors") or ())


def air_landing_face(definition, face):
    icon, markings = ground_airborne_markings(definition, face)
    return icon == "Air Landing" or "Air Landing" in markings


def glider_airstrip_face(definition, face):
    icon, markings = ground_airborne_markings(definition, face)
    return icon == "Combat Engineer" and bool(markings & {"Glider", "Air Landing"})


def reviewed_airborne_face(definition, face, *, glider=False, type_id=None):
    if type_id in SEPARATE_PARA_RIFLE_BRIGADES:
        raise ValueError("The separate Para-Rifle brigade must complete the optional Soviet OB conversion before airborne operations.")
    classification = classify_ground_unit_movement(definition, active_face=face)
    kind, descriptors = ground_airborne_markings(definition, face)
    combined = (kind == "Infantry" and "Airborne" in descriptors
                or kind == "Airborne" and "Infantry" in descriptors)
    trained = not combined or ground_unit_is_commando(kind, descriptors)
    eligible = trained and (kind == "Airborne" or "Air Droppable" in descriptors or combined)
    if kind == "Glider" or "Glider" in descriptors:
        eligible = glider and trained
    elif glider and air_landing_face(definition, face):
        eligible = trained
    if classification["status"] != "allowed" or not eligible:
        raise ValueError("Use a reviewed Airborne or Air Droppable face, or a Glider or Air Landing face in a glider.")
    size = classification["value"].get("unit_size_symbol")
    if size is None:
        raise ValueError("Review the ground counter's printed airdrop size.")
    return size


def airborne_capture_turn(entries, site, side):
    """Game Turn of the latest airborne capture, reset by a later ownership change."""
    from rules.resources import ownership_changes

    for entry in reversed(entries):
        row = entry.get("payload")
        claims = ownership_changes(entry)
        if not any(tuple(change["key"]) == site for change in claims):
            continue
        if not any(tuple(change["key"]) == site and change["after"] == side for change in claims):
            break
        # An airlift can transfer ownership only when reinforcing an airborne
        # occupation that had not yet reached 1 SP.
        if entry["kind"] in ("airborne_drop", "airborne_assault_result", "air_transport"):
            return row["window"][0]
        break
    return None


def airborne_crash_capture(entry, target, side):
    """Identify the immediately preceding ground capture of an enemy-owned airbase hex."""
    from rules.resources import CAPTURE_COMBAT, ownership_changes

    return (entry.get("kind") in (*CAPTURE_COMBAT, "move", "stack_move", "ground_overrun")
            and any(tuple(row["key"]) == tuple(target) and row["after"] == side
                    and row["before"] in ({"axis", "allied"} - {side}) for row in ownership_changes(entry)))


def glider_capacity(distance, rating):
    """R16a 10.N.4.a. A matched tug gives the glider full cargo capacity."""
    reach, capacity, tug, glider = (to_fraction(rating.get(key)) for key in
                                  ("tug_range", "capacity", "tug_wings", "glider_wings"))
    if capacity <= 0 or reach <= 0 or not 0 < tug == glider <= 1 or type(rating.get("extended")) is not bool:
        raise ValueError("A reviewed glider needs an equal-sized Type T or HB tug and printed cargo capacity.")
    maximum = floor_whole(reach * Fraction(3, 4))
    if rating["extended"]:
        maximum = floor_whole(maximum * Fraction(3, 2))
    if type(distance) is not int or not 1 <= distance <= maximum:
        raise ValueError("The glider flight exceeds the tug's range after its 25% penalty.")
    return capacity


def glider_tug_gsp_capacity(distance, glider, *, freezing):
    """A Type T tug gets half its ordinary cargo rating before the drop factors."""
    from rules.air_supply import air_supply_capacity

    if glider.get("tug_code") != "T":
        raise ValueError("Only a Type T tug may carry and parachute GSPs.")
    load = glider.get("supply_rating")
    if not isinstance(load, dict):
        raise ValueError("Review the Type T tug's printed supply rating.")
    payload = {**load, "printed_capacity": str(to_fraction(load.get("printed_capacity")) / 2),
               "printed_range": str(floor_whole(to_fraction(glider.get("tug_range")) * Fraction(3, 4)))}
    return air_supply_capacity(distance, [payload], freezing, "airdrop", "gsp")[1]


def glider_recovery_slots(entries, side, turn, wings):
    """Queue used gliders at one wing per side per Game Turn (R16a 10.N.4.a.viii)."""
    reserved = {}
    for entry in entries:
        row = entry.get("payload", {})
        rating = row.get("glider")
        if entry["kind"] == "airborne_drop" and rating and row.get("side") == side and not row.get("tug_lost"):
            due = row["glider_recovery_turn"]
            if due > turn:
                reserved[due] = reserved.get(due, 0) + to_fraction(rating["glider_wings"])
    due = turn + 1
    while reserved.get(due, 0) + wings > 1:
        due += 1
    return due


def parachute_capacity(distance, loads):
    if type(distance) is not int or distance < 1 or not loads:
        raise ValueError("A parachute flight needs a confirmed range and ready aircraft.")
    total = Fraction()
    for load in loads:
        reach, capacity = (to_fraction(load.get(key)) for key in ("printed_range", "printed_capacity"))
        if reach <= 0 or capacity <= 0 or type(load.get("extended_allowed")) is not bool:
            raise ValueError("Review the transport's capacity and range.")
        if distance * 4 <= reach:
            total += capacity
        elif distance <= reach:
            total += capacity / 2
        elif load["extended_allowed"] and distance * 2 <= reach * 3:
            total += capacity / 4
        else:
            raise ValueError("Parachute landings use Short, Normal or eligible Extended Range.")
    return total


def disruption_result(die, modifier, *, occupied=False):
    if type(die) is not int or not 1 <= die <= 10 or type(modifier) is not int or type(occupied) is not bool:
        raise ValueError("Record a D10 and the reviewed whole-number disruption DRM.")
    score = die + modifier
    return "normal" if score >= 2 else "disrupted" if score >= 0 else "cannot_attack" if score >= -2 and not occupied else "eliminated"


def landing_effect(unit, window):
    record = unit.get("airborne_landing")
    if record:
        turn, index = record["player_turn"]
        elapsed = (window[0] - turn) * 2 + window[1] - index
        if 0 <= elapsed < 2:
            return record
    return {}


def landing_disrupted(unit, window):
    return landing_effect(unit, window).get("result") in ("disrupted", "cannot_attack")


def occupied_airborne_site(unit, window):
    landing = landing_effect(unit, window)
    site = landing.get("assault_hex")
    return tuple(site) if site and landing.get("player_turn") == window[:2] else None


def surprise_modifier(landing, window):
    """Success Table airborne and disruption modifiers, C16 p11."""
    if not landing or landing.get("method") == "crash":
        return None
    turn, index = landing["player_turn"]
    if [turn, index] == window[:2]:
        return {"normal": 5, "disrupted": 3}.get(landing["result"])
    if turn + 1 == window[0] and landing["result"] in ("normal", "disrupted", "cannot_attack"):
        # The attacker is the landing side. Disruption ends in its next Initial Phase.
        return 2
    return None


def surprise_combat_drm(die, modifier):
    if type(die) is not int or not 1 <= die <= 10 or type(modifier) is not int:
        raise ValueError("Tactical surprise needs a D10 and its Success Table modifier.")
    return 2 if die + modifier > 6 else 0
