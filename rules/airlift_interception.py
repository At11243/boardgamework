"""Escort endurance and replay for the outbound Rule 8.I ground-airlift contacts."""
from rules.air_engagement import CHOICES, replay_engagement
from rules.foundations import to_fraction


OUTBOUND_UNSUPPORTED_CHOICES = frozenset(CHOICES) - {"escort_bypass", "destroyer_bypass"}


def escorts_at(escorts, engagements, retired, distance):
    return [uid for uid, profile in escorts.items() if uid not in retired
            and distance <= 2 * to_fraction(profile["range"]) - 5 * bool(engagements.get(uid))]


def update_escorts(result, escorts, engagements, retired):
    paired = {uid for stage in result["engagements"] for pair in stage["pairs"] for uid in pair}
    for uid in escorts:
        engagements[uid] = engagements.get(uid, 0) + int(uid in paired)
        outcome = result["outcomes"][uid]
        if not outcome["steps"] or outcome["return"] or engagements[uid] >= 2:
            retired.add(uid)


def airlift_interrupted(result, transports, profiles):
    return any((outcome := result["outcomes"][uid])["return"] or outcome["steps"] < profiles[uid]["steps"]
               for uid in transports)


def airlift_atac_disposition(row, uid):
    route = row.get("outbound_atac") or {}
    dispositions = set()
    for contact in route.get("contacts", ()):
        formation = contact["formation"]
        if uid in formation["profiles"] and formation["result"]["outcomes"][uid]["steps"] < formation["profiles"][uid]["steps"]:
            side = row["side"] if uid in route["escorts"] or uid in {
                load["unit_id"] for load in row["aircraft_loads"]} else contact["controller"]
            dispositions.add("EFT" if contact["owner"] == side else "EHT")
    return next(iter(dispositions)) if len(dispositions) == 1 else None


def validate_airlift_atac(route, transports, origin, destination, distance, side, site_key):
    if (not isinstance(route, dict) or not isinstance(route.get("path"), list)
            or not isinstance(route.get("contacts"), list) or not isinstance(route.get("escorts"), dict)):
        raise ValueError("Record the outbound fighter route, escorts and reached contacts.")
    path = [site_key(site) for site in route["path"]]
    if (len(path) < 3 or len(path) != distance + 1 or len(set(path)) != len(path)
            or path[0] != origin or path[-1] != destination):
        raise ValueError("The fighter contacts must belong to the entered outbound airlift route.")
    escorts = route["escorts"]
    if (set(escorts).intersection(transports) or any(not isinstance(uid, str) or not uid
            or not isinstance(profile, dict) or type(profile.get("steps")) is not int or profile["steps"] not in (1, 2)
            or to_fraction(profile.get("range")) <= 0 for uid, profile in escorts.items())):
        raise ValueError("Record distinct escort aircraft with reviewed range and strength.")
    kinds = dict.fromkeys(escorts, "escort")
    remaining = {uid: profile["steps"] for uid, profile in escorts.items()}
    losses, engagements, retired = {}, {}, set()
    stopped, index = None, 0
    for contact in route["contacts"]:
        if (stopped or not isinstance(contact, dict) or type(contact.get("index")) is not int
                or not index < contact["index"] < distance or contact.get("owner") not in ("axis", "allied")
                or contact.get("controller") not in ("axis", "allied") or contact["controller"] == side):
            raise ValueError("Resolve ordered contacts in opposing-controlled airspace before any interruption.")
        index = contact["index"]
        formation = contact.get("formation")
        if not isinstance(formation, dict):
            raise ValueError("Record the intercepted airlift formation and results.")
        plan, profiles = formation.get("plan"), formation.get("profiles")
        if (not isinstance(plan, dict) or not isinstance(profiles, dict) or plan.get("night") or plan.get("cancelled")
                or plan.get("acev") or any(plan.get(choice) for choice in OUTBOUND_UNSUPPORTED_CHOICES)
                or formation.get("fire") != {"return_fire": False, "attack_drm": 0, "reply_drm": 0}):
            raise ValueError("Use the supported daylight outbound fighter formation.")
        active = escorts_at(escorts, engagements, retired, index)
        if plan.get("escorts", []) != active:
            raise ValueError("The recorded escorts must match their remaining range and engagements.")
        try:
            interceptors = [*plan.get("superiority", ()), *plan.get("destroyers", ())]
            if not interceptors or set(interceptors).intersection((*kinds, *transports)):
                raise ValueError("Commit distinct interceptors once per route.")
            for uid in (*transports, *active):
                profile = profiles[uid]
                if (profile["distance"] != index or profile.get("fatigued", False) != bool(engagements.get(uid))
                        or uid in remaining and remaining[uid] != profile["steps"]
                        or uid in active and profile["range"] != escorts[uid]["range"]
                        or uid in transports and profile["face"]["kind"] != "T"):
                    raise ValueError("The aircraft profile must reflect its flight and escort fatigue.")
            if any(profiles[uid].get("fatigued") for uid in interceptors):
                raise ValueError("Only continuing escorts use the mid-course fatigue rule.")
            outcomes = replay_engagement(formation, transports)
        except (KeyError, TypeError, AttributeError) as error:
            raise ValueError("Incomplete airlift interception evidence.") from error
        kinds.update(dict.fromkeys(interceptors, "interception"))
        for uid, outcome in outcomes.items():
            steps = profiles[uid]["steps"]
            remaining[uid] = outcome["steps"]
            if outcome["steps"] < steps:
                prior_loss, initial = losses.get(uid, (0, steps))
                losses[uid] = prior_loss + steps - outcome["steps"], initial
        if airlift_interrupted(formation["result"], transports, profiles):
            stopped = index
        update_escorts(formation["result"], active, engagements, retired)
    if route.get("stopped") != stopped or route.get("stopped") is not None and type(route["stopped"]) is not int:
        raise ValueError("A disrupted airlift must stop at its recorded interception.")
    return {**route, "path": [list(site) for site in path]}, kinds, losses
