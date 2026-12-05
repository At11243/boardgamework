"""Apply chart-reviewed Naval Unit Bombing effects in an active naval segment."""
from collections import Counter

from counters.counter_faces import face_pixmap, flipped_instance
from game.action_history import append_event
from game.air_transfer import AirMission, polar_night, winter_air_issue
from game.carrier_air import CarrierAir, naval_atac_efficiency
from game.cas_defense import CASDefense
from game.movement_sequence import orders, record_order, require_naval_side
from game.naval_ice import naval_ice_state
from game.naval_routes import naval_route_state, naval_weather
from game.naval_spotting import NavalSpotting
from game.naval_task_groups import NavalTaskGroups
from game.pursuit import active_entries
from game.sea_ice import sea_ice_conditions
from rules.air_operations import air_supply_allows_mission, aircraft_wing_size, printed_air_range
from rules.air_engagement import NIGHT_RANGES, validate_formation
from rules.antiaircraft import aa_nation, escort_aa_weights, expend_naval_aa, naval_aa_expenditure, naval_aa_points, naval_heavy_aa
from rules.carrier_air import deck_fuel, deck_mission_type
from rules.air_transport import extended_airlift_available
from rules.movement_sequence import NAVAL_ORDER_WINDOWS
from rules.naval_air_strike import (NAVAL_AIR_STRIKE, aerial_torpedo_points, located_group, naval_attack_factors,
                                   naval_bombing_points, naval_contact_order, require_attempt_slot,
                                   require_automatic_naval_weapon, require_torpedo_band,
                                   rolled_aerial_torpedoes, rolled_naval_bombing, validate_supply_bombing)
from rules.naval_air_spotting import BANDS
from rules.naval_task_groups import escort_firing_rosters, ship_fuel
from rules.naval_ice import air_strike_ice_modifiers
from rules.naval_combat import HIT_POINTS, SURFACE_SHIPS, surface_gunnery_drms
from rules.naval_service import CAPITAL_SHIPS, MAJOR_COMBATANTS, transit_counter_result
from rules.sides import nationality_key
from rules.foundations import to_fraction
from game.soviet_recovery import soviet_food_effects


class NavalAirStrike(AirMission):
    opening_mission = "bombing"

    def available(self):
        state = orders(self.view)
        return bool(state and state.naval and state.current and not self.view.history_blocked())

    def aircraft(self, uid, *, deck_cost=1):
        view = self.view
        state = orders(view)
        if not self.available():
            raise ValueError("Use Naval Cooperation during an active naval movement segment.")
        unit = view.units.get(uid)
        if unit is None:
            raise ValueError("Select a ready Naval Cooperation air counter.")
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
        face = view.effective_unit_face(unit)
        ratings = definition.get("aircraft", {}).get(face, {})
        kind = (ratings.get("aircraft_type_code") or "").strip().upper()
        if not kind or kind in ("UNKNOWN", "N/A", "G"):
            raise ValueError("Review the aircraft's printed type.")
        if unit.get("naval_air_home") and not unit.get("air_base"):
            side = view.campaign_unit_side(definition, unit)
            if (side not in ("axis", "allied") or view.campaign_control_issue(definition)
                    or not air_supply_allows_mission(view.ground_supply_status(unit), self.opening_mission)
                    or not aircraft_wing_size(definition, face)):
                raise ValueError("Choose an available reviewed carrier aircraft eligible for bombing.")
            CarrierAir(view).strike_deck(unit, side, definition, face, cost=deck_cost)
            return unit, side, definition, face
        if not state.can_cooperate(view.campaign_unit_side(definition, unit)):
            raise ValueError("Shore-based Naval Cooperation must use its eligible naval window.")
        repeat = require_attempt_slot(active_entries(view), uid, view.movement_window(), state.current, kind)
        return self.ready_aircraft(uid, naval=True, repeat_naval_bombing=repeat)

    def targets(self, side):
        groups = NavalTaskGroups(self.view)
        spotted = NavalSpotting(self.view).spotted_groups(side)
        return {gid: group for gid, group in groups.states().items() if gid in spotted and group["members"]
                and groups.group_side(gid) not in (None, side) and gid not in groups.engagements()}

    def polar_port(self, target):
        return bool(target and target["port"] and polar_night(self.view, tuple(target["site"])))

    def ice_modifiers(self, target):
        return air_strike_ice_modifiers(target, naval_ice_state(self.view)[0], sea_ice_conditions(self.view))

    def damage_profile(self, group, uid):
        view = self.view
        unit = view.units.get(uid)
        if not unit or uid not in group["members"] or unit["hex_key"] != tuple(group["site"]):
            raise ValueError("Select an intact ship counter in the contacted task group.")
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
        rating = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
        kind = (rating.get("ship_type") or "").strip().upper()
        if (definition.get("review_status") != "Verified" or kind not in SURFACE_SHIPS | CAPITAL_SHIPS | MAJOR_COMBATANTS
                or "flotilla" in (definition.get("unit_type") or "").casefold()):
            raise ValueError("Reviewed carrier, capital, escort and major combatant hulls can receive automatic hits.")
        protection = to_fraction(rating.get("protection"))
        if protection.denominator != 1 or not 1 <= protection <= len(HIT_POINTS):
            raise ValueError("Review the ship's printed hull protection before applying hits.")
        profile = {"code": kind, "protection": int(protection)}
        nation = nationality_key(definition.get("nationality") or "")
        if (nation in ("japan", "japanese") and kind in ("CA", "CL", "DD")
                and "L" in (rating.get("capacity_code") or "").strip().upper()):
            profile["ijn_long_lance"] = True
        return profile

    def declare(self, side, group, aircraft, *, centre, ruling, location_faces=None):
        view = self.view
        state = orders(view)
        target = self.targets(side).get(group)
        if not self.available() or not target or target["port"] or not ruling.strip() or not isinstance(aircraft, dict) or not aircraft:
            raise ValueError("Select a spotted task group at sea and declare all attacking forces.")
        if state.pending_naval_raid() or (state.current, side, group, target["zone"]) in state.naval_targets:
            raise ValueError("Finish the pending naval attack. Each target in this segment has one declaration.")
        flights, airbases = {}, {}
        for uid, choice in aircraft.items():
            unit, allegiance, definition, face = self.aircraft(uid)
            if allegiance != side:
                raise ValueError("Declare only ready aircraft from the attacking side.")
            if not isinstance(choice, dict) or choice.get("method") not in ("Bombing", "Torpedo bombing"):
                raise ValueError("Select the range band and attack method for each force.")
            band, method = choice.get("band"), choice["method"]
            escort = choice.get("role") == "escort"
            station, distance, kind, carrier = self.strike_route(uid, target, band, method, centre, escort=escort)
            require_attempt_slot(active_entries(view), uid, view.movement_window(), state.current, kind)
            ratings = definition["aircraft"][face]
            code = (ratings.get("capacity_code") or "").strip().upper()
            if not escort and method == "Torpedo bombing":
                require_automatic_naval_weapon(kind, code, torpedo=True)
            if not escort and method == "Bombing":
                naval_bombing_points(ratings.get("close_air_support"), kind, band, distance, printed_air_range(ratings),
                                     view.ground_supply_status(unit), at_sea=True, friendly=False, code=code)
            flights[uid] = (choice.get("leader") or uid, carrier, {
                "band": band, "method": method, "distance": distance, "type": kind,
                "ship": carrier["ship"] if carrier else None,
                **({"role": "escort"} if escort else {}),
            })
            if not carrier:
                airbases.setdefault(unit["hex_key"], []).append(uid)
        for origin, ids in airbases.items():
            self.check_launch_capacity(origin, side, ids)
        forces = {}
        for uid, (lead, _, flight) in flights.items():
            if lead != uid:
                continue
            if flight.get("role") == "escort":
                raise ValueError("Attach an escort to a bombing aircraft leading the force.")
            forces[uid] = flight
        for uid, (lead, _, flight) in flights.items():
            if lead == uid:
                continue
            if lead not in forces or bool(flight["ship"]) != bool(forces[lead]["ship"]):
                raise ValueError("Join a declared bomber flight using the same shore-based or embarked launch category.")
            if not flight.get("role") and flight["method"] != forces[lead]["method"]:
                raise ValueError("Bombers in each force must use the same attack method.")
            forces[lead].setdefault("wingmen", {})[uid] = flight
        fuel, launched = Counter(), set()
        for lead, deck, flight in flights.values():
            ship = flight["ship"]
            if not ship or (lead, ship) in launched:
                continue
            launched.add((lead, ship))
            fuel[ship] += 1
            if fuel[ship] > ship_fuel(deck["before_group"], ship):
                raise ValueError("The carrier needs one SMA point for each declared force it launches.")
        bombers = {uid for uid, (_, _, flight) in flights.items() if flight.get("role") != "escort"}
        if location_faces is not None and (not isinstance(location_faces, dict) or set(location_faces) != bombers):
            raise ValueError("Provide one location die for every bomber.")
        contacts = {}
        for leader, force in forces.items():
            members = {leader: {key: value for key, value in force.items() if key != "wingmen"}, **force.get("wingmen", {})}
            escorts = {uid: member for uid, member in members.items() if member.get("role") == "escort"}
            waves = {}
            for uid, member in members.items():
                if uid in escorts:
                    continue
                locate = view.dice_service.roll("1D10", purpose="Naval bombing target location",
                                                manual_faces=[location_faces[uid]] if location_faces is not None else None)
                waves.setdefault(naval_contact_order(locate["value"]), {})[uid] = {**member, "locate": locate}
            for contact, bombers_for_contact in sorted(waves.items()):
                first, *others = bombers_for_contact
                wingmen = {uid: bombers_for_contact[uid] for uid in others}
                if contact == min(waves):
                    wingmen.update(escorts)
                contacts[first] = {**bombers_for_contact[first], **({"formation": leader} if len(members) > 1 else {}),
                                   **({"wingmen": wingmen} if wingmen else {})}
        return record_order(view, "naval_raid", side, target=group, zone=target["zone"], mover=state.current,
                            station=list(station), forces=contacts, ruling=ruling)

    def strike_route(self, uid, target, band, method, centre, *, escort=False, deck_cost=1):
        unit, side, definition, face = self.aircraft(uid, deck_cost=deck_cost)
        deck = CarrierAir(self.view)
        carrier = (deck.strike_deck(unit, side, definition, face, cost=deck_cost)
                   if unit.get("naval_air_home") and not unit.get("air_base") else None)
        ratings = definition["aircraft"][face]
        printed = ratings["aircraft_type_code"].strip().upper()
        reach = printed_air_range(ratings)
        code = (ratings.get("capacity_code") or "").strip().upper()
        kind = (deck_mission_type(printed, "cap") if escort else
                next((part for part in printed.split("/") if part and part[-1] in "ABF"), None)
                if method == "Torpedo bombing" else deck_mission_type(printed, "strike"))
        if not kind or not escort and method == "Torpedo bombing" and "V" not in code:
            raise ValueError("The aircraft needs the applicable bombing type or Code V torpedo capability.")
        station = tuple(target["site"]) if target["port"] else self.view.canonical_hex_key(centre) if centre else None
        if station not in self.view.hexes:
            raise ValueError("Review the printed centre hex for an attack at sea.")
        recorded = naval_route_state(self.view)[0].get(station)
        if not target["port"] and recorded and recorded != target["zone"].upper():
            raise ValueError("Choose the printed centre of the target's current sea zone.")
        if band not in BANDS or band == "extended" and not extended_airlift_available(definition):
            raise ValueError("Choose a legal naval range band.")
        limit = reach * to_fraction(BANDS[band][0]) - (0 if target["port"] else 2)
        origin = tuple(carrier["origin"]) if carrier else unit["hex_key"]
        if self.polar_port(target):
            if issue := winter_air_issue(self.view, station, definition, face):
                raise ValueError(issue)
            limit = min(limit, NIGHT_RANGES["Arctic and Sub-Arctic"][self.view.turn_state["month"] - 1])
        if limit < 0:
            raise ValueError("Allow two additional hexes of range for naval attacks at sea.")
        distance = deck.distance(origin, station, limit, unit)
        if carrier:
            carrier["target_site"] = list(station)
        if not escort and method == "Torpedo bombing":
            require_torpedo_band(kind, code, band)
        return station, distance, kind, carrier

    def formation_members(self, state, force, side, target, station, carrier, states):
        wingmen, flights = {}, {}
        launches = {carrier["ship"]: carrier} if carrier else {}
        view = self.view
        entries = active_entries(view)
        for uid, order in force.get("wingmen", {}).items():
            cost = state.naval_launch_cost(force, order["ship"])
            member, owner, definition, face = self.aircraft(uid, deck_cost=cost)
            escort = order.get("role") == "escort"
            _, distance, kind, deck = self.strike_route(uid, target, order["band"], order["method"], station,
                                                       escort=escort, deck_cost=cost)
            if owner != side or bool(deck) != bool(carrier):
                raise ValueError("Fly the declared aircraft using the same shore-based or embarked launch category.")
            if deck:
                ship, gid = deck["ship"], deck["group_id"]
                launch = launches.get(ship)
                if launch is None:
                    launch = {**deck, "before_group": states[gid], "after_group": deck_fuel(states[gid], ship, cost)}
                    launches[ship] = launch
                    states[gid] = launch["after_group"]
                deck = {**deck, **{key: launch[key] for key in ("before_group", "after_group")}}
            ratings = definition["aircraft"][face]
            plane = {"unit_id": uid, "type": kind, "code": (ratings.get("capacity_code") or "").strip().upper(),
                     "range": str(printed_air_range(ratings)), "band": order["band"], "distance": distance,
                     "wings": str(aircraft_wing_size(definition, face))}
            repeat = require_attempt_slot(entries, uid, view.movement_window(), state.current, kind)
            wingmen[uid] = {"aircraft": plane, "role": "escort" if escort else "bomber",
                            **({"locate": order["locate"]} if not escort else {}),
                            **({"carrier": deck} if deck else {"shore_sortie": {"station": list(station), "repeat": repeat}})}
            flights[uid] = (member, plane, ratings, view.ground_supply_status(member))
        return wingmen, flights

    def record(self, uid, group, *, distance, band, method, locate_face, hits, disposition, ruling, friendly_group=None,
               attack_factors=None, attempts=None, successes=None, centre=None, bombing=None,
               defense_faces=None, bombing_faces=None, naval_raid=None):
        view = self.view
        state = orders(view)
        raid, force = None, None
        if naval_raid is not None:
            if not state:
                raise ValueError("Open the naval orders for the declared attack.")
            raid, force = state.naval_force(uid, naval_raid)
            if group != raid["target"] or bombing is None:
                raise ValueError("Resolve the target and defenses of the declared attack.")
            band, method, centre = force["band"], force["method"], tuple(raid["station"])
            locate_face = force["locate"]["faces"][0]
        elif state and state.pending_naval_raid():
            raise ValueError("Resolve the pending naval attack before starting another sortie.")
        deck_cost = state.naval_launch_cost(force, force["ship"]) if force else 1
        unit, side, definition, face = self.aircraft(uid, deck_cost=deck_cost)
        embarked = unit.get("naval_air_home") and not unit.get("air_base")
        if not embarked:
            require_naval_side(view, side, cooperation=True, resolving_raid=bool(raid))
        groups = NavalTaskGroups(view)
        target = groups.states().get(group) if raid else self.targets(side).get(group)
        if target is None or not ruling.strip():
            raise ValueError("Select a spotted enemy group and record the defenses, attack and damage rulings.")
        if raid and (side != raid["side"] or target["port"] or target["zone"] != raid["zone"] or group in groups.engagements()):
            raise ValueError("Resolve the declared attack against the same opposing group in its recorded sea zone.")
        ratings = definition["aircraft"][face]
        kind = ratings["aircraft_type_code"].strip().upper()
        reach = printed_air_range(ratings)
        code = (ratings.get("capacity_code") or "").strip().upper()
        in_port = target["port"]
        polar_port = self.polar_port(target)
        if polar_port:
            if issue := winter_air_issue(view, tuple(target["site"]), definition, face):
                raise ValueError(issue)
            if bombing is not None:
                raise ValueError("Use reviewed resolution for a polar-night attack on ships in port (R16a 3.B.2.b).")
        carrier, station = None, None
        if embarked or bombing is not None or polar_port:
            station, distance, kind, carrier = self.strike_route(uid, target, band, method, centre, deck_cost=deck_cost)
        if method == "Torpedo bombing":
            require_torpedo_band(kind, code, band)
        repeat = require_attempt_slot(active_entries(view), uid, view.movement_window(), state.current, kind)
        if not raid and not in_port and (state.current, side, group, target["zone"]) in state.naval_targets:
            raise ValueError("All attacking forces must share one declaration for this target and segment.")
        if (band not in BANDS or type(distance) is not int or distance < 0
                or distance + (0 if in_port else 2) > reach * to_fraction(BANDS[band][0])
                or band == "extended" and not extended_airlift_available(definition)):
            raise ValueError("Review range to the printed sea-zone center, the two-hex margin and any torpedo restriction.")
        if not in_port and not target["zone"]:
            raise ValueError("Review the group's current sea zone.")
        states = groups.states()
        if carrier:
            states[carrier["group_id"]] = carrier["after_group"]
        wingmen, other_flights = self.formation_members(state, force, side, target, station, carrier, states) if force and force.get(
            "wingmen") else ({}, {})
        friendlies = [gid for gid, item in states.items() if not item["port"] and item["members"]
                      and item["zone"] == target["zone"] and groups.group_side(gid) == side]
        if (not in_port and locate_face is None
                and (bombing is None or len(friendlies) > 1 or any(len(states[gid]["members"]) > 1 for gid in friendlies))):
            raise ValueError("Enter a reviewed location die when friendly contact would need a choice of ship or task group.")
        if bombing is not None and target["members"] and (in_port or locate_face is None or locate_face >= 6 or locate_face == 0):
            self.damage_profile(target, bombing.get("target_ship"))
        roll = (force["locate"] if force else None if in_port else
                view.dice_service.roll("1D10", manual_faces=[locate_face] if locate_face is not None else None,
                                       purpose="Naval bombing target location"))
        die = roll["value"] if roll else None
        if die == 1 and len(friendlies) > 1 and friendly_group not in friendlies:
            raise ValueError("Confirm the friendly group approached at half strength.")
        friendly = (friendlies[0] if len(friendlies) == 1 else friendly_group) if die == 1 else None
        actual = group if in_port else located_group(die, group, friendly)
        grade = view.ground_supply_status(unit)
        review = None
        automatic, defense, air_changes = None, None, None
        window = view.movement_window()
        wings = aircraft_wing_size(definition, face)
        plane = {"unit_id": uid, "type": kind, "code": code, "range": str(reach), "band": band,
                 "distance": distance, "wings": str(wings)}
        if bombing is not None:
            if hits or attack_factors is not None or disposition != "ready":
                raise ValueError("Use calculated attacks independently of adjudicated damage and aircraft results.")
            requested_cap = (bombing.get("defense") or {}).get("cap", [])
            if raid and isinstance(requested_cap, list) and any(uid in requested_cap for uid in state.naval_cap_used):
                raise ValueError("A CAP fighter can engage only one attacking force in this resolution.")
            flights = {uid: (unit, plane, ratings, grade), **other_flights}
            results, defense, air_changes, hits = self.resolve_bombing(
                flights, wingmen, side, station, target, states.get(actual), bool(actual and actual == friendly),
                bombing, defense_faces, bombing_faces, torpedo=method == "Torpedo bombing")
            automatic = results.pop(uid)
            for air_id, result in results.items():
                wingmen[air_id]["automatic"] = result
        if attack_factors is not None:
            effective = naval_attack_factors(attack_factors, grade, friendly_contact=bool(actual and actual == friendly))
            review = {"grade": grade, "before_supply": str(to_fraction(attack_factors)), "effective": str(effective),
                      "attempts": attempts, "successes": successes}
        if automatic is None:
            validate_supply_bombing(review, grade, actual=actual, friendly_contact=bool(actual and actual == friendly), hits=hits)
        if hits and actual is None:
            raise ValueError("A flight that did not locate a group cannot inflict hits.")
        before_group = states.get(actual)
        after_group = before_group
        ships = []
        profiles = {}
        spend_aa = naval_aa_expenditure((defense or {}).get("aa_fire"))
        if hits or spend_aa:
            if (actual in groups.engagements() or not set(hits) <= set(before_group["members"])
                    or any(type(count) is not int or count < 1 for count in hits.values())):
                raise ValueError("Allocate reviewed positive hits to the located group outside a pending surface combat.")
            profiles = {ship: self.damage_profile(before_group, ship) for ship in hits}
            sunk = set()
            for ship in dict.fromkeys([*hits, *sorted(spend_aa)]):
                old = view.units[ship]
                firing = expend_naval_aa(old) if ship in spend_aa else old
                new = transit_counter_result(firing, profiles[ship], hits[ship]) if ship in hits else firing
                ships.append({"unit_id": ship, "before": old, "after": new})
                if new is None:
                    sunk.add(ship)
            after_group = {**before_group, "members": [ship for ship in before_group["members"] if ship not in sunk]}
        after = None
        if disposition == "reduce":
            after, _ = flipped_instance(unit, view.counter_project_dir)
            if aircraft_wing_size(definition, after["active_face"]) != wings - to_fraction("1/2"):
                raise ValueError("Review the reduced face before applying the aircraft step loss.")
        elif disposition == "ready":
            after = dict(unit)
        elif disposition != "eliminate":
            raise ValueError("Review the aircraft's disposition after air defenses.")
        if after:
            after["last_air_mission"] = {"kind": "naval_unit_bombing", "player_turn": window[:2]}
        changes = [*(air_changes or [{"unit_id": uid, "before": unit, "after": after}]), *ships]
        pictures = {row["unit_id"]: face_pixmap(row["after"], view.counter_project_dir) for row in changes
                    if row["after"] and row["after"]["hex_key"] is not None}
        payload = {"window": window, "side": side, "mover": state.current, "target": group, "target_port": in_port, "friendly": friendly,
                   "group_id": actual, "before_group": before_group, "after_group": after_group,
                   "locate": roll, "hits": hits, "method": method, "ship_ratings": profiles,
                   "ruling": ruling.strip(), "counter_changes": changes, "aircraft": plane}
        if not in_port:
            payload["target_zone"] = target["zone"]
        if raid:
            payload["naval_raid"] = naval_raid
        if wingmen:
            payload["wingmen"] = wingmen
        if carrier:
            payload["carrier"] = carrier
        if review is not None:
            payload["bombing_supply"] = review
        if automatic is not None:
            payload.update(automatic=automatic, defense=defense, air_count=len(air_changes))
            if not carrier:
                payload["shore_sortie"] = {"station": list(station), "repeat": repeat}
        if before_group and (ice := self.ice_modifiers(before_group)):
            payload["ice_drms"] = ice
        state.apply_naval_strike(payload)
        result = "friendly contact at half strength" if actual and actual == friendly else "target located" if actual else "no contact"
        label = "Polar-night naval bombing" if polar_port else "Naval bombing"
        append_event(view.action_history, NAVAL_AIR_STRIKE, payload, f"{unit['name']} · {label} · {result}")
        view.apply_combat_counter_snapshots(changes, "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return payload

    def naval_fire(self, located, side, options, *, torpedo, ice):
        view = self.view
        state = view.turn_state
        definitions = view.load_unit_definitions_lookup()
        sources = []
        roster = escort_firing_rosters(located)
        grouping = {"escort_groups": roster} if roster else {}
        weights = escort_aa_weights(grouping)
        for uid in located["members"]:
            ship = view.units[uid]
            definition = definitions.get(ship["type_id"], {})
            face = definition.get("naval", {}).get(view.effective_unit_face(ship), {})
            printed = face.get("antiaircraft")
            code = (face.get("ship_type") or "").strip().upper()
            if definition.get("review_status") != "Verified" or not code or printed in (None, "", "Unknown", "UNKNOWN"):
                raise ValueError("Review each contacted ship's printed AA or use reviewed naval AA.")
            printed = 0 if printed == "N/A" else to_fraction(printed)
            flotilla = "flotilla" in (definition.get("unit_type") or "").casefold()
            spent = ship.get("naval_aa_spent", 0)
            points = naval_aa_points(printed, spent, located["port"])
            nation = aa_nation(definition.get("nationality"))
            sources.append({"id": uid, "class": "ship", "nation": nation, "points": str(points),
                            "heavy": str(points * naval_heavy_aa(code, flotilla)), "printed": str(printed),
                            "code": code, "flotilla": flotilla, "spent": spent})
        points = {source["id"]: to_fraction(source["points"]) * weights.get(source["id"], 1) for source in sources}
        nations = {source["nation"] for source in sources if points[source["id"]]}
        naval_nations = {"germany": "Germany", "soviet": "USSR", "italy": "Italy", "minor_axis": "Minor Nations",
                         "free_allied": "Free French"}
        from game.naval_ice import iced_port_aa

        adjusted_nem = None
        ice_access = None
        if located["port"] and nations:
            enemy = "allied" if side == "axis" else "axis"
            adjusted_nem, ice_access = iced_port_aa(
                view, tuple(located["site"]), enemy, [view.units[uid] for uid in located["members"]],
                full_supply=options.get("ice_full_supply"),
            )
            if ice_access and (not located["fuel"] or located.get("refueling") or located.get("depleted_refuel_segments")):
                raise ValueError("Complete replenishment before applying the icebreaker NEM exception.")
        nem = 0
        if nations and adjusted_nem is None:
            if len(nations) > 1 or None in nations:
                raise ValueError("Review the naval efficiency modifier for a mixed or unsupported task group.")
            nation = next(iter(nations))
            navy = naval_nations.get(nation)
            if nation == "western":
                western = {nationality_key(definitions[view.units[source["id"]]["type_id"]].get("nationality") or "")
                           for source in sources if points[source["id"]]}
                if len(western) != 1:
                    raise ValueError("Review the naval efficiency modifier for the mixed Western Allied force.")
                country = next(iter(western))
                navy = ("USA" if country in ("united states", "united states of america", "usa") else "Canada" if country == "canada"
                        else "Britain & Australia" if country in ("united kingdom", "great britain", "british commonwealth", "australia") else None)
            if navy is None:
                raise ValueError("Review the task group's NEM before firing ship AA.")
            nem = surface_gunnery_drms(state["year"], "Calm", {"navy": navy, "radar": False},
                                       soviet_famine=soviet_food_effects(view).famine)["efficiency"]
        radar_points = sum(points[source["id"]] for source in sources if source["nation"] == "western" and (
            source["code"] == "CLA" or to_fraction(source["printed"]) >= 6 and "R" in definitions[view.units[source["id"]]["type_id"]]
            ["naval"][view.effective_unit_face(view.units[source["id"]])].get("capacity_code", "")))
        total = sum(points.values())
        radar = (state["year"], state["month"]) >= (1943, 11) and bool(total and radar_points * 3 >= total)
        return {"mission": "naval_torpedo" if torpedo else "naval_bombing", "side": "allied" if side == "axis" else "axis",
                "year": state["year"], "month": state["month"], "night": False, "static": located["port"], "german_radar_area": False,
                "divisor": 1, "extra_drm": options.get("aa_drm", 0) + (ice["naval_aa"] if ice else 0),
                "determined": options.get("determined", False), "sources": sources, "unconfirmed_organic": [], "firing_heavy": [],
                "port": located["port"], "nem": nem, "naval_radar": radar, **grouping,
                **({"icebreaker_access": ice_access} if ice_access is not None else {})}

    def resolve_bombing(self, flights, wingmen, side, station, target, located, friendly,
                        request, defense_faces, bombing_faces, *, torpedo=False):
        view = self.view
        escorts = [uid for uid, member in wingmen.items() if member["role"] == "escort"]
        bombers = [uid for uid in flights if uid not in escorts]
        lead = flights[bombers[0]][0]
        for uid in bombers:
            plane = flights[uid][1]
            require_automatic_naval_weapon(plane["type"], plane["code"], torpedo=torpedo)
        options = dict(request.get("defense") or {}) if located else {}
        cap_ids = options.pop("cap", [])
        if not isinstance(cap_ids, list) or any(not isinstance(uid, str) for uid in cap_ids) or len(set(cap_ids)) != len(cap_ids):
            raise ValueError("Select each ready carrier patrol only once.")
        cap, naval_profiles = {}, {}
        superiority = options.pop("cap_superiority", [])
        if not isinstance(superiority, list) or any(uid not in cap_ids for uid in superiority) or len(superiority) != len(set(superiority)):
            raise ValueError("Select air-superiority fighters from the defending patrols.")
        if cap_ids and not friendly and not target["port"]:
            if options.get("interceptions") or options.get("formation"):
                raise ValueError("Choose carrier patrols or the reviewed shore interception for this strike.")
            enemy = "allied" if side == "axis" else "axis"
            available = CarrierAir(view).patrols(enemy, target["zone"])
            if not set(cap_ids) <= available.keys():
                raise ValueError("Each CAP fighter must be active in the contacted sea zone.")
            cap = {uid: available[uid] for uid in cap_ids}
        victim = request.get("target_ship") if located and located["members"] else None
        if friendly and victim not in located["members"]:
            options = {}
            if len(located["members"]) == 1:
                victim = located["members"][0]
            else:
                raise ValueError("Select a ship in the friendly group contacted on the location roll.")
        profile = (self.damage_profile(located, victim)
                   if located and victim in located["members"] else None)
        if located and located["members"] and not profile:
            raise ValueError("Select a reviewed target ship in the located group.")
        if friendly and options.get("interceptions"):
            raise ValueError("Use reviewed resolution for interception of a mistaken friendly attack.")
        if cap or wingmen:
            if options.get("interceptions") or options.get("formation"):
                raise ValueError("Resolve the declared formation together with its carrier patrol defenders.")
            definitions = view.load_unit_definitions_lookup()
            naval_profiles = {uid: {"type": plane["type"], "distance": plane["distance"],
                                    "nem": naval_atac_efficiency(view, definitions[unit["type_id"]])}
                              for uid, (unit, plane, _, _) in flights.items()}
            naval_profiles.update({fighter: {"type": row["type"], "distance": 0,
                                              "nem": naval_atac_efficiency(view, definitions[view.units[fighter]["type_id"]])}
                                   for fighter, row in cap.items()})
            tactics = request.get("tactics")
            if tactics is not None:
                roles = validate_formation(tactics, bombers)
                if (roles["escorts"] != set(escorts) or roles["superiority"] | roles["destroyers"] != set(cap)
                        or roles["jettison"] or roles["withheld"] or tactics.get("night")):
                    raise ValueError("Use the escorts and interceptors assigned to this naval formation.")
            else:
                tactics = {"escorts": escorts, "superiority": [uid for uid in superiority if uid in cap],
                           "destroyers": [uid for uid in cap if uid not in superiority]}
            options["formation"] = {**tactics, "gci": [uid for uid, row in cap.items() if row["gci"]]}

        def payload(uid, value, wings):
            if not profile:
                return 0
            _, plane, _, grade = flights[uid]
            if torpedo:
                return aerial_torpedo_points(plane, wings, grade, friendly=friendly)
            return naval_bombing_points(value, plane["type"], plane["band"], plane["distance"],
                                        to_fraction(plane["range"]), grade, at_sea=not target["port"], friendly=friendly,
                                        code=plane["code"])

        def reduced(after, row):
            definition = view.load_unit_definitions_lookup()[after["type_id"]]
            face = view.effective_unit_face(after)
            return payload(row["unit_id"], definition["aircraft"][face].get("close_air_support"), aircraft_wing_size(definition, face))

        ice = self.ice_modifiers(located) if located else None
        aa_evidence = None
        if options.get("calculate_aa") and located and located["members"] and not friendly:
            if options.get("determined") and any(not set(flights[uid][1]["code"]) & set("SVMAO") for uid in bombers):
                raise ValueError("Only naval-coded aircraft may declare a determined naval bombing attack.")
            aa_evidence = self.naval_fire(located, side, options, torpedo=torpedo, ice=ice)
            if located["port"]:
                from game.target_aa import land_fire

                shore = land_fire(view, tuple(located["site"]), side, "Operational bombing")
                aa_evidence["sources"].extend(shore["sources"])
                aa_evidence["german_radar_area"] = shore["german_radar_area"]
                aa_evidence["unconfirmed_organic"] = shore["unconfirmed_organic"]
        else:
            options.pop("calculate_aa", None)
            options.pop("determined", None)
        if ice and options.get("aa") and aa_evidence is None:
            options["aa_drm"] = options.get("aa_drm", 0) + ice["naval_aa"]
        printed = {uid: 0 if torpedo else flights[uid][2].get("close_air_support") for uid in bombers}
        loads = [{"unit_id": uid, "delivered": str(payload(uid, printed[uid], flights[uid][1]["wings"]))} for uid in bombers]
        label = "Carrier strike" if lead.get("naval_air_home") else "Shore-based naval strike"
        plan = CASDefense(self, station, side, [flights[uid][0] for uid in bombers], loads, options, reduced_payload=reduced,
                          label=label, aa_evidence=aa_evidence, naval_profiles=naval_profiles)
        survivors, defense = plan.resolve(defense_faces)
        if not target["port"] and (formation := defense.get("formation")):
            formation["territory"] = None
        if cap:
            defense["cap"] = cap
        pictures = []
        for air_id, after in survivors.items():
            mission = plan.mission_kind(air_id, "naval_unit_bombing")
            stamp = {"kind": mission, "player_turn": view.movement_window()[:2]}
            pictures.append({"unit_id": air_id, "before": view.units[air_id],
                             "after": {**after, "last_air_mission": stamp} if after else None})
        sea = naval_weather(view, station, zone=target.get("zone")).get("sea_condition") or request.get("sea")
        from game.air_weather import sea_bombing_support

        sea_review = ({"sea_support": sea_bombing_support(view, target["zone"], side)}
                      if located and not target["port"] and sea in ("Calm", "Rough", "Stormy") else {})
        dice = iter(bombing_faces) if bombing_faces is not None else None
        results, hits = {}, Counter()
        for load in loads:
            uid = load["unit_id"]
            _, plane, _, grade = flights[uid]
            evidence = {"target_ship": victim, "printed": str(to_fraction(printed[uid])), "grade": grade,
                        "attack_drm": request.get("attack_drm", 0) + (ice["attack"] if ice else 0),
                        "critical_drm": request.get("critical_drm", 0), "sea": sea,
                        "fraction_attempt": request.get("fraction_attempt", False), "protection": profile["protection"] if profile else None,
                        "load": load, "target_code": profile["code"] if profile else None, **sea_review}
            if profile and profile.get("ijn_long_lance"):
                evidence["ijn_long_lance"] = True
            used = []

            def roll(purpose):
                die = view.dice_service.roll("1D10", purpose=purpose, manual_faces=None if dice is None else [next(dice, None)])
                used.append(die)
                return die

            effect = (rolled_aerial_torpedoes(load["delivered"], evidence, plane, in_port=target["port"], roll=roll) if torpedo
                      else rolled_naval_bombing(load["delivered"], evidence, plane, target["port"], roll))
            results[uid] = {**evidence, "result": effect, "dice": used}
            if effect["hits"]:
                hits[victim] += effect["hits"]
        if dice is not None and next(dice, None) is not None:
            raise ValueError("Supply one die digit for each recorded strike or critical roll.")
        return results, defense, pictures, dict(hits)
