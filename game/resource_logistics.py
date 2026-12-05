"""Resource transactions at their ordinary campaign entry points."""

from collections import deque
from fractions import Fraction

from game.action_history import append_event
from game.air_transfer import AirMission
from game.national_supply import national_supply_gauge, national_supply_status
from game.rail_work import RailNetwork, RailWork, rail_influence_issue
from game.supply_profiles import active_profile, emplaced_terminal
from maps.mapping_fields import terrain_component_verified
from rules.foundations import format_fraction, to_fraction
from rules.logistics import supply_balances
from rules.rail import GAUGES, rail_paths
from rules.rail_capacity import CapacityLedger, charged_networks, compact_networks
from rules.resources import (CAPTURE_COMBAT, INITIAL, NAVAL_WINDOWS, RAIL_WINDOW, RESOURCE_EVENT, freight_sp, german_lp_issue,
                             national_gsp_rate, provision_cost, scenario_lp_issue)
from rules.sides import nationality_key
from rules.turn_sequence import phasing_side


def port_delivery(view, nation, destination, lp, *, from_terminal, convert=False):
    if not lp:
        if convert:
            raise ValueError("Choose an arriving LP consignment to convert.")
        return {}
    if convert:
        from game.supply_profiles import logistics_nations, port_class

        side = view.campaign_unit_side({"nationality": nation})
        present = any(role == "Supply Terminal" and view.units[uid]["hex_key"] == destination
                      for owner in logistics_nations(view, nation, side)
                      for uid, role in view.supply_logistics_targets(owner, side=side).items())
        if not port_class(view, destination) or present:
            raise ValueError("Optional arrival conversion requires a verified port without a Supply Terminal (15.S.2.g).")
        return {"convert_lp": True}
    return {"delay_lp": True} if from_terminal and emplaced_terminal(view, nation, destination) else {}


def stage_stock_capture(view, changes, occupiers, *, combat=False, overrun=False):
    """Attach a seizure to the parent movement or resolved retreat for atomic undo."""
    changes = [change for change in changes if change["before"] in ("axis", "allied")
               and change["after"] != change["before"]]
    if not changes:
        return
    definitions = view.load_unit_definitions_lookup()
    nations = {nationality_key(definition.get("nationality") or "") for unit in occupiers if unit
               and (definition := definitions.get(unit["type_id"], {}))
               and view.regular_occupation_face(unit, definition) is not None}
    if len(nations) != 1:
        return
    nation = nations.pop()
    model = ResourceLogistics(view)
    ledger = model.stock()
    turn, player, _ = view.movement_window()
    abandoned = set()
    if not combat and not overrun:
        for entry in reversed(model.entries()):
            payload = entry.get("payload")
            if not isinstance(payload, dict):
                continue
            if entry["kind"] == "turn_advance" and (
                    payload["before_turn"]["game_turn"], payload["before_turn"]["player_turn_index"]) != (turn, player):
                break
            if entry["kind"] not in ("combat_retreat", "combat_decisive", "combat_stavka"):
                continue
            before = payload["before_turn"]
            if (before["game_turn"], before["player_turn_index"]) != (turn, player):
                continue
            battle = next((attack for attack in before.get("declared_attacks", ())
                           if attack["attack_id"] == payload.get("attack_id")), None)
            if battle and any(len(change.get("path", ())) > 1 and change.get("after")
                              and tuple(change["path"][0]) == tuple(battle["target_hex"])
                              for change in payload.get("counter_changes", ())):
                abandoned.add((phasing_side(before), tuple(battle["target_hex"])))
    for change in changes:
        side = change["after"]
        site = tuple(change["key"])
        if view.campaign_unit_side({"nationality": nation}) != side or not (
                ledger.enemy_stock(side, site) or ledger.enemy_fuel(side, site)):
            continue
        roll = (view.dice_service.roll("1D10", purpose="Capture stock left by retreating defenders")
                if combat or (side, site) in abandoned else None)
        ready = turn + int(side == phasing_side(view.turn_state) or player == 1)
        change["stock_capture"] = {"nation": nation, "ready_turn": ready, "roll": roll}


def qm_freight_issue(view, unit, mode):
    if not unit or mode in ("Tactical", "Pursuit"):
        return ""
    definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
    if (definition.get("unit_type") in ("Quarter Master", "Motorised Quarter Master")
            and unit["unit_id"] in ResourceLogistics(view).stock().qm_cargo):
        return "A Quartermaster carrying supply freight must use Tactical Movement (15.L.2.d)."
    return ""


def require_site_provisions(view, site, side, service, units):
    log = ResourceLogistics(view)
    turn = tuple(view.movement_window()[:2])
    if not any(entry["kind"] == RESOURCE_EVENT and entry["payload"]["operation"] in ("service_review", "provision")
               and entry["payload"].get("service") == service and entry["payload"]["window"][:2] == list(turn)
               and tuple(entry["payload"]["site"]) == site and entry["payload"]["side"] == side for entry in log.entries()):
        return
    ledger = log.stock()
    if not ledger.service_reviews.get((service, turn, side, site)):
        return
    if any((service, turn, uid) not in ledger.provisions for uid in units):
        raise ValueError(f"Record {service} provisioning for the departing units in the Resource Ledger.")


class ResourceLogistics:
    def __init__(self, view):
        self.view = view

    def entries(self):
        history = self.view.action_history
        return history["entries"][:history["cursor"]]

    def stock(self):
        return supply_balances(self.entries(), resource_ledger=True)

    def naval_rail_route(self, profile, site):
        from game.supply_profiles import supply_terms

        source = tuple(profile["payload"]["site"])
        nation = profile["payload"]["nation"]
        trace = self.view.trace_counter_supply(None, source, site_nation=nation, target_override=site,
                                               route_kind="rsr", allowance=40, profile_leg=True)
        if not trace.found:
            raise ValueError(f"The port needs a verified RSR from its supplying terminal.\n{trace.report}")
        _, network = supply_terms(self.view, profile, "rsr_st", trace.path, "General", {}, 0)
        return {"rail_path": [list(key) for key in trace.path], "rail_network": network}

    def naval_qm_route(self, profile, site):
        from game.supply_graph import SupplyGraph
        from game.supply_profiles import port_class

        view = self.view
        policy = profile["payload"]
        source, nation = tuple(policy["site"]), policy["nation"]
        motor_port = port_class(view, source) in ("Large Port", "Great Port")
        graph = SupplyGraph(view, None, site_nation=nation)
        motor_qms = {}
        for uid in view.units:
            qm = graph.element(uid)
            if not qm or not graph.operational(qm):
                continue
            if qm[0] == "rqm" and qm[1] == source:
                try:
                    river = graph.river_supply_link(source, site, qm, policy, "", navigation_review=False)
                except ValueError:
                    continue
                return {"rvsr_edges": [[list(a), list(b)] for a, b in river], "qm_id": uid}
            if qm[0] != "qm" or not motor_port:
                continue
            try:
                allowance = graph.printed_movement(qm[3])
            except ValueError:
                continue
            if qm[1] not in motor_qms or allowance > motor_qms[qm[1]][1]:
                motor_qms[qm[1]] = uid, allowance
        if source not in motor_qms:
            return {}
        pending = deque([(source, (source,), (motor_qms[source][0],))])
        unvisited = motor_qms.keys() - {source, site}
        while pending:
            start, path, chain = pending.popleft()
            allowance = motor_qms[start][1]
            nearby = view.hex_distances({start}, int(allowance)) if unvisited else {}
            for destination in (site, *sorted(unvisited.intersection(nearby))):
                trace = view.trace_counter_supply(None, start, site_nation=nation, target_override=destination,
                                                  route_kind="qmsr", allowance=allowance, profile_leg=True)
                if not trace.found:
                    continue
                connected = (*path, *trace.path[1:])
                if destination == site:
                    return {"qmsr_path": [list(key) for key in connected], "qm_id": chain[0], "qm_chain": list(chain)}
                unvisited.remove(destination)
                pending.append((destination, connected, (*chain, motor_qms[destination][0])))
        return {}

    def check_naval_route_supply(self, site, review):
        from game.supply_profiles import active_profile, profile_at, require_profile_funding

        if not review or not review.get("source") or not review["supplied"]:
            return
        source, nation = tuple(review["source"]), review["nation"]
        if source == site:
            return
        profile = profile_at(self.view, nation, source)
        system = profile["payload"]["system"] if profile else None
        if review.get("qmsr_path") or review.get("rvsr_edges"):
            require_profile_funding(self.view, nation, source, "general")
            if system != "qm" or not self.naval_qm_route(profile, site):
                raise ValueError("The port needs a live Quartermaster supply route from its supplying terminal.")
            return
        uses_rail = system == "no_qm"
        if not uses_rail:
            if review.get("rail_path"):
                raise ValueError("The reviewed Overseas rail supply profile changed. Record a new port supply review.")
            return
        profile = active_profile(self.view, nation, source)
        require_profile_funding(self.view, nation, source, "general")
        self.naval_rail_route(profile, site)

    def naval_supply(self, nation, site, ruling, *, supplied, system=None, source=None):
        from game.supply_profiles import active_profile, port_class, require_profile_funding

        row = self.row(nation, site, "naval_supply_review", ruling, phases=(*INITIAL, *NAVAL_WINDOWS))
        port = self.view.map_definitions.get(site, {}).get("port") or {}
        facility = port.get("facilities")
        if facility not in ("Present", "Absent"):
            raise ValueError("Review whether the port has a naval facility before recording supply.")
        row.update(port_type=port_class(self.view, site), facility=facility == "Present", supplied=supplied)
        if system is not None:
            row["system"] = system
        if source is not None:
            profile = active_profile(self.view, nation, source)
            require_profile_funding(self.view, nation, source, "general")
            if profile["payload"]["system"] == "no_qm" and source != site:
                row.update(self.naval_rail_route(profile, site))
            elif profile["payload"]["system"] == "qm" and source != site:
                row.update(self.naval_qm_route(profile, site))
            row["source"] = list(source)
        return self.record(row, f"Reviewed naval supply at {self.view.mapped_hex_reference(site)}")

    def receive_fuel(self, nation, site, points, ruling):
        from game.supply_profiles import port_class

        row = self.row(nation, site, "fuel_receipt", ruling)
        row.update(port_type=port_class(self.view, site), fuel_points=points)
        return self.record(row, f"Received {points} authorized Fuel Points at {self.view.mapped_hex_reference(site)}")

    def row(self, nation, site, operation, ruling, *, phases=INITIAL):
        view = self.view
        window, side = view.movement_window(), phasing_side(view.turn_state)
        if (view.history_blocked() or window[2] not in phases or not ruling.strip() or not view.board_records
                or view.campaign_unit_side({"nationality": nation}) != side
                or not AirMission(view).friendly_owned(site, side)):
            raise ValueError("Choose a friendly stockpile of the phasing nation in the applicable phase and record its evidence.")
        return {"nation": nation, "side": side, "site": list(site), "window": window, "operation": operation,
                "ruling": ruling.strip(), "lp_thirds": 0, "gsp": "0"}

    def record(self, row, description):
        append_event(self.view.action_history, RESOURCE_EVENT, row, description)
        self.view.stack_changed.emit()
        self.view.history_changed.emit()
        return description

    def isolated_candidates(self, nation):
        view = self.view
        for uid, role in view.supply_logistics_targets(nation).items():
            unit = view.units[uid]
            if not unit.get("entrained") and view.ground_supply_status(unit) in ("U1", "U2", "U3"):
                yield uid

    def production(self, nation, site, overseas_source, units, amount, ruling, *, external_source=False):
        view = self.view
        row = self.row(nation, site, "produce", ruling)
        profile = active_profile(view, nation, overseas_source)["payload"]
        if profile["system"] == "continental":
            raise ValueError("Confirm the Overseas profile under which the isolated force operates.")
        if not units or any(uid not in self.isolated_candidates(nation) for uid in units):
            raise ValueError("Select the nation's verified isolated ground units.")
        turn = view.turn_state
        rate = national_gsp_rate(nation, row["side"], turn["year"])
        amount = to_fraction(amount)
        if amount.denominator != 1 or rate == 0:
            raise ValueError("National production requires a positive whole number of GSP and an available chart allowance.")
        eligibility = national_supply_status(view, nation, site, row["side"], general_supply=True)
        if rate is None:
            definitions = view.load_unit_definitions_lookup()
            for uid in units:
                unit = view.units[uid]
                definition = definitions[unit["type_id"]]
                size = (definition.get("faces", {}).get(view.effective_unit_face(unit), {}).get("unit_size_override")
                        or definition.get("unit_size"))
                if size != "Regiment" or not (site == unit["hex_key"] or site in dict(view.movement_neighbors(unit["hex_key"], {}))):
                    raise ValueError("One-off production is placed with or adjacent to each selected isolated Regiment (15.T.1.b).")
        elif not external_source and (not eligibility or eligibility[0] != "eligible"):
            raise ValueError("Choose an eligible national source or cite the OB's off-map source and receipt location.")
        row.update(gsp=str(amount), month=[turn["year"], turn["month"]], isolated_units=list(units),
                   overseas_source=list(overseas_source), external_source=bool(external_source))
        return self.record(row, f"Generated {amount} GSP · {view.mapped_hex_reference(site)}")

    def allowance(self, nation, site, lp_thirds, ruling, *, command=None, active_operations=False):
        view = self.view
        row = self.row(nation, site, "allowance", ruling)
        turn = view.turn_state
        date = turn["year"], turn["month"], turn["half"]
        if nation == "romania" and (1941, 7, "I") <= date <= (1942, 5, "I"):
            cities = [key for key, props in view.map_definitions.items()
                      if "Verified" in (props.get("review_status"), props.get("details_review_status"))
                      and nationality_key((props.get("settlement") or {}).get("name") or "") in ("odessa", "odesa")]
            owners = {view.hexes.get(key, {}).get("owner_side") for key in cities}
            if len(owners) != 1 or not owners <= {"axis", "allied"}:
                raise ValueError("Review Odessa's printed location and current ownership before issuing Romanian LP.")
            row["odessa_axis"] = owners == {"axis"}
        limit = (german_lp_issue(*date, command) if nation == "germany"
                 else sum(scenario_lp_issue(nation, *date, odessa_axis=row.get("odessa_axis"))))
        if not limit or not 0 < lp_thirds <= limit:
            raise ValueError("There is no matching standard LP issue in the reviewed OB for this date and amount.")
        row.update(month=[turn["year"], turn["month"]], issue=turn["half"], lp_thirds=lp_thirds)
        if nation == "germany":
            row["command"] = command
        if nation == "bulgaria":
            row["active_operations"] = active_operations
        return self.record(row, f"Recorded scenario allowance of {format_fraction(Fraction(lp_thirds, 3))} LP")

    def aid(self, nation, site, recipient, amount, authority, ruling):
        row = self.row(nation, site, "aid", ruling)
        if self.view.campaign_unit_side({"nationality": recipient}) != "allied":
            raise ValueError("Select an eligible Allied recipient nation.")
        row.update(recipient=recipient, authority=authority, gsp=str(to_fraction(amount)))
        return self.record(row, f"Transferred GSP to {recipient.title()} at the same stockpile")

    def check_service_site(self, service, site, isolated):
        view = self.view
        if service == "air":
            if site not in AirMission(view).airbases():
                raise ValueError("Choose a reviewed airbase for the air supply finding.")
        elif service == "naval":
            from game.supply_profiles import port_class

            props = view.map_definitions.get(site, {})
            settlement = (props.get("settlement") or {}).get("type")
            if not port_class(view, site) or isolated and settlement in (
                    "Small Town", "Large Town", "Small City", "Major City", "Great City"):
                raise ValueError("This GSP provision rule is for a reviewed isolated port without a town or city (15.U.3).")
            if isolated and (settlement in (None, "Unknown") and "Verified" not in (
                    props.get("review_status"), props.get("details_review_status"))):
                raise ValueError("Review the port's settlement before spending GSP on naval provisions.")
        else:
            raise ValueError("Choose air or naval provisions.")

    def service_candidates(self, nation, site, service):
        from rules.air_operations import aircraft_wing_size
        from rules.naval_combat import SURFACE_ESCORTS

        view = self.view
        definitions = view.load_unit_definitions_lookup()
        for uid, unit in view.units.items():
            if unit["hex_key"] != site:
                continue
            definition = definitions.get(unit["type_id"], {})
            if (definition.get("review_status") != "Verified"
                    or nationality_key(definition.get("nationality") or "") != nation):
                continue
            face = view.effective_unit_face(unit)
            if service == "air":
                code = (definition.get("aircraft", {}).get(face, {}).get("aircraft_type_code") or "").strip().upper()
                wings = aircraft_wing_size(definition, face)
                if wings and code in ("F", "A", "D", "R", "B", "HB", "T"):
                    yield uid, {"code": code, "wings": str(wings)}
            elif definition.get("counter_category") == "Naval unit":
                code = (definition.get("naval", {}).get(face, {}).get("ship_type") or "").strip().upper()
                if code in SURFACE_ESCORTS | {"DEF", "TBF"}:
                    yield uid, {"code": code}

    def service_review(self, nation, site, service, isolated, ruling):
        row = self.row(nation, site, "service_review", ruling, phases=INITIAL if service == "air" else (*INITIAL, *NAVAL_WINDOWS))
        self.check_service_site(service, site, isolated)
        row.update(service=service, isolated=isolated)
        return self.record(row, f"Recorded {service} supply conditions at {self.view.mapped_hex_reference(site)}")

    def provision(self, nation, site, service, units, ruling):
        row = self.row(nation, site, "provision", ruling, phases=INITIAL if service == "air" else (*INITIAL, *NAVAL_WINDOWS))
        self.check_service_site(service, site, True)
        candidates = dict(self.service_candidates(nation, site, service))
        if not units or any(uid not in candidates for uid in units):
            raise ValueError("Choose eligible units at this base or port.")
        loads = [candidates[uid] for uid in units]
        cost = provision_cost(service, loads)
        row.update(service=service, units=list(units), service_loads=loads, gsp=str(cost))
        return self.record(row, f"Spent {format_fraction(cost)} GSP on {service} provisions")

    def capture(self, nation, site, ruling, *, manual_faces=None):
        view = self.view
        row = self.row(nation, site, "capture", ruling)
        ledger = self.stock()
        source = ledger.ownership.get(site)
        opposing = ledger.enemy_stock(row["side"], site)
        fuel = ledger.enemy_fuel(row["side"], site)
        if (not source or source[2]["after"] != row["side"] or source[2]["before"] not in ("axis", "allied")
                or not (opposing or fuel)):
            raise ValueError("There is no unresolved enemy stockpile on this recorded capture hex.")
        event = next(entry for entry in reversed(self.entries()) if entry["action_id"] == source[0])
        evidence = event.get("payload") or {}
        if not isinstance(evidence, dict):
            evidence = {}
        movement = (event.get("after") or {}).get("ground_movement") or {}
        phase = evidence.get("window", movement.get("window"))
        if not phase and (turn := evidence.get("before_turn")):
            phase = [turn["game_turn"], turn["player_turn_index"]]
        if phase and phase[:2] == row["window"][:2]:
            raise ValueError("Seized stock becomes available in the capturing side's next Initial Phase (15.W.1.c).")
        combat = source[1] in CAPTURE_COMBAT
        roll = view.dice_service.roll("1D10", purpose="Capture enemy LP and GSP", manual_faces=manual_faces) if combat else None
        row.update(source_action=source[0], combat=combat, roll=roll, lp_thirds=sum(lp for lp, _ in opposing.values()),
                   gsp=str(sum(gsp for _, gsp in opposing.values())))
        if fuel:
            row["fuel_points"] = str(fuel)
        return self.record(row, f"Resolved captured supply at {view.mapped_hex_reference(site)}")

    def rail_quote(self, nation, origin, destination, lp, gsp, ruling, *, gauge=None, confirm_start=False):
        view = self.view
        row = self.row(nation, origin, "rail", ruling, phases=(RAIL_WINDOW,))
        side, window = row["side"], row["window"]
        gauge = gauge or national_supply_gauge(view, nation)
        if gauge not in GAUGES or origin == destination:
            raise ValueError("Choose the rail gauge and a different friendly destination.")
        if lp < 0 or gsp < 0 or not (lp or gsp):
            raise ValueError("Enter a positive rail freight load.")
        rail, work = RailNetwork(view), RailWork(view)
        ledger = CapacityLedger(self.entries())
        start_owners, verified = rail.start_owners()
        if not verified and not confirm_start:
            raise ValueError("Confirm turn-start rail ownership when it is missing from history.")
        definitions = view.load_unit_definitions_lookup()
        enemies = view.enemy_ground_hexes(side, definitions)
        occupants, known = {}, {}
        for unit in view.units.values():
            occupants.setdefault(unit["hex_key"], []).append(unit)

        def allowed(site):
            if site not in known:
                owner = view.hexes.get(site, {}).get("owner_side")
                props = view.map_definitions.get(site, {})
                known[site] = (owner == side and start_owners.get(site, owner) == side and site not in enemies
                               and (terrain_component_verified(props) or rail.onega_land(site))
                               and props.get("surface") in ("Land", "Mixed land/water")
                               and not rail_influence_issue(view, site, side, definitions, occupants))
            return known[site]

        def edges(site):
            if not allowed(site):
                return
            for end, kind in rail.links.get(site, ()):
                if allowed(end) and rail.reviewed(site, end):
                    use = rail.use(site, end, kind)
                    if not use.movement and use.gauge == gauge:
                        yield end, kind, use.movement_cost

        route = rail_paths(origin, edges, 400, destination=destination).get(destination)
        if not route:
            raise ValueError("No verified friendly freight route on that gauge within the R-row allowance.")
        path, _, _ = route
        networks = [work.network_at(ledger, site, gauge, side) for site in path]
        if None in networks:
            raise ValueError("Review the capacity network at each rail location.")
        carrier = work.roster_id(nation)
        if not all(ledger.permits(window[0], side, network, carrier) for network in networks):
            raise ValueError("Review this nation's access to the route's railway network.")
        exempt = bool(nation == "italy" and lp and all(
            nationality_key(view.starting_nationality(site) or "") in ("soviet union", "ussr", "soviet") for site in path))
        load = freight_sp(0 if exempt else lp, gsp)
        charges = charged_networks(compact_networks(networks)) if load else []
        for network in dict.fromkeys(networks):
            if reason := ledger.reason(window[0], side, network, load if network in charges else 0, window=window):
                raise ValueError(reason)
        available = view.supply_stock(nation, origin, side=side)
        if lp > available[0] or gsp > available[1]:
            raise ValueError("The departure stockpile has insufficient available LP or GSP.")
        row.update(path=[list(site) for site in path], gauge=gauge, capacity_nation=carrier, capacity_sp=str(load),
                   capacity_networks=networks, capacity_charges=charges, lp_thirds=lp, gsp=str(gsp), rail_lp_exempt=exempt,
                   delay_lp=bool(lp and emplaced_terminal(view, nation, origin) and emplaced_terminal(view, nation, destination)))
        return row

    def rail(self, nation, origin, destination, lp, gsp, ruling, **kwargs):
        row = self.rail_quote(nation, origin, destination, lp, gsp, ruling, **kwargs)
        return self.record(row, f"Delivered {format_fraction(Fraction(lp, 3))} LP and {format_fraction(gsp)} GSP by rail")

    def qm_candidates(self, nation, site):
        view = self.view
        yield from (uid for uid, role in view.supply_logistics_targets(nation).items()
                    if role in ("Quarter Master", "Motorised Quarter Master")
                    and view.units[uid]["hex_key"] == site and not view.units[uid].get("entrained"))

    def river_qm_candidates(self, nation, site):
        view = self.view
        yield from (uid for uid, role in view.supply_logistics_targets(nation).items()
                    if role == "River Quarter Master" and view.units[uid]["hex_key"] == site
                    and not view.units[uid].get("entrained"))

    def river_qm(self, nation, site, destination, uid, lp, gsp, ruling, *, water_link=(), convert=False):
        from game.supply_graph import SupplyGraph
        from game.supply_profiles import profile_at

        view = self.view
        row = self.row(nation, site, "rqm", ruling, phases=(RAIL_WINDOW,))
        if uid not in self.river_qm_candidates(nation, site) or not AirMission(view).friendly_owned(destination, row["side"]):
            raise ValueError("Choose an emplaced River QM and a different friendly receiving port.")
        graph = SupplyGraph(view, uid)
        qm = graph.element(uid)
        if not qm or not graph.operational(qm):
            raise ValueError("The River QM needs its OP face to operate the route.")
        profile = profile_at(view, nation, site)
        policy = active_profile(view, nation, site)["payload"] if profile else {}
        path, split = graph.river_supply_link(site, destination, qm, policy, ruling, water_link=water_link, with_split=True)
        capacity = graph.qm_limit(qm, ruling)
        row.update(carrier=uid, destination=list(destination), river_path=[[list(a), list(b)] for a, b in path],
                   rqm_capacity=str(10 if capacity is None else capacity), lp_thirds=lp, gsp=str(to_fraction(gsp)),
                   delay_lp=False)
        row.update(port_delivery(view, nation, destination, lp, convert=convert,
                                 from_terminal=bool(lp and emplaced_terminal(view, nation, site))))
        if water_link:
            row.update(water_path=[list(key) for key in water_link], river_before=split)
        return self.record(row, f"Delivered supplies by River QM · {view.mapped_hex_reference(destination)}")

    def qm(self, nation, site, uid, operation, *, lp=0, gsp="0", ruling):
        from game.supply_graph import SupplyGraph

        view = self.view
        row = self.row(nation, site, operation, ruling, phases=(RAIL_WINDOW,))
        if uid not in self.qm_candidates(nation, site):
            raise ValueError("Choose the nation's motorised Quartermaster at this stockpile.")
        graph, unit = SupplyGraph(view, uid), view.units[uid]
        element = graph.element(uid)
        if not element or graph.operational(element):
            raise ValueError("A motorised Quartermaster must show its transport face to carry freight.")
        movement = view.committed_movement(unit)
        if movement and movement["mode"] != "Tactical":
            raise ValueError("This Quartermaster has already moved in a different mode this turn.")
        if operation == "qm_load":
            capacity = graph.qm_limit(element, ruling)
            kind = ("standard" if capacity is None else "small" if 5 <= capacity <= 10
                    else "large" if 11 <= capacity <= 25 else None)
            if kind is None:
                raise ValueError("The printed capacity has no matching motorised QM cargo class (15.L.2.e).")
            row.update(carrier=uid, lp_thirds=lp, gsp=str(to_fraction(gsp)), capacity_class=kind,
                       from_terminal=bool(lp and emplaced_terminal(view, nation, site)))
        else:
            cargo = self.stock().qm_cargo.get(uid)
            if not cargo:
                raise ValueError("This Quartermaster has no consignment aboard.")
            row.update({key: cargo[key] for key in ("carrier", "lp_thirds", "gsp", "capacity_class", "from_terminal")})
            row["loaded_at"] = cargo["site"]
            row["delay_lp"] = bool(cargo["from_terminal"] and tuple(cargo["site"]) != site
                                   and emplaced_terminal(view, nation, site))
        return self.record(row, f"{'Loaded' if operation == 'qm_load' else 'Unloaded'} {unit['name']} supply freight")
