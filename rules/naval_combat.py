"""Ordinary surface transit checks from R16a 13.A–C, H–J, N and C16 pp19, 22."""

from fractions import Fraction
from math import floor

from rules.foundations import to_fraction
from rules.naval_task_groups import ship_fuel, surface_tactical_speed, with_ship_fuel
from rules.soviet_recovery import FoodEffects

GUNNERY_ROWS = (
    ("M", "M", "M", "M", "M", "M*", "M*", "H*"),
    ("M", "M", "M", "M", "M*", "M*", "H*", "H"),
    ("M", "M", "M", "M*", "M*", "H*", "H", "H"),
    ("M", "M", "M", "M*", "H*", "H", "H", "H"),
    ("M", "M", "M*", "H*", "H", "H", "H", "H"),
    ("M", "M", "M*", "H", "H", "H", "H", "H"),
    ("M", "M*", "H*", "H", "H", "H", "H", "H"),
    ("M", "M*", "H", "H", "H", "H", "H", "H"),
    ("M*", "H*", "H", "H", "H", "H", "H", "H"),
    ("M*", "H", "H", "H", "H", "H", "H", "2H"),
    ("H*", "H", "H", "H", "H", "H", "2H", "2H"),
    ("H", "H", "H", "H", "H", "2H", "2H", "2H*"),
)
HIT_POINTS = (1, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 10)
SURFACE_SHIPS = {"BB", "BBV", "BC", "BD", "CA", "CL", "CLA", "DD", "DE", "MN"}
GUNNERY_CAPITALS = {"BB", "BBV", "BC"}
SURFACE_ESCORTS = {"DD", "DE"}
RANGE_BANDS = ("Long", "Short", "Torpedo")
RANGE_ORDERS = {"Close": 1, "Open": -1}


def valid_hull_hits(hits):
    """Hits are whole points or exact half-points under R16a 2.A and 4.C.7.e."""
    return type(hits) in (int, float) and hits >= 0 and hits % 0.5 == 0
SEA_EFFECTS_DRM = {None: 0, "Calm": 0, "Rough": -1, "Stormy": -2}
GUNNERY_SEA_SCALE = {"Rough": Fraction(9, 10), "Stormy": Fraction(4, 5)}


def sea_gunnery_factors(gunnery, sea):
    """R16a 3.A.5.d.iv. Reduce pooled gunnery and round the result down."""
    factors = to_fraction(gunnery)
    return floor(factors * GUNNERY_SEA_SCALE[sea]) if sea in GUNNERY_SEA_SCALE else factors


def sea_torpedo_factors(torpedoes, sea):
    """R16a 3.A.5.d.iv.3.b. Stormy seas halve available torpedo factors."""
    factors = to_fraction(torpedoes)
    return max(Fraction(1), factors / 2) if sea == "Stormy" and factors > 0 else factors


GUNNERY_CHART_YEARS = (1941, 1942, 1943)
GUNNERY_NAVY_DRMS = {
    "Britain & Australia": ((1, 1, 2), (1, 1, 2)),
    "Canada": ((0, 1, 1), (0, 1, 1)),
    "Free French": ((-1, 0, 0), (0, 1, 1)),
    "USA": ((0, 1, 2), (1, 1, 2)),
    "USSR": ((-1, -1, -1), (0, 0, 0)),
    "Germany": ((1, 1, 0), (1, 1, 1)),
    "Italy": ((0, -1, -1), (0, 0, 1)),
    "Minor Nations": ((-1, -1, -1), (0, 0, 0)),
}


def naval_chart_index(year, navy):
    if navy is None:
        return None
    if (not isinstance(navy, str) or navy not in GUNNERY_NAVY_DRMS or type(year) is not int
            or year not in GUNNERY_CHART_YEARS):
        raise ValueError("Choose a reviewed navy and a supported campaign year for the naval chart.")
    return GUNNERY_CHART_YEARS.index(year)


def maneuver_efficiencies(year, navies, *, soviet_famine=False):
    if navies is None:
        return [None, None]
    if not isinstance(navies, list) or len(navies) != 2:
        raise ValueError("Review the maneuver chart for both task groups.")
    rates = []
    for navy in navies:
        index = naval_chart_index(year, navy)
        rate = None if index is None else GUNNERY_NAVY_DRMS[navy][0][index]
        rates.append(FoodEffects(famine=True).nem(rate) if navy == "USSR" and soviet_famine else rate)
    return rates


def maneuver_efficiency_drm(efficiencies, side, *, relative):
    own = efficiencies[side]
    if not relative:
        return own
    opposing = efficiencies[1 - side]
    return own - opposing if own is not None and opposing is not None else None


def surface_gunnery_drms(year, sea, profile, *, soviet_famine=False):
    """C16 pp19, 22. Apply the firing surface fleet's own NEM and reviewed radar."""
    if sea not in tuple(SEA_EFFECTS_DRM) or not isinstance(profile, dict):
        raise ValueError("Review the sea state and the applicable gunnery chart row.")
    navy, radar = profile.get("navy"), profile.get("radar")
    if type(radar) is not bool or radar and navy is None:
        raise ValueError("Choose a reviewed navy and a supported campaign year for NEM or radar.")
    index = naval_chart_index(year, navy)
    efficiency_drm, radar_drm = 0, 0
    if index is not None:
        efficiency, equipment = GUNNERY_NAVY_DRMS[navy]
        efficiency_drm, radar_drm = efficiency[index], equipment[index] if radar else 0
        if navy == "USSR" and soviet_famine:
            efficiency_drm = FoodEffects(famine=True).nem(efficiency_drm)
    return {"sea": SEA_EFFECTS_DRM[sea], "efficiency": efficiency_drm, "radar": radar_drm}


def damage_adjusted_gunnery(profile, protection):
    printed = to_fraction(profile.get("printed_gunnery"))
    hits = profile.get("hull_hits")
    if (printed < 0 or type(protection) is not int or not 1 <= protection <= len(HIT_POINTS)
            or not valid_hull_hits(hits) or hits >= HIT_POINTS[protection - 1]
            or type(profile.get("ngs_spent")) is not bool):
        raise ValueError("Review the ship's printed gunnery, remaining hull and ammunition state.")
    hull = HIT_POINTS[protection - 1]
    return floor(printed * (hull - to_fraction(hits)) / hull) if hits else printed


def surface_salvo(source, target, combat_range, profile, *, full_secondary=False, sea=None):
    """Single allocation from one ordinary surface ship under 13.E, J, M and N."""
    code, target_code = source["code"], target["code"]
    ngs = profile.get("ngs_spent")
    if code not in SURFACE_SHIPS or target_code not in SURFACE_SHIPS or combat_range not in ("Long", "Short"):
        raise ValueError("Review the ship types and gunnery range.")
    damaged = damage_adjusted_gunnery(profile, source["protection"])
    share = to_fraction(profile.get("share", 1))
    if not 0 < share <= 1:
        raise ValueError("Allocate a positive share of the ship's guns up to its full strength.")
    heavy = Fraction(4, 5) if code == "MN" else Fraction(7, 10)
    if combat_range == "Short":
        reach = 1
    elif code in SURFACE_ESCORTS:
        reach = 0
    else:
        reach = heavy
    secondary_rule = full_secondary and combat_range == "Short" and (
        code in GUNNERY_CAPITALS | {"MN"} and target_code in SURFACE_ESCORTS)
    if ((code in GUNNERY_CAPITALS | {"MN"} and target_code in SURFACE_ESCORTS)
            or (code in SURFACE_ESCORTS | {"CLA"} and target_code in GUNNERY_CAPITALS)):
        matchup = Fraction(1, 2)
    elif code in SURFACE_ESCORTS | {"CLA"} and target_code in SURFACE_ESCORTS:
        matchup = 2
    else:
        matchup = 1
    if secondary_rule:
        matchup = 1 - heavy / 2
    ammunition_factor = Fraction(1, 5) if ngs else 1
    gun_factors = damaged * share * reach * matchup
    effective = sea_gunnery_factors((floor(gun_factors) if secondary_rule else gun_factors) * ammunition_factor, sea)
    if effective <= 0:
        return None
    net = min(11, floor(effective - target["protection"]))
    return {"damage_adjusted": str(damaged), "range_factor": str(reach), "target_factor": str(matchup),
            "ammunition_factor": str(ammunition_factor), "effective": str(effective), "net": net}


def planned_surface_salvos(plan, ordnance, armed, combat_range, *, full_secondary=False, sea=None):
    if not isinstance(plan, list) or len(plan) != 2 or ordnance is None:
        raise ValueError("Record the selected firing ship and target for each side.")
    salvos = {}
    for index, profile in enumerate(plan):
        if profile is None:
            continue
        if not isinstance(profile, dict) or any(not isinstance(profile.get(field), str) for field in ("source", "target")):
            raise ValueError("Choose a verified firing ship and an opposing target.")
        source, target = profile["source"], profile["target"]
        if source not in armed[index] or target not in ordnance[1 - index]:
            raise ValueError("Choose an armed ship and an opposing target in this engagement.")
        result = surface_salvo(ordnance[index][source], ordnance[1 - index][target], combat_range, profile,
                               full_secondary=full_secondary, sea=sea)
        if result is not None:
            salvos[index] = result
    return salvos


def gunnery_columns(effective, protection):
    """R16a 13.J.3 uses the top column first and deducts protection on each roll."""
    gross = to_fraction(effective)
    full_rolls, remainder = divmod(gross, 11 + protection)
    return [11] * full_rolls + ([floor(remainder - protection)] if remainder else [])


def gunnery_interference_drm(codes):
    """R16a 13.J.4.b caps the interference penalty for escort groups."""
    escorts = sum(code in SURFACE_ESCORTS for code in codes)
    return 1 - (len(codes) - escorts + min(escorts, 2))


def planned_group_salvos(plan, ordnance, armed, combat_range, *, full_secondary=False, sea=None):
    """Allocate each ship's gunnery once, then pool and modify each target's attack under 13.J."""
    if not isinstance(plan, list) or len(plan) != 2 or ordnance is None:
        raise ValueError("Record both sides' gunnery allocations.")
    result = {}
    for index, allocations in enumerate(plan):
        if not isinstance(allocations, list):
            raise ValueError("Record each side's gunnery allocations as a list.")
        totals, targets_by_ship, targets = {}, {}, {}
        for profile in allocations:
            if (not isinstance(profile, dict)
                    or any(not isinstance(profile.get(key), str) for key in ("source", "target", "share"))
                    or any(type(profile.get(key)) is not int for key in ("modifier", "critical_drm"))):
                raise ValueError("Select a firing ship, target, gunnery share and reviewed modifiers.")
            uid, target = profile["source"], profile["target"]
            if uid not in armed[index] or target not in ordnance[1 - index]:
                raise ValueError("Choose an armed ship and an opposing target in this engagement.")
            ship_targets = targets_by_ship.setdefault(uid, set())
            if target in ship_targets:
                raise ValueError("Allocate a ship's fire to each target only once.")
            ship_targets.add(target)
            share = to_fraction(profile["share"])
            totals[uid] = totals.get(uid, 0) + share
            if not 0 < share <= 1 or totals[uid] > 1:
                raise ValueError("A ship can allocate at most 100% of its guns across all targets.")
            calculation = surface_salvo(ordnance[index][uid], ordnance[1 - index][target], combat_range, profile,
                                         full_secondary=full_secondary)
            if calculation:
                targets.setdefault(target, []).append((profile, calculation))
        shots = []
        active_targets = {}
        for target, contributions in targets.items():
            for profile, _ in contributions:
                active_targets.setdefault(profile["source"], set()).add(target)
        for target, contributions in targets.items():
            profile = contributions[0][0]
            if any(any(entry.get(key) != profile.get(key) for key in ("modifier", "critical_drm", "environment"))
                   for entry, _ in contributions):
                raise ValueError("Use the same reviewed gunnery and critical DRM for ships pooling against one target.")
            sources = [entry["source"] for entry, _ in contributions]
            counts = [len(active_targets[uid]) for uid in sources]
            split = max(counts) if max(counts) > 1 else 0
            interference = gunnery_interference_drm([ordnance[index][uid]["code"] for uid in sources])
            effective = sea_gunnery_factors(sum(to_fraction(calc["effective"]) for _, calc in contributions), sea)
            if not effective:
                continue
            shots.append({"target": target, "sources": sources, "modifier": profile["modifier"],
                          "critical_drm": profile["critical_drm"], "split_drm": -split,
                          "interference_drm": interference, "effective": str(effective)})
            if "environment" in profile:
                shots[-1]["environment"] = profile["environment"]
        if shots:
            result[index] = shots
    return result


def gunnery_critical_required(result, hits, protection, source, target):
    """R16a 13.J.6 and 13.L, with the two-hull-point exception on C16 p22."""
    if not hits or (target in GUNNERY_CAPITALS and source not in GUNNERY_CAPITALS | {"CA"}):
        return False
    return result == "2H*" or protection in (3, 4) and source in GUNNERY_CAPITALS | {"CA", "BD", "MN"}


def naval_success(die, drm):
    adjusted = die + drm
    return "S" if adjusted >= 8 else "F*" if adjusted >= 5 else "F"


def gunnery_range(bands, engaged):
    return "Long" if not engaged or bands == ["Long", "Long"] else "Short"


def transit_weather_effects(weather, sea):
    """Opening range and withdrawal DRMs under R16a 13.C, E, H and C16 p19."""
    if weather not in (None, "G", "P", "S") or sea not in tuple(SEA_EFFECTS_DRM):
        raise ValueError("Review the engagement's weather and sea conditions.")
    opening = None if weather is None else "Long" if weather == "G" else "Short"
    return opening, -SEA_EFFECTS_DRM[sea]


def change_range(bands, orders, groups, ordnance, damage, roll, *, efficiencies=(None, None), night_drm=0):
    """R16a 13.G (printed pp88–89). One division per side."""
    if not isinstance(bands, list) or len(bands) != 2 or any(band not in RANGE_BANDS for band in bands):
        raise ValueError("Record each division's current range band.")
    if not isinstance(orders, list) or len(orders) != 2:
        raise ValueError("Record the range orders for both divisions.")
    next_bands, checks = list(bands), []
    for index, order in enumerate(orders):
        if order is None:
            continue
        if (not isinstance(order, dict) or order.get("direction") not in RANGE_ORDERS
                or type(order.get("nem")) is not int):
            raise ValueError("Choose close or open and review the Naval Efficiency Modifier.")
        step = RANGE_BANDS.index(bands[index]) + RANGE_ORDERS[order["direction"]]
        if not 0 <= step < len(RANGE_BANDS):
            raise ValueError("A division can only move one band within its side of the tactical display.")
        next_bands[index] = RANGE_BANDS[step]
    if not any(orders) or not all(group["members"] for group in groups):
        return list(bands), checks
    if all(orders) and orders[0]["direction"] == orders[1]["direction"]:
        return next_bands, checks
    speeds = [surface_tactical_speed(group, manifest, damage=damage)
              for group, manifest in zip(groups, ordnance)]
    for index, order in enumerate(orders):
        if order is None:
            continue
        difference = speeds[index] - speeds[1 - index]
        efficiency = maneuver_efficiency_drm(efficiencies, index, relative=True)
        die = roll("Naval range change")
        result = naval_success(die["value"], difference + order["nem"] + (efficiency or 0) + night_drm)
        checks.append({"group": index, "speed_drm": str(difference), "roll": die, "result": result})
        if efficiency is not None:
            checks[-1]["efficiency_drm"] = efficiency
        if night_drm:
            checks[-1]["night_drm"] = night_drm
        if result != "S":
            next_bands[index] = bands[index]
    return next_bands, checks


def torpedo_damage(order, protection, target_code, defect, roll, *, night=None, force_criticals=False, hull_multiplier=1):
    """R16a 13.K.1–2 (printed p90). Ordinary surface torpedoes."""
    strikes, damage_rolls = [], []
    strike_drm = order["modifier"] + (night["torpedo"] if night else 0)
    divisor = night["torpedo_divisor"] if night else 5
    for _ in range(order["attacks"]):
        die = roll("Naval torpedo strike")
        strikes.append(die)
        if naval_success(die["value"], strike_drm) == "S":
            damage_rolls.append(roll("Naval torpedo damage"))
    hits = sum(die["value"] for die in damage_rolls) // divisor
    if defect == "third":
        hits //= 3
    elif defect == "half":
        hits //= 2
    elif defect == "subtract":
        hits = max(0, hits - 1)
    hits *= hull_multiplier
    critical_count = hits
    if target_code in GUNNERY_CAPITALS and not (force_criticals or night and night["critical"]):
        successful = (die for die in strikes if naval_success(die["value"], strike_drm) == "S")
        critical_count = sum(strike["value"] == 10 and damage["value"] >= 5
                             for strike, damage in zip(successful, damage_rolls)) if hits else 0
    critical = [roll("Naval torpedo critical hit") for _ in range(critical_count)]
    return {"strikes": strikes, "damage_rolls": damage_rolls, "critical": critical,
            "hits": hits + sum(critical_hits(die["value"], order["critical_drm"], protection) for die in critical)}


def torpedo_allocation(order, index, bands, ordnance, gun_hits, date, *, sea=None):
    """Check the firing and target ships after simultaneous gunnery."""
    if (not isinstance(order, dict) or any(type(order.get(key)) is not int for key in
                                          ("attacks", "modifier", "critical_drm"))
            or any(not isinstance(order.get(key), str) for key in ("source", "target"))):
        raise ValueError("Choose a torpedo ship, an opposing target, and reviewed attack modifiers.")
    source, target = order["source"], order["target"]
    if bands[index] != "Torpedo" or source not in ordnance[index] or target not in ordnance[1 - index]:
        raise ValueError("Select a ship at torpedo range and an opposing ship in the engagement.")
    ship, victim = ordnance[index][source], ordnance[1 - index][target]
    for uid, record in ((source, ship), (target, victim)):
        if record["hull_hits"] + gun_hits.get(uid, 0) >= HIT_POINTS[record["protection"] - 1]:
            return None
    rating, spent = ship["torpedo"], ship["torpedo_spent"]
    loads = 2 if ship["code"] in {"BD", "CA", "CL", "CLA", "MN"} else 1
    if rating is None or ship["code"] in GUNNERY_CAPITALS:
        raise ValueError("Review a conventional torpedo rating on an eligible escort or major combatant.")
    usable = floor(rating - ship["hull_hits"] - gun_hits.get(source, 0))
    available = floor(min(sea_torpedo_factors(usable, sea), loads * rating - spent))
    if available < 1:
        return None
    if not 0 <= order["attacks"] <= available:
        raise ValueError(f"That ship can make up to {available} torpedo attempts after sea conditions, damage and expenditure.")
    order = {**order, "attacks": order["attacks"] or available}
    nation = ship["nation"]
    defect = None
    if nation in ("germany", "german", "kriegsmarine") and (1939, 9, "I") <= date <= (1942, 7, "II"):
        defect = "subtract"
    if nation in ("usa", "us", "united states", "united states of america", "usn", "american"):
        if (1941, 12, "I") <= date <= (1942, 12, "II"):
            defect = "half"
        elif (1943, 1, "I") <= date <= (1943, 10, "II"):
            defect = "subtract"
    return order, victim, defect


def torpedo_ship_orders(orders):
    """Accept one order per firing ship, including a legacy single-ship allocation."""
    if orders is None:
        return []
    if isinstance(orders, dict):
        return [orders]
    if not isinstance(orders, list) or any(not isinstance(order, dict) or not isinstance(order.get("source"), str)
                                           for order in orders):
        raise ValueError("Review each firing ship's torpedo allocation.")
    if len({order["source"] for order in orders}) != len(orders):
        raise ValueError("Allocate each firing ship's torpedo load once per round.")
    return orders


def fall_of_shot_orders(requested, prior, manifests, night):
    """R16a 13.P.1.c, printed p93 / PDF p95."""
    if any(not isinstance(items, list) or any(not isinstance(uid, str) for uid in items)
           or len(items) != len(set(items)) for items in (requested, prior)):
        raise ValueError("Record each Code F spotter once.")
    eligible = {uid for manifest in manifests for uid, ship in manifest.items() if ship.get("code_f") is True}
    if set(requested) - eligible or set(requested) & set(prior) or night and prior:
        raise ValueError("Choose available Code F ships that have not already launched during this engagement.")
    return set() if night else set(requested) | set(prior)


def fall_of_shot_drm(sources, spotting):
    active = set(sources) & spotting
    if active and active != set(sources):
        raise ValueError("Pool fire from ships using the same spotting method, or assign the spotted ships a different target.")
    return int(bool(active))


def fall_of_shot_fuel(before, after, combat_cost, launched):
    if any(ship_fuel(before, uid) < combat_cost + 1 for uid in launched):
        raise ValueError("A Code F launch needs one SMA in addition to the round's combat cost.")
    remaining = {uid: max(0, ship_fuel(before, uid) - combat_cost - int(uid in launched))
                 for uid in after["members"]}
    if remaining:
        return with_ship_fuel(after, remaining)
    # No ship remains to retain any of the individual fuel balances.
    return {key: value for key, value in after.items() if key != "ship_fuel_surplus"}


def gunnery_result(net, protection, die, drm):
    if type(net) is not int or type(protection) is not int or not 1 <= protection <= len(HIT_POINTS):
        raise ValueError("Record whole net gunnery factors and a protection rating from 1 to 12.")
    column = max(0, (net - 1) // 2) if net <= 6 else min(7, net - 4)
    result = GUNNERY_ROWS[max(-1, min(10, die + drm)) + 1][column]
    hits = {"M": 0, "M*": int(protection == 1), "H*": int(protection <= 2), "H": 1, "2H": 2, "2H*": 2}[result]
    return result, hits


def critical_hits(die, drm, protection):
    adjusted = die + drm
    return HIT_POINTS[protection - 1] if adjusted >= 10 else 2 if adjusted >= 6 else int(adjusted >= 3)


def transit_round_status(round_number, withdrawals, shots, groups):
    if any(not group["members"] for group in groups):
        return "sunk"
    if round_number == 1:
        return "evaded" if withdrawals and (len(withdrawals) == 2 or withdrawals[0]["result"] == "S") else "engaged"
    return "disengaged" if any(row["result"] in ("F*", "S") for row in withdrawals) else "engaged"


def evaded_attack_pairs(row):
    """R16a 13.C.1.f. The evaded opponent cannot attack the escaping group again in this segment."""
    if row["status"] != "evaded":
        return []
    groups = row["groups"]
    return [(groups[1 - attempt["group"]], groups[attempt["group"]])
            for attempt in row["withdrawals"] if attempt["result"] == "S"]
