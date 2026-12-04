"""Supply payload and disruption under R16a 8.M, 10.N.4.b and 15.T.2."""
from fractions import Fraction
import re

from rules.air_operations import printed_air_range
from rules.air_transport import extended_airlift_available
from rules.resources import air_lp_capacity
from rules.foundations import floor_whole, to_fraction
from rules.sides import nationality_key


def air_supply_ratings(definition, face, aqm):
    aircraft = definition.get("aircraft", {}).get(face, {})
    kind = (aircraft.get("aircraft_type_code") or "").strip().upper()
    code = (aircraft.get("capacity_code") or "").strip().upper()
    if "F" in code:
        raise ValueError("Code F supply operations require separate basing review.")
    if kind == "T":
        match = re.fullmatch(r"(\d+)(\*)?", code)
        if match:
            extra = match[2] and (aqm or nationality_key(definition.get("nationality") or "") == "italy")
            capacity = Fraction(match[1]) + (Fraction(1, 2) if extra else 0)
        elif code in ("*", "(1)"):
            capacity = Fraction(1, 2) if code == "*" else Fraction(1)
        else:
            raise ValueError("Review the Type T aircraft's printed cargo rating.")
    elif kind in ("B", "HB", "NB", "NHB"):
        capacity = to_fraction(aircraft.get("strategic_bombing")) / 10
    else:
        raise ValueError("Supply missions here require a Type T transport or Type B bomber.")
    if capacity <= 0:
        raise ValueError("The aircraft needs a positive supply cargo rating.")
    return {"printed_range": str(printed_air_range(aircraft)), "printed_capacity": str(capacity),
            "extended_allowed": extended_airlift_available(definition)}


def air_supply_capacity(distance, loads, freezing, operation, resource):
    if (not isinstance(loads, list) or not loads or type(distance) is not int or distance <= 0
            or type(freezing) is not bool or operation not in ("airlift", "airdrop") or resource not in ("gsp", "infantry", "lp")
            or (operation == "airdrop" and resource != "gsp")):
        raise ValueError("Invalid air supply flight or cargo type.")
    results = []
    for load in loads:
        if not isinstance(load, dict) or type(load.get("extended_allowed")) is not bool:
            raise ValueError("Record the reviewed supply rating of every aircraft.")
        reach, rating = (to_fraction(load.get(key)) for key in ("printed_range", "printed_capacity"))
        if reach <= 0 or rating <= 0 or distance > 2 * reach:
            raise ValueError("All selected aircraft need cargo capacity and enough range.")
        if distance * 4 <= reach:
            band, multiplier = "Short", 2
        elif distance <= reach:
            band, multiplier = "Normal", 1
        elif load["extended_allowed"] and distance * 2 <= reach * 3:
            band, multiplier = "Extended", Fraction(1, 2)
        elif operation == "airlift":
            band, multiplier = "Long", Fraction(1, 4)
        else:
            raise ValueError("GSP airdrops permit Short, Normal and eligible Extended Range.")
        # One GSP weighs a quarter SP. Round GSP carrying capacity down in whole deliverable GSPs.
        cargo = rating * multiplier / (2 if freezing else 1)
        if operation == "airdrop":
            cargo /= 2
        if resource == "gsp":
            cargo = floor_whole(cargo * 4)
        elif band in ("Extended", "Long"):
            cargo = Fraction(floor_whole(rating * multiplier), 2 if freezing else 1)
        results.append((band, cargo))
    capacity = sum(cargo for _, cargo in results)
    return results, air_lp_capacity(capacity) if resource == "lp" else capacity


def drop_groups(gsp):
    if type(gsp) is not int or gsp <= 0:
        raise ValueError("Airdrop a positive whole number of GSPs.")
    complete, remainder = divmod(gsp, 3)
    return [3] * complete + ([remainder] if remainder else [])
