"""Outbound ground-airlift contacts under R16a 8.J, 8.M.2 and 12.C–D."""
from rules.air_defense import antiaircraft_result
from rules.antiaircraft import target_aa, validate_aa_fire
from rules.dice import validate_roll
from rules.overflight_aa import engaging_aa


def resolve_airlift_fire(fire, profiles, roll):
    """Resolve the whole force in one overflown hex before applying losses."""
    aircraft = {uid: {**profile, **target_aa(fire, profile)} for uid, profile in profiles.items()}
    if not any(plane["base"] for plane in aircraft.values()):
        return None
    dice = []

    def die(kind, purpose):
        record = validate_roll(roll(kind, purpose))
        if (record["roll_type"], record["purpose"]) != (kind, purpose):
            raise ValueError("Record the correct roll for each outbound AA step.")
        dice.append(record)
        return record["value"]

    contact = die("1D10", "Airlift overflight contact")
    shots = {}
    for uid, plane in aircraft.items():
        strength = engaging_aa(plane["base"], contact) * (2 if "L" in plane["codes"] else 1)
        result = (antiaircraft_result(strength, die("1D10", "Airlift overflight AA"), plane["modifier"])["result"]
                  if strength else "-")
        shots[uid] = {"strength": strength, "result": result}
    candidates = [uid for uid, shot in shots.items() if shot["result"] == "-"]
    returned = []
    for shot in shots.values():
        if shot["result"] == "1R" and candidates:
            limit = 100 - 100 % len(candidates)
            index = die("percentile", "Airlift secondary AA return") - 1
            while index >= limit:
                index = die("percentile", "Airlift secondary AA return") - 1
            returned.append(candidates.pop(index % len(candidates)))
    firing = [source["id"] for source in fire["sources"] if source["class"] == "heavy_mobile"] if (
        any(shot["strength"] for shot in shots.values())) else []
    return {"fire": {**fire, "aircraft": aircraft, "firing_heavy": firing}, "rolls": dice,
            "shots": shots, "secondary_returns": returned}


def airlift_disrupted(contact):
    return any(shot["result"] != "-" for shot in contact["shots"].values())


def airlift_aa_losses(contact):
    return {uid: int(shot["result"][0]) for uid, shot in contact["shots"].items()
            if shot["result"] in ("1", "1R", "2")}


def airlift_loss_disposition(row, uid):
    for contact in (row.get("outbound_aa") or {}).get("contacts", ()):
        if uid in airlift_aa_losses(contact):
            return "EFT" if contact["owner"] == row["side"] else "EHT"
    return None


def validate_airlift_route(route, ids, origin, destination, distance, side, site_key):
    if (not isinstance(route, dict) or not isinstance(route.get("path"), list)
            or not isinstance(route.get("contacts"), list) or not 1 <= len(ids) <= 100):
        raise ValueError("Record the outbound route and airlift force.")
    path = [site_key(site) for site in route["path"]]
    if (len(path) < 3 or len(path) != distance + 1 or len(set(path)) != len(path)
            or path[0] != origin or path[-1] != destination):
        raise ValueError("The recorded airlift route must connect both bases via the intermediate hexes in order.")
    arrived, index, losses = True, 0, {}
    for contact in route["contacts"]:
        if (not arrived or not isinstance(contact, dict) or type(contact.get("index")) is not int
                or not index < contact["index"] < len(path) - 1 or not isinstance(contact.get("rolls"), list)
                or contact.get("owner") not in ("axis", "allied")):
            raise ValueError("Resolve each outbound AA hex once, in route order, until the lift is disrupted.")
        index = contact["index"]
        fire = contact.get("fire")
        shots = contact.get("shots")
        if not isinstance(shots, dict) or any(not isinstance(shot, dict) for shot in shots.values()):
            raise ValueError("Record the outbound AA results for each transport.")
        profiles = validate_aa_fire(fire, set(ids), fired=any(shot.get("strength") for shot in shots.values()))
        if (set(profiles) != set(ids) or fire["mission"] != "operational" or fire["side"] == side
                or fire["determined"] or fire["night"] or fire["divisor"] != 1
                or any(plane["type"] != "T" for plane in profiles.values())
                or any(source["class"] == "ship" for source in fire["sources"])):
            raise ValueError("Only eligible land AA may engage the outbound Type T airlift.")
        dice = iter(contact["rolls"])
        replay = resolve_airlift_fire(fire, {uid: profiles[uid] for uid in ids}, lambda *_: next(dice, None))
        if (not replay or any(contact.get(key) != value for key, value in replay.items())
                or next(dice, None) is not None):
            raise ValueError("Outbound AA evidence must replay the recorded shots and returns.")
        if airlift_disrupted(contact):
            arrived = False
            losses = {uid: (steps, profiles[uid]["steps"])
                      for uid, steps in airlift_aa_losses(contact).items()}
    if type(route.get("arrived")) is not bool or route["arrived"] != arrived:
        raise ValueError("A disrupted lift cannot land its ground cargo.")
    return {**route, "path": [list(site) for site in path]}, losses
