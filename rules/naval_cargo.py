"""Ordinary port and NSP lift under R16a 9.J and C16 pp10, 13, 19."""
from rules.foundations import to_fraction
from rules.weather import BEACH_CARGO_SCALE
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


def nsp_capacity(ratings):
    capacity = to_fraction((ratings.get("capacity_code") or "").removesuffix("D"))
    if capacity.denominator != 1 or capacity <= 0:
        raise ValueError("Review the NSP's printed shipping capacity.")
    return int(capacity)


def barge_load(cargo, carrier):
    """R16a 9.J.3.b and C16 p13. Use the specific barge's printed lift."""
    if (not isinstance(cargo, dict) or cargo.get("kind") not in ("stock", "unit")
            or cargo.get("landing_barge") != carrier or not isinstance(carrier, str) or not carrier
            or type(cargo.get("heavy")) is not bool):
        raise ValueError("Record a supply shipment or ground counter on one reviewed landing barge.")
    if cargo["kind"] == "unit":
        if not isinstance(cargo.get("unit_id"), str) or not cargo["unit_id"] or cargo.get("terminal"):
            raise ValueError("Select an eligible ground counter for the barge's lift.")
    elif (not isinstance(cargo.get("nation"), str) or not cargo["nation"].strip()
          or cargo["heavy"] != bool(cargo.get("lp_thirds"))):
        raise ValueError("Record the supplying nation and the load's LP handling classification.")
    load, _ = convoy_load(cargo)
    if load <= 0:
        raise ValueError("A landing barge consignment needs a positive load.")
    return load


def barge_shipment(carrier):
    return f"barge:{carrier}"


def lost_barge_passengers(changes):
    passengers = {}
    for change in changes:
        cargo = (change["before"] or {}).get("landing_barge_cargo", {}).get("cargo", {})
        if change["after"] is None and cargo.get("kind") == "unit":
            passengers[cargo["unit_id"]] = barge_shipment(change["unit_id"])
    return passengers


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
    barge = cargo.get("landing_barge")
    if beach is not None:
        return beach_booking(before, window, cargo_id, cargo, beach)
    if (not (tender or "Convoy" in before["kind"]) or not before["port"]
            or before.get("refueling") or port_type not in PORT_BASING_CAPACITY):
        raise ValueError("Select an available convoy in a verified friendly port.")
    manifest = dict(before.get("cargo", {}))
    if barge is not None:
        if barge not in before["members"] or barge_load(cargo, barge) > to_fraction(capacity):
            raise ValueError("The shipment exceeds this landing barge's available lift.")
    elif tender:
        if tender not in before["members"] or to_fraction(cargo["fuel_points"]) > 15 or manifest:
            raise ValueError("Use an available type ST tanker with no other group cargo and at most 15 FP.")
    elif operation == "load" and cargo_id not in manifest and cargo["kind"] != "srp":
        manifest[cargo_id] = cargo
    elif operation == "unload" and manifest.get(cargo_id) == cargo:
        del manifest[cargo_id]
    else:
        raise ValueError("Cargo booking must add a new load or offload an existing consignment.")
    if barge is None and sum(convoy_load(item)[0] for item in manifest.values()) > capacity:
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
    if not tender and barge is None:
        after["cargo"] = manifest
    return after, port_load, smp


def barge_beach_booking(before, window, cargo, capacity, landing):
    """R16a 9.J.5.c,e,f and C16 p19. Discharge an embarked unit without transhipping."""
    carrier = cargo.get("landing_barge")
    sea = landing.get("sea")
    if (before["port"] or before["kind"] != "Slow Convoy" or before.get("refueling")
            or carrier not in before["members"] or cargo.get("kind") != "unit" or sea not in ("Calm", "Rough")
            or type(landing.get("cliff")) is not bool):
        raise ValueError("Unload a ground counter directly from a landing barge in Calm or Rough seas.")
    available = to_fraction(capacity) * BEACH_CARGO_SCALE[sea]
    if barge_load(cargo, carrier) > available:
        raise ValueError("The weather-adjusted landing barge lift is insufficient for this ground counter.")
    segment = naval_segment(window)
    smp = before["allowance"] if cargo["heavy"] else 2
    spent = (before["spent"] if before["segment"] == segment else 0) + smp
    if spent > before["allowance"] or before.get("held_segment") == segment:
        raise ValueError("The convoy lacks enough SMPs to unload at this beach.")
    return {**before, "segment": segment, "spent": spent}, smp, 4 + 3 * landing["cliff"]


def lc_beach_booking(before, window, reference, cargo, capacity, landing):
    """Transfer and immediately unload light ground cargo, R16a 9.J.5.b,c,f and C16 p19."""
    sea, craft = landing.get("sea"), landing.get("lc")
    manifest = dict(before.get("cargo", {}))
    if (before["port"] or "Convoy" not in before["kind"] or before.get("refueling")
            or not craft or craft not in before["members"] or manifest.get(reference) != cargo
            or cargo.get("kind") != "unit" or cargo.get("heavy") is not False or cargo.get("terminal")
            or cargo.get("landing_barge") or sea not in ("Calm", "Rough") or type(landing.get("cliff")) is not bool):
        raise ValueError("Transfer light ground cargo from this convoy's NSPs through a reviewed LC to a friendly beach.")
    if convoy_load(cargo)[0] > to_fraction(capacity) * BEACH_CARGO_SCALE[sea]:
        raise ValueError("The weather-adjusted landing craft lift is insufficient for this ground counter.")
    segment = naval_segment(window)
    # The shared convoy track books two transhipment SMPs once for both vessels.
    smp = 2 + (2 if before["kind"] == "Slow Convoy" else 4)
    spent = (before["spent"] if before["segment"] == segment else 0) + smp
    if spent > before["allowance"] or before.get("held_segment") == segment:
        raise ValueError("The convoy lacks enough SMPs to transfer and unload at this beach.")
    del manifest[reference]
    return {**before, "segment": segment, "spent": spent, "cargo": manifest}, smp, 4 + 3 * landing["cliff"]


def barge_transhipment(before, window, reference, cargo, capacity, sea):
    """R16a 9.J.5.b.iii and C16 p19. Both ships use four SMP on their shared convoy track."""
    barge = cargo.get("landing_barge")
    original = before.get("cargo", {}).get(reference)
    if (before["port"] or before["kind"] != "Slow Convoy" or before.get("refueling")
            or barge not in before["members"] or sea not in ("Calm", "Rough") or not original
            or original["kind"] != "unit" or cargo != {**original, "landing_barge": barge}
            or barge_load(cargo, barge) > to_fraction(capacity)):
        raise ValueError("Transfer eligible ground cargo from a convoy's NSP hold into an empty barge with sufficient lift.")
    segment = naval_segment(window)
    smp = 4
    spent = (before["spent"] if before["segment"] == segment else 0) + smp
    if spent > before["allowance"] or before.get("held_segment") == segment:
        raise ValueError("The convoy lacks enough SMPs to transfer cargo to its landing barge.")
    manifest = dict(before["cargo"])
    del manifest[reference]
    return {**before, "segment": segment, "spent": spent, "cargo": manifest}, smp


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
