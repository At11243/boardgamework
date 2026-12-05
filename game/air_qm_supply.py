"""Air Quartermaster supply access and priority under R16a 15.L.4.a.iii."""

from collections import defaultdict, deque

from game.action_history import append_event
from game.air_transfer import AirMission
from game.national_supply import reviewed_supply_rail_use
from game.supply_profiles import INITIAL, active_profile, decision_row, entries, logistics_nations, profile_at, require_profile_funding
from game.water_transport import WaterRoutes, shortest_route
from rules.distribution import ProfiledQuartermasterLift, quartermaster_allocations
from rules.foundations import to_fraction
from rules.sea_ice import FULL_ICE
from rules.supply_profiles import SUPPLY_AQM, SUPPLY_PROFILE, SupplyProfileLedger
from rules.turn_sequence import phasing_side


SUPPLY_PORTS = {"General Port", "Large Port", "Great Port"}
SUPPLY_ROADS = {"Tarmac Road", "Metalled Road", "Gravel Road"}


class AirQuartermasterSupply:
    def __init__(self, graph):
        self.graph = graph
        self.view = graph.view
        self.air = AirMission(self.view)
        self.routes = WaterRoutes(self.view)

    def nearby_connection(self, site):
        from game.sea_ice import sea_ice_conditions

        view, rail = self.view, self.routes.rail
        nearby = tuple(s for s in (site, *rail.neighbors(site)) if self.air.friendly_owned(s, self.graph.side))
        for port in nearby:
            if ((view.map_definitions.get(port, {}).get("port") or {}).get("type") in SUPPLY_PORTS
                    and self.routes.port(port) and sea_ice_conditions(view).get(port) not in (*FULL_ICE, "coastal")):
                return "port", port
        for start in nearby:
            for end, kind in rail.links.get(start, ()):
                if not self.air.friendly_owned(end, self.graph.side):
                    continue
                if (use := reviewed_supply_rail_use(rail, start, end, kind, support_side=self.graph.side)) is not None:
                    if use.stage == 0 and not use.supply:
                        return "rail", start
        return None

    def feeder_leg(self, site, feeders, profile, *, arrival=False, water_link=(), ruling=""):
        graph, view = self.graph, self.view
        qm = graph.element(feeders[-1])
        if (not qm or qm[0] not in ("qm", "rqm") or not graph.operational(qm)
                or not self.air.friendly_owned(site, graph.side)):
            raise ValueError("Every feeder must be an operating Quartermaster on a friendly supply route.")
        origin = qm[1]
        if water_link and qm[0] != "rqm":
            raise ValueError("Choose the River Quartermaster operating the non-river stretch.")
        if site == origin and not water_link and (not arrival or self.nearby_connection(site)):
            return "local", (site,)
        if qm[0] == "rqm":
            if not self.routes.port(site):
                raise ValueError("A River Quartermaster must serve a verified friendly port.")
            edges, split = graph.river_supply_link(origin, site, qm, profile, ruling, water_link=water_link,
                                                   with_split=True, navigation_review=False)
            if water_link:
                first = self.river_hex_path(origin, water_link[0], edges[:split])
                second = self.river_hex_path(water_link[-1], site, edges[split:])
                return "river", (*first, *water_link[1:], *second[1:])
            return "river", self.river_hex_path(origin, site, edges)
        allowance = min(graph.printed_movement(graph.element(uid)[3]) for uid in feeders)
        trace = view.trace_counter_supply(None, origin, site_nation=graph.nation, route_kind="qmsr", profile_leg=True,
                                          target_override=site, allowance=allowance,
                                          arrival_links=SUPPLY_ROADS if arrival else ())
        if not trace.found or len(trace.path) < 2:
            raise ValueError("The Air Quartermaster needs a verified metalled or gravel road in the feeder's QMSR."
                             if arrival else "No reviewed QMSR joins the motorised feeder to the next relay.")
        return "road", trace.path

    @staticmethod
    def river_hex_path(origin, destination, edges):
        links = defaultdict(set)
        for left, right in edges:
            links[left].add(right)
            links[right].add(left)
        return shortest_route((origin,), lambda key: key == destination, lambda key: sorted(links[key]))

    def feeder_chain(self, site, feeders, profile, *, crossing=None, ruling="", rail_approach=None, rail_transfers=None):
        graph = self.graph
        origin = tuple(profile["site"])
        elements = [graph.element(uid) for uid in feeders]
        start = tuple(rail_approach["path"][-1]) if rail_approach else origin
        if (not elements or any(not qm or qm[0] not in ("qm", "rqm") or not graph.operational(qm) for qm in elements)
                or len(set(feeders)) != len(feeders) or elements[0][1] != start
                or not graph.terminal(origin, allow_moving=True)):
            raise ValueError("Start with an operating feeder at the friendly supply terminal and use distinct relays.")
        groups = self.feeder_groups(feeders, elements)
        if any(left[:2] == right[:2] and left[0] == "rqm" for left, right in zip(elements, elements[1:])):
            raise ValueError("Select one River Quartermaster for each co-located river link.")
        crossing = crossing or {}
        if len(crossing) > 1 or crossing.keys() - set(feeders):
            raise ValueError("Select a River Quartermaster in the chain for the reviewed non-river stretch.")
        rail_transfers = rail_transfers or {}
        stops = [graph.element(group[0])[1] for group in groups[1:]] + [site]
        legs = []
        for index, (group, destination) in enumerate(zip(groups, stops, strict=True)):
            if transfer := rail_transfers.get(group[-1]):
                if group[-1] in crossing:
                    raise ValueError("Choose a river crossing or a railway for this Quartermaster's onward link.")
                legs.append((group, "rail", tuple(map(tuple, transfer["path"]))))
            else:
                legs.append((group, *self.feeder_leg(destination, group, profile, arrival=index == len(groups) - 1,
                                                     water_link=crossing.get(group[-1], ()), ruling=ruling)))
        return legs

    def feeder_groups(self, feeders, elements=None):
        if elements is None:
            elements = [self.graph.element(uid) for uid in feeders]
        groups = []
        for uid, element in zip(feeders, elements, strict=True):
            if groups and element[0] == "qm" and self.graph.element(groups[-1][-1])[:2] == element[:2]:
                groups[-1].append(uid)
            else:
                groups.append([uid])
        return groups

    def feeder_route(self, site, feeder, profile):
        return self.feeder_chain(site, (feeder,), profile)[0][1:]

    def reservation(self, marker):
        ledger = SupplyProfileLedger(entries(self.view))
        return ledger.lift.reservation(self.view.movement_window()[:2], marker)

    def regional_rail(self, profile, purpose="general"):
        from game.regional_service_supply import RegionalServiceRail

        if not profile or profile["payload"]["system"] != "exception":
            return None
        source = tuple(profile["payload"]["site"])
        try:
            active_profile(self.view, profile["payload"]["nation"], source)
        except ValueError:
            return None
        return RegionalServiceRail(self.view, profile, purpose)

    def rail_approach(self, profile, first, gauge, *, purpose="general"):
        source = tuple(profile["payload"]["site"])
        qm = self.graph.element(first)
        rail = self.regional_rail(profile, purpose)
        leg = rail.leg(source, qm[1], gauge=gauge) if rail and qm and qm[0] in ("qm", "rqm") else None
        if not leg:
            raise ValueError("Trace the committed regional railway directly to the first Quartermaster.")
        return {key: leg[key] for key in ("path", "gauge", "network")}

    def rail_route(self, profile, marker, site, feeders, gauge, receivers, purpose="general"):
        if not gauge and not receivers:
            return None, {}
        rail = self.regional_rail(profile, purpose)
        if not gauge or not rail:
            raise ValueError("Use a committed regional railway for each selected rail transfer.")
        if any(not (qm := self.graph.element(uid)) or qm[0] not in ("qm", "rqm") or not self.graph.operational(qm)
               for uid in feeders):
            raise ValueError("Use operating Quartermasters on the reviewed regional route.")
        receivers = {feeders[0]} if receivers is None else set(receivers)
        groups = self.feeder_groups(feeders)
        if receivers - {group[0] for group in groups} - {marker}:
            raise ValueError("A railway must reach the first counter in its receiving Quartermaster group.")
        approach = self.rail_approach(profile, feeders[0], gauge, purpose=purpose) if feeders[0] in receivers else None
        transfers = {}
        stops = [(group[0], self.graph.element(group[0])[1]) for group in groups[1:]] + [(marker, site)]
        for group, (receiver, stop) in zip(groups, stops, strict=True):
            if receiver not in receivers:
                continue
            feeder = group[-1]
            element = self.graph.element(feeder)
            self.graph.mixed_rail_endpoint(element[0], element[1])
            if receiver == marker and not self.nearby_connection(site):
                raise ValueError("A railway handoff needs a qualifying Air Quartermaster basing connection.")
            if not (leg := rail.leg(element[1], stop, gauge=gauge)):
                raise ValueError("Trace a committed regional railway directly between the marked receivers.")
            transfers[feeder] = {"receiver": receiver, **{key: leg[key] for key in ("path", "gauge", "network")}}
        networks = {leg["network"] for leg in transfers.values()}
        if approach:
            networks.add(approach["network"])
        if len(networks) != 1:
            raise ValueError("Use one committed regional network for the Air Quartermaster's railway links.")
        return approach, transfers

    def live_priority(self, marker, site, feeder, source, *, upstream=(), crossing=None, rail_gauge=None, rail_to=None,
                      purpose="general"):
        row = self.reservation(marker)
        if (not row or row["feeder"] != feeder or tuple(row["base"]) != site or tuple(row["site"]) != source
                or row["nation"] != self.graph.nation):
            raise ValueError("Reserve upstream lift for the Air Quartermaster in Supply System Profiles first.")
        checked = ProfiledQuartermasterLift.feeder_links(row)
        recorded = tuple(member["feeder"] for leg in checked
                         for member in ProfiledQuartermasterLift.feeder_members(leg, row["sp"]))
        if recorded != (*upstream, feeder):
            raise ValueError("Reserve upstream lift for the Air Quartermaster in Supply System Profiles first.")
        reviewed = {leg["feeder"]: tuple(map(tuple, leg["water_link"])) for leg in checked if "water_link" in leg}
        if crossing is not None and crossing != reviewed:
            raise ValueError("Use the non-river stretch recorded with the priority reservation.")
        booked_rail = row.get("rail_approach")
        transfers = {leg["feeder"]: leg["rail_transfer"] for leg in checked if "rail_transfer" in leg}
        expected_receivers = {transfer["receiver"] for transfer in transfers.values()}
        if booked_rail:
            expected_receivers.add(recorded[0])
        requested = {recorded[0]} if rail_to is None and rail_gauge else set(rail_to or ())
        rail = booked_rail or next(iter(transfers.values()), None)
        if requested != expected_receivers or rail_gauge != (rail["gauge"] if rail else None):
            raise ValueError("Use the regional railway approach recorded with the priority reservation.")
        nation, origin = row["nation"], tuple(row["site"])
        profile = active_profile(self.view, nation, origin)
        if profile["action_id"] != row["profile_id"]:
            raise ValueError("This Air Quartermaster reservation needs its original funded profile.")
        require_profile_funding(self.view, nation, origin, "general")
        current_rail, current_transfers = self.rail_route(profile, marker, site, recorded, rail_gauge, requested, purpose)
        if current_rail != booked_rail or current_transfers != transfers:
            raise ValueError("The recorded regional railway approach is no longer usable.")
        live = self.feeder_chain(site, (*upstream, feeder), profile["payload"], crossing=reviewed, ruling=row["ruling"],
                                 rail_approach=booked_rail, rail_transfers=transfers)
        if len(live) != len(checked) or any(
                set(group) != {member["feeder"] for member in ProfiledQuartermasterLift.feeder_members(leg, row["sp"])}
                or kind != leg["connection"] or list(map(list, path)) != leg["path"]
                for (group, kind, path), leg in zip(live, checked, strict=True)):
            raise ValueError("The recorded upstream Air Quartermaster route is no longer usable.")
        return row

    def potential_chains(self, site, source, *, crossing=None, ruling="", rail_gauge=None, rail_to=None, marker=None):
        for chain, _ in self.candidate_chains(site, source, crossing=crossing, ruling=ruling, rail_gauge=rail_gauge,
                                              rail_to=rail_to, marker=marker):
            yield chain

    def candidate_chains(self, site, source, *, crossing=None, ruling="", rail_gauge=None, rail_to=None, marker=None,
                         discover_rail=False):
        entry = profile_at(self.view, self.graph.nation, source)
        if not entry or entry["payload"]["system"] not in ("qm", "exception") or not self.graph.terminal(source, allow_moving=True):
            return
        profile = entry["payload"]
        crossing = crossing or {}
        active, motors = {}, defaultdict(list)
        for uid in self.view.units:
            if (qm := self.graph.element(uid)) and qm[0] in ("qm", "rqm") and self.graph.operational(qm):
                active[(uid,)] = qm[1]
                if qm[0] == "qm":
                    try:
                        reach = self.graph.printed_movement(qm[3])
                    except ValueError:
                        continue
                    motors[qm[1]].append((uid, reach))
        for position, motors_at_site in motors.items():
            for threshold in sorted({reach for _, reach in motors_at_site}):
                group = tuple(uid for uid, reach in motors_at_site if reach >= threshold)
                if len(group) > 1:
                    active[group] = position
        rail = self.regional_rail(entry) if rail_gauge else None
        start_networks = {source: None}
        if rail:
            for position in set(active.values()) - {source, site}:
                if leg := rail.leg(source, position, gauge=rail_gauge):
                    start_networks[position] = leg["network"]
        pending = deque(((group,), frozenset((group[0],)) if position != source else frozenset(), start_networks[position])
                        for group, position in active.items() if position in start_networks
                        and (discover_rail or not rail_gauge
                             or (position != source) == (rail_to is None or group[0] in rail_to)))
        relevant = set(rail_to or ()) | set(crossing)
        visited = {(chain[0], chain[0], frozenset(relevant.intersection(chain[0])), network)
                   for chain, _, network in pending}
        rail_links = {}
        while pending:
            chain, rails, network = pending.popleft()
            first, feeder = chain[0], chain[-1]
            flat = tuple(uid for group in chain for uid in group)
            if relevant <= set((*flat, marker)) and (not discover_rail or rails):
                receivers = rails if discover_rail else rail_to
                try:
                    if rail_gauge:
                        approach, transfers = self.rail_route(entry, marker, site, flat, rail_gauge, receivers)
                        self.feeder_chain(site, flat, profile, crossing=crossing, ruling=ruling,
                                          rail_approach=approach, rail_transfers=transfers)
                    else:
                        self.feeder_leg(site, feeder, profile, arrival=True, water_link=crossing.get(feeder[-1], ()),
                                        ruling=ruling)
                except ValueError:
                    pass
                else:
                    yield flat, receivers
            for group in sorted(active):
                if active[group] == site or any(active[group] == active[step] for step in chain):
                    continue
                forced = rail_to is not None and group[0] in rail_to
                modes = (False, True) if discover_rail else (forced,)
                for by_rail in modes:
                    next_rails = rails | {group[0]} if by_rail else rails
                    next_network = network
                    if by_rail:
                        if not rail or feeder[-1] in crossing:
                            continue
                        endpoints = active[feeder], active[group]
                        if endpoints not in rail_links:
                            rail_links[endpoints] = rail.leg(*endpoints, gauge=rail_gauge)
                        leg = rail_links[endpoints]
                        if not leg or network and network != leg["network"]:
                            continue
                        next_network = leg["network"]
                    state = first, group, frozenset(relevant.intersection((*flat, *group))), next_network
                    if state in visited:
                        continue
                    try:
                        if by_rail:
                            element = self.graph.element(feeder[-1])
                            self.graph.mixed_rail_endpoint(element[0], element[1])
                        else:
                            self.feeder_leg(active[group], feeder, profile, water_link=crossing.get(feeder[-1], ()), ruling=ruling)
                    except ValueError:
                        continue
                    visited.add(state)
                    pending.append(((*chain, group), next_rails, next_network))

    def site_can_form(self, site, *, crossing=None, ruling=""):
        return ((not crossing and self.nearby_connection(site) is not None)
                or self.formation_feeders(site, crossing=crossing, ruling=ruling) is not None)

    def formation_feeders(self, site, *, crossing=None, ruling=""):
        from game.supply_graph import SupplyGraph

        sources = {(entry["payload"]["nation"], tuple(entry["payload"]["site"])) for entry in entries(self.view)
                   if entry["kind"] == SUPPLY_PROFILE and entry["payload"]["side"] == self.graph.side
                   and self.graph.nation in logistics_nations(self.view, entry["payload"]["nation"], self.graph.side)}
        for nation, source in sorted(sources):
            supply = AirQuartermasterSupply(SupplyGraph(self.view, None, site_nation=nation))
            chain = next(supply.potential_chains(site, source, crossing=crossing, ruling=ruling), None)
            if chain:
                return nation, source, chain, None, {}
            rail = supply.regional_rail(profile_at(self.view, nation, source))
            if rail:
                for gauge in rail.gauges:
                    candidate = next(supply.candidate_chains(site, source, crossing=crossing, ruling=ruling,
                                                               rail_gauge=gauge, discover_rail=True), None)
                    if candidate:
                        chain, receivers = candidate
                        approach, transfers = supply.rail_route(rail.profile, None, site, chain, gauge, receivers)
                        return nation, source, chain, approach, transfers
        return None

    def record(self, marker, source, feeder, ruling, *, upstream=(), crossing=None, rail_gauge=None, rail_to=None):
        graph, view = self.graph, self.view
        qm = graph.element(marker)
        profile = active_profile(view, graph.nation, source)
        row = decision_row(view, profile, ruling)
        if (view.history_blocked() or row["window"][2] not in INITIAL
                or phasing_side(view.turn_state) != graph.side or not qm or qm[0] != "aqm"
                or "assigned_lift" not in qm[2] or not graph.operational(qm)):
            raise ValueError("Choose an active assigned Air Quartermaster in its owning Initial Phase.")
        site = qm[1]
        if issue := graph.air_qm_base_issue(site):
            raise ValueError(issue)
        require_profile_funding(view, graph.nation, source, "general")
        chain = (*upstream, feeder)
        crossing = crossing or {}
        rail, transfers = self.rail_route(profile, marker, site, chain, rail_gauge, rail_to)
        legs = self.feeder_chain(site, chain, profile["payload"], crossing=crossing, ruling=ruling, rail_approach=rail,
                                 rail_transfers=transfers)
        if rail:
            row["rail_approach"] = rail
        limits = {uid: graph.qm_limit(graph.element(uid), ruling) for uid in chain}
        amount = min([graph.qm_limit(qm, ruling), *(sum(limits[uid] for uid in group)
                     for group, _, _ in legs if all(limits[uid] is not None for uid in group))])
        if amount <= 0 or any(limit == 0 for limit in limits.values()):
            raise ValueError("The Air Quartermaster and feeder must have positive operating capacity.")
        ledger = SupplyProfileLedger(entries(view)).lift
        stamp = row["window"][:2]
        printed = {uid: str(limit) if limit is not None else None for uid, limit in limits.items()}
        route = []
        for group, connection, path in legs:
            last = group[-1]
            link = {"feeder": last, "feeder_site": list(path[0]), "connection": connection,
                    "path": list(map(list, path)), "feeder_limit": printed[last]}
            if last in crossing:
                link["water_link"] = list(map(list, crossing[last]))
            if last in transfers:
                link["rail_transfer"] = transfers[last]
            if len(group) > 1:
                available = {uid: ledger.reservation_capacity(stamp, uid, limits[uid]) for uid in group}
                try:
                    shares = quartermaster_allocations(available, (group,), {}, to_fraction(amount))
                except ValueError as error:
                    raise ValueError("Reserve Air Quartermaster lift before other allocations use the upstream capacity.") from error
                link["members"] = [{"feeder": uid, "feeder_limit": printed[uid], "sp": str(shares[uid])} for uid in group]
            route.append(link)
        row.update(marker=marker, base=list(site), sp=str(amount), **route[-1])
        if len(route) > 1:
            row["upstream"] = route[:-1]
        append_event(view.action_history, SUPPLY_AQM, row,
                     f"{view.units[marker]['name']} · Reserved {amount} SP from {view.units[feeder]['name']}")
        view.history_changed.emit()
        return row
