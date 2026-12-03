"""Coastal batteries against naval gunfire missions, R16a 4.A.3, 13.J and 13.Q.3."""
from rules.naval_combat import SEA_EFFECTS_DRM, critical_hits, gunnery_result, torpedo_damage
from rules.naval_service import transit_counter_result

COASTAL_WATERS = ("Other coastal waters", "River", "Fjord")
COASTAL_TORPEDO_ATTEMPTS = 4
COASTAL_SUPPLY_STATES = ("Full", "Partial", "Depleted")
COASTAL_SUPPLY_OPERATIONS = {
    "deplete": "Record isolated expenditure or opening depletion",
    "begin": "Begin route resupply",
    "partial": "Complete partial resupply",
    "full": "Complete full resupply",
    "interrupt": "Record broken supply route",
    "gsp": "Spend one GSP for full resupply",
}


class CoastalSupplyLedger:
    """Coastal ammunition and work start by battery, from the applied history prefix."""

    def __init__(self, entries=()):
        self.states = {}
        for entry in entries:
            self.apply(entry["kind"], entry.get("payload"))

    def state(self, battery):
        return self.states.get(battery, ("Full", None))

    def apply(self, kind, row):
        if kind == "coastal_emplacement":
            change = row["counter_changes"][0]
            if (change["after"].get("coastal_emplacement") or {}).get("state") == "emplaced":
                self.states.pop(change["unit_id"], None)
        if kind == "coastal_fire" and "supply" in row:
            battery = row["battery_id"]
            status, _ = self.state(battery)
            if row["supply"]["status"] != status or status == "Depleted":
                raise ValueError("Coastal fire requires the battery's recorded available ammunition.")
            if row["supply"]["isolated"]:
                self.states[battery] = ("Depleted", None)
        if kind == "coastal_supply":
            battery = row["battery_id"]
            self.states[battery] = coastal_supply_transition(self.state(battery), row["operation"], row["window"][0])


def coastal_supply_transition(state, operation, turn):
    status, start = state
    if operation == "deplete" and (status != "Depleted" or start is not None):
        return "Depleted", None
    if operation == "gsp" and status != "Full":
        return "Full", None
    if operation == "begin" and status != "Full" and start is None:
        return status, turn
    if operation == "interrupt" and start is not None:
        return status, None
    if operation == "partial" and status == "Depleted" and start is not None and turn >= start + 1:
        return "Partial", start
    if operation == "full" and start is not None and turn >= start + 2:
        return "Full", None
    raise ValueError("That resupply step is unavailable. A reviewed route takes one full game turn for partial supply and two for full supply.")


def coastal_strength(strength, supply):
    if supply not in COASTAL_SUPPLY_STATES:
        raise ValueError("Review the coastal battery's ammunition status.")
    return {"Full": strength, "Partial": strength // 2, "Depleted": 0}[supply]


def coastal_gunnery_drms(context, fuel):
    """C16 pp19 and 22. River position and fuel depletion share the +4 row."""
    if (not isinstance(context, dict) or context.get("waters") not in COASTAL_WATERS
            or context.get("sea") not in tuple(SEA_EFFECTS_DRM) or type(fuel) is not int or fuel < 0):
        raise ValueError("Review the coastal engagement's waters, sea conditions and target fuel.")
    waters = context["waters"]
    return {"sea": SEA_EFFECTS_DRM[context.get("sea")], "fuel_or_river": 4 if fuel == 0 or waters == "River" else 0,
            "fjord": 2 if waters == "Fjord" else 0}


def coastal_rounds(level, long, weather, *, transit=False):
    if (type(level) is not int or not 1 <= level <= 8 or type(long) is not int or long < 0
            or weather not in ("G", "P", "S")):
        raise ValueError("Review the battery level, its long-range component and the weather.")
    short = ("Short", 2 * (level + long))
    return [("Long", 2 * long), short] if long and weather == "G" and not transit else [short]


def coastal_fire_result(level, long, weather, drm, critical_drm, manifest, counters, roll, *, transit=False, chart_drm=None,
                        supply="Full"):
    if type(drm) is not int or type(critical_drm) is not int:
        raise ValueError("Enter whole-number Naval Gunnery and critical hit DRMs.")
    shots = []
    survivors = counters.copy()
    modifier = drm + sum(chart_drm.values()) if chart_drm is not None else drm
    for band, strength in coastal_rounds(level, long, weather, transit=transit):
        for uid, ship in manifest.items():
            if survivors[uid] is None:
                continue
            protection = ship["protection"]
            remaining = coastal_strength(strength, supply)
            while remaining > 0 and survivors[uid] is not None:
                allocation = min(remaining, 11 + protection)
                remaining -= allocation
                net = allocation - protection
                die = roll("Coastal gunnery")
                result, hits = gunnery_result(net, protection, die["value"], modifier)
                critical = roll("Coastal gunnery critical hit") if net >= 11 and die["value"] + modifier >= 10 else None
                if critical:
                    hits += critical_hits(critical["value"], critical_drm, protection)
                shots.append({"target": uid, "range": band, "net": net, "roll": die, "result": result,
                              "hits": hits, "critical": critical})
                if chart_drm is not None:
                    shots[-1]["chart_drm"] = chart_drm
                survivors[uid] = transit_counter_result(survivors[uid], ship, hits)
    return shots, survivors


def validate_coastal_torpedo_orders(indicator, orders, manifest, *, supply="Full"):
    """R16a 4.A.3.a.iv. An equipped battery has four attempts in the Short round."""
    if indicator != "Present" or not isinstance(orders, list) or not orders:
        raise ValueError("Choose a coastal battery with reviewed torpedoes and a Short-range allocation.")
    total, used = 0, set()
    for order in orders:
        if (not isinstance(order, dict) or not isinstance(order.get("target"), str)
                or order["target"] not in manifest or order["target"] in used
                or any(type(order.get(field)) is not int for field in ("attacks", "modifier", "critical_drm"))
                or not 1 <= order["attacks"] <= COASTAL_TORPEDO_ATTEMPTS):
            raise ValueError("Allocate each torpedo salvo to a distinct ship in the target group.")
        used.add(order["target"])
        total += order["attacks"]
    if supply == "Full" and total > COASTAL_TORPEDO_ATTEMPTS:
        raise ValueError("A coastal battery can allocate at most four torpedo attempts in its Short round.")
    if total > coastal_strength(COASTAL_TORPEDO_ATTEMPTS, supply):
        raise ValueError("Torpedo allocations exceed the battery's current ammunition strength.")


def coastal_torpedo_result(orders, manifest, counters, roll):
    survivors = counters.copy()
    shots = []
    for order in orders:
        target = order["target"]
        if survivors[target] is None:
            continue
        ship = manifest[target]
        attack = torpedo_damage(order, ship["protection"], ship["code"], None, roll, force_criticals=True)
        survivors[target] = transit_counter_result(survivors[target], ship, attack["hits"])
        shots.append({"target": target, "range": "Short", **attack})
    return shots, survivors
