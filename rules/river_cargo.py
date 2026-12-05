"""River lift and amphibious landings under R16a 5.C, 9.K and 14.H."""

from rules.foundations import to_fraction
from rules.river_battle import RIVER_DAMAGE
from rules.river_operations import RIVER_OPERATION, surviving_river_cargo
from rules.water_transport import ferry_load


RIVER_CARGO = "river_cargo"
RIVER_ASSAULT_RESULT = "river_assault_result"
ASSAULT_HANDLING_MP = 2


def shipment_id(carrier):
    return f"river:{carrier}"


def cargo_manifest(entries, carrier=None, *, lp_destructions=None):
    manifests = {}
    tactical_sp = {}
    for entry in entries:
        row = entry.get("payload", {})
        river_strike = row.get("river_strike") if entry["kind"] == "infrastructure_strike" else None
        if entry["kind"] == RIVER_OPERATION or river_strike:
            hulls = row.get("hulls", {}) if not river_strike else (
                {river_strike["unit_id"]: river_strike["effect"]} if river_strike["effect"] else {})
            for uid, loss in hulls.items():
                if carrier is not None and uid != carrier:
                    continue
                cargo = manifests.get(uid, {})
                faces = iter(roll["faces"][0] for roll in loss["cargo_rolls"])
                try:
                    survivors = surviving_river_cargo(cargo, loss["before_capacity"], loss["hits"], lambda: next(faces))
                except StopIteration as error:
                    raise ValueError("Missing recorded river cargo allocation roll.") from error
                if next(faces, None) is not None:
                    raise ValueError("Unused recorded river cargo allocation roll.")
                removed = cargo.keys() - survivors.keys()
                expected = sorted(uid for uid in removed if cargo[uid].get("kind") != "stock")
                stock = {uid: survivors.get(uid) for uid, item in cargo.items()
                         if item.get("kind") == "stock" and survivors.get(uid) != item}
                if expected != loss["cargo_losses"] or stock != loss.get("stock_losses", {}):
                    raise ValueError("River cargo losses do not agree with the hull event.")
                if lp_destructions is not None and stock:
                    thirds = sum(cargo[reference]["lp_thirds"] - (after or {}).get("lp_thirds", 0)
                                 for reference, after in stock.items())
                    if thirds:
                        lp_destructions[entry["action_id"], uid] = thirds
                manifests[uid] = survivors
            continue
        if entry["kind"] == RIVER_DAMAGE and (carrier is None or row["unit_id"] == carrier):
            cargo = manifests.get(row["unit_id"], {})
            losses = {change["unit_id"] for change in row["counter_changes"][1:]}
            if not losses <= cargo.keys() or row["counter_changes"][0]["after"] is None and losses != cargo.keys():
                raise ValueError("River hull losses must match the embarked cargo.")
            capacity = row["capacity"]
            total = sum(map(cargo_weight, cargo.values()))
            remaining = total - sum(cargo_weight(cargo[uid]) for uid in losses)
            if remaining > capacity or capacity and any(remaining + cargo_weight(cargo[uid]) <= capacity for uid in losses):
                raise ValueError("Record only the reviewed cargo losses required by the remaining lift.")
            for uid in losses:
                del cargo[uid]
            continue
        if entry["kind"] != RIVER_CARGO or carrier is not None and row["carrier"] != carrier:
            continue
        cargo = manifests.setdefault(row["carrier"], {})
        uid = row.get("stock_id") or row["counter_changes"][0]["unit_id"]
        if row["operation"] in ("load", "withdraw"):
            if uid in cargo or sum(map(cargo_weight, cargo.values())) + cargo_weight(row["cargo"]) > row["capacity"]:
                raise ValueError("River cargo cannot board twice or exceed the carrier's lift.")
            plan = row["cargo"].get("plan") or {}
            if any(any((prior.get("plan") or {}).get(field) != plan.get(field)
                       for field in ("target", "d_day", "follow_through")) for prior in cargo.values()):
                raise ValueError("Combat-loaded river cargo must share one assault target and D-Day.")
            cargo[uid] = row["cargo"]
        else:
            if uid not in cargo or cargo.pop(uid) != row["cargo"]:
                raise ValueError("Discharged river cargo must match its boarding record.")
            plan = row["cargo"].get("plan") or {}
            if row["operation"] == "land" and plan.get("follow_through"):
                key = (*row["window"][:2], tuple(plan["target"]))
                if key in tactical_sp and tactical_sp[key][0] != plan["follow_through"]:
                    raise ValueError("A tactical landing force uses one supporting ground attack.")
                total = tactical_sp.get(key, (None, 0))[1] + cargo_weight(row["cargo"])
                if total > 3:
                    raise ValueError("A tactical landing force may land at most 3 SP.")
                tactical_sp[key] = plan["follow_through"], total
    return manifests if carrier is None else manifests.get(carrier, {})


def cargo_weight(cargo):
    if cargo.get("kind") == "stock":
        return ferry_load(cargo)
    weight = to_fraction(cargo["sp"])
    if weight <= 0:
        raise ValueError("River cargo requires positive reviewed stacking points.")
    return weight


def river_landing(unit, window):
    record = unit.get("river_landing", {})
    return record if isinstance(record, dict) and record.get("player_turn") == window[:2] else {}


def occupied_river_assault(unit, window):
    landing = river_landing(unit, window)
    return tuple(landing["target"]) if landing.get("occupied") and not landing.get("settled") else None


def tactical_landings(entries, window):
    for entry in entries:
        if entry["kind"] == RIVER_CARGO:
            row = entry["payload"]
            if row["operation"] == "land" and row["window"][:2] == window[:2] and row["cargo"]["plan"].get("follow_through"):
                yield row
