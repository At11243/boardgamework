"""Live air recovery and End Player Turn accounting."""
from game.action_history import append_event, counter_changes
from game.air_transfer import AirMission
from rules.foundations import effective_option, to_fraction
from rules.air_quartermaster import AIR_QM_FIGHTERS
from rules.interdiction import BAI_KINDS
from rules.carrier_air import CARRIER_AIR, ship_launch_only
from rules.naval_air_strike import naval_flights
from rules.movement_sequence import opposite
from rules.terminal_supply import terminal_rail_path
from rules.turn_handoff import AIR_RECOVERY, AIR_RETURN, END_TURN, HANDOFF_OPENED, RETURN_FLIGHTS, TURN_END_REVIEW, player_window, return_reach
from rules.turn_sequence import phasing_side


def entries(view):
    history = view.action_history
    return history["entries"][:history["cursor"]]


def handoff(view):
    turn = view.movement_window()[:2]
    active = None
    review = None
    for entry in entries(view):
        kind, row = entry["kind"], entry.get("payload") or {}
        if kind == "turn_advance" and player_window(row["after_turn"]) == turn and "air_return_roster" in row:
            active = dict(row["air_return_roster"])
            review = None
        elif kind == HANDOFF_OPENED and row["window"][:2] == turn:
            active = dict(row["roster"])
            review = None
        elif kind == AIR_RECOVERY and row["window"][:2] == turn and active is not None:
            active.pop(row["unit_id"], None)
        elif kind == TURN_END_REVIEW and row["window"][:2] == turn and active is not None:
            review = entry
    return active, review


def roster(view):
    """Most recent still-airborne sortie, patrol or lot for each live aircraft."""
    from game.initial_phase import naval_air_assignments
    from rules.air_operations import printed_air_range

    window = view.movement_window()
    turn = window[:2]
    definitions = view.load_unit_definitions_lookup()
    pending = {}
    assignments = naval_air_assignments(view)
    source_entries = entries(view)
    declared = {}

    def path_data(unit, *, kind, source, base=None, position=None, reach=None, distance=None, carrier=None, deck_type=None):
        definition = definitions.get(unit["type_id"], {})
        side = view.campaign_unit_side(definition)
        ratings = definition.get("aircraft", {}).get(view.effective_unit_face(unit), {})
        ship = view.units.get(carrier)
        if not deck_type and ship:
            ship_definition = definitions.get(ship["type_id"], {})
            deck = ship_definition.get("naval", {}).get(view.effective_unit_face(ship), {})
            deck_type = deck.get("ship_type")
        shore_only = ship_launch_only(deck_type, ratings.get("capacity_code") or "")
        if reach is None:
            try:
                reach = printed_air_range(ratings)
            except ValueError:
                pass
        if reach is not None and reach <= 0:
            reach = None
        return {"kind": kind, "source": source, "side": side if side in ("axis", "allied") else None,
                "base": list(base) if base and not shore_only else None, "position": list(position) if position else None,
                "range": str(reach) if reach is not None else None, "distance": distance, "carrier": carrier,
                **({"shore_only": True} if shore_only else {})}

    for uid, assignment in assignments.items():
        unit = view.units.get(uid)
        if unit and assignment.get("role") in ("cap", "gunnery_spotting"):
            carrier = assignment["carrier"]
            ship = view.units.get(carrier)
            position = ship["hex_key"] if ship else None
            if position is None:
                position = next(((change["before"] or {}).get("hex_key") for entry in reversed(source_entries)
                                 for change in counter_changes(entry) if change["unit_id"] == carrier
                                 and (change["before"] or {}).get("hex_key")), None)
            pending[uid] = path_data(unit, kind="carrier", source="assignment:" + uid, carrier=carrier,
                                     position=position, base=(unit.get("air_base") or {}).get("hex_key"))
    for entry in source_entries:
        kind, row = entry["kind"], entry.get("payload")
        if not isinstance(row, dict) or (row.get("window") or [])[:2] != turn:
            continue
        if kind == "movement_order" and row.get("operation") == "patrol":
            uid = row["aircraft"]
            if unit := view.units.get(uid):
                pending[uid] = path_data(unit, kind="patrol", source=entry["action_id"],
                                         base=(unit.get("air_base") or {}).get("hex_key"), distance=row["distance"],
                                         reach=to_fraction(row["range"]) * {"normal": 1, "extended": to_fraction("3/2"), "long": 2}[row["band"]])
        elif kind == CARRIER_AIR and row["operation"] == "launch":
            uid = row["aircraft"]
            if unit := view.units.get(uid):
                ship = view.units.get(row["ship"], {})
                position = ship.get("hex_key") or row["target"] if row["mission"] == "cap" else row["target"]
                pending[uid] = path_data(unit, kind="carrier", source=entry["action_id"], carrier=row["ship"],
                                         position=position, base=row["site"], reach=to_fraction(row["range"]),
                                         distance=row["distance"], deck_type=row["deck_type"])
        elif kind == CARRIER_AIR and row["operation"] == "turnaround":
            pending.pop(row["aircraft"], None)
        elif kind == "movement_order" and row.get("operation") == "declare":
            declared[row["mission"]] = row
        elif kind == "movement_order" and row.get("operation") == "review" and row.get("flew"):
            mission = declared.get(row.get("mission"), row)
            for uid in row.get("launched", ()):
                if unit := view.units.get(uid):
                    base = (unit.get("air_base") or {}).get("hex_key") or unit.get("hex_key")
                    pending[uid] = path_data(unit, kind="review", source=entry["action_id"], base=base,
                                             position=mission.get("target"))
        elif kind == AIR_QM_FIGHTERS:
            outcomes = (row["formation"] or {}).get("result", {}).get("outcomes", {})
            for uid, flight in row["flights"].items():
                if outcomes.get(uid, {}).get("return"):
                    pending.pop(uid, None)
                elif unit := view.units.get(uid):
                    pending[uid] = path_data(unit, kind="sortie", source=entry["action_id"], base=flight["origin"],
                                             position=row["contact"], reach=to_fraction(flight["range"]),
                                             distance=flight["distance"])
        elif kind in RETURN_FLIGHTS:
            defense = row.get("defense") or {}
            returned = {shot["target"] for shot in defense.get("shots", ())
                        if shot["kind"] in ("interception", "aa") and shot["result"] in ("R", "R*", "2R")}
            returned.update(result["target"] for key in ("secondary_returns", "interception_returns")
                            for result in defense.get(key, ()))
            formation = defense.get("formation")
            if formation:
                returned.update(uid for uid, result in formation["result"]["outcomes"].items()
                                if result["return"])
            loads = {load["unit_id"]: load for load in row.get("loads", ())}
            naval = {}
            if kind == "naval_air_strike":
                naval = naval_flights(row)
                loads = {uid: flight["aircraft"] for uid, flight in naval.items()}
                for uid, flight in naval.items():
                    if flight.get("carrier"):
                        returned.discard(uid)
                    elif row["group_id"] is None:
                        returned.add(uid)
            elif kind == "air_asw":
                loads = {row["aircraft"]: {"range": row["reach"], "distance": row["distance"], "band": row["band"]}}
            if formation:
                loads = {**formation["profiles"], **loads}
            for change in counter_changes(entry):
                uid, old = change["unit_id"], change["before"] or {}
                unit, load = view.units.get(uid), loads.get(uid)
                if patrol := defense.get("cap", {}).get(uid):
                    if unit and change["after"] is not None and uid in returned:
                        pending[uid] = path_data(unit, kind="carrier", source=entry["action_id"], carrier=patrol["ship"],
                                                 position=patrol["site"], base=patrol["site"])
                    continue
                if uid in returned:
                    pending.pop(uid, None)
                    continue
                if not unit or not load or change["after"] is None:
                    continue
                if (unit.get("last_air_mission") or {}).get("player_turn") != turn:
                    continue
                origin = (old.get("air_base") or {}).get("hex_key") or old.get("hex_key")
                position = row.get("site")
                carrier_ship, deck_type = None, None
                if uid in naval:
                    # At sea the group's marker does not identify the printed sea-zone centre.
                    position = ((naval[uid].get("shore_sortie") or {}).get("station")
                                or (row["before_group"]["site"] if row["target_port"] else None))
                    reach = to_fraction(load["range"]) * {"normal": 1, "extended": to_fraction("3/2"), "long": 2}[load["band"]]
                    if carrier := naval[uid].get("carrier"):
                        origin, position, carrier_ship = carrier["origin"], carrier["target_site"], carrier["ship"]
                        deck_type = carrier.get("deck_type")
                elif kind == "air_asw":
                    if deck := row.get("carrier"):
                        origin, position, carrier_ship = deck["launch"], deck["station"], deck["ship"]
                    else:
                        position = None
                    reach = to_fraction(load["range"]) * (to_fraction("3/2") if load["band"] == "extended" else 1)
                else:
                    reach = return_reach(load)
                pending[uid] = path_data(unit, kind="carrier" if carrier_ship else "sortie", source=entry["action_id"],
                                         base=origin, position=position, reach=reach, distance=load.get("distance"),
                                         carrier=carrier_ship, deck_type=deck_type)
        elif kind in ("air_transfer", "air_transport", "airborne_drop", "air_supply", AIR_RECOVERY):
            # These flows already complete landing/return, or have an explicit recovery record.
            for change in counter_changes(entry):
                pending.pop(change["unit_id"], None)
    for uid, unit in view.units.items():
        definition = definitions.get(unit["type_id"], {})
        mission = unit.get("mission")
        if (uid not in pending and (ship := unit.get("naval_air_home")) and unit["hex_key"] is None
                and (ship not in view.units or unit.get("deck_partner", ship) not in view.units)):
            pending[uid] = path_data(unit, kind="carrier", source="stranded:" + uid, carrier=ship)
        if uid not in pending and mission and (definition.get("counter_category") == "Air unit" or unit.get("air_base")):
            pending[uid] = path_data(unit, kind="review", source="mission:" + uid, position=unit["hex_key"],
                                     base=(unit.get("air_base") or {}).get("hex_key"))
    return pending


def airborne_before_return(view):
    """Aircraft off base during a guided Player Turn must not be captured as based counters."""
    from rules.movement_sequence import AIR, NAVAL, PURSUIT, RAIDS, SPOTTING
    from rules.movement_sequence import movement_orders
    from rules.combat_sequence import combat_orders

    window = view.movement_window()
    if window[2] == AIR_RETURN:
        return set(handoff(view)[0] or {})
    if window[2] in (AIR, NAVAL, PURSUIT, RAIDS, SPOTTING) and movement_orders(entries(view), view.turn_state) is not None:
        return set(roster(view))
    if combat_orders(entries(view), view.turn_state) is not None:
        return set(roster(view))
    # Reaction can capture a former departure base, too.
    if window[2] == "reaction_movement" and any(
            entry["kind"] == "turn_advance" and "combat_orders" in entry["payload"]
            and player_window(entry["payload"]["after_turn"]) == window[:2] for entry in entries(view)):
        return set(roster(view))
    return set()


def ensure_open(view):
    """Begin the guided review for an older save already inside the handoff."""
    if handoff(view)[0] is None:
        window = view.movement_window()
        append_event(view.action_history, HANDOFF_OPENED, {
            "window": window, "roster": roster(view) if window[2] == AIR_RETURN else {},
        }, "Opened the guided turn handoff for this saved position")


class AirRecovery:
    def __init__(self, view):
        self.view = view
        self.air = AirMission(view)

    def pending(self):
        known = handoff(self.view)[0]
        return roster(self.view) if known is None and self.view.movement_window()[2] == AIR_RETURN else known or {}

    def carrier_site(self, flight, *, uid):
        from game.naval_task_groups import NavalTaskGroups

        if flight.get("shore_only"):
            return None
        ship_id = flight.get("carrier")
        unit = self.view.units.get(uid, {})
        if uid and unit.get("naval_air_home") and unit["hex_key"] is None:
            from game.carrier_air import CarrierAir

            try:
                deck = CarrierAir(self.view).recovery(uid, ship_id, flight)
            except ValueError:
                return None
            return tuple(deck["before_group"]["site"])
        ship = self.view.units.get(ship_id)
        if not ship or not ship["hex_key"]:
            return None
        groups = NavalTaskGroups(self.view)
        group = groups.states().get(ship.get("naval_task_group"))
        if not group or ship_id not in group["members"] or groups.group_side(ship["naval_task_group"]) != flight["side"]:
            return None
        site = tuple(group["site"])
        if group["port"] and self.view.hexes.get(site, {}).get("owner_side") != flight["side"]:
            return None
        return site

    def bases(self, uid):
        view = self.view
        flight = self.pending().get(uid, {})
        unit = view.units.get(uid)
        side = self.flight_side(flight, unit)
        if not unit or side not in ("axis", "allied") or flight.get("range") is None:
            return {}
        base = tuple(flight["base"] or ())
        start = tuple(flight["position"] or ())
        limit = to_fraction(flight["range"])
        from game.airbases import commando_landing_allowed
        from game.air_transfer import winter_air_issue

        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
        face = view.effective_unit_face(unit)
        ratings = definition.get("aircraft", {}).get(face, {})
        known = {key: val for key, val in self.air.airbases().items()
                 if key in view.hexes and (self.air.friendly_owned(key, side) or commando_landing_allowed(view, key, side))
                 and not winter_air_issue(view, key, definition, face) and not self.air.landing_issue(key, side, ratings, unit)}
        if not flight.get("shore_only") and effective_option(view.turn_state["rules_profile"]["options"], "tactical_rebasing"):
            known = {key: val for key, val in known.items() if key == base}
        if start:
            distances = self.air.flight_distances(start, [key for key in known if key != start], limit, (unit,))
            if start in known:
                distances[start] = 0
        else:
            distances = {}
            # Naval returns with a reviewed sea-centre distance can retrace the outbound route.
            if base in known and flight["distance"] is not None and flight["distance"] <= limit:
                distances[base] = flight["distance"]
        return {key: (known[key], distance) for key, distance in distances.items()}

    def flight_side(self, flight, unit):
        if not unit:
            return None
        definition = self.view.load_unit_definitions_lookup().get(unit["type_id"], {})
        side = self.view.campaign_unit_side(definition)
        return side if side in ("axis", "allied") and flight.get("side") in (None, side) else None

    def rail_loc(self, definition, side, source, destination):
        from game.national_supply import national_supply_gauge, national_supply_status, reviewed_supply_rail_use
        from game.national_rules import axis_rail_garrison_check
        from game.water_transport import WaterRoutes
        from rules.sides import nationality_key

        view = self.view
        nation = nationality_key(definition.get("nationality") or "")
        known = national_supply_status(view, nation, source, side)
        if known and known[0] in ("ineligible", "unknown"):
            raise ValueError(known[1])
        gauge = national_supply_gauge(view, nation)
        if gauge is None:
            raise ValueError("The national source needs a verified rail gauge for this Continental LOC.")
        water = WaterRoutes(view)
        network = water.rail
        definitions = view.load_unit_definitions_lookup()
        enemies = view.enemy_ground_hexes(side, definitions)
        garrison = axis_rail_garrison_check(view, side, definitions, network)
        findings = {}
        issues = set()

        def admissible(site):
            if site not in findings:
                findings[site] = (site not in enemies and view.hexes.get(site, {}).get("owner_side") == side
                                  and view.get_hex_ezoi_level(site, side) == "None" and not garrison(site)[0])
            return findings[site]

        def conditions(site):
            return view.evaluate_hex_weather(site).get("value") or {}

        def links(site):
            for end, kind in network.links.get(site, ()):
                if not admissible(end):
                    continue
                use = reviewed_supply_rail_use(network, site, end, kind)
                if use is not None and use.gauge == gauge and not use.supply:
                    temperature = conditions(end).get("temperature") if use.stage else None
                    if not use.stage or temperature is not None:
                        yield end, use.stage, temperature == "F"
            yield from view.ferry_loc_links(water, site, side, gauge,
                                            lambda end: (None if admissible(end) else "Rail ferry endpoint blocked.", False),
                                            lambda end: ("None", "allowed"), conditions, issues)

        if admissible(source) and admissible(destination):
            path = terminal_rail_path(source, destination, links)
            if path:
                return path
        raise ValueError("No reviewed friendly rail LOC connects this airbase to the selected national source.")

    def alternate_supply_proof(self, definition, side, source, site, supply, *, verified=False):
        """Return the evidence for a Continental or Overseas diversion under 8.B.5."""
        from game.national_supply import national_supply_status
        from game.supply_profiles import profile_at, require_profile_funding
        from rules.sides import nationality_key

        view = self.view
        source = view.canonical_hex_key(source) if source is not None else None
        if source is None or not self.air.friendly_owned(source, side):
            raise ValueError("Choose the reviewed friendly national source or supplied overseas terminal for the alternate base.")
        nation = nationality_key(definition.get("nationality") or "")
        require_profile_funding(view, nation, source, "air", overseas=supply == "overseas")
        evidence = {"supply_source": list(source)}
        if supply == "continental":
            if verified and (national_supply_status(view, nation, source, side) or (None,))[0] != "eligible":
                raise ValueError("The alternate needs a verified eligible national supply source.")
            evidence["rail_loc"] = [list(key) for key in self.rail_loc(definition, side, source, site)]
        elif profile_at(view, nation, source):
            trace = view.trace_counter_supply(None, source, site_nation=nation, target_override=site,
                                              route_kind="msr", profile_leg=True, air_return_ferry=True)
            if trace.found:
                evidence["overseas_msr"] = [list(key) for key in trace.path]
                if trace.ferry_service:
                    evidence["overseas_ferry"] = trace.ferry_service
            else:
                raise ValueError("The alternate needs a verified MSR from the recorded air-funded Overseas terminal.")
        if verified and supply == "overseas" and "overseas_msr" not in evidence:
            raise ValueError("The alternate needs a verified MSR from an air-funded overseas terminal.")
        return evidence

    def verified_diversions(self, uid, *, reachable=None):
        """Yield in-range alternates with live rail LOC or Overseas MSR evidence."""
        from game.national_supply import source_candidates
        from rules.sides import nationality_key
        from rules.supply_profiles import SUPPLY_PROFILE

        view = self.view
        flight = self.pending().get(uid, {})
        unit = view.units.get(uid)
        side = self.flight_side(flight, unit)
        if side is None or effective_option(view.turn_state["rules_profile"]["options"], "tactical_rebasing"):
            return
        home = tuple(flight.get("base") or ())
        reachable = self.bases(uid) if reachable is None else reachable
        alternates = sorted((data[1], site) for site, data in reachable.items() if site != home)
        if not alternates:
            return
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
        nation = nationality_key(definition.get("nationality") or "")
        profiles = {tuple(entry["payload"]["site"]): entry["payload"]["system"]
                    for entry in entries(view) if entry["kind"] == SUPPLY_PROFILE and entry["payload"]["nation"] == nation}
        sources = [("continental", site) for site in source_candidates(view, nation)]
        sources.extend(("overseas", site) for site, system in profiles.items() if system != "continental")
        for distance, site in alternates:
            for supply, source in sources:
                try:
                    proof = self.alternate_supply_proof(definition, side, source, site, supply, verified=True)
                except ValueError:
                    continue
                yield {"site": site, "distance": distance, "supply": supply, **proof}
                break

    def record(self, uid, *, mode, ruling, site=None, supply="home", position=None, manual_distance=None, source_site=None,
               loss_reason=None, disposition="EFT", reduced=False, contact=None, return_waypoints=None, return_aa_faces=None):
        from counters.counter_faces import face_pixmap, flipped_instance
        from game.airbases import recorded_airbase
        from rules.air_operations import aircraft_wing_size

        view, window = self.view, self.view.movement_window()
        flight = self.pending().get(uid)
        if window[2] != AIR_RETURN or view.history_blocked() or not flight or not ruling.strip():
            raise ValueError("Select an outstanding aircraft and record the reviewed Air Return conditions.")
        unit = view.units.get(uid)
        if unit is None:
            raise ValueError("The aircraft has no live snapshot. Restore the related casualty or review the inconsistent save.")
        definitions = view.load_unit_definitions_lookup()
        definition = definitions.get(unit["type_id"], {})
        side = self.flight_side(flight, unit)
        if side is None:
            raise ValueError("Review the aircraft's current allegiance and flight ownership.")
        flight = {**flight, "side": side}
        if return_waypoints is not None and (mode != "land" or reduced or contact):
            raise ValueError("Calculate return-route AA with a land recovery and no manually entered loss.")
        options = view.turn_state["rules_profile"]["options"]
        if loss_reason in ("intercepted", "overflight_aa"):
            contact = loss_reason
        if reduced or contact:
            option = {"intercepted": "mid_course_interception", "overflight_aa": "mid_course_aa"}.get(contact)
            if option is None or not effective_option(options, option):
                raise ValueError("Enable the applicable Mid-Course Interception or Mid-Course Anti-Aircraft Fire option.")
            if contact == "overflight_aa" and any(entry["action_id"] == flight["source"]
                                                and (entry["kind"] == "close_air_support"
                                                     or entry["payload"].get("target_kind") in BAI_KINDS)
                                                for entry in entries(view)):
                raise ValueError("Mid-Course AA does not apply to CAS or BAI (R16a 8.J.1).")
        change = {"unit_id": uid, "before": unit, "after": None}
        payload = {"window": window, "side": side, "unit_id": uid, "source": flight["source"], "mode": mode,
                   "ruling": ruling.strip(), "counter_changes": [change]}
        if contact:
            payload["contact"] = contact
        after = None
        if mode == "lost":
            if loss_reason == "no_landing":
                reachable = self.bases(uid)
                if flight.get("shore_only") and reachable:
                    raise ValueError("An in-range friendly airbase is available for this Code Y aircraft.")
                if tuple(flight["base"] or ()) in reachable or self.carrier_site(flight, uid=uid):
                    raise ValueError("A legal home landing is still available for this aircraft.")
                if diversion := next(self.verified_diversions(uid, reachable=reachable), None):
                    label = view.mapped_hex_reference(diversion["site"])
                    raise ValueError(f"A verified supplied alternate landing is available at {label}.")
            payload.update(reason=loss_reason, disposition=disposition)
        elif mode in ("land", "carrier"):
            after = dict(unit)
            if reduced:
                after, _ = flipped_instance(unit, view.counter_project_dir)
                size = aircraft_wing_size(definition, view.effective_unit_face(unit))
                if aircraft_wing_size(definition, after["active_face"]) != size - to_fraction("1/2"):
                    raise ValueError("A return-leg loss requires a verified reduced face.")
            if mode == "carrier":
                site = self.carrier_site(flight, uid=uid)
                if site is None:
                    raise ValueError("The original carrier must still be present with a friendly naval group.")
                after.update(naval_air_home=flight["carrier"], air_base=None)
                payload["carrier"] = flight["carrier"]
                if unit.get("naval_air_home") and unit["hex_key"] is None:
                    from game.carrier_air import CarrierAir

                    payload["deck"] = CarrierAir(view).recovery(uid, flight["carrier"], flight, after)
            else:
                site = view.canonical_hex_key(site) if site is not None else None
                known = self.air.airbases()
                from game.airbases import commando_landing_allowed

                if site not in known or not (self.air.friendly_owned(site, side) or commando_landing_allowed(view, site, side)):
                    raise ValueError("Choose a known airbase in friendly owned and accessible territory.")
                from game.air_transfer import winter_air_issue

                face = view.effective_unit_face(after)
                ratings = definition.get("aircraft", {}).get(face, {})
                if issue := winter_air_issue(view, site, definition, face):
                    raise ValueError(issue)
                if issue := self.air.landing_issue(site, side, ratings, after):
                    raise ValueError(issue)
                home = site == tuple(flight["base"] or ())
                if flight.get("shore_only"):
                    supply = "ship_launch"
                else:
                    if not home and effective_option(options, "tactical_rebasing"):
                        raise ValueError("Tactical Rebasing requires mission aircraft to return to their departure airbase (R16a 8.E).")
                    if home and supply != "home" or not home and supply not in ("continental", "overseas"):
                        raise ValueError("Confirm a rail LOC to the national source or the required supplied overseas MSR for the alternate base.")
                    if not home:
                        payload.update(self.alternate_supply_proof(definition, side, source_site, site, supply))
                limit = to_fraction(flight["range"]) if flight.get("range") is not None else None
                matched = self.bases(uid).get(site)
                if matched and position is None and manual_distance is None:
                    distance = matched[1]
                elif position and limit:
                    start = view.canonical_hex_key(position)
                    if not start:
                        raise ValueError("Review the mapped return origin.")
                    distance = 0 if start == site else self.air.flight_distances(start, [site], limit, (unit,)).get(site)
                    if flight["position"] and start != tuple(flight["position"]):
                        raise ValueError("Use the recorded return origin when it is known.")
                elif (home and flight["position"] is None and flight["distance"] is None
                      and type(manual_distance) is int and manual_distance >= 0):
                    distance = manual_distance
                else:
                    distance = None
                if distance is None or limit is None or distance > limit:
                    raise ValueError("Confirm a legal in-range return route for this airbase.")
                state = recorded_airbase(view, site)
                after["air_base"] = state["base"] if state else known[site]
                after.pop("naval_air_home", None)
                after.pop("deck_transport", None)
                after.pop("deck_ready", None)
                after.pop("deck_partner", None)
                payload.update(supply=supply, distance=distance, range=str(limit))
            after.update(hex_key=None if payload.get("deck") else site, mission=None)
            if after["hex_key"] is not None and site != unit["hex_key"]:
                after["stack_order"] = max((item["stack_order"] for item in view.units.values() if item["hex_key"] == site), default=-1) + 1
            payload.update(site=list(site), reduced=reduced)
            change["after"] = after
        if return_waypoints is not None:
            from game.return_overflight import resolve_return_aa

            route, survivor, loss_area = resolve_return_aa(self, flight, unit, site, return_waypoints, return_aa_faces)
            payload["return_aa"] = route
            if survivor is None:
                payload.update(mode="lost", reason="overflight_aa", disposition=loss_area)
                for field in ("site", "reduced", "supply", "distance", "range", "supply_source", "rail_loc",
                              "overseas_msr", "overseas_ferry"):
                    payload.pop(field, None)
                after = None
            else:
                payload["distance"] = len(route["path"]) - 1
                if loss_area:
                    for field in ("active_face", "image_path", "face_assignment"):
                        if field in survivor:
                            after[field] = survivor[field]
                        else:
                            after.pop(field, None)
                    payload.update(reduced=True, contact="overflight_aa", disposition=loss_area)
            change["after"] = after
        pictures = {uid: face_pixmap(after, view.counter_project_dir)} if after and after["hex_key"] is not None else {}
        ensure_open(view)
        append_event(view.action_history, AIR_RECOVERY, payload, f"{unit['name']} · Air Return · {payload['mode']}")
        view.apply_combat_counter_snapshots([change], "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return payload


def accounting(view):
    from game.air_replacements import AirReplacements
    from game.ground_replacements import GroundReplacements
    from rules.naval_intelligence import NavalIntelligenceContacts

    current = view.movement_window()[:2]
    ground, air = GroundReplacements(view), AirReplacements(view)
    losses = {}
    for side in ("axis", "allied"):
        losses.update({("ground", *key): {**row, "side": side} for key, row in ground.losses(side=side, include_current=True).items()
                       if row["window"] == current})
        losses.update({("air", *key): {**row, "side": side} for key, row in air.casualties(side, include_current=True)
                       if row["window"] == current})
    nim = NavalIntelligenceContacts(entries(view))
    non_phasing = opposite(phasing_side(view.turn_state))
    assigned = set(nim.contacts.values()) | set(nim.submarine_contacts.values()) | {row["search_id"] for row in nim.watches.values()}
    expiring = sorted(uid for uid in assigned if nim.searches[uid]["side"] == non_phasing and nim.active(uid, current))
    return losses, expiring


def review_end(view, ruling):
    if view.movement_window()[2] != END_TURN or view.history_blocked() or not ruling.strip():
        raise ValueError("Open the guided End Player Turn window before reviewing replacements.")
    losses, expiring = accounting(view)
    payload = {"window": view.movement_window(), "side": phasing_side(view.turn_state), "ruling": ruling.strip(),
               "losses": [list(key) for key in sorted(losses)], "expiring_searches": expiring}
    ensure_open(view)
    append_event(view.action_history, TURN_END_REVIEW, payload, f"End Player Turn · {len(losses)} casualty records")
    view.history_changed.emit()
    return payload


def require_complete(view):
    phase = view.movement_window()[2]
    if phase not in (AIR_RETURN, END_TURN):
        return None
    pending, review = handoff(view)
    if pending is None and phase == AIR_RETURN:
        pending = roster(view)
    if pending:
        raise ValueError("Resolve every outstanding aircraft in Air Return before advancing.")
    if phase == END_TURN:
        from game.national_surrender import SOVIET_NAMES, german_armistice_forces, seat_status, unit_nation

        outcome = seat_status(view)[1].get("finland")
        if outcome and (sites := outcome["payload"].get("terms", {}).get("withdrawal_sites", ())):
            first = outcome["payload"]["window"][0]
            turn, side = view.turn_state["game_turn"], phasing_side(view.turn_state)
            area = set(map(tuple, sites))
            if side == "axis" and turn == first and german_armistice_forces(view, area):
                raise ValueError("Withdraw or record internment for the remaining German forces in the Finnish armistice area.")
            if side == "allied" and turn >= first + 5:
                area.difference_update(view.campaign_identity().ceded_territory)
                definitions = view.load_unit_definitions_lookup()
                if any(unit["hex_key"] in area and unit_nation(definition) in SOVIET_NAMES
                       and definition.get("counter_category") in ("Ground unit", "Air unit", "Naval unit")
                       for unit in view.units.values() if (definition := definitions.get(unit["type_id"]))):
                    raise ValueError("Withdraw the remaining Soviet forces from the Finnish armistice area before advancing.")
        losses, expiring = accounting(view)
        row = review["payload"] if review else {}
        if (losses or expiring) and (row.get("losses") != [list(key) for key in sorted(losses)]
                                     or row.get("expiring_searches") != expiring):
            raise ValueError("Confirm the loss and spotting records in End Player Turn Review before advancing.")
    return review
