"""One supply aircraft and optional escort facing a reviewed defense contact."""
from counters.counter_faces import flipped_instance
from game.air_defense import AirDefense
from game.air_transfer import AirMission
from rules.air_defense import air_to_air_result, antiaircraft_result, day_interception_range
from rules.air_operations import aircraft_wing_size, printed_air_range
from rules.air_supply import air_supply_capacity, air_supply_ratings
from rules.turn_sequence import non_phasing_side
from rules.foundations import effective_option


def steps_lost(result):
    return int(result[0]) if result[0].isdigit() else 0


class AirMissionDefense:
    def __init__(self, view, target, aircraft, settings):
        self.view, self.target, self.aircraft, self.settings = view, target, aircraft, settings
        self.fighter = self.escort = None
        uid = settings.get("fighter")
        self.definitions = view.load_unit_definitions_lookup()
        defender = non_phasing_side(view.turn_state)
        self.waypoint = settings.get("waypoint")
        self.contact = self.waypoint or target
        options = view.turn_state["rules_profile"]["options"]
        if self.waypoint and ((uid and not effective_option(options, "mid_course_interception"))
                              or (settings.get("aa") and not effective_option(options, "mid_course_aa"))):
            raise ValueError("Enable the matching optional mid-course rule before resolving this contact.")
        if self.waypoint:
            owner = view.hexes.get(self.waypoint, {}).get("owner_side")
            controller, _ = view.assess_hex_occupation(self.waypoint)
            if (controller or owner) != defender:
                raise ValueError("Mid-course contact requires an opposing-controlled overflight hex.")
        if escort_id := settings.get("escort"):
            if escort_id == aircraft["unit_id"]:
                raise ValueError("The escort must be a separate fighter.")
            mission = AirMission(view)
            escort, side, definition, face = mission.ready_aircraft(escort_id)
            if (side == defender or escort["hex_key"] != aircraft["hex_key"] or day_interception_range(definition, face) is None):
                raise ValueError("Use a ready friendly day fighter at the flight's departure airbase.")
            escort_range = printed_air_range(definition["aircraft"][face]) * 2
            if not mission.flight_distances(aircraft["hex_key"], [self.contact], escort_range, (aircraft, escort)).get(self.contact):
                raise ValueError("Review the escort’s range and neutral overflight access to the combat contact.")
            mission.check_launch_capacity(aircraft["hex_key"], side, [aircraft["unit_id"], escort_id])
            self.escort = escort
        if uid:
            if uid not in {row[0] for row in AirDefense(view, self.contact).interceptors(defender, include_ids=True)}:
                raise ValueError("That fighter cannot still intercept at this target.")
            self.fighter = view.units[uid]
        self.return_fire = bool(self.fighter and (self.escort or settings.get("return_fire")))
        if not self.fighter and not self.escort and not settings.get("aa"):
            raise ValueError("Assign an eligible fighter or record confirmed AA.")
        if self.fighter:
            air_to_air_result(settings.get("intercept_differential"), 1, settings.get("intercept_drm"))
            if self.return_fire:
                air_to_air_result(settings.get("return_differential"), 1, settings.get("return_drm"))
        if settings.get("aa"):
            antiaircraft_result(settings["aa"], 1, settings.get("aa_drm"))
        self.reduced = {}
        for unit in (aircraft if settings.get("aa") or self.fighter and not self.escort else None,
                     self.escort if self.fighter else None, self.fighter if self.return_fire else None):
            if unit is None:
                continue
            definition = self.definitions[unit["type_id"]]
            if aircraft_wing_size(definition, view.effective_unit_face(unit)) == 1:
                updated, _ = flipped_instance(unit, view.counter_project_dir)
                if aircraft_wing_size(definition, updated["active_face"]) != 1 / 2:
                    raise ValueError(f"Review the reduced-strength aircraft face for {unit['name']} before rolling.")
                self.reduced[unit["unit_id"]] = updated

    def damaged(self, unit, result):
        steps = steps_lost(result)
        if not steps or unit is None:
            return unit
        original = self.view.units[unit["unit_id"]]
        if steps == 1 and self.view.effective_unit_face(unit) == self.view.effective_unit_face(original):
            return self.reduced.get(unit["unit_id"])
        return None

    def resolve(self, flight, manual_faces=None):
        view, settings = self.view, self.settings
        faces = iter(manual_faces) if manual_faces is not None else None
        shots = []

        def roll_die(kind):
            digits = None if faces is None else [next(faces, None)]
            roll = view.dice_service.roll("1D10", purpose=f"Supply flight {kind}",
                                         manual_faces=digits)
            return roll

        def shoot(kind, strength, modifier):
            roll = roll_die(kind)
            evaluate = antiaircraft_result if kind == "aa" else air_to_air_result
            result = evaluate(strength, roll["value"], modifier)["result"]
            shots.append({"kind": kind, "strength": strength, "modifier": modifier, "roll": roll, "result": result})
            return result

        aircraft, fighter, escort = self.aircraft, self.fighter, self.escort
        returned = False
        if fighter:
            outgoing = shoot("interception", settings["intercept_differential"], settings["intercept_drm"])
            incoming = (shoot("return fire", settings["return_differential"], settings["return_drm"])
                        if self.return_fire else "-")
            if escort is not None:
                escort = self.damaged(escort, outgoing)
            else:
                aircraft = self.damaged(aircraft, outgoing)
            fighter = self.damaged(fighter, incoming)
            returned = self.escort is None and outgoing in ("R", "R*")
        if aircraft and not returned and settings.get("aa"):
            aa = settings["aa"]
            if self.waypoint:
                roll = roll_die("overflight")
                effective = 0 if roll["value"] <= 5 else (aa + 1) // 2 if roll["value"] <= 8 else aa
                shots.append({"kind": "overflight", "strength": aa, "engaging_aa": effective, "roll": roll})
                aa = effective
            if aa:
                result = shoot("aa", aa, settings["aa_drm"])
                aircraft = self.damaged(aircraft, result)
                returned = result in ("R", "R*")
        if faces is not None and next(faces, None) is not None:
            raise ValueError("Supply one die digit for each air defense roll.")
        amount = flight["amount"]
        if aircraft is not None and not returned and aircraft["active_face"] != self.aircraft["active_face"]:
            try:
                ratings = air_supply_ratings(self.definitions[aircraft["type_id"]], aircraft["active_face"],
                                             flight["aqm_assignment"])
                _, capacity = air_supply_capacity(flight["distance"], [ratings], flight["freezing"],
                                                  flight["operation"], flight["resource"])
                amount = str(min(int(amount), capacity))
            except ValueError:
                amount = "0"
        if returned or aircraft is None:
            amount = "0"
        return aircraft, fighter, escort, amount, {"fighter": self.fighter["unit_id"] if self.fighter else None,
                                                   "escort": self.escort["unit_id"] if self.escort else None,
                                                   "waypoint": list(self.waypoint) if self.waypoint else None,
                                                   "shots": shots, "returned": returned}
