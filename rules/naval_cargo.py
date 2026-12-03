"""Ordinary port and NSP lift under R16a 9.J and C16 pp10, 13, 19."""
from rules.foundations import to_fraction
from rules.naval_task_groups import naval_segment
from rules.opening_setup import PORT_BASING_CAPACITY
from rules.water_transport import ferry_load


def convoy_load(cargo):
    if cargo["kind"] in ("unit", "srp"):
        sp = to_fraction(cargo["sp"])
        if sp <= 0 or cargo["multiplier"] not in (1, 2, 3):
            raise ValueError("Review the unit's stacking and shipping weight.")
        return sp * cargo["multiplier"], sp
    load = ferry_load(cargo)
    return load, load


def surviving_srp(item, nation, service, shares, retained=0):
    sp = to_fraction(item["sp"]) - 1 - to_fraction(retained)
    if sp <= 0:
        return None
    return {"kind": "srp", "nation": nation, "service": service, "shares": shares,
            "sp": str(sp), "multiplier": item["multiplier"], "heavy": item["heavy"]}


def embarked_points(cargo):
    if not cargo:
        return 0
    companion = cargo.get("companion_srp")
    return to_fraction(cargo["sp"]) + (to_fraction(companion["sp"]) if companion else 0)


def convoy_booking(before, window, port_type, operation, cargo_id, cargo, capacity):
    if "Convoy" not in before["kind"] or not before["port"] or before.get("refueling") or port_type not in PORT_BASING_CAPACITY:
        raise ValueError("Select an available convoy in a verified friendly port.")
    manifest = dict(before.get("cargo", {}))
    if operation == "load" and cargo_id not in manifest and cargo["kind"] != "srp":
        manifest[cargo_id] = cargo
    elif operation == "unload" and manifest.get(cargo_id) == cargo:
        del manifest[cargo_id]
    else:
        raise ValueError("Cargo booking must add a new load or offload an existing consignment.")
    if sum(convoy_load(item)[0] for item in manifest.values()) > capacity:
        raise ValueError("This cargo exceeds the convoy's available NSP lift.")
    if port_type == "Small Port" and cargo["heavy"]:
        raise ValueError("Heavy cargo and LPs need a General or larger port in this workflow.")
    segment = naval_segment(window)
    smp = before["allowance"] if cargo["heavy"] or cargo["kind"] in ("stock", "srp") else 1
    spent = (before["spent"] if before["segment"] == segment else 0) + smp
    if spent > before["allowance"]:
        raise ValueError("The convoy lacks enough sea movement points to handle this cargo.")
    _, port_load = convoy_load(cargo)
    return {**before, "cargo": manifest, "segment": segment, "spent": spent}, port_load, smp
