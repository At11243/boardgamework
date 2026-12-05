"""Review connected supply legs without making resource or supply-profile decisions."""

from dataclasses import replace

from counters.counter_faces import identified_face
from game.air_transfer import AirMission
from game.national_supply import national_supply_gauge, national_supply_status
from game.rail_work import rail_influence_issue
from game.sea_ice import reviewed_surface, sea_ice_conditions
from game.water_transport import WaterRoutes, shortest_route
from maps.mapping_fields import details_component_verified, terrain_component_verified
from rules.air_transport import AIR_QM_RANGE_BANDS, EXTENDED_RANGE_NATIONS
from rules.air_quartermaster import remaining_interdiction
from rules.foundations import effective_option, to_fraction
from rules.sides import nationality_key
from rules.supply import ContinentalSupplyTrace
from rules.sea_ice import FULL_ICE
from rules.supply_profiles import SYSTEMS, air_qm_transport_efficiency, route_allowed
from rules.terminal_supply import (explicitly_unlimited_qm, motorised_qm_faces, moving_terminal, printed_qm_capacities,
                                   river_qm_faces, river_qm_hull_capacity, river_qm_port_allowed)


ROLES = {"Supply Terminal": "terminal", "Quarter Master": "qm", "Motorised Quarter Master": "qm",
         "Air Quarter Master": "aqm", "River Quarter Master": "rqm"}


def logistics_role(kind):
    if kind.endswith("Army Group HQ"):
        return "army_group"
    if kind.endswith("Army HQ"):
        return "army"
    if kind.endswith("Corps HQ"):
        return "corps"
    return ROLES.get(kind)


class SupplyGraph:
    def __init__(self, view, uid, *, site_nation=None):
        self.view, self.uid = view, uid
        self.definitions = view.load_unit_definitions_lookup()
        target = view.units.get(uid, {})
        definition = self.definitions.get(target.get("type_id"), {})
        self.nation = nationality_key(site_nation or definition.get("nationality") or "")
        self.side = view.campaign_unit_side({"nationality": self.nation} if site_nation else definition)

    def element(self, uid, army_as_corps=None):
        from game.supply_profiles import logistics_nations

        unit = self.view.units.get(uid, {})
        definition = self.definitions.get(unit.get("type_id"), {})
        if (definition.get("review_status") != "Verified" or not unit.get("hex_key") or unit.get("entrained")
                or not AirMission(self.view).friendly_owned(unit["hex_key"], self.side)):
            return None
        face = self.view.effective_unit_face(unit)
        if unit.get("active_face") == "unassigned" and (motorised_qm_faces(definition) or river_qm_faces(definition)):
            try:
                face = identified_face(unit, unit.get("face_assignment") or definition, self.view.counter_project_dir)
            except ValueError:
                return None
        ground = definition.get("ground", {})
        ratings = ground.get(face, {})
        role = logistics_role(ratings.get("unit_type_override") or definition.get("unit_type") or "")
        if not role:
            return None
        owner = nationality_key(definition.get("nationality") or "")
        if owner != self.nation and (role not in ("terminal", "qm", "rqm", "aqm")
                                     or owner not in logistics_nations(self.view, self.nation, self.side)):
            return None
        if uid == army_as_corps and role == "army":
            role = "corps"
        if role == "rqm" and unit.get("river_qm_hits"):
            ratings = {**ratings, "river_qm_hits": unit["river_qm_hits"]}
        if role == "aqm":
            from game.air_quartermaster import assigned_lift, assignment_for

            ratings = {**ratings, "air_qm_nation": owner}
            if assignment := assignment_for(self.view, uid):
                lift = assigned_lift(self.view, uid, assignment)
                ratings.update(assigned_lift=lift, printed_rating="OP" if lift else "")
        return role, unit["hex_key"], ratings, ground

    def relays(self):
        return {uid: data[0] for uid in self.view.units if uid != self.uid and (data := self.element(uid))}

    def engineer_corps(self, uid):
        unit = self.view.units.get(uid, {})
        definition = self.definitions.get(unit.get("type_id"), {})
        if not unit:
            return False
        face = self.view.effective_unit_face(unit)
        kind = (definition.get("ground", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type") or "")
        return kind.endswith("Corps HQ") and "Engineer" in kind

    def engineer_recipient(self):
        unit = self.view.units[self.uid]
        definition = self.definitions[unit["type_id"]]
        face = self.view.effective_unit_face(unit)
        kind = definition.get("ground", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type") or ""
        return "Engineer" in kind

    def terminal(self, site, *, allow_moving=False):
        from game.supply_profiles import emplaced_terminal

        return emplaced_terminal(self.view, self.nation, site, allow_moving=allow_moving)

    @staticmethod
    def operational(element):
        return (element[2].get("printed_rating") or "").strip().upper() == "OP"

    def linked_los(self, origin, links, evidence, *, overseas=False):
        """Recheck the endpoints and live Air/River QM behind each reviewed special LOS edge."""
        view = self.view
        water = WaterRoutes(view)
        air = AirMission(view)
        links = [(uid, end) for uid, end in links]
        if links and not evidence.strip():
            raise ValueError("Record the current transport assignment or navigable serviced route for each special LOS leg.")
        edges = []
        if overseas:
            for service in water.ledger.services.values():
                if service["kind"] not in ("open_general", "open_rail") or service["side"] != self.side:
                    continue
                if water.issue(service, self.side, supply=True, los=True):
                    continue
                ends = [tuple(site) for site in service["ends"]]
                for port, island in (ends, ends[::-1]):
                    if ((view.map_definitions.get(port, {}).get("port") or {}).get("type") in ("Large Port", "Great Port")
                            and self.terminal(port)):
                        edges.append((port, island))
        for uid, end in links:
            data = self.element(uid)
            if not data or data[0] != "rqm" or not self.operational(data):
                raise ValueError("A special LOS leg needs an emplaced River QM. An ASR cannot remove combat isolation (15.D.4.c).")
            _, start, _, _ = data
            if end == start or not air.friendly_owned(end, self.side):
                raise ValueError("A special LOS leg must end in a different friendly-owned hex.")
            river = water.route(start, end, "river_general", navigation_review=True)
            if len(river) > 120:
                raise ValueError("The RvSR exceeds 120 river hexsides (15.D.3.a).")
            for site in {site for crossing in river for site in crossing}:
                frozen = (view.evaluate_hex_weather(site).get("value") or {}).get("frozen_tier")
                if frozen is None or frozen >= 2 or site in view.enemy_ground_hexes(self.side, self.definitions):
                    raise ValueError("The River QM needs a reviewed ice-free route clear of enemy occupation.")
            edges.append((start, end))
        return view.trace_counter_supply(self.uid, origin, route_kind="los", special_los=edges)

    @staticmethod
    def printed_movement(faces):
        ratings = {to_fraction(face["movement"]) for face in faces.values()
                   if face.get("movement") not in (None, "", "Unknown", "N/A")}
        if len(ratings) != 1 or min(ratings) <= 0:
            raise ValueError("Review the Quarter Master's printed movement rating before tracing its route.")
        return ratings.pop()

    def trace(self, origin, mode, relays=(), *, national_source=None, rail_end=None, rail_gauge=None, evidence="", special=(),
              status="General", qm_id=None, destination=None, army_as_corps=None, rail_to=(), water_link=(), air_qm_range="Normal",
              continue_air_qm=False):
        from game.supply_profiles import (ASSAM_GENERAL_ONLY, active_profile, continuing_air_qm_review, entries,
                                          no_qm_enabled, profile_at, supply_terms)
        from rules.supply_profiles import SupplyProfileLedger
        from rules.turn_sequence import phasing_side

        view, uid = self.view, self.uid
        if self.side not in ("axis", "allied") or not view.units.get(uid, {}).get("hex_key") or origin is None:
            raise ValueError("Choose a mapped source and a verified on-map recipient on a known side.")
        profile = profile_at(view, self.nation, origin)
        if continue_air_qm and (mode != "asr" or status != "General" or destination is not None or not profile):
            raise ValueError("Continuing E2 support needs the original Air Quartermaster's direct supply route.")
        if mode == "los":
            return self._trace_geometry(origin, mode, relays, national_source=national_source, evidence=evidence, special=special)
        if any(self.engineer_corps(relay) for relay in relays) and (status == "Offensive" or not self.engineer_recipient()):
            raise ValueError("An Engineer Corps HQ can only distribute General Supply to engineering units (15.P.3).")
        if army_as_corps is not None and (not profile or profile["payload"]["system"] != "qm"
                or mode not in ("qmsr", "rvsr", "mixed") or not relays or relays[-1] != army_as_corps
                or not (extra_army := self.element(army_as_corps)) or extra_army[0] != "army"):
            raise ValueError("Only the final Army HQ in a standard Overseas QM chain may serve as a Corps HQ.")
        if profile:
            profile = active_profile(view, self.nation, origin)
            policy = profile["payload"]
            if not route_allowed(policy["system"], mode, optional=no_qm_enabled(view)):
                raise ValueError(f"This route is outside the {SYSTEMS[policy['system']]} profile.")
            if policy["system"] == "exception":
                exception = policy["exception"]
                if exception == "india" and status == "Offensive":
                    raise ValueError(ASSAM_GENERAL_ONLY)
                if exception in ("east_prussia", "aoi") and mode not in ("rsr_local", "rsr_gsp", "mixed"):
                    raise ValueError("Use the local rail-net route or expend local GSPs.")
                if exception in ("norway", "egypt", "east_africa") and mode not in ("rsr_st", "mixed"):
                    raise ValueError("This regional provision requires an emplaced ST and its rail network.")
            if policy["system"] == "continental" and status == "Offensive":
                raise ValueError("Use Continental Supply and Spending for Army LP allocations and Combat Offensive Supply.")
            if policy["system"] == "no_qm" and any((element := self.element(uid)) and element[0] in ("qm", "aqm", "rqm")
                    and element[1] == origin and self.operational(element) for uid in view.units):
                raise ValueError("An operational Quartermaster is present at this source. Use the standard Overseas system.")
            if (policy["system"] == "no_qm" and mode == "rsr_st" and status == "Offensive"
                    and tuple(element[0] for relay in relays if (element := self.element(relay))) != ("army", "corps")):
                raise ValueError("Terminal railway Offensive Supply needs an Army HQ followed by a Corps HQ (15.E.1.a.i).")
            if mode == "qmsr" and (policy["system"] == "continental") != (national_source is not None):
                raise ValueError("An Extended Continental QM uses a rail-connected ST and Army Group HQ. An Overseas QM uses its supplying port.")
        elif mode not in ("msr", "qmsr", "rsr_st", "rsr_gsp"):
            raise ValueError("Assign the source a campaign supply system first.")
        if status == "Offensive" and mode == "overseas_ferry":
            raise ValueError("Use a separately delivered GSP expenditure for Offensive Supply across a ferry.")
        if status == "Offensive" and mode == "asr" and not evidence.strip():
            raise ValueError("Review the additional Air QM resources or spend separately delivered GSPs.")
        if status == "Offensive" and mode != "asr" and not self.offensive_recipient(relays, army_as_corps):
            raise ValueError("The recipient must stack with an Army HQ or stack with or be adjacent to a Corps HQ.")
        if mode == "port_msr":
            result = self.port_msr(origin, relays, rail_gauge)
        elif mode == "overseas_ferry":
            result = self.overseas_ferry(origin, destination, relays)
        elif mode == "mixed":
            rail_gauge = rail_gauge or national_supply_gauge(view, self.nation)
            result = self.mixed_route(origin, relays, rail_to, rail_gauge, policy, evidence, army_as_corps,
                                      water_link=water_link, water_qm=qm_id if water_link else None, air_qm_range=air_qm_range)
        elif mode in ("rvsr", "asr"):
            result = self.special_route(origin, mode, qm_id, destination, relays, evidence, status=status,
                                        army_as_corps=army_as_corps, water_link=water_link if mode == "rvsr" else (),
                                        air_qm_range=air_qm_range)
        else:
            result = self._trace_geometry(origin, mode, relays, national_source=national_source, rail_end=rail_end,
                                          rail_gauge=rail_gauge, evidence=evidence, special=special,
                                          policy=profile["payload"] if profile else None, army_as_corps=army_as_corps)
        if not result.found:
            return result
        if result.distribution:
            return result
        if not profile:
            if mode == "msr":
                return result
            return replace(result, report=result.report + "\n\nPlanning preview. Assign this source a campaign supply system before recording supply.",
                           review_only=True)
        if profile["payload"]["system"] == "continental" and mode == "msr" and status == "General":
            return result
        unit = view.units.get(uid, {})
        definition = self.definitions.get(unit.get("type_id"), {})
        sp = view.combat_stacking_points(definition, view.effective_unit_face(unit), unit["name"])
        if sp <= 0:
            raise ValueError("Confirm positive stacking points for the profiled recipient.")
        qm_limits = {}
        pools = []
        previous_motor_site = None
        for relay in (*relays, *((qm_id,) if qm_id and qm_id not in relays else ())):
            element = self.element(relay)
            if element and element[0] in ("qm", "rqm", "aqm"):
                qm_limits[relay] = self.qm_limit(element, evidence)
            if element and element[0] == "qm":
                if element[1] == previous_motor_site and relay not in rail_to:
                    pools[-1].append(relay)
                else:
                    pools.append([relay])
                previous_motor_site = element[1]
            else:
                previous_motor_site = None
        pools = [pool for pool in pools if len(pool) > 1]
        continuation = continuing_air_qm_review(self, profile, qm_id, result.air_qm_legs) if continue_air_qm else None
        status = "E2" if continuation else result.status if result.status in ("E1", "E2") else status
        terminal = self.terminal(origin, allow_moving=True)
        local_stock = mode == "port_msr" and (not terminal or not relays) or (mode == "rvsr" and not terminal)
        if mode == "mixed":
            ledger = SupplyProfileLedger(entries(view))
            window, phasing = view.movement_window(), phasing_side(view.turn_state)
            local_stock = not ledger.paid(profile, window, phasing, "offensive" if status == "Offensive" else "general")
        gsp, network = supply_terms(view, profile, mode, result.rail_path, status, qm_limits, sp,
                                    local_stock=local_stock, qm_pools=pools, air_qm_legs=result.air_qm_legs,
                                    rail_gauge=rail_gauge)
        if gsp and view.supply_stock(self.nation, origin, side=self.side)[1] < gsp:
            raise ValueError(f"The source needs {gsp} GSP for this counter's stacking points.")
        roles = {element[0]: relay for relay in relays if (element := self.element(relay, army_as_corps))}
        chain = None
        if policy["system"] != "continental" and (roles.get("army") or roles.get("corps") or roles.get("army_group")
                                                  or terminal and not local_stock):
            chain = {"source": terminal or f"site:{profile['action_id']}", "army_group_id": roles.get("army_group"),
                     "terminal_moving": bool(terminal and moving_terminal(view.units[terminal], view.units,
                                                                          view.turn_state["game_turn"]))}
        flight_notes = []
        for key, leg in (result.air_qm_legs or {}).items():
            lift = "unlimited lift" if qm_limits[key] is None else f"{qm_limits[key]} SP before range adjustments"
            distance = f"{leg['distance']} hexes at {leg['band']} Range (printed radius {leg['range']})" if "band" in leg else (
                f"{leg['distance']} of {leg['range']} hexes")
            charges = AIR_QM_RANGE_BANDS[leg.get("band", "Normal")][1]
            adjustment = f" Each SP delivered uses {charges} SP of normal lift." if charges > 1 else ""
            if penalty := leg.get("interdiction"):
                adjustment += f" Area AA reduces further delivery by {penalty} SP."
            flight_notes.append(f"{view.units[key]['name']} flies {distance} with {lift}.{adjustment}")
        route_report = ("Confirmed continuing Air QM support at E2. Retain the existing marker age."
                        if continuation else result.report)
        report = "\n".join((f"{SYSTEMS[policy['system']]} · {status}", route_report, *flight_notes))
        return replace(result, status=status, profile_use={"sp": str(sp), "gsp": str(gsp), "network": network,
                                                           "local_stock": local_stock, "army_id": roles.get("army"),
                                                           "corps_id": roles.get("corps"),
                                                           "distribution": chain,
                                                           "qm_pools": pools,
                                                           **({"continuing_air_qm": continuation} if continuation else {}),
                                                           **({"air_qm_legs": result.air_qm_legs} if result.air_qm_legs else {}),
                                                           "qm_limits": {key: str(limit) if limit is not None else None
                                                                         for key, limit in qm_limits.items()}},
                       report=report)

    def offensive_recipient(self, relays, army_as_corps=None):
        if not relays:
            return False
        element = self.element(relays[-1], army_as_corps)
        if not element or element[0] not in ("army", "corps"):
            return False
        role, site, *_ = element
        recipient = self.view.units[self.uid]["hex_key"]
        same_hex = effective_option(self.view.turn_state["rules_profile"]["options"], "corps_offensive_same_hex")
        return site == recipient or role == "corps" and not same_hex and any(
            key == recipient for key, _ in self.view.movement_neighbors(site, {}))

    def mixed_route(self, origin, relays, rail_to, gauge, policy, evidence, army_as_corps, *, water_link=(), water_qm=None,
                    air_qm_range="Normal"):
        """Trace the links in order. The ledger charges all QMs on the same route (15.M)."""
        view = self.view
        chain = [(uid, self.element(uid, army_as_corps)) for uid in relays]
        if not evidence.strip() or not self.terminal(origin, allow_moving=True) or any(not item for _, item in chain):
            raise ValueError("A mixed chain needs an operating terminal, verified relays and reviewed route authority.")
        if len(set(relays)) != len(relays) or self.uid in relays or set(rail_to) - set(relays):
            raise ValueError("Use each relay once and attach rail legs to their receiving elements.")
        if rail_to and policy["system"] != "exception":
            raise ValueError("Mixed chains use rail only through an applicable 15.F exception.")
        if water_link and not any(uid == water_qm and item[0] == "rqm" and next_uid not in rail_to
                                  for (uid, item), next_uid in zip(chain, (*relays[1:], self.uid))):
            raise ValueError("Select the River QM in the chain that operates the non-river stretch.")
        order = {"qm": 0, "rqm": 0, "aqm": 0, "army_group": 1, "army": 2, "corps": 3}
        roles = [order[item[0]] for _, item in chain]
        if not any(role > 0 for role in roles) or not (rail_to or roles.count(0) >= 2) or any(
                a > b or a == b > 0 for a, b in zip(roles, roles[1:])):
            raise ValueError("Link supply transport elements before the Army Group, Army or Corps HQs (15.M.1–2).")
        air = AirMission(view)
        notes, path, rail_path = [], [origin], []
        previous, start, motor_allowance = None, origin, None
        air_qm_legs, air_feeders, air_rail_approaches, ground_feeders = {}, {}, {}, []
        target = view.units[self.uid]["hex_key"]
        for uid, element in (*chain, (self.uid, ("unit", target, {}, {}))):
            role, site, _, _ = element
            if role in ("qm", "rqm", "aqm") and not self.operational(element):
                raise ValueError("Each Quartermaster in the chain must show its operational face.")
            parent = previous[0] if previous else None
            if role == "aqm" and parent in ("qm", "rqm"):
                incoming_rail = set((*ground_feeders, uid)).intersection(rail_to)
                if "assigned_lift" in element[2] and incoming_rail:
                    air_rail_approaches[uid] = incoming_rail
                air_feeders[uid] = tuple(ground_feeders)
            if role in ("qm", "rqm"):
                ground_feeders.append(uid)
            if uid in rail_to:
                if parent in ("army_group", "army", "corps"):
                    raise ValueError("An HQ can only distribute through a subordinate HQ or to units.")
                self.mixed_rail_endpoint(parent, start)
                stage = {"east_prussia": 0, "aoi": 1, "india": 1}.get(policy["exception"])
                leg = view.trace_counter_supply(uid, start, route_kind="rsr", allowance=40, rail_stage=stage,
                                                rail_gauge=gauge, profile_leg=True)
                rail_path.extend(leg.path)
            elif parent == "rqm":
                crossing = water_link if previous_uid == water_qm else ()
                river = self.river_supply_link(start, site, previous, policy, evidence, water_link=crossing)
                note = self.nonriver_report(crossing)
                leg = ContinentalSupplyTrace(note + f"River QM · {len(river)} navigable hexsides (15.M.2.c).",
                                              found=True, path=(start, *crossing, site))
            elif parent == "aqm":
                if site not in air.airbases() or not air.friendly_owned(site, self.side):
                    raise ValueError("An Air QM link must reach a friendly airbase within its printed range.")
                air_qm_legs[previous_uid] = self.air_qm_leg(air, previous_uid, start, site, previous, air_qm_range,
                                                          feeders=air_feeders.get(previous_uid, ()), supply_source=origin,
                                                          water_qm=water_qm, water_link=water_link,
                                                          rail_to=air_rail_approaches.get(previous_uid, ()), rail_gauge=gauge)
                if role not in ("qm", "rqm", "aqm"):
                    self.mixed_rail_endpoint("aqm", site)
                leg = ContinentalSupplyTrace("Air QM between friendly airbases (15.M.2.d).",
                                              found=True, path=(start, site))
            else:
                leg_options = {"hq_nation": self.nation}
                if parent == "qm":
                    leg_options = {"route_kind": "qmsr", "allowance": motor_allowance}
                    if role == "aqm" and "assigned_lift" in element[2]:
                        from game.air_qm_supply import SUPPLY_ROADS

                        leg_options["arrival_links"] = SUPPLY_ROADS
                elif parent == "corps":
                    leg_options = {"adjacent_only": True}
                leg = view.trace_counter_supply(uid, start, rail_gauge=gauge, profile_leg=True, **leg_options)
            notes.append(leg.report)
            if not leg.found:
                return ContinentalSupplyTrace("\n\n".join(notes))
            path.extend(leg.path[1:])
            if role == "qm":
                printed = self.printed_movement(element[3])
                motor_allowance = min(printed, motor_allowance) if parent == "qm" and start == site and uid not in rail_to else printed
            previous, start, previous_uid = element, site, uid
        return replace(self.result(notes, path, evidence), rail_path=tuple(rail_path), air_qm_legs=air_qm_legs or None)

    def mixed_rail_endpoint(self, parent, site):
        if parent == "rqm" and not WaterRoutes(self.view).port(site):
            raise ValueError("An RQM transfer must use a verified port.")
        if parent == "aqm":
            air = AirMission(self.view)
            lines = WaterRoutes(self.view).rail
            if site not in air.airbases() or not any(lines.reviewed(site, end) and not lines.use(site, end, kind).supply
                                                      for end, kind in lines.links.get(site, ())):
                raise ValueError("An Air QM's onward rail transfer needs a reviewed airbase on usable rail.")

    def qm_limit(self, element, evidence):
        limits = printed_qm_capacities(element[3])
        damage = element[2].get("river_qm_hits", 0)
        if len(limits) == 1:
            limit = max(0, limits.pop() - damage)
        elif not limits and explicitly_unlimited_qm(element[3]):
            limit = max(0, river_qm_hull_capacity(element[3]) - damage) if damage else None
        elif not limits and "unlimited" in evidence.casefold() and not damage:
            limit = None
        else:
            raise ValueError("Confirm the printed SP allowance or cite the scenario’s unlimited QM authority.")
        if element[0] == "aqm":
            from game.airbases import AirbaseOperations, installed_air_qm_capacity

            view, site = self.view, element[1]
            if (assigned := element[2].get("assigned_lift")) is not None:
                limit = assigned if limit is None else min(limit, assigned)
            if state := AirbaseOperations(view, site).initial():
                base_capacity = installed_air_qm_capacity(state)
                limit = base_capacity if limit is None else min(limit, base_capacity)
            if limit:
                weather = (view.evaluate_hex_weather(site).get("value") or {}).get("weather")
                limit *= air_qm_transport_efficiency(element[2]["air_qm_nation"], view.turn_state["year"], weather)
        return limit

    def port_msr(self, origin, relays, gauge):
        """15.E.1.b port and airbase choices use distinct HQ allowances."""
        view = self.view
        if not WaterRoutes(view).port(origin) and origin not in AirMission(view).airbases():
            raise ValueError("Choose a verified supply port or airbase.")
        terminal = self.terminal(origin, allow_moving=True)
        chain = [self.element(uid) for uid in relays]
        roles = tuple(item[0] for item in chain if item is not None)
        if len(chain) != len(roles) or roles not in ((), ("army",), ("corps",), ("army", "corps")):
            raise ValueError("Choose the permitted Army HQ and optional Corps HQ chain.")
        if terminal and roles and roles[0] != "army":
            raise ValueError("An emplaced ST's no-rail HQ chain starts with an Army HQ.")
        if not terminal and chain and chain[0][1] != origin:
            raise ValueError("The first HQ must be co-located with the local GSP source.")
        if not chain:
            return view.trace_counter_supply(self.uid, origin, allowance=3, profile_leg=True)
        return self.hq_msr(origin, relays, chain, first_limit=6 if terminal else None, gauge=gauge,
                           corps_projects=not terminal and roles == ("corps",))

    def hq_msr(self, origin, relays, chain, *, first_limit, gauge=None, corps_projects=False):
        notes, path = [], []
        start = origin
        for index, uid in enumerate((*relays, self.uid)):
            adjacent = index == len(relays) and chain[-1][0] == "corps" and not corps_projects
            variable_msr = not adjacent and (index > 0 or first_limit is None)
            leg = self.view.trace_counter_supply(uid, start, rail_gauge=gauge, adjacent_only=adjacent, profile_leg=True,
                                                 hq_nation=self.nation if variable_msr else None,
                                                 allowance=first_limit if not index else None)
            notes.append(leg.report)
            if not leg.found:
                return ContinentalSupplyTrace("\n\n".join(notes))
            path.extend(leg.path[1:] if path else leg.path)
            if index < len(chain):
                start = chain[index][1]
        return self.result(notes, path, "R16a 15.E.1.b")

    def overseas_ferry(self, origin, destination, relays):
        from rules.water_transport import ferry_hex_path

        if (not self.terminal(origin) or len(relays) != 1 or not (army := self.element(relays[0]))
                or army[:2] != ("army", origin)):
            raise ValueError("An overseas supply ferry needs a co-located Army HQ and emplaced ST at its port.")
        water = WaterRoutes(self.view)
        service = next((service for service in water.ledger.services.values() if service["kind"] in ("open_general", "open_rail")
                        and {tuple(site) for site in service["ends"]} == {origin, destination}
                        and not water.issue(service, self.side, supply=True, los=True)), None)
        if not service:
            raise ValueError("Choose a connected operational printed ferry and its destination port.")
        leg = self.view.trace_counter_supply(self.uid, destination, profile_leg=True)
        path = ferry_hex_path(service, origin)
        path += leg.path[1:] if leg.path and leg.path[0] == destination else leg.path
        status = "E2" if service["kind"] == "open_general" and water.ledger.hits(service) else "E1"
        return replace(leg, path=path, status=status,
                       report=f"R16a 15.E.1.c and 7.F.6.c · Overseas ferry sustains {status}.\n" + leg.report)

    def air_qm_base_issue(self, site):
        props = self.view.map_definitions.get(site, {})
        if not terrain_component_verified(props) or not details_component_verified(props):
            return "Review the Air Quartermaster airbase terrain and city or port (15.L.4.a.ii)."
        if props.get("surface") not in ("Land", "Mixed land/water") or not set(props.get("terrain") or ()) & {"Clear", "Hills"}:
            return "An Air Quartermaster needs an airbase in Clear or Hills terrain (15.L.4.a.ii)."
        city = (props.get("settlement") or {}).get("type")
        port = (props.get("port") or {}).get("type")
        if city not in ("Major City", "Great City") and (city != "Small City" or port not in ("Large Port", "Great Port")):
            return "An Air Quartermaster needs a Major or Great City, or a city with a Large or Great Port (15.L.4.a.ii)."
        return ""

    def air_qm_leg(self, air, uid, origin, end, qm, maximum, *, feeders=(), supply_source=None, water_qm=None, water_link=(),
                   rail_gauge=None, rail_to=()):
        if maximum not in AIR_QM_RANGE_BANDS:
            raise ValueError("Choose Normal, Extended or Long Range for the Air Quartermaster.")
        reach = self.printed_movement(qm[3])
        extended = qm[2]["air_qm_nation"] in EXTENDED_RANGE_NATIONS
        if maximum == "Extended" and not extended:
            raise ValueError("This Air Quartermaster's nation cannot use Extended Range (15.L.4.d and 8.B.6.d).")
        if origin not in air.airbases():
            raise ValueError("The Air QM needs a mapped airbase and a recipient or base within its ASR.")
        if issue := self.air_qm_base_issue(origin):
            raise ValueError(issue)
        flight_limit = reach * AIR_QM_RANGE_BANDS[maximum][0]
        distance = 0 if end == origin else air.flight_distances(origin, [end], flight_limit, (self.view.units[uid],)).get(end)
        if distance is None:
            raise ValueError("The Air QM needs a mapped airbase and a recipient or base within its ASR.")
        leg = {"range": str(reach), "distance": distance}
        if "assigned_lift" in qm[2]:
            from game.air_qm_supply import AirQuartermasterSupply

            supply = AirQuartermasterSupply(self)
            if feeders:
                crossing = {water_qm: water_link} if water_qm in feeders and water_link else {}
                supply.live_priority(uid, origin, feeders[-1], supply_source, upstream=feeders[:-1], crossing=crossing,
                                     rail_gauge=rail_gauge if rail_to else None, rail_to=rail_to)
                leg["feeder"] = feeders[-1]
            elif not supply.nearby_connection(origin):
                raise ValueError("This Air Quartermaster needs a qualifying port, high-capacity railway, or a reserved upstream QM route (15.L.4.a.iii).")
            leg["endpoints"] = [list(origin), list(end)]
        history = self.view.action_history
        if hits := remaining_interdiction(history["entries"][:history["cursor"]], self.view.movement_window(), uid):
            leg["interdiction"] = str(hits)
        if distance > reach:
            leg["band"] = "Extended" if extended and distance * 2 <= reach * 3 else "Long"
        return leg

    def special_route(self, origin, mode, qm_id, destination, relays, evidence, *, status, army_as_corps, water_link=(),
                      air_qm_range="Normal"):
        view = self.view
        qm = self.element(qm_id)
        if not qm or qm[0] != {"rvsr": "rqm", "asr": "aqm"}[mode] or qm[1] != origin or not self.operational(qm):
            raise ValueError("Choose the applicable emplaced River or Air Quartermaster at the source.")
        if not evidence.strip() or mode == "asr" and relays:
            raise ValueError("Review the operating assignment for this direct river or air leg.")
        target = view.units[self.uid]["hex_key"]
        air = AirMission(view)
        if mode == "asr":
            end = destination or target
            legs = {qm_id: self.air_qm_leg(air, qm_id, origin, end, qm, air_qm_range)}
            if destination is None:
                grade = "Offensive" if status == "Offensive" else "E1"
                return ContinentalSupplyTrace(f"Air QM airdrop · R16a 15.D.4.b–d. Record {grade}.",
                                              found=True, status=grade, path=(origin, target), air_qm_legs=legs)
            if end not in air.airbases() or not air.friendly_owned(end, self.side):
                raise ValueError("The ASR must arrive at a friendly airbase.")
            leg = view.trace_counter_supply(self.uid, end, hq_nation=self.nation, profile_leg=True)
            return replace(leg, path=(origin, *leg.path), report="Air Supply Route · R16a 15.D.4.a\n" + leg.report,
                           air_qm_legs=legs)
        from game.supply_profiles import profile_at

        policy = profile_at(view, self.nation, origin)["payload"]
        river = self.river_supply_link(origin, destination, qm, policy, evidence, water_link=water_link)
        water_note = self.nonriver_report(water_link)
        if target in ({key for edge in river for key in edge} | {origin, destination}):
            if not relays:
                return ContinentalSupplyTrace(water_note + "Ground unit alongside the RvSR · R16a 15.D.3.e.",
                                              found=True, path=(origin, *water_link, target))
        if relays:
            chain = [self.element(uid, army_as_corps) for uid in relays]
            if any(not element for element in chain) or tuple(element[0] for element in chain) not in (
                    ("army",), ("corps",), ("army", "corps")):
                raise ValueError("Choose an Army HQ, a Corps HQ or an Army-to-Corps connection from the serviced port.")
            terminal = self.terminal(origin, allow_moving=True)
            if not terminal and chain[0][1] != destination:
                raise ValueError("Without a supplying ST the first HQ must be at the serviced port to extend its MSR.")
            port_corps = not terminal and len(chain) == 1 and chain[0][0] == "corps"
            leg = (view.trace_counter_supply(self.uid, destination, allowance=6, profile_leg=True)
                   if port_corps else self.hq_msr(destination, relays, chain, first_limit=6))
        else:
            leg = view.trace_counter_supply(self.uid, destination, allowance=6 if self.terminal(origin, allow_moving=True) else 3,
                                            profile_leg=True)
        return replace(leg, path=(origin, *water_link, *leg.path),
                       report="River Supply Route · R16a 15.D.3\n" + water_note + leg.report)

    def nonriver_report(self, water_link):
        if not water_link:
            return ""
        refs = " → ".join(self.view.mapped_hex_reference(site) for site in water_link)
        return f"Reviewed non-river stretch (15.L.3) · {refs}\n"

    def river_supply_link(self, origin, destination, qm, policy, evidence, *, water_link=(), with_split=False,
                          navigation_review=True, receiving_bank=False):
        from game.supply_profiles import port_class

        view = self.view
        port = port_class(view, origin)
        self.qm_limit(qm, evidence)
        ratings = printed_qm_capacities(qm[3])
        printed = ratings.pop() if len(ratings) == 1 else None
        if not river_qm_port_allowed(port, printed, policy.get("general_rqm")):
            raise ValueError("A River QM needs a Large or Great Port, or the reviewed 10-SP General Port exception.")
        return self.reviewed_river_route(origin, destination, evidence, water_link=water_link, with_split=with_split,
                                         navigation_review=navigation_review, receiving_bank=receiving_bank)

    def reviewed_river_route(self, origin, destination, evidence, *, water_link=(), with_split=False,
                             navigation_review=True, receiving_bank=False):
        view = self.view
        if destination is None:
            raise ValueError("Choose the serviced river port.")
        routes = WaterRoutes(view)
        river_before = 0
        if water_link:
            if origin == destination or not routes.port(destination) or not AirMission(view).friendly_owned(destination, self.side):
                raise ValueError("Choose a different verified friendly port served by the river route.")
            ice = sea_ice_conditions(view)
            surfaces = [reviewed_surface(view, site) for site in water_link]
            if (not 1 <= len(water_link) <= 7 or len(set(water_link)) != len(water_link)
                    or surfaces.count("Water") > 4 or surfaces.count("Mixed land/water") > 3
                    or any(surface not in ("Water", "Mixed land/water") for surface in surfaces)
                    or any(ice.get(site) in (*FULL_ICE, "coastal") for site in water_link)
                    or any(b not in routes.rail.neighbors(a) for a, b in zip(water_link, water_link[1:]))):
                raise ValueError("The non-river stretch needs consecutive verified water or shore hexes, up to 4 water and 3 shore, free of ice.")
            if not evidence.strip():
                raise ValueError("Record the non-river ice, navigation and convoy interdiction review.")

            def river_leg(start, end):
                if start == end:
                    return ()
                path = shortest_route(tuple(routes.river_sides(start, True)), lambda edge: end in edge,
                                      lambda edge: routes.linked_sides(edge, True))
                if not path:
                    raise ValueError("Each end of the non-river stretch must join its port or a continuous navigable river leg.")
                return path

            first = river_leg(origin, water_link[0])
            river_before = len(first)
            river = (*first, *river_leg(water_link[-1], destination))
        elif receiving_bank:
            if not routes.port(origin) or not AirMission(view).friendly_owned(destination, self.side):
                raise ValueError("Trace the river from a reviewed port to a friendly bank.")
            river = routes.river_path(origin, destination, navigation_review=navigation_review)
        else:
            river = routes.route(origin, destination, "river_general", navigation_review=navigation_review)
        if len(river) > 120:
            raise ValueError("The RvSR exceeds 120 river hexsides (15.D.3.a).")
        enemy = view.enemy_ground_hexes(self.side, self.definitions)
        if any(site in enemy for site in water_link):
            raise ValueError("Enemy occupation blocks the reviewed non-river stretch.")
        occupants = {}
        for unit in view.units.values():
            occupants.setdefault(unit["hex_key"], []).append(unit)
        for site in {key for edge in river for key in edge}:
            freeze = (view.evaluate_hex_weather(site).get("value") or {}).get("frozen_tier")
            if (freeze is None or freeze >= 2 or site in enemy or (
                    view.get_hex_ezoi_level(site, self.side) in ("Full", "Unknown") and
                    rail_influence_issue(view, site, self.side, self.definitions, occupants))):
                raise ValueError("The RvSR needs resolved ice, enemy occupation and enemy-influence evidence.")
        return (river, river_before) if with_split else river

    def _trace_geometry(self, origin, mode, relays=(), *, national_source=None, rail_end=None, rail_gauge=None, evidence="",
                        special=(), policy=None, army_as_corps=None):
        view, uid = self.view, self.uid
        if not view.units.get(uid, {}).get("hex_key") or self.side not in ("axis", "allied"):
            raise ValueError("Select a verified on-map recipient on a known side.")
        if not origin:
            raise ValueError("Choose a mapped supply origin.")
        if mode == "los":
            terminal = self.terminal(origin)
            status = national_supply_status(view, self.nation, origin, self.side, general_supply=True)
            use_national = national_source == origin or (not terminal and status and status[0] == "eligible")
            if national_source is not None and national_source != origin:
                raise ValueError("For a national-source LOS, the route origin and the national source must be the same hex.")
            if use_national:
                if not status or status[0] != "eligible":
                    raise ValueError("Confirm the national source before tracing LOS from it.")
            elif not terminal:
                water = WaterRoutes(view)
                if not evidence.strip() or not water.port(origin):
                    raise ValueError("Choose an eligible national source, emplaced ST, or reviewed ice-free overseas port.")
                if sea_ice_conditions(view).get(origin) in (*FULL_ICE, "coastal"):
                    raise ValueError("Ice closes this overseas port.")
            return self.linked_los(origin, special, evidence, overseas=not use_national)
        if len(relays) != len(set(relays)) or uid in relays:
            raise ValueError("Use each relay once along the supply chain.")
        elements = [self.element(relay, army_as_corps) for relay in relays]
        if any(element is None for element in elements):
            raise ValueError("Every relay must be a verified friendly logistics counter of the recipient's nation.")
        if mode not in ("msr", "qmsr", "rsr_st", "rsr_gsp", "rsr_local") or not evidence.strip():
            raise ValueError("Record the supply authority, operating conditions and spending evidence for the route.")

        notes, path, rail_path = [], [], ()
        distribution = None
        bridge_msr_loss = 0

        def add(trace):
            notes.append(trace.report)
            path.extend(trace.path if not path or not trace.path or path[-1] != trace.path[0] else trace.path[1:])
            return trace.found

        start = origin
        parent = "origin"
        exception = (policy or {}).get("exception")
        if mode == "msr" and (national_source is not None or relays):
            if national_source is None:
                raise ValueError("Choose the national source that feeds the Continental supply chain.")
            verified = view.verify_continental_terminal(self.nation, origin, national_source, rail_gauge=rail_gauge,
                                                        side=self.side, allow_moving=True)
            if verified.operational:
                notes.append(verified.report)
                path.extend(verified.rail_path)
                bridge_msr_loss = getattr(verified, "bridge_msr_loss", 0)
            else:
                if self.terminal(origin, allow_moving=True):
                    return ContinentalSupplyTrace(verified.report)
                loc = view.trace_counter_supply(uid, national_source, national_source=True, allowance=0,
                                                target_override=origin, rail_gauge=rail_gauge, profile_leg=True)
                if not add(loc):
                    return ContinentalSupplyTrace(f"{verified.report}\n\n{loc.report}")
                if not relays or elements[0][1] != origin or elements[0][0] not in ("army", "corps"):
                    raise ValueError("A chain without a terminal starts with an Army or Corps HQ on the verified LOC.")
            if any(role == "army_group" for role, *_ in elements) and not verified.operational:
                raise ValueError("An Army Group HQ extends General Supply from a terminal, under 15.N.2.")
            roles = {info[0]: relay for relay, info in zip(relays, elements, strict=True)}
            distribution = {"terminal_id": verified.terminal_id if verified.operational else None,
                            "national_source": list(national_source), "army_group_id": roles.get("army_group"),
                            "army_group_role": "front" if roles.get("army_group") else None,
                            "army_id": roles.get("army"), "corps_id": roles.get("corps")}
        if mode in ("qmsr", "rsr_st") and not self.terminal(origin, allow_moving=national_source is None):
            raise ValueError("This supply chain requires a verified emplaced ST at its origin.")
        if mode == "qmsr":
            if not elements or elements[0][0] not in ("qm", "army_group"):
                raise ValueError("Choose an emplaced motorised QM, with a co-located Army Group HQ for Extended Continental supply.")
            if elements[0][0] == "army_group" and (elements[0][1] != origin or len(elements) < 2 or elements[1][0] != "qm"):
                raise ValueError("Extended Continental supply needs an Army Group HQ at the ST followed by a motorised QM.")
            if elements[0][0] == "army_group" and national_source is None:
                raise ValueError("Choose the eligible national source for the Continental ST.")
            if national_source is not None:
                from rules.distribution import EXTENDED_CONTINENTAL_NATIONS

                if self.nation not in EXTENDED_CONTINENTAL_NATIONS:
                    raise ValueError("This nation has no Barbarossa P&E authority for Extended Continental Supply.")
            if elements[0][0] == "qm":
                if national_source is not None or elements[0][1] != origin:
                    raise ValueError("Start an Overseas QM chain at its supplying ST. Use an Army Group HQ at a Continental ST.")
                if not WaterRoutes(view).port(origin) or (view.map_definitions[origin].get("port") or {}).get("type") not in (
                        "Large Port", "Great Port"):
                    raise ValueError("The Overseas QM chain starts at an emplaced ST in a Large or Great Port.")
            if national_source is not None:
                verified = view.verify_continental_terminal(self.nation, origin, national_source, rail_gauge=rail_gauge, side=self.side)
                notes.append(verified.report)
                if not verified.operational:
                    return ContinentalSupplyTrace("\n\n".join(notes))
                path.extend(verified.rail_path)
                bridge_msr_loss = getattr(verified, "bridge_msr_loss", 0)
        if mode.startswith("rsr"):
            ports = WaterRoutes(view)
            if mode == "rsr_st" and (not policy or policy["system"] != "exception") and (
                    not ports.port(origin) or (view.map_definitions[origin].get("port") or {}).get("type") not in ("Large Port", "Great Port")):
                raise ValueError("An overseas ST rail route starts at a Large or Great Port.")
            if mode == "rsr_gsp" and (not policy or policy.get("exception") != "east_prussia") and not (
                    ports.port(origin) or origin in AirMission(view).airbases()):
                raise ValueError("An overseas GSP rail route starts at a verified port or airbase.")
            if mode == "rsr_gsp" and any(element and element[0] in ("army", "army_group")
                                         for element in (*elements, self.element(uid))):
                raise ValueError("An RSR starting with GSPs does not supply Army or Army Group HQs.")
            east_prussia = exception == "east_prussia"
            local_stage = 0 if east_prussia else 1 if exception in ("aoi", "india") else None
            if east_prussia and any(role not in ("army", "corps") for role, *_ in elements):
                raise ValueError("East Prussian rail supply provides the Army and Corps HQ links in 15.F.1.")
            mixed = any(role == "qm" for role, *_ in elements)
            if mixed and (mode != "rsr_st" or "15.f." not in evidence.casefold() or elements[0][0] != "qm"):
                raise ValueError("A mixed rail and QM chain requires an emplaced ST, a cited 15.F exception, and a QM on the RSR.")
            if elements:
                if rail_end is not None and rail_end != elements[0][1]:
                    raise ValueError("The first HQ must be at the recorded RSR endpoint.")
                rail_end = elements[0][1]
            target = rail_end or view.units[uid]["hex_key"]
            budget = max(1, len(view.map_definitions) * 4) if mode == "rsr_local" else 40 if mode == "rsr_st" else 20
            rail_leg = view.trace_counter_supply(uid, origin, route_kind="rsr", allowance=budget,
                                                  target_override=target, rail_gauge=rail_gauge, profile_leg=True,
                                                  rail_stage=local_stage, unlimited_rail=east_prussia)
            if not rail_leg.found and exception == "aoi":
                from game.supply_profiles import entries
                from rules.supply_profiles import SupplyProfileLedger

                for (turn, _), reservation in SupplyProfileLedger(entries(view)).rail.items():
                    if (turn != view.turn_state["game_turn"] or reservation["nation"] != self.nation
                            or tuple(reservation["site"]) != origin or reservation.get("network_site") in (None, list(origin))):
                        continue
                    alternative = view.trace_counter_supply(uid, tuple(reservation["network_site"]), route_kind="rsr",
                                                            allowance=budget, target_override=target,
                                                            rail_gauge=reservation["gauge"], profile_leg=True, rail_stage=1)
                    if alternative.found:
                        rail_leg = alternative
                        break
            if not add(rail_leg):
                return ContinentalSupplyTrace("\n\n".join(notes))
            rail_path = rail_leg.path
            start, parent = target, "rsr"
            if not elements and target != view.units[uid]["hex_key"]:
                if not add(view.trace_counter_supply(uid, start, hq_nation=self.nation, profile_leg=True)):
                    return ContinentalSupplyTrace("\n\n".join(notes))
            if not elements:
                return replace(self.result(notes, path, evidence), rail_path=rail_path)

        permitted = {"origin": ("army_group", "army", "corps", "qm", "unit"), "rsr": ("qm", "army_group", "army", "corps"),
                     "army_group": ("army", "corps", "unit", "qm"), "army": ("corps", "unit"),
                     "corps": ("unit",), "qm": ("qm", "army_group", "army", "corps", "unit")}
        allowance = None
        for relay, element in zip((*relays, uid), (*elements, ("unit", view.units[uid]["hex_key"], {}, {})), strict=True):
            role, target, _, ratings = element
            if role not in permitted[parent] or role == "qm" and mode not in ("qmsr", "rsr_st"):
                raise ValueError("The selected supply elements are out of order under Rules 15.B.6 and 15.M.")
            if role == "qm" and not self.operational(element):
                raise ValueError("A motorised Quarter Master must show its operational face.")
            if mode == "qmsr" and national_source is not None and parent == "qm" and role == "qm":
                raise ValueError("The Overseas QM daisy-chain procedure does not apply to a Continental chain.")
            route = dict(rail_gauge=rail_gauge, profile_leg=True)
            if parent == "origin" and distribution and distribution["terminal_id"]:
                route["hq_nation"] = self.nation
            if parent == "qm":
                route.update(route_kind="qmsr", allowance=allowance)
            elif parent in ("army_group", "army", "corps"):
                route.update(hq_nation=self.nation)
                if parent == "corps" and mode != "msr":
                    route.update(adjacent_only=True)
                if parent == "army" and exception == "east_prussia":
                    route.update(hq_nation=None, allowance=6)
            if start != target and route.get("route_kind", "msr") == "msr" and bridge_msr_loss != 0:
                route["bridge_msr_loss"] = bridge_msr_loss
                bridge_msr_loss = 0
            leg = view.trace_counter_supply(relay, start, **route)
            if not add(leg):
                return ContinentalSupplyTrace("\n\n".join(notes))
            if role == "qm":
                printed = self.printed_movement(ratings)
                allowance = min(printed, allowance) if parent == "qm" and start == target else printed
            else:
                allowance = None
            parent, start = role, target
        return replace(self.result(notes, path, evidence), rail_path=rail_path, distribution=distribution)

    @staticmethod
    def result(notes, path, evidence):
        return ContinentalSupplyTrace("Connected supply route (R16a 15.B–E, 15.M and C16 p14).\n"
                                      + "\n\n".join(notes) + f"\n\nReviewed evidence: {evidence.strip()}",
                                      found=True, path=tuple(path))
