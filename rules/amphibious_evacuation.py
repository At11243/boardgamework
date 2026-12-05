"""R16a 9.K.3.g.iii, 9.K.4 and C16 pp13, 19."""

from fractions import Fraction

from rules.foundations import to_fraction
from rules.naval_cargo import convoy_load
from rules.naval_task_groups import cruising_allowance, naval_segment
from rules.replacements import BRANCHES, amounts as replacement_amounts
from rules.weather import BEACH_CARGO_SCALE


EVACUATION = "amphibious_evacuation"
EVACUATION_INITIAL = ("initial_supply_and_events", "initial_administration", "initial_air_and_naval_coop")


def evacuation_beach_key(row):
    return tuple(row["window"][:2]), row["side"], tuple(row["site"])


def abandoned_equipment(loads):
    return {branch: str(sum(to_fraction(row["left"][branch]) for row in loads)) for branch in BRANCHES}


def evacuation_equipment(basis, ground_sp, landing_craft):
    cost = replacement_amounts(basis)
    sp = to_fraction(ground_sp)
    if sp <= 0 or not sum(cost.values()) or type(landing_craft) is not int or landing_craft < 0:
        raise ValueError("Review the unit's SP, replacement cost, and assigned landing craft.")
    if cost["heavy_armour"]:
        raise ValueError("Review any Heavy Armour as Armour for this evacuation roll.")
    if landing_craft and not sp <= landing_craft <= 3 * sp:
        raise ValueError("Allocate one to three LC per evacuated SP.")
    if landing_craft and landing_craft != sp and landing_craft < 2 * sp:
        raise ValueError("Assign the printed one-LC or two-to-three-LC rescue rate per SP.")
    rate = Fraction(1, 2) if landing_craft >= 2 * sp else Fraction(1, 4) if landing_craft else Fraction()
    saved = {branch: cost[branch] * rate for branch in BRANCHES}
    saved["infantry"] = cost["infantry"]
    return saved, {branch: cost[branch] - saved[branch] for branch in BRANCHES}


def evacuation_lift_factor(sea, storm_throughput=None):
    """Beach cargo throughput under R16a 3.A.5.d.iv.2–3, printed p14 / PDF p16."""
    if sea == "Stormy":
        if storm_throughput not in ("half", "full"):
            raise ValueError("Record the Stormy embarkation ruling and choose half or full beach throughput.")
        return BEACH_CARGO_SCALE[sea] if storm_throughput == "half" else Fraction(1)
    if storm_throughput is not None or sea not in (None, "Calm", "Rough"):
        raise ValueError("Use the Stormy throughput ruling only with a recorded Stormy sea condition.")
    return BEACH_CARGO_SCALE.get(sea, Fraction(1))


def evacuation_freight(saved, nation, service, reference, *, beach_lift=None):
    total = sum(saved.values())
    if not total:
        return None
    return {"kind": "srp", "nation": nation, "service": service, "sp": str(total), "multiplier": 1,
            "heavy": bool(saved["armour"] or saved["artillery"]), "evacuation": reference,
            **({"evacuation_beach_lift": beach_lift} if beach_lift is not None else {}),
            "shares": {branch: str(saved[branch] / total) for branch in BRANCHES}}


def capture_equipment(left, face):
    if type(face) is not int or not 1 <= face <= 10:
        raise ValueError("Capturing abandoned equipment requires a 1D10 roll.")
    return {"infantry": "0", "heavy_armour": "0",
            "armour": str(to_fraction(left["armour"]) * (1 if face == 10 else Fraction(1, 2) if face >= 6 else 0)),
            "artillery": str(to_fraction(left["artillery"]) * (Fraction(1, 2) if face == 10 else Fraction(1, 4) if face >= 6 else 0))}


def evacuation_booking(before, window, operation, reference, freight, capacity):
    segment = naval_segment(window)
    manifest = dict(before.get("cargo", {}))
    if ("Convoy" not in before["kind"] or before.get("refueling") or before.get("held_segment") == segment
            or operation not in ("embark", "arrive") or (operation == "arrive") != before["port"]):
        raise ValueError("Use a ready convoy at the evacuation anchorage or receiving port.")
    if operation == "embark":
        if reference in manifest:
            raise ValueError("This evacuation load is already aboard.")
        if freight:
            manifest[reference] = freight
        smp = 2 if before["kind"] == "Slow Convoy" else 4
    else:
        if window[2] != "pursuit_movement" or not freight or manifest.get(reference) != freight:
            raise ValueError("Discharge this evacuation load at a friendly port during the second naval segment.")
        del manifest[reference]
        smp = 1
    if sum(convoy_load(item)[0] for item in manifest.values()) > capacity:
        raise ValueError("The convoy lacks shipping lift for the evacuation cargo.")
    if operation == "embark" and freight and "evacuation_beach_lift" in freight:
        beach_load = Fraction()
        for item in manifest.values():
            load, _ = convoy_load(item)
            handling = item.get("evacuation_beach_lift", {})
            if not isinstance(handling, dict) or handling and (type(handling.get("segment")) is not int
                    or handling["segment"] < 0 or handling.get("factor") not in ("1", "9/10", "1/2")):
                raise ValueError("Invalid evacuation beach handling record.")
            if handling.get("segment") == segment:
                load /= to_fraction(handling["factor"])
            beach_load += load
        if beach_load > capacity:
            raise ValueError("The convoy lacks weather-adjusted beach lift for the evacuation cargo.")
    spent = (before["spent"] if before["segment"] == segment else 0) + smp
    if spent > cruising_allowance(before):
        raise ValueError("The convoy lacks remaining SMPs in this naval segment.")
    return {**before, "cargo": manifest, "segment": segment, "spent": spent}
