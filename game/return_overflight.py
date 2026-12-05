"""Calculate optional AA encounters on a bombing flight's recorded return route."""
from counters.counter_faces import flipped_instance
from game.cas_defense import CASDefense
from game.target_aa import land_fire
from rules.air_operations import aircraft_wing_size
from rules.antiaircraft import target_aa
from rules.foundations import effective_option, to_fraction
from rules.interdiction import BAI_KINDS
from rules.overflight_aa import RETURN_AA_MISSIONS, engaging_aa, overflight_shot


def return_mission(view, flight):
    from game.turn_handoff import entries

    if not effective_option(view.turn_state["rules_profile"]["options"], "mid_course_aa") or not flight.get("position"):
        return None
    return next((entry for entry in reversed(entries(view)) if entry["action_id"] == flight["source"]
                 and entry["kind"] in RETURN_AA_MISSIONS and entry["payload"].get("target_kind") not in BAI_KINDS
                 and (entry["kind"] != "naval_air_strike" or flight["kind"] == "sortie")), None)


def resolve_return_aa(recovery, flight, unit, destination, waypoints, faces=None):
    view = recovery.view
    mission = return_mission(view, flight)
    if not mission or not isinstance(waypoints, (list, tuple)) or not waypoints or flight.get("range") is None:
        raise ValueError("Enable Mid-Course AA and use a bombing flight with a known return origin and range.")
    path = [tuple(flight["position"]), *(view.canonical_hex_key(site) for site in waypoints), destination]
    if len(path) - 1 > to_fraction(flight["range"]) or any(
            left == right or recovery.air.flight_distances(left, (right,), 1, (unit,)).get(right) != 1
            for left, right in zip(path, path[1:])):
        raise ValueError("Enter each adjacent, accessible hex of the return route within range.")
    definition = view.load_unit_definitions_lookup()[unit["type_id"]]
    side = flight["side"]
    label = "Daylight oil bombing" if RETURN_AA_MISSIONS[mission["kind"]] == "strategic" else "Operational bombing"
    formation = ((mission["payload"].get("defense") or {}).get("formation") or {}).get("plan") or {}
    batteries = [(index, view.hexes.get(site, {}).get("owner_side"),
                  land_fire(view, site, side, label, night=bool(formation.get("night"))))
                 for index, site in enumerate(path[1:-1], start=1)]
    before_face = view.effective_unit_face(unit)
    size = aircraft_wing_size(definition, before_face)
    if size not in (to_fraction("1/2"), 1):
        raise ValueError("Verify the returning aircraft's current size.")
    steps = int(2 * size)
    initial, current, disposition = steps, unit, None
    rolls = iter(faces) if faces is not None else None
    contacts = []

    def die(purpose):
        return view.dice_service.roll("1D10", purpose=purpose,
                                      manual_faces=None if rolls is None else [next(rolls, None)])

    for index, owner, fire in batteries:
        if not steps:
            break
        rating = definition["aircraft"][view.effective_unit_face(current)]
        combat = CASDefense.combat_rating(rating)
        aircraft = {"type": combat["kind"], "codes": combat["code"], "steps": steps}
        battery = target_aa(fire, aircraft)
        if not battery["base"]:
            continue
        if owner not in ("axis", "allied"):
            raise ValueError("Confirm ownership where enemy AA could cause a return-route loss.")
        locate = die("Return overflight contact")
        shot = die("Return overflight AA") if engaging_aa(battery["base"], locate["value"]) else None
        strength, result = overflight_shot(fire, aircraft, locate, shot)
        fire["aircraft"] = {unit["unit_id"]: {**aircraft, **battery}}
        if strength:
            fire["firing_heavy"] = [source["id"] for source in fire["sources"] if source["class"] == "heavy_mobile"]
        contacts.append({"index": index, "owner": owner, "fire": fire, "locate": locate, "shot": shot,
                         "strength": strength, "result": result})
        loss = int(result[0]) if result[0].isdigit() else 0
        if loss:
            steps = max(0, steps - loss)
            disposition = "EFT" if owner == side else "EHT"
            if steps:
                current, _ = flipped_instance(current, view.counter_project_dir)
                if aircraft_wing_size(definition, current["active_face"]) != to_fraction("1/2"):
                    raise ValueError("A one-step AA loss needs a reviewed reduced aircraft face.")
            else:
                current = None
    if rolls is not None and next(rolls, None) is not None:
        raise ValueError("Supply one die for each recorded overflight roll.")
    return {"mission": mission["kind"], "path": [list(site) for site in path], "steps": initial,
            "range": flight["range"], "surviving_steps": steps, "contacts": contacts}, current, disposition
