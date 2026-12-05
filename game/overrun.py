"""Stage a Rule 7.E ground overrun without changing the live campaign."""
from copy import deepcopy
from fractions import Fraction

from counters.counter_faces import identified_face
from counters.counter_state import stack_ids
from game.artillery_effects import artillery_stack
from game.fortification_operations import FortificationOperations, coastal_ground_rating, fortification_records
from game.ground_special_effects import active_kind
from game.soviet_opening import campaign_stacking, guided_invasion_turn, shock_artillery_cover
from game.soviet_politics import politics_history, soviet_ground
from rules.armour_engineers import combat_points
from rules.combat_odds import printed_ground_strength, supply_adjusted_ground_strength
from rules.coastal_defence import coastal_fortification_level
from rules.combat_modifiers import printed_hex_fortification, reduced_printed_fortifications
from rules.foundations import to_fraction
from rules.movement import classify_campaign_movement, resolve_hex_terrain
from rules.national_operations import german_motorised
from rules.national_defection import FINNISH_NAMES
from rules.overrun import (
    OVERRUN_WINDOWS, july_shock_review, opening_shock_odds, opening_shock_usage, overrun_loss, overrun_odds, overrun_roll_type,
    overrun_surcharge,
)
from rules.airborne import landing_disrupted
from rules.antiaircraft import organic_ground_strength
from rules.weather import parse_climate_zone
from rules.opening_setup import opening_movement_restriction
from rules.turn_sequence import current_substep, phasing_side
from rules.sides import nationality_key
from maps.mapping_fields import details_component_verified, reconcile_hexsides, terrain_component_verified

ROAD_TYPES = {"Tarmac Road", "Metalled Road", "Gravel Road"}
USABLE_LINE_TYPES = ROAD_TYPES | {"Track", "High Capacity Railway", "Low Capacity Railway",
                                  "Broad Gauge High Cap RR", "Broad Gauge Low Cap RR"}
OVERRUN_TERRAIN = {"Clear", "Steppe", "Hills/Desert Hills", "Desert", "Woods", "Wooded Hills"}
OVERRUN_SETTLEMENTS = {"None", "Town", "Large Town", "Point of Interest", "Small City", "Major City", "Great City"}


def reviewed_overrun_fort(view, target, definitions, *, reduced=None):
    props = view.map_definitions.get(target, {})
    fort = view.field_fortification_level(target)
    if reduced is None:
        reduced = reduced_printed_fortifications(fortification_records(view))
    if target not in reduced and details_component_verified(props):
        printed = printed_hex_fortification(props)
        fort = max(fort, {"Major Fortifications": 3, "Fortifications": 1}.get(printed, 0))
    residents = [view.units[uid] for uid in stack_ids(view.units, target)
                 if definitions.get(view.units[uid]["type_id"], {}).get("counter_category") == "Ground unit"]
    unguarded = bool(residents) and all(coastal_ground_rating(
        view, target, definitions[unit["type_id"]], view.effective_unit_face(unit)) == 0 for unit in residents)
    for unit in residents:
        definition = definitions[unit["type_id"]]
        if definition.get("review_status") != "Verified":
            continue
        face = view.effective_unit_face(unit)
        ratings = definition.get("ground", {}).get(face, {})
        try:
            if ratings.get("format") == "Fortification level":
                fort = max(fort, min(4, int(to_fraction(ratings.get("fortification_level")))))
            elif ratings.get("format") == "Coastal defense" and not unguarded:
                if details_component_verified(props) and props.get("port_fortification") == "Present":
                    fort = max(fort, 2)
                else:
                    fort = max(fort, coastal_fortification_level(to_fraction(ratings.get("cd_level"))))
        except ValueError:
            continue
    return fort


class GroundOverrun:
    def __init__(self, view, target, attacker_ids, *, attack_values, defence, settlement=None, fort=None,
                 use_road=False, line_usable=False, river_success=False, blockade=False,
                 hq_supply=False, exceptions_reviewed=False, airborne_stop=(), retreat_first=False,
                 opening_shock=False, july_shock=False):
        self.turn = deepcopy(view.turn_state)
        self.original = deepcopy(view.units)
        self.root = view.counter_project_dir
        self.window = current_substep(self.turn)["substep_id"]
        if not view.board_records or view.history_blocked() or self.window not in OVERRUN_WINDOWS:
            raise ValueError("Finish active movement or editing. Overrun is available during Movement, Pursuit, or combat advance.")
        candidates = view.overrun_opportunities().get(target, ())
        if not attacker_ids or len(set(attacker_ids)) != len(attacker_ids) or not set(attacker_ids).issubset(candidates):
            raise ValueError("Choose eligible attackers for this occupied hex.")
        if not exceptions_reviewed:
            raise ValueError("Confirm the applicable national and airborne rulings.")
        self.side = phasing_side(self.turn)
        self.target = target
        self.attackers = list(attacker_ids)
        self.definitions = view.load_unit_definitions_lookup()
        self.organic_defence = view.combat_organic_defence(target, definitions=self.definitions)
        if self.organic_defence and retreat_first:
            raise ValueError("Organic AA is fixed. The whole defending stack cannot retreat before the overrun.")
        self.attack_id = self.turn["resolved_attack_ids"][-1] if self.window == "combat_resolution" else None
        self.retreat_first = retreat_first
        self.airborne_stop = set(airborne_stop) | {uid for uid in self.attackers
                                                  if view.airborne_overrun_eligible(self.original[uid])}
        if self.airborne_stop - set(self.attackers):
            raise ValueError("Only participating counters can receive an airborne movement stop.")
        self.defenders = []
        for uid in stack_ids(self.original, target):
            unit = self.original[uid]
            definition = self.definitions.get(unit["type_id"], {})
            if definition.get("counter_category") == "Marker":
                continue
            port = view.map_definitions.get(target, {})
            if (definition.get("counter_category") == "Naval unit" and definition.get("review_status") == "Verified"
                    and port.get("port_component_verification_source") and (port.get("port") or {}).get("type")
                    and view.campaign_unit_side(definition, unit) in ("axis", "allied")):
                # Ground occupation decides ownership; resolve ships under 4.C.7 only after capture.
                continue
            if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit"
                    or view.campaign_unit_side(definition) not in ("axis", "allied")
                    or view.campaign_unit_side(definition) == self.side):
                raise ValueError("Resolve unverified, friendly, or other-service occupants before the overrun.")
            if active_kind(definition, view.effective_unit_face(unit)) == "Commando/Special Forces":
                raise ValueError("Special Forces cannot be overrun (R16a 14.C.4.b).")
            self.defenders.append(uid)
        if not self.defenders and not self.organic_defence:
            raise ValueError("The target must contain a verified opposing ground force.")
        fixed_batteries = [uid for uid in self.defenders if coastal_ground_rating(
            view, target, self.definitions[self.original[uid]["type_id"]], view.effective_unit_face(self.original[uid])) == 0]
        unguarded_battery = bool(self.defenders) and len(fixed_batteries) == len(self.defenders) and not self.organic_defence
        if unguarded_battery:
            for uid in self.attackers:
                unit = self.original[uid]
                definition = self.definitions[unit["type_id"]]
                face = view.regular_occupation_face(unit, definition)
                if FortificationOperations.is_capture_unit(definition, face):
                    break
            else:
                raise ValueError("Destroying an unguarded coastal battery requires a non-support ground counter of at least 1 SP.")
            defence = 0
        disrupted = (bool(self.defenders) and not self.organic_defence
                     and all(landing_disrupted(self.original[uid], view.movement_window()) for uid in self.defenders))
        disrupted_printed = None
        if disrupted:
            strengths = [printed_ground_strength(self.definitions[self.original[uid]["type_id"]],
                                                 view.effective_unit_face(self.original[uid]), attacking=False)
                         for uid in self.defenders]
            if None in strengths:
                raise ValueError("Verify each disrupted airborne counter's printed defence strength.")
            disrupted_printed = sum(strengths, Fraction())
            if retreat_first or opening_shock or july_shock:
                raise ValueError("Use the disrupted-airborne overrun procedure for this stack (R16a 10.N.4.c.v).")

        props = view.map_definitions.get(target, {})
        weather = view.evaluate_hex_weather(target)
        if not terrain_component_verified(props) or weather["status"] != "allowed":
            raise ValueError("Verify defending terrain and current weather.")
        terrain = resolve_hex_terrain(props, frozen_tier=weather["value"]["frozen_tier"])
        if terrain not in OVERRUN_TERRAIN:
            raise ValueError("Rule 7.E prohibits overruns into this terrain under the current weather.")
        if props.get("details_review_status") == "Verified" or props.get("review_status") == "Verified":
            settlement = (props.get("settlement") or {}).get("type") or settlement
        if settlement not in OVERRUN_SETTLEMENTS:
            raise ValueError("Confirm the target settlement from map or scenario evidence.")
        if settlement.endswith("City"):
            raise ValueError("Rule 7.E prohibits overruns into cities.")
        self.reduced = reduced_printed_fortifications(fortification_records(view))
        recorded_fort = reviewed_overrun_fort(view, target, self.definitions, reduced=self.reduced)
        if view.field_fortification_level(target) >= 3:
            raise ValueError(f"Recorded Level {view.field_fortification_level(target)} field fortifications prohibit an overrun under Rule 7.E.")
        if recorded_fort >= 3:
            raise ValueError(f"Recorded Level {recorded_fort} or improved fortifications prohibit an overrun under Rule 7.E.")
        if type(fort) is not int or not 0 <= fort <= 4:
            raise ValueError("Confirm the fortification level or its equivalent.")
        if fort < recorded_fort:
            raise ValueError(f"The reviewed fortification level must include the recorded Level {recorded_fort} works.")
        if fort >= 3:
            raise ValueError("Rule 7.E prohibits Level 3/4 and improved fortifications.")
        self.ends_movement = fort > 0
        self.info = {}
        self.modes = {}
        self.entry = {}
        attackers_sp = Fraction(0)
        attack, ase = Fraction(0), Fraction(0)
        river = False
        for uid in self.attackers:
            unit = self.original[uid]
            definition = self.definitions.get(unit["type_id"], {})
            if reason := opening_movement_restriction(unit, self.turn):
                raise ValueError(reason)
            if unit.get("entrained"):
                raise ValueError(f"{unit['name']} must detrain before an overrun.")
            if view.overrun_movement_ended(unit) and not view.airborne_overrun_eligible(unit):
                raise ValueError(f"{unit['name']} must finish this movement window.")
            face = identified_face(unit, unit.get("face_assignment") or definition, view.counter_project_dir)
            info = classify_campaign_movement(definition, unit, active_face=face)
            if info["status"] != "allowed" or info["value"].get("is_rail_only"):
                raise ValueError(f"{unit['name']} needs a verified overland movement allowance.")
            self.info[uid] = info["value"]
            allowance, mode = view.counter_movement_allowance(unit)
            if self.attack_id:
                mode = "Tactical"
            if mode not in ("Tactical", "Operational", "Pursuit", "Road Pursuit"):
                raise ValueError("This movement mode cannot overrun.")
            if self.window == "pursuit_movement":
                pursuit = view.pursuit_allowance_for_unit(unit, definition, road_only=mode == "Road Pursuit")
                if pursuit["status"] != "allowed" or not pursuit["value"].get("can_overrun", True):
                    raise ValueError(f"{unit['name']} cannot overrun in Pursuit.")
            self.modes[uid] = mode
            origin = unit["hex_key"]
            crossing, edge, linked, transport_verified = self.crossing(view, origin, props)
            if crossing["high_mountain"] == "Present" or crossing["relief"] in ("Mountain", "Wooded Mountain", "Jungle"):
                raise ValueError("A Mountain or Jungle hexside prohibits an overrun.")
            if crossing["fortification"] == "Major Fortifications":
                raise ValueError("A Major Fortification hexside prohibits an overrun.")
            self.ends_movement |= crossing["fortification"] == "Fortifications"
            river |= crossing["waterway"] == "Major River"
            needs_line = terrain in ("Woods", "Wooded Hills") or crossing["relief"] == "Wooded Hill"
            if (needs_line or use_road or mode == "Road Pursuit") and not transport_verified:
                raise ValueError("Verify transport on both sides of this overrun crossing.")
            if needs_line and (not USABLE_LINE_TYPES.intersection(linked) or not line_usable):
                raise ValueError("Woods and Wooded Hills need a verified usable transport link across the attack edge.")
            if use_road and (not ROAD_TYPES.intersection(linked) or not line_usable):
                raise ValueError("The double-road option needs a verified, serviceable road for every attacker.")
            if mode == "Road Pursuit" and not line_usable:
                raise ValueError("Confirm the verified Road Pursuit route is serviceable.")
            rating = to_fraction(attack_values.get(uid))
            if rating < 0 or (printed_ground_strength(definition, face, attacking=True) == 0 and rating != 0):
                raise ValueError("Enter a valid reviewed attack subtotal for each counter.")
            uphill = (crossing["coastal_cliff"] == "Present" or
                      crossing["escarpment"] == "Present" and crossing["higher_ground"] == "Neighbor hex")
            attack += rating / (2 if settlement in ("Town", "Large Town") or uphill else 1)
            points = view.combat_stacking_points(definition, face, unit["name"])
            attackers_sp += points
            if opening_shock or july_shock:
                descriptors = (definition.get("ground", {}).get(face, {}).get("descriptors")
                               or definition.get("faces", {}).get(face, {}).get("descriptors") or ())
                ase += combat_points(active_kind(definition, face), "Heavy" in descriptors, points, (1941, 6, 2))[0]
            context = {"definitions": self.definitions, "unit_side": self.side, "mode": mode, "ezoi": {},
                       "enemy_ground_hexes": view.enemy_ground_hexes(self.side, self.definitions) - {target},
                       "zoi_units": {k: u for k, u in self.original.items() if k not in self.defenders},
                       "organic_cleared_site": target if self.organic_defence else None,
                       "overrun_crossing": crossing, "overrun_links": linked if use_road or mode == "Road Pursuit" else (),
                       "overrun_road": use_road, "overrun_entry": True, "ignore_zoi_cost": bool(self.attack_id)}
            entry, _, reason = view.movement_edge_cost({**unit, "active_face": face}, origin, target, edge, context)
            if entry is None:
                if not transport_verified and "road" in reason.lower():
                    raise ValueError("Verify the shared transport before claiming road access.")
                raise ValueError(reason)
            self.entry[uid] = (entry, allowance - view.movement_points_spent(unit))
        self.river_required = river
        if river and (not river_success or not any(info["is_special_forces"] for info in self.info.values())):
            raise ValueError("A Major River requires a verified participating Special Forces unit and a confirmed Success Table S.")

        for uid in self.attackers:
            if view.ground_supply_status(self.original[uid]) != "Offensive":
                if not hq_supply or not any(
                    "HQ" in self.definitions[self.original[other]["type_id"]].get("unit_type", "")
                    and self.original[other]["hex_key"] == self.original[uid]["hex_key"]
                    and view.ground_supply_status(self.original[other]) == "Offensive" for other in self.attackers
                ):
                    raise ValueError("Each participant needs Offensive Supply or a participating co-located Offensive HQ.")
        if not self.attack_id and len(set(self.modes.values())) != 1:
            raise ValueError("Movement and Pursuit overruns require the stack to use the same movement mode.")

        base_defence = to_fraction(defence)
        if self.organic_defence and (base_defence < 0 or not self.defenders and base_defence):
            raise ValueError("Enter only the counter defence subtotal. Organic AA is added automatically.")
        defence = (base_defence + organic_ground_strength(self.organic_defence)) * (2 if fort >= 2 else 1)
        self.odds = overrun_odds(attack, defence, operational="Operational" in self.modes.values())
        if disrupted_printed is not None:
            if attack < disrupted_printed:
                raise ValueError("Match the disrupted airborne stack's printed defence to overrun it at 12:1.")
            self.odds = Fraction(12)
        if 1 <= self.odds <= 6 and not opening_shock and any(
                                     not (info["is_motorised"] or info["is_semi_motorised"])
                                     for info in self.info.values()):
            raise ValueError("At 6:1 or less every overrunning unit must be Motorised or Semi-Motorised.")
        if 1 <= self.odds < 4 and not blockade:
            raise ValueError("The 1:1 through 3:1 bands require a confirmed qualifying blockade relief.")
        self.weak_defence = not defence or not self.organic_defence and all(self.weak_unit(uid) for uid in self.defenders)
        self.opening_shock = opening_shock
        self.defenders_hold = False
        shock_evidence = {}
        if opening_shock or july_shock:
            allowed_turns = (1,) if opening_shock else (2, 3)
            if (not self.defenders or opening_shock and july_shock or guided_invasion_turn(view) not in allowed_turns or retreat_first or not all(
                soviet_ground(view, self.definitions[self.original[uid]["type_id"]]) for uid in self.defenders
            )):
                raise ValueError("Apply the dated Axis shock option against a Soviet stack in the guided invasion.")
        if opening_shock:
            self.odds = opening_shock_odds(self.turn, self.odds, ase)
            shock_evidence["opening_shock_ase"] = str(ase)
        if july_shock:
            defender_sp = sum(
                view.combat_stacking_points(self.definitions[unit["type_id"]], view.effective_unit_face(unit), unit["name"])
                for unit in (self.original[uid] for uid in self.defenders)
            )
            review = {"ase": str(ase), "zone": parse_climate_zone(props.get("weather_zone")), "defender_sp": str(defender_sp)}
            self.defenders_hold = july_shock_review(self.turn, self.odds, review)
            shock_evidence["july_shock"] = review
        self.loss_odds = Fraction(10) if july_shock else self.odds
        self.roll_type = overrun_roll_type(self.loss_odds, weak_defence=self.weak_defence)
        if retreat_first or opening_shock:
            self.roll_type = None
        self.attacking_sp = attackers_sp
        self.factors = (attack, defence)
        self.review = {"settlement": settlement, "fort": fort, "road": use_road, "line_usable": line_usable,
                       "movement_mode_rules": 1,
                       "river_required": river, "river_success": river_success and river,
                       "blockade": blockade, "hq_supply": hq_supply,
                       "attack_inputs": {uid: str(to_fraction(attack_values[uid])) for uid in self.attackers},
                       "defence_input": str(base_defence)}
        if disrupted_printed is not None:
            self.review["disrupted_airborne_printed"] = str(disrupted_printed)
        if shock_evidence:
            self.review.update(shock_evidence)
            candidate = {"kind": "ground_overrun", "payload": {"before_turn": self.turn, "attackers": self.attackers,
                                                              "review": self.review}}
            opening_shock_usage([*politics_history(view), candidate])
        self.costs = {}
        for uid in self.attackers:
            entry, remaining = self.entry[uid]
            info = self.info[uid]
            definition = self.definitions[self.original[uid]["type_id"]]
            special = (info["is_special_forces"] or german_motorised(definition, info)
                       or nationality_key(definition.get("nationality") or "") in FINNISH_NAMES)
            surcharge = 1 if retreat_first else overrun_surcharge(self.odds, special=special)
            total = entry + surcharge
            if not self.attack_id and (total > remaining or remaining <= 0):
                raise ValueError(f"{self.original[uid]['name']} needs {total} MP and has {remaining} MP remaining.")
            self.costs[uid] = {"entry": str(entry), "surcharge": surcharge, "total": str(total)}
        if not self.defenders_hold:
            self.check_stacking(view, self.attackers)

    def crossing(self, view, origin, props):
        source = view.map_definitions.get(origin, {})
        forward = [edge for key, edge in view.movement_neighbors(origin, {}) if key == self.target]
        reverse = [edge for key, edge in view.movement_neighbors(self.target, {}) if key == origin]
        if len(forward) != 1 or len(reverse) != 1:
            raise ValueError("Verify the adjacent overrun hexside.")
        fields = ("waterway", "high_mountain", "relief", "fortification", "escarpment", "coastal_cliff", "higher_ground")
        a, b = (record.get("hexsides", {}).get(str(i), {}) if details_component_verified(record) else {}
                for record, i in ((source, forward[0]), (props, reverse[0])))
        crossing, _ = reconcile_hexsides(a, b, fields)
        if self.target in self.reduced:
            crossing["fortification"] = "None"
        for field in fields[:-1]:
            if field not in crossing:
                raise ValueError(f"Verify {field.replace('_', ' ')} on the shared hexside.")
        if crossing["escarpment"] == "Present" and "higher_ground" not in crossing:
            raise ValueError("Verify which side is higher at the escarpment.")
        transport_verified = all(record.get("transport_review_status") == "Verified" for record in (source, props))
        linked = [record["type"] for record in view.transport_segments.values()
                  if {record["source_key"], record["target_key"]} == {origin, self.target}] if transport_verified else []
        return crossing, forward[0], linked, transport_verified

    def weak_unit(self, uid):
        unit = self.original[uid]
        definition = self.definitions[unit["type_id"]]
        face = identified_face(unit, unit.get("face_assignment") or definition, self.root)
        data = definition.get("ground", {}).get(face, {})
        return (printed_ground_strength(definition, face, attacking=False, unit=unit) == 0
                or any(str(data.get(field, "")).strip() == "(1)" for field in ("defense", "combat_strength")))

    def check_stacking(self, view, attackers, units=None):
        if not attackers:
            return
        units = self.original if units is None else units
        entries = [{"definition": self.definitions[units[uid]["type_id"]],
                    "active_face": view.effective_unit_face(units[uid])} for uid in attackers]
        result = campaign_stacking(view, view.map_definitions.get(self.target), entries)
        if result["status"] != "allowed":
            raise ValueError(result["explanation"])

    def losses(self, roll):
        if self.retreat_first or self.opening_shock:
            return Fraction(0), False
        return overrun_loss(self.loss_odds, self.attacking_sp, roll, weak_defence=self.weak_defence)


def overrun_strength_input(view, unit, definition, *, attacking):
    """Populate the reviewed starting factor. The player confirms Rule 10 adjustments."""
    from game.interdiction import combat_zones, zones
    from game.soviet_special_operations import special_forces
    from rules.combat_modifiers import interdicted_combat_supply

    face = identified_face(unit, unit.get("face_assignment") or definition, view.counter_project_dir)
    if not attacking and definition.get("review_status") == "Verified":
        from game.target_aa import positional_aa_site, positional_aa_waiting
        from rules.positional_aa import is_positional_aa

        if is_positional_aa(definition, face):
            side = view.campaign_unit_side(definition, unit)
            if unit["unit_id"] in positional_aa_waiting(view, side):
                return 0
            position = positional_aa_site(view, unit["hex_key"], side)
            if position is not True:
                return 0 if position is False else None
    if not attacking and (coastal := coastal_ground_rating(view, unit["hex_key"], definition, face)) is not None:
        return coastal
    status = view.ground_supply_status(unit)
    supplied_zones, crossed_zones = (), ()
    if not special_forces(view, unit, definition):
        supplied_zones, crossed_zones = combat_zones(view, zones(view), unit, view.campaign_unit_side(definition, unit))
    status, _ = interdicted_combat_supply(status, supplied_zones)
    supplied = supply_adjusted_ground_strength(definition, face, status, attacking=attacking, unit=unit)
    value = supplied if supplied is not None else printed_ground_strength(definition, face, attacking=attacking, unit=unit)
    if value is not None and guided_invasion_turn(view) == 1 and soviet_ground(view, definition):
        definitions = view.load_unit_definitions_lookup()
        roles = artillery_stack(view, unit["hex_key"], "allied", definitions)[0]
        cover = shock_artillery_cover(view, roles, definitions)
        if cover is None:
            return None
        if not cover:
            value /= 2
    return value * interdicted_combat_supply(None, (*supplied_zones, *crossed_zones))[1] if value is not None else None
