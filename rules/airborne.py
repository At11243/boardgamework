"""Parachute assault capacity and disruption under R16a 10.N, pp79–80."""
from fractions import Fraction

from rules.foundations import to_fraction

AIRBORNE_PLANNING = ("initial_administration", "initial_air_and_naval_coop")
AIRBORNE_WINDOW = "movement_ground_and_air"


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
    if not landing:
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
