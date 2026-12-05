"""AO and ASR replenishment under R16a 5.C.2.m and 15.X.7.b, C16 pp14, 19."""
from fractions import Fraction

from rules.foundations import to_fraction
from rules.naval_task_groups import (cruising_allowance, fuel_available, group_station_cost, naval_segment,
                                     sea_time_available, ship_departure_fuel, ship_fuel, ship_sea_start,
                                     with_fuel, with_ship_fuel)
from rules.sides import nationality_key

RAS_NAVIES = {"britain", "british", "uk", "united kingdom", "great britain", "british commonwealth", "canada", "australia",
              "new zealand", "south africa", "united states", "united states of america", "usa", "u.s.a.", "japan", "germany"}
ROYAL_NAVY = {"britain", "british", "uk", "united kingdom", "great britain"}
US_NAVY = {"united states", "united states of america", "usa", "u.s.a."}
RN_OILER_CARRIERS = {"victorious", "illustrious", "formidable", "indomitable", "implacable", "indefatigable"}
US_OILER_CARRIER_CLASSES = ("Essex", "Midway")


def ras_navy(nation):
    value = nationality_key(nation)
    if value not in RAS_NAVIES:
        raise ValueError("Surface replenishment at sea requires an eligible Allied, German or Japanese navy.")
    return value if value in ("germany", "japan") else "allied"


def fuel_stock_limit(kind, named, capacity):
    if type(named) is not bool or to_fraction(capacity) <= 0 or named and to_fraction(capacity) != 1:
        raise ValueError("Confirm a named oiler or the generic oiler's printed cargo capacity.")
    if kind == "ASR" and not named and to_fraction(capacity) == 1:
        return 20
    if kind != "AO":
        raise ValueError("A Type ASR uses its fixed 20 Fuel Point capacity.")
    return 30 * to_fraction(capacity)


def oiler_stock(named, capacity, fuel, *, kind="AO"):
    maximum = fuel_stock_limit(kind, named, capacity)
    if not 0 < to_fraction(fuel) <= maximum:
        raise ValueError(f"Fuel Points must fit the supply ship's capacity of {maximum} FP.")
    stock = {"named": named, "capacity": str(to_fraction(capacity)), "fuel": str(to_fraction(fuel))}
    if kind == "ASR":
        stock["kind"] = kind
    return stock


def replenish_torpedoes(unit):
    if not unit.get("naval_torpedo_spent"):
        raise ValueError("Torpedo replenishment requires recorded expenditure.")
    after = dict(unit)
    del after["naval_torpedo_spent"]
    return after


def replenish_receiver(before, window, navy, named, target_fuel, *, provisions=False, ship_fuel_after=None,
                       reviewed_smp=None, german_surface_review=False):
    segment = naval_segment(window)
    cost = 2 if navy == "japan" else 0 if named else 1
    if navy == "germany":
        if german_surface_review is not True:
            raise ValueError("Confirm the reviewed German surface exception for this transfer.")
        if type(reviewed_smp) is not int or reviewed_smp < 0:
            raise ValueError("Record the reviewed German receiving SMP charge.")
        cost = reviewed_smp
    elif reviewed_smp is not None or german_surface_review is not False:
        raise ValueError("Use the published SMP charge for the receiving navy.")
    idle = max(0, segment - before["segment"] - 1) * group_station_cost(before)
    spent = (before["spent"] if before["segment"] == segment else 0) + cost
    if (before.get("held_segment") == segment or spent > cruising_allowance(before) or not sea_time_available(before, segment)):
        raise ValueError("The receiving group needs available movement, time at sea, and a higher reviewed SMA.")
    filled = set(before["members"])
    if ship_fuel_after is None:
        if type(target_fuel) is not int or target_fuel <= before["fuel"] - idle:
            raise ValueError("Enter a higher reviewed receiving SMA.")
        result = with_fuel(before, target_fuel)
    else:
        if not isinstance(ship_fuel_after, dict) or not ship_fuel_after or set(ship_fuel_after) - filled:
            raise ValueError("Enter receiving SMA for the ships taking fuel.")
        filled = set(ship_fuel_after)
        balances = {uid: max(0, ship_fuel(before, uid) - idle) for uid in before["members"]}
        for uid, raw in ship_fuel_after.items():
            amount = to_fraction(raw)
            maximum = ship_departure_fuel(before, uid)
            if before.get("extended_supply") and maximum:
                maximum += maximum // 2
            if amount <= balances[uid] or maximum and amount > maximum:
                raise ValueError("The ship's reviewed receiving SMA must increase and fit its recorded tank limit.")
            balances[uid] = amount
        result = with_ship_fuel(before, balances)
        if target_fuel is not None and to_fraction(target_fuel) != fuel_available(result):
            raise ValueError("The resulting group SMA must equal the lowest receiving balance.")
    result.update(segment=segment, spent=spent)
    if provisions and not (before.get("extended_supply") or before.get("long_sea_time")):
        starts = {uid: segment if uid in filled else ship_sea_start(before, uid) for uid in before["members"]}
        oldest = min(starts.values())
        result["at_sea_since"] = oldest
        if any(value != oldest for value in starts.values()):
            result["ship_sea_start"] = starts
        else:
            result.pop("ship_sea_start", None)
    return result, cost, idle


def capital_ras_navy(profile, year):
    """R16a 15.X.7.c.iii–v. US carrier class is reviewed explicitly."""
    if (not isinstance(profile, dict) or any(not isinstance(profile.get(key), str)
                                             for key in ("nation", "code", "name", "carrier_class"))
            or type(year) is not int):
        raise ValueError("Review the supplying capital ship's navy, type, name and class.")
    nation, code = nationality_key(profile["nation"]), profile["code"]
    if nation in ROYAL_NAVY and code == "CV" and nationality_key(profile["name"]).removeprefix("hms ") in RN_OILER_CARRIERS:
        return "royal_navy"
    if nation in US_NAVY and code == "CV" and profile["carrier_class"] in US_OILER_CARRIER_CLASSES:
        return "us_navy"
    if code in ("BB", "BC") and year >= 1944 and nation in ROYAL_NAVY | US_NAVY:
        return "royal_navy" if nation in ROYAL_NAVY else "us_navy"
    raise ValueError("Use a listed Royal Navy carrier, a reviewed U.S. Essex or Midway carrier, or an eligible BB/BC from January I 1944.")


def capital_ras_transfer(source, target, window, *, year, provider, escort, source_full, escort_full, target_fuel, sea):
    navy = capital_ras_navy(provider, year)
    eligible_escorts = ROYAL_NAVY if navy == "royal_navy" else US_NAVY
    if (not isinstance(escort, dict) or escort.get("code") != "DD" or not isinstance(escort.get("nation"), str)
            or nationality_key(escort["nation"]) not in eligible_escorts
            or len(source["members"]) != 1 or len(target["members"]) != 1
            or source["port"] or target["port"] or source["zone"].upper() != target["zone"].upper()
            or sea not in ("Calm", "Rough")):
        raise ValueError("Confirm an escorting DD of the supplying navy in the same sea zone in Calm or Rough seas.")
    if (type(source_full) is not int or source_full <= 0 or type(escort_full) is not int or escort_full <= 0
            or type(target_fuel) is not int or not 0 < target_fuel <= escort_full
            or source.get("departure_fuel", source_full) != source_full
            or target.get("departure_fuel", escort_full) != escort_full
            or not source.get("extended_supply") and fuel_available(source) > source_full):
        raise ValueError("Enter each ship's reviewed full-tank SMA and a receiving SMA within its tank limit.")
    segment = naval_segment(window)
    source_idle = max(0, segment - source["segment"] - 1) * group_station_cost(source)
    if not sea_time_available(source, segment) or source.get("held_segment") == segment:
        raise ValueError("The supplying ship needs available sea time and a segment clear of station duty.")
    receiver, cost, idle = replenish_receiver(target, window, "allied", False, target_fuel)
    delivered = target_fuel - max(0, fuel_available(target) - idle)
    debit = Fraction(source_full, 10) * delivered / escort_full
    remaining = fuel_available(source) - source_idle - debit
    if remaining < 0:
        raise ValueError("The supplying ship has insufficient SMA for the requested transfer.")
    donor = {**with_fuel(source, remaining), "segment": segment,
             "spent": source["spent"] if source["segment"] == segment else 0}
    return donor, receiver, {"delivered": str(delivered), "source_debit": str(debit), "source_idle": source_idle,
                             "smp": cost, "idle": idle}
