"""Ordinary surface night combat under R16a 13.R (printed p95 / PDF p97)."""
from rules.weather import ARCTIC_ZONES
from rules.sides import nationality_key


NIGHT_CAPABILITIES = ("Untrained", "Code R", "NNCT")
NNCT_NAVIES = {"britain", "british", "uk", "united kingdom", "great britain", "australia", "new zealand",
               "canada", "india", "british india", "south africa", "japan"}
US_NAVIES = {"united states", "united states of america", "usa", "u.s.a."}


def night_trained(nation, year, month):
    nation = nationality_key(nation or "")
    return nation in NNCT_NAVIES or nation in US_NAVIES and (year, month) >= (1943, 6)


def polar_night_check(month, zone):
    return month in (11, 12, 1) and zone in ARCTIC_ZONES


def night_check(requested, month, zone, polar_modifier, roll):
    if type(requested) is not bool or type(polar_modifier) is not int:
        raise ValueError("Review the night attempt and Arctic efficiency modifier.")
    polar = polar_night_check(month, zone)
    die = roll("Naval night combat check") if polar or requested else None
    active = bool(die and (die["value"] + polar_modifier <= 9 if polar else die["value"] <= 3))
    return die, active


def night_opening(order, month, zone, day_range, roll):
    if (not isinstance(order, dict) or type(order.get("requested")) is not bool
            or type(order.get("polar_modifier")) is not int or day_range not in ("Long", "Short")
            or order.get("choice") not in ("Long", "Short", "Torpedo")
            or not isinstance(order.get("capabilities"), list) or len(order["capabilities"]) != 2
            or any(value not in NIGHT_CAPABILITIES for value in order["capabilities"])):
        raise ValueError("Review both forces' night capabilities and opening range.")
    die, active = night_check(order["requested"], month, zone, order["polar_modifier"], roll)
    opening = day_range
    if active:
        source, target = order["capabilities"]
        opening = "Short" if source == "Untrained" else "Long"
        if source == "NNCT" and target == "Untrained":
            opening = order["choice"]
    return {"order": order, "zone": zone, "day_range": day_range, "roll": die, "active": active, "range": opening}


def night_effects(state, side):
    active = bool(state and state["active"])
    own_weak = active and state["order"]["capabilities"][side] == "Untrained"
    target_weak = active and state["order"]["capabilities"][1 - side] == "Untrained"
    resolution_drm = -2 * (active + own_weak)
    return {"gunnery": resolution_drm, "torpedo": resolution_drm + 2 * target_weak,
            "torpedo_divisor": 3 if target_weak else 5, "critical": target_weak,
            "evasion": 2 * target_weak, "range": 2 * active}


def contingent_day_torpedoes(state, round_number):
    return (round_number == 1 and state and not state["active"] and state["order"]["choice"] == "Torpedo"
            and state["order"]["capabilities"] == ["NNCT", "Untrained"])
