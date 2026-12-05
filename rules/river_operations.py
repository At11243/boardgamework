"""River retreat, shipping attrition and naval gunnery under R16a 13.M and 14.H."""

from rules.convoy_scatter import lose_lift_step
from rules.foundations import to_fraction
from rules.naval_combat import HIT_POINTS, critical_hits, gunnery_columns, gunnery_critical_required, gunnery_result
from rules.river_battle import flotilla_after_hits


RIVER_OPERATION = "river_operation"
RSP_POOL = "river-replacement-pool"


def rsp_after_hits(unit, printed, hits):
    losses = min(printed, unit.get("nsp_losses", 0) + hits)
    after = {**unit, "nsp_losses": losses}
    if not losses:
        after.pop("nsp_losses")
    if losses == printed:
        after.update(hex_key=None, off_map_location={"id": RSP_POOL, "kind": "holding",
                     "name": "River shipping replacement pool", "reference": "R16a 13.M.5 and 16.C.1",
                     "source": {"file": "TSWW_PRODUCTON_RULES_V1_6a.pdf", "edition": "1.6a",
                                "printed_page": 91, "pdf_page": 93}})
    return after


def remaining_river_craft(unit, code, printed, hits, *, from_air=False):
    if code == "RSP":
        return rsp_after_hits(unit, printed, hits)
    if code == "RF":
        total = unit.get("naval_hits", 0) + hits
        return None if from_air and total >= 3 else flotilla_after_hits(unit, total)
    raise ValueError("Choose a River Flotilla or River Shipping Points.")


def surviving_river_cargo(cargo, capacity, hits, digit):
    """Allocate lost lift using the shipping damage procedure in R16a 13.M.5."""
    if hits >= capacity:
        return {}
    remaining = {uid: item if item.get("kind") == "stock" else {**item, "kind": "unit", "multiplier": 1}
                 for uid, item in cargo.items()}
    for loss in range(hits):
        lose_lift_step(remaining, capacity - loss, digit, lambda item: None)
    return {uid: item if item.get("kind") == "stock" else cargo[uid] for uid, item in remaining.items()}


def river_gunnery(source, target, coastal, modifier, critical_drm, dice):
    """Resolve a short-range salvo using the published columns and protection."""
    strength = to_fraction(source["gunnery"]) * (4 if coastal else 1)
    drm = modifier + int(coastal)
    if strength < 0:
        raise ValueError("Review the ship's effective gunnery.")
    shots = []
    for column in gunnery_columns(strength, target["protection"]) if strength else ():
        roll = dice("Short-range river gunnery")
        result, hits = gunnery_result(column, target["protection"], roll["value"], drm)
        critical = None
        if gunnery_critical_required(result, hits, target["protection"], source["code"], target["code"]):
            critical = dice("River gunnery critical hit")
            extra = critical_hits(critical["value"], critical_drm, target["protection"])
            # A protection-1 river counter can have multiple shipping or hull points.
            if critical["value"] + critical_drm >= 10 and target["code"] in ("RF", "RSP"):
                extra = target["remaining"]
            hits += extra
        shots.append(dict(column=column, roll=roll, result=result, critical=critical, hits=hits))
    return dict(effective=str(strength), drm=drm, shots=shots, hits=sum(shot["hits"] for shot in shots))


def surface_after_river_fire(unit, protection, hits, fire):
    total = unit.get("naval_hits", 0) + hits
    if total >= HIT_POINTS[protection - 1]:
        return None
    after = dict(unit)
    if total:
        after["naval_hits"] = total
    if fire:
        after["naval_ammo_spent"] = unit.get("naval_ammo_spent", 0) + 1
    return after
