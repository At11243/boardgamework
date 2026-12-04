"""Ordinary port and NSP lift under R16a 9.J and C16 pp10, 13, 19."""
from rules.foundations import to_fraction
from rules.naval_task_groups import naval_segment
from rules.opening_setup import PORT_BASING_CAPACITY
from rules.water_transport import ferry_load


def convoy_load(cargo):
    if cargo["kind"] in ("fuel", "base_stores"):
        field, rate = ("fuel_points", 30) if cargo["kind"] == "fuel" else ("nsp", 1)
        amount = to_fraction(cargo.get(field))
        if amount <= 0 or cargo["kind"] == "base_stores" and amount.denominator != 1:
            raise ValueError("Record a positive fuel consignment or whole NSPs of dedicated stores.")
        load = amount / rate
        return load, load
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


def convoy_booking(before, window, port_type, operation, cargo_id, cargo, capacity, *, beach=None):
    tender = cargo.get("tender") if cargo["kind"] == "fuel" else None
    if beach is not None:
        return beach_booking(before, window, cargo_id, cargo, beach)
    if (not (tender or "Convoy" in before["kind"]) or not before["port"]
            or before.get("refueling") or port_type not in PORT_BASING_CAPACITY):
        raise ValueError("Select an available convoy in a verified friendly port.")
    manifest = dict(before.get("cargo", {}))
    if tender:
        if tender not in before["members"] or to_fraction(cargo["fuel_points"]) > 15 or manifest:
            raise ValueError("Use an available type ST tanker with no other group cargo and at most 15 FP.")
    elif operation == "load" and cargo_id not in manifest and cargo["kind"] != "srp":
        manifest[cargo_id] = cargo
    elif operation == "unload" and manifest.get(cargo_id) == cargo:
        del manifest[cargo_id]
    else:
        raise ValueError("Cargo booking must add a new load or offload an existing consignment.")
    if sum(convoy_load(item)[0] for item in manifest.values()) > capacity:
        raise ValueError("This cargo exceeds the convoy's available NSP lift.")
    if any(item["kind"] == "base_stores" for item in manifest.values()) and len(manifest) != 1:
        raise ValueError("A convoy carrying dedicated naval base stores may carry no other cargo.")
    if port_type == "Small Port" and cargo["heavy"]:
        raise ValueError("Heavy cargo and LPs need a General or larger port in this workflow.")
    segment = naval_segment(window)
    smp = before["allowance"] if cargo["heavy"] or cargo["kind"] in ("stock", "srp", "fuel", "base_stores") else 1
    spent = (before["spent"] if before["segment"] == segment else 0) + smp
    if spent > before["allowance"]:
        raise ValueError("The convoy lacks enough sea movement points to handle this cargo.")
    _, port_load = convoy_load(cargo)
    after = {**before, "segment": segment, "spent": spent}
    if not tender:
        after["cargo"] = manifest
    return after, port_load, smp


def beach_booking(before, window, cargo_id, cargo, craft):
    """Land a portion of embarked GSPs using committed LCs or LBs, R16a 9.J.5."""
    manifest = dict(before.get("cargo", {}))
    aboard = manifest.get(cargo_id)
    quantity = to_fraction(cargo.get("gsp"))
    if (before["port"] or before.get("refueling") or "Convoy" not in before["kind"]
            or cargo.get("kind") != "stock" or cargo.get("lp_thirds") != 0 or cargo.get("heavy")
            or quantity.denominator != 1 or quantity <= 0 or aboard is None
            or aboard.get("kind") != "stock" or any(cargo.get(field) != aboard.get(field)
                                                   for field in ("kind", "nation", "from_terminal"))
            or quantity > to_fraction(aboard["gsp"]) or craft not in ("LC", "LB")):
        raise ValueError("Use a committed LC or LB to land whole GSPs from this offshore convoy.")
    remaining = to_fraction(aboard["gsp"]) - quantity
    if remaining or aboard["lp_thirds"]:
        manifest[cargo_id] = {**aboard, "gsp": str(remaining)}
    else:
        del manifest[cargo_id]
    segment = naval_segment(window)
    infantry = 2 if before["kind"] == "Slow Convoy" else 4
    smp = infantry + (2 if craft == "LC" else 4)
    spent = (before["spent"] if before["segment"] == segment else 0) + smp
    if spent > before["allowance"] or before.get("held_segment") == segment:
        raise ValueError("The convoy lacks enough SMPs to tranship and unload supplies this segment.")
    return {**before, "segment": segment, "spent": spent, "cargo": manifest}, 0, smp
