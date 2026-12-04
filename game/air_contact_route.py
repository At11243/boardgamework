"""Ordered GSP airdrop contacts under R16a 8.I–J, 11.C and 12.D."""
from counters.counter_faces import flipped_instance
from game.air_defense import AirDefense
from game.air_mission_defense import steps_lost
from rules.air_defense import air_to_air_result, antiaircraft_result, day_interception_range
from rules.air_operations import printed_air_range
from rules.air_replacements import air_steps
from rules.air_supply import air_supply_capacity, air_supply_ratings
from rules.air_transport import extended_airlift_available
from rules.foundations import ceil_whole, effective_option, floor_whole, to_fraction
from rules.turn_sequence import non_phasing_side


LEGS = ("outbound", "target", "return")


def route_points(origin, destination, contacts, leg):
    start, finish = (origin, destination) if leg == "outbound" else (destination, origin)
    points = [start]
    for contact in contacts:
        if contact["leg"] == leg and points[-1] != contact["site"]:
            points.append(contact["site"])
    return [*points, finish]


class AirContactRoute:
    def __init__(self, supply, aircraft, destination, contacts, escort_id, flight):
        self.supply, self.view, self.flight = supply, supply.view, flight
        self.transport_id = aircraft["unit_id"]
        self.escort_id = escort_id
        self.units = {self.transport_id: aircraft}
        self.definitions = self.view.load_unit_definitions_lookup()
        origin = aircraft["hex_key"]
        side, defender = flight["side"], non_phasing_side(self.view.turn_state)
        options = self.view.turn_state["rules_profile"]["options"]
        route = {leg: route_points(origin, destination, contacts, leg) for leg in ("outbound", "return")}
        limit = 2 * to_fraction(flight["aircraft_loads"][0]["printed_range"])
        outbound_aircraft = (aircraft,)
        if escort_id is not None:
            escort, escort_side, definition, face = supply.ready_aircraft(escort_id)
            if (escort_id == self.transport_id or escort_side != side or escort["hex_key"] != origin
                    or day_interception_range(definition, face) is None):
                raise ValueError("Select a ready day fighter at the departure airbase to escort this flight.")
            supply.check_launch_capacity(origin, side, [self.transport_id, escort_id])
            self.units[escort_id] = escort
            self.escort_printed = printed_air_range(definition["aircraft"][face])
            self.escort_extended = extended_airlift_available(definition)
            self.escort_range = 2 * self.escort_printed
            outbound_aircraft = (aircraft, escort)
        outbound = self.distance(route["outbound"], limit, outbound_aircraft)
        inbound = self.distance(route["return"], limit, (aircraft,))
        _, capacity = air_supply_capacity(outbound, flight["aircraft_loads"], flight["freezing"], "airdrop", "gsp")
        if to_fraction(flight["amount"]) > capacity:
            raise ValueError("The permitted shared route leaves insufficient capacity for the planned load.")
        flight.update(distance=outbound, capacity=str(capacity))
        air_supply_capacity(inbound, flight["aircraft_loads"], flight["freezing"], "airdrop", "gsp")
        self.distances = [outbound, inbound]
        self.contacts = []
        fighter_bases = {}
        route_distance = 0
        previous = origin
        for contact in contacts:
            leg, site = contact["leg"], contact["site"]
            if leg == "return" and (not self.contacts or self.contacts[-1]["leg"] != "return"):
                route_distance, previous = outbound, destination
            route_distance += self.distance((previous, site), limit,
                                            (aircraft,) if leg == "return" else outbound_aircraft)
            previous = site
            if leg == "target":
                route_distance = outbound
            if leg != "target":
                owner = self.view.hexes.get(site, {}).get("owner_side")
                controller, _ = self.view.assess_hex_occupation(site)
                if (controller or owner) != defender:
                    raise ValueError("Mid-course contacts require opposing-controlled airspace.")
                if (contact["fighters"] and not effective_option(options, "mid_course_interception")
                        or contact.get("aa") and not effective_option(options, "mid_course_aa")):
                    raise ValueError("Enable the optional mid-course rule for the chosen defense.")
            eligible = {row[0] for row in AirDefense(self.view, site).interceptors(defender, include_ids=True)} if contact["fighters"] else set()
            for fighter in contact["fighters"]:
                uid = fighter["id"]
                if uid not in eligible or uid in self.units:
                    raise ValueError("Each interceptor must be eligible at its contact and can be assigned once per route.")
                unit = self.view.units[uid]
                self.units[uid] = unit
                fighter_bases.setdefault(unit["hex_key"], []).append(uid)
                if any(type(fighter.get(field)) is not int for field in ("drm", "return_drm")):
                    raise ValueError("Confirm both air-combat DRMs.")
            if contact.get("aa"):
                antiaircraft_result(contact["aa"], 1, contact.get("aa_drm"))
            home = self.distance((site, origin), limit, (aircraft,))
            self.contacts.append({**contact, "distance": route_distance, "from_base": home})
        for base, ids in fighter_bases.items():
            supply.check_launch_capacity(base, defender, ids)

    def distance(self, points, maximum, aircraft):
        total = 0
        for left, right in zip(points, points[1:]):
            if left != right:
                distance = self.supply.flight_distances(left, [right], maximum, aircraft).get(right)
                if distance is None:
                    raise ValueError("Review aircraft range and neutral overflight permission along the route.")
                total += distance
        return total

    def rating(self, unit, field):
        face = self.view.effective_unit_face(unit)
        return to_fraction(self.definitions[unit["type_id"]]["aircraft"][face].get(field))

    def differential(self, attacker, defender, fallback, fatigued, route_distance):
        try:
            attack = self.rating(attacker, "attack_factor")
            defense = self.rating(defender, "air_defense")
        except ValueError:
            if type(fallback) is int and not fatigued:
                return fallback
            raise ValueError("Review the attack and defense ratings to apply the escort's combat penalty.") from None
        if attacker["unit_id"] == self.escort_id and route_distance > self.escort_printed:
            if self.escort_extended and 2 * route_distance <= 3 * self.escort_printed:
                attack = max(1, ceil_whole(3 * attack / 4))
            else:
                attack = max(1, floor_whole(attack / 2))
        if fatigued:
            if attacker["unit_id"] == self.escort_id:
                attack = floor_whole(attack / 2)
            if defender["unit_id"] == self.escort_id:
                defense = floor_whole(defense / 2)
        return floor_whole(attack - defense)

    def damage(self, unit, result):
        lost = steps_lost(result)
        if not lost:
            return unit
        definition = self.definitions[unit["type_id"]]
        steps = air_steps(definition, self.view.effective_unit_face(unit))
        if steps is None:
            raise ValueError("Review the strength of each aircraft before applying losses.")
        if lost >= steps:
            return None
        reduced, _ = flipped_instance(unit, self.view.counter_project_dir)
        if air_steps(definition, reduced["active_face"]) != steps - lost:
            raise ValueError("Assign a reviewed reduced-strength face before applying airborne losses.")
        return reduced

    def resolve(self, release, faces=None):
        current = dict(self.units)
        transport = self.transport_id
        escort = self.escort_id
        dice = iter(faces) if faces is not None else None
        launched = {transport: "airdrop"}
        if escort:
            launched[escort] = "escort"
        contacts = []
        stopped, escort_home = False, False
        escort_engagements = 0
        attempted = None

        def roll(label):
            return self.view.dice_service.roll("1D10", purpose=label, manual_faces=None if dice is None else [next(dice, None)])

        def shoot(shots, kind, source, target, strength, modifier):
            die = roll(f"Air route {kind}")
            chart = antiaircraft_result if kind == "aa" else air_to_air_result
            result = chart(strength, die["value"], modifier)["result"]
            shots.append({"kind": kind, "source": source, "target": target, "strength": strength, "modifier": modifier,
                          "roll": die, "result": result})
            current[target] = self.damage(current[target], result)
            return result

        def payload():
            if stopped or current[transport] is None:
                return 0
            if current[transport] == self.units[transport]:
                return int(self.flight["amount"])
            unit = current[transport]
            try:
                ratings = air_supply_ratings(self.definitions[unit["type_id"]], unit["active_face"], self.flight["aqm_assignment"])
                _, capacity = air_supply_capacity(self.flight["distance"], [ratings], self.flight["freezing"], "airdrop", "gsp")
            except ValueError:
                return 0
            return int(min(int(self.flight["amount"]), capacity))

        for contact in self.contacts:
            if contact["leg"] == "return" and attempted is None:
                attempted = payload()
                release(attempted)
            if stopped or current[transport] is None:
                break
            shots = []
            if escort and not escort_home:
                available = self.escort_range - 5 * bool(escort_engagements)
                if contact["distance"] + contact["from_base"] > 2 * available:
                    escort_home = True
            paired = escort if escort and current[escort] is not None and not escort_home else None
            escort_fought = transport_fired = False
            for fighter in contact["fighters"]:
                if stopped or current[transport] is None:
                    break
                uid = fighter["id"]
                target = paired if paired and not escort_fought else transport
                air_unit, interceptor = current[target], current[uid]
                fatigued = target == escort and bool(escort_engagements)
                escort_distance = (contact["distance"] + contact["from_base"]) / 2
                pair_fallback = fighter.get("escort_diff" if target == escort else "intercept_diff")
                attack = self.differential(interceptor, air_unit, pair_fallback, fatigued, escort_distance)
                returns = target == escort or fighter.get("return_fire") and not transport_fired
                retaliation = (self.differential(air_unit, interceptor, fighter.get("return_diff"), fatigued, escort_distance)
                               if returns else None)
                launched[uid] = "interception"
                result = shoot(shots, "interception", uid, target, attack, fighter["drm"])
                if returns:
                    shoot(shots, "return fire", target, uid, retaliation, fighter["return_drm"])
                    transport_fired |= target == transport
                if target == escort:
                    escort_fought = True
                    escort_engagements += 1
                    if current[escort] is None or result in ("R", "R*") or escort_engagements >= 2:
                        escort_home = True
                else:
                    stopped = result in ("R", "R*")
            aa = contact.get("aa", 0)
            dtm = None
            if "dtm_adjacent_aa" in contact and not stopped and current[transport] is not None:
                attempted = payload()
                release(attempted)
                dtm = {"base": aa, "adjacent": contact["dtm_adjacent_aa"], "drm": contact.get("aa_drm", 0)}
                dtm["automatic_loss"] = max(aa, dtm["adjacent"]) >= 10
                aa *= 2
            if not stopped and current[transport] is not None and aa:
                if contact["leg"] != "target":
                    die = roll("Air route overflight")
                    effective = 0 if die["value"] <= 5 else (aa + 1) // 2 if die["value"] <= 8 else aa
                    shots.append({"kind": "overflight", "strength": aa, "engaging_aa": effective, "roll": die})
                    aa = effective
                if aa:
                    bonus = 3 if dtm and dtm["automatic_loss"] else 0
                    stopped = shoot(shots, "aa", None, transport, aa, contact["aa_drm"] + bonus) in ("R", "R*")
            if dtm and dtm["automatic_loss"] and current[transport] is not None:
                current[transport] = self.damage(current[transport], "1")
            contacts.append({"leg": contact["leg"], "site": list(contact["site"]), "shots": shots,
                             "escort_engagements": escort_engagements, "escort_home": escort_home,
                             **({"determined": dtm} if dtm else {})})
        if attempted is None:
            attempted = payload()
            release(attempted)
        if dice is not None and next(dice, None) is not None:
            raise ValueError("Supply one die digit for each actual air defense roll.")
        spent = int(self.flight["amount"]) if current[transport] is None and not attempted else attempted
        return current, launched, str(spent), str(attempted), {"contacts": contacts, "return_distance": self.distances[1],
                                                               "escort": escort}
