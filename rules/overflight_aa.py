"""Rule 8.J overflight engagement and Air Return evidence."""
from rules.air_defense import antiaircraft_result
from rules.antiaircraft import target_aa, validate_aa_fire
from rules.dice import validate_roll
from rules.foundations import to_fraction


RETURN_AA_MISSIONS = {"airbase_strike": "operational", "infrastructure_strike": "operational",
                      "strategic_strike": "strategic", "naval_air_strike": "operational"}


def engaging_aa(points, die):
    if type(points) is not int or points < 0 or type(die) is not int or not 1 <= die <= 10:
        raise ValueError("An overflight needs whole AA points and a valid D10 result.")
    return 0 if die <= 5 else (points + 1) // 2 if die <= 8 else points


def overflight_shot(fire, aircraft, contact, shot):
    profile = target_aa(fire, aircraft)
    opening = validate_roll(contact)
    if opening["roll_type"] != "1D10" or opening["purpose"] != "Return overflight contact" or not profile["base"]:
        raise ValueError("Roll once for eligible enemy AA on this part of the return route.")
    base = engaging_aa(profile["base"], opening["value"])
    strength = base * (2 if "L" in aircraft["codes"] else 1)
    if not strength:
        if shot is not None:
            raise ValueError("A missed overflight contact cannot fire.")
        return strength, "-"
    die = validate_roll(shot)
    if die["roll_type"] != "1D10" or die["purpose"] != "Return overflight AA":
        raise ValueError("Resolve the overflight with one recorded AA die.")
    return strength, antiaircraft_result(strength, die["value"], profile["modifier"])["result"]


def validate_return_aa(row, site_key):
    plan = row["return_aa"]
    uid = row["unit_id"]
    if (not isinstance(plan, dict) or plan.get("mission") not in RETURN_AA_MISSIONS
            or not isinstance(plan.get("path"), list) or len(plan["path"]) < 3
            or not isinstance(plan.get("contacts"), list) or not isinstance(plan.get("range"), str)
            or type(plan.get("steps")) is not int or plan["steps"] not in (1, 2)):
        raise ValueError("Record the aircraft, range and intermediate return hexes.")
    path = [list(site_key(site)) for site in plan["path"]]
    if len(path) - 1 > to_fraction(plan["range"]) or any(a == b for a, b in zip(path, path[1:])):
        raise ValueError("Use a mapped, in-range return route.")
    initial = steps = plan["steps"]
    position, contacts, disposition = 0, [], None
    for contact in plan["contacts"]:
        if not isinstance(contact, dict) or not steps or type(index := contact.get("index")) is not int or not position < index < len(path) - 1:
            raise ValueError("Resolve return-route contacts in flown order, ending with any aircraft loss.")
        position = index
        fire = contact.get("fire")
        strength = contact.get("strength")
        if type(strength) is not int or strength < 0:
            raise ValueError("Record the AA strength brought to bear on the returning flight.")
        planes = validate_aa_fire(fire, {uid}, fired=bool(strength))
        aircraft = planes.get(uid)
        if (not aircraft or aircraft["steps"] != steps or fire["determined"] or fire["side"] == row["side"]
                or fire["mission"] != RETURN_AA_MISSIONS[plan["mission"]] or contact.get("owner") not in ("axis", "allied")):
            raise ValueError("Replay the aircraft's surviving strength against eligible enemy AA.")
        strength, result = overflight_shot(fire, aircraft, contact.get("locate"), contact.get("shot"))
        heavy = [source["id"] for source in fire["sources"] if source["class"] == "heavy_mobile"] if strength else []
        if contact.get("strength") != strength or contact.get("result") != result or fire["firing_heavy"] != heavy:
            raise ValueError("Replay the contacted AA, firing batteries and result.")
        loss = int(result[0]) if result[0].isdigit() else 0
        steps = max(0, steps - loss)
        if loss:
            disposition = "EFT" if contact["owner"] == row["side"] else "EHT"
        contacts.append(contact)
    if plan.get("surviving_steps") != steps or (steps == 0) != (row["mode"] == "lost"):
        raise ValueError("The aircraft's Air Return must match the applied losses.")
    if steps and (row["mode"] != "land" or path[-1] != list(site_key(row.get("site")))
                  or row.get("distance") != len(path) - 1 or row.get("range") != plan["range"]
                  or row.get("reduced") != (steps < initial)):
        raise ValueError("Land at the recorded route's endpoint with the surviving aircraft face.")
    if (row.get("disposition") != disposition or (row.get("contact") or row.get("reason")) !=
            ("overflight_aa" if disposition else None)):
        raise ValueError("Use the recorded overflight loss and its territory.")
    return {**plan, "path": path, "contacts": contacts}
