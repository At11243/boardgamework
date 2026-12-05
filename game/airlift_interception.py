"""Plan and resolve outbound fighter contacts on a ground airlift."""
from collections import defaultdict

from counters.counter_faces import flipped_instance
from game.air_defense import AirDefense
from game.cas_defense import CASDefense, air_acev
from rules.air_defense import day_interception_range
from rules.air_engagement import AirEngagement, surviving_formation, validate_formation
from rules.airlift_interception import OUTBOUND_UNSUPPORTED_CHOICES, airlift_interrupted, escorts_at, update_escorts
from rules.air_operations import aircraft_wing_size, printed_air_range
from rules.air_transport import extended_airlift_available
from rules.foundations import effective_option, to_fraction
from rules.movement_sequence import opposite


def eligible_interceptors(view, site, side):
    owner = view.hexes.get(site, {}).get("owner_side")
    control, _ = view.assess_hex_occupation(site)
    if owner in ("axis", "allied") and (control or owner) == opposite(side):
        return AirDefense(view, site).interceptors(opposite(side), include_ids=True, require_target_control=False)
    return []


class AirliftInterception:
    def __init__(self, mission, path, side, aircraft, escort_ids, plans):
        self.mission, self.view, self.path, self.side = mission, mission.view, path, side
        view = self.view
        if not effective_option(view.turn_state["rules_profile"]["options"], "mid_course_interception"):
            raise ValueError("Enable Mid-Course Interception before planning outbound fighter contacts.")
        self.transports = [unit["unit_id"] for unit in aircraft]
        self.definitions = view.load_unit_definitions_lookup()
        self.escorts, self.plans, self.result, self.participants = {}, {}, [], {}
        self.engagements, self.retired, self.stopped = {}, set(), None
        if (not isinstance(plans, dict) or any(type(index) is not int or not 0 < index < len(path) - 1 for index in plans)
                or len(set(escort_ids)) != len(escort_ids) or set(escort_ids).intersection(self.transports)):
            raise ValueError("Choose distinct escorts and intermediate fighter contact hexes.")
        for uid in escort_ids:
            unit, allegiance, definition, face = mission.ready_aircraft(uid, mission_role="escort")
            if (allegiance != side or unit["hex_key"] != path[0] or day_interception_range(definition, face) is None):
                raise ValueError("Select ready day escorts at the airlift's departure base.")
            reach = printed_air_range(definition["aircraft"][face])
            self.escorts[uid] = {"range": str(reach), "steps": int(2 * aircraft_wing_size(definition, face))}
            self.participants[uid] = (unit, "escort")
        mission.check_launch_capacity(path[0], side, [*self.transports, *escort_ids])
        bases, used = defaultdict(list), set()
        for index, plan in sorted(plans.items()):
            groups = validate_formation(plan, self.transports)
            if (plan.get("night") or plan.get("cancelled") or plan.get("acev")
                    or any(groups[key] for key in OUTBOUND_UNSUPPORTED_CHOICES) or plan.get("escorts", []) != list(escort_ids)):
                raise ValueError("Use daylight formations with the committed escorts and the supported outbound orders.")
            fighters = [*plan.get("superiority", ()), *plan.get("destroyers", ())]
            eligible = {row[0]: row for row in eligible_interceptors(view, path[index], side)}
            if not fighters or set(fighters) & used or any(uid not in eligible for uid in fighters):
                raise ValueError("Choose fresh eligible interceptors once per flight, in opposing-controlled airspace.")
            used.update(fighters)
            for uid in fighters:
                bases[eligible[uid][2]].append(uid)
            self.plans[index] = plan, {uid: eligible[uid][3] for uid in fighters}
        for base, ids in bases.items():
            mission.check_launch_capacity(base, opposite(side), ids)

    def profile(self, unit, distance, *, escort=False):
        definition = self.definitions[unit["type_id"]]
        face = self.view.effective_unit_face(unit)
        size = aircraft_wing_size(definition, face)
        if size is None:
            raise ValueError("Review the aircraft's current strength before resolving interception.")
        rating = definition["aircraft"][face]
        reach = printed_air_range(rating)
        alternate = "back" if face == "front" else "front"
        reduced = definition["aircraft"].get(alternate) if size == 1 and aircraft_wing_size(definition, alternate) == 1 / 2 else None
        acev, soviet, bonus = air_acev(self.view, definition)
        return {"steps": int(2 * size), "distance": distance, "range": self.escorts[unit["unit_id"]]["range"] if escort else str(reach),
                "face": CASDefense.combat_rating(rating), "reduced": CASDefense.combat_rating(reduced) if reduced else None,
                "acev": acev, "soviet": soviet, "versus_soviet": bonus, "extended": extended_airlift_available(definition),
                "u3": self.view.ground_supply_status(unit) == "U3", "fatigued": bool(self.engagements.get(unit["unit_id"]))}

    def damage(self, unit, remaining):
        if not remaining:
            return None
        reduced, _ = flipped_instance(unit, self.view.counter_project_dir)
        if aircraft_wing_size(self.definitions[unit["type_id"]], reduced["active_face"]) != to_fraction("1/2"):
            raise ValueError("Review the reduced face before applying this airlift loss.")
        return reduced

    def engage(self, index, current, roll):
        if index not in self.plans:
            return
        site = self.path[index]
        plan, fighters = self.plans[index]
        active = escorts_at(self.escorts, self.engagements, self.retired, index)
        plan = surviving_formation(plan, self.escorts.keys() - set(active))
        for uid in active:
            escort = current[uid]
            if any(self.mission.flight_distances(left, (right,), 1, (escort,)).get(right) != 1
                   for left, right in zip(self.path[:index], self.path[1:index + 1])):
                raise ValueError("The escort must have access along the outbound route to its contact.")
        profiles = {uid: self.profile(current[uid], index, escort=uid in active) for uid in (*self.transports, *active)}
        for uid, distance in fighters.items():
            unit = self.view.units[uid]
            self.participants[uid] = unit, "interception"
            current[uid] = unit
            profiles[uid] = self.profile(unit, distance)
        fire = {"return_fire": False, "attack_drm": 0, "reply_drm": 0}
        result = AirEngagement(self.transports, plan, profiles, roll, **fire).resolve()
        for uid, outcome in result["outcomes"].items():
            if outcome["steps"] < profiles[uid]["steps"]:
                current[uid] = self.damage(current[uid], outcome["steps"])
        if airlift_interrupted(result, self.transports, profiles):
            self.stopped = index
        update_escorts(result, active, self.engagements, self.retired)
        self.result.append({"index": index, "owner": self.view.hexes.get(site, {}).get("owner_side"),
                            "controller": opposite(self.side),
                            "formation": {"plan": plan, "profiles": profiles, "fire": fire, "result": result}})

    def receipt(self):
        return {"path": [list(site) for site in self.path], "escorts": self.escorts,
                "contacts": self.result, "stopped": self.stopped}
