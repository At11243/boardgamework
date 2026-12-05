"""Review verified waterways and resolve ferry trips in campaign history."""

from collections import defaultdict, deque
from copy import deepcopy
from fractions import Fraction

from counters.counter_faces import face_pixmap
from counters.counter_state import stack_ids
from game.action_history import append_event
from game.rail_work import RailNetwork, RailWork, rail_influence_issue
from maps.mapping_fields import terrain_component_verified
from rules.foundations import to_fraction
from rules.interdiction import active_zones, ferry_interdiction_cost
from rules.movement import MOVEMENT_MODE_MULTIPLIERS, classify_ground_unit_movement
from rules.opening_setup import opening_movement_restriction
from rules.positional_aa import is_positional_aa, positional_aa_points
from rules.soviet_rail import factory_engineer_assignment_issue
from rules.rail import GAUGES
from rules.rail_capacity import CapacityLedger, capacity_load, extend_journey
from rules.sides import nationality_key
from rules.supply import ground_supply_effects
from rules.turn_sequence import phasing_side, unit_stacking_points
from rules.water_transport import (OPEN_WATER, PORTS, RAIL_FERRIES, WATERWAYS, WATER_CARGO, WATER_DAMAGE,
                                   WATER_KINDS, WATER_MOVE, WATER_SERVICE, WaterLedger, ferry_hex_path, ferry_load, river_mp)


FERRY_LINES = ("Ferry", "High Capacity Ferry")
NAVAL_WINDOWS = ("movement_naval_segments", "pursuit_movement")


def shortest_route(seeds, goal, neighbors):
    previous = dict.fromkeys(seeds)
    queue = deque(seeds)
    while queue:
        key = queue.popleft()
        if goal(key):
            path = [key]
            while previous[path[-1]] is not None:
                path.append(previous[path[-1]])
            return tuple(reversed(path))
        for neighbor in neighbors(key):
            if neighbor not in previous:
                previous[neighbor] = key
                queue.append(neighbor)
    return ()


class WaterRoutes:
    def __init__(self, view):
        self.view = view
        self.rail = RailNetwork(view)
        self.ledger = WaterLedger(self.rail.entries)
        self.ferry = defaultdict(set)
        for row in view.transport_segments.values():
            if row["type"] in FERRY_LINES:
                a, b = row["source_key"], row["target_key"]
                self.ferry[a].add(b)
                self.ferry[b].add(a)

    def port(self, site):
        props = self.view.map_definitions.get(site, {})
        from game.port_capture import port_access_issue

        owner = self.view.hexes.get(site, {}).get("owner_side")
        return (terrain_component_verified(props) and props.get("surface") in ("Land", "Mixed land/water")
                and "Verified" in (props.get("review_status"), props.get("details_review_status"))
                and (props.get("port") or {}).get("type") in PORTS and not port_access_issue(self.view, site, owner))

    def river_edge(self, a, b):
        sides = []
        for start, end in ((a, b), (b, a)):
            side = self.rail.neighbors(start).get(end)
            props = self.view.map_definitions.get(start, {})
            if "Verified" in (props.get("review_status"), props.get("details_review_status")):
                sides.append(props.get("hexsides", {}).get(str(side), {}))
        water = {row.get("waterway") for row in sides} - {None, "Unknown"}
        if len(water) != 1 or not water.intersection(WATERWAYS):
            return None, "Unverified"
        values = {row.get("navigation") for row in sides}
        navigation = ("Not navigable" if "Not navigable" in values else
                      "Navigable" if "Navigable" in values else "Unknown")
        return water.pop(), navigation

    def river_sides(self, site, review):
        for end in self.rail.neighbors(site):
            river, navigation = self.river_edge(site, end)
            if river and (navigation == "Navigable" or review and navigation == "Unknown"):
                yield tuple(sorted((site, end)))

    def linked_sides(self, edge, review):
        a, b = edge
        for bank, across in ((a, b), (b, a)):
            direction = self.rail.neighbors(bank)[across]
            for neighbor in self.river_sides(bank, review):
                end = neighbor[0] if neighbor[1] == bank else neighbor[1]
                other_direction = self.rail.neighbors(bank)[end]
                if (other_direction - direction) % 6 in (1, 5):
                    yield neighbor

    def river_path(self, origin, end, *, navigation_review=False):
        for permitted in (False, True) if navigation_review else (False,):
            seeds = tuple(sorted(self.river_sides(origin, permitted)))
            path = shortest_route(seeds, lambda edge: end in edge, lambda edge: self.linked_sides(edge, permitted))
            if path:
                return path
        raise ValueError("No reviewed navigable stretch connects these sites. Review missing navigation evidence and breaks.")

    def route(self, origin, end, kind, *, navigation_review=False):
        if origin == end or not all(self.port(site) for site in (origin, end)):
            raise ValueError("Choose two different ports with verified terrain and printed port types.")
        if kind in OPEN_WATER:
            def neighbors(site):
                interior = self.view.map_definitions.get(site, {}).get("surface")
                if site == origin or interior in ("Water", "Mixed land/water") or self.port(site):
                    return (other for other in sorted(self.ferry[site]) if self.rail.reviewed(site, other))
                return ()
            path = shortest_route((origin,), lambda site: site == end, neighbors)
            if not path:
                raise ValueError("The ports need a connected route of reviewed printed ferry links.")
            return path
        if kind == "river_rail":
            if not self.river_edge(origin, end)[0]:
                raise ValueError("River rail ferry ports must face each other across a verified river.")
            return origin, end
        if kind == "river_general":
            return self.river_path(origin, end, navigation_review=navigation_review)
        raise ValueError("Choose an applicable ferry service type.")

    def shore_lines(self, site, other, gauge, *, supply=True):
        for end, kind in self.rail.links.get(site, ()):
            if end == other or not self.rail.reviewed(site, end):
                continue
            use = self.rail.use(site, end, kind)
            if not (use.supply if supply else use.movement) and use.gauge == gauge:
                yield use

    def issue(self, service, side, *, supply=False, los=False):
        view = self.view
        ends = tuple(tuple(site) for site in service["ends"])
        if service["side"] != side or any(view.hexes.get(site, {}).get("owner_side") != side for site in ends):
            return "Both ports need confirmed friendly ownership and a service review for this side."
        if not all(self.port(site) for site in ends):
            return "Both ports need reviewed map evidence."
        kind = service["kind"]
        path = service["path"]
        if kind == "river_general":
            edges = [tuple(tuple(site) for site in pair) for pair in path]
            for a, b in edges:
                channel, navigation = self.river_edge(a, b)
                if not channel or navigation == "Not navigable" or (
                    navigation == "Unknown" and not service["navigation_review"]
                ):
                    return "The river route has an unverified or non-navigable hexside."
            sites = {site for edge in edges for site in edge}
        else:
            sites = {tuple(site) for site in path}
            if kind in OPEN_WATER:
                for a, b in zip(path, path[1:]):
                    a, b = tuple(a), tuple(b)
                    if b not in self.ferry[a] or not self.rail.reviewed(a, b):
                        return "The route needs verified printed ferry links."
                if any(self.port(site) and view.hexes.get(site, {}).get("owner_side") != side for site in sites):
                    return "An intermediate ferry port needs confirmed friendly ownership."
            elif not self.river_edge(*ends)[0]:
                return "The opposite ports need a verified river crossing."
        definitions = view.load_unit_definitions_lookup()
        enemies = view.enemy_ground_hexes(side, definitions)
        if any(site in enemies for site in (sites if kind == "river_general" else ends)):
            return "Enemy occupation blocks the ferry."
        if kind not in OPEN_WATER:
            occupants = defaultdict(list)
            for counter in view.units.values():
                occupants[counter["hex_key"]].append(counter)
            for site in sites:
                conditions = view.evaluate_hex_weather(site).get("value") or {}
                frozen = conditions.get("frozen_tier")
                if frozen is None:
                    return "River ice conditions need reviewed weather."
                if frozen >= 2:
                    return "Frozen rivers close ferry service."
                if kind == "river_general":
                    level = view.projected_hex_zoi(site, "allied" if side == "axis" else "axis",
                                                   None, (definitions, occupants), {})
                    if level != "None":
                        return "A river general ferry needs a stretch clear of enemy ZOI with resolved influence."
        if kind in RAIL_FERRIES:
            if any(not tuple(self.shore_lines(a, b, service["gauge"], supply=supply)) for a, b in (ends, ends[::-1])):
                return "Both rail ferry ports need a usable railway on the reviewed gauge."
            if kind == "river_rail":
                rail = RailWork(view)
                ledger = CapacityLedger(self.rail.entries)
                networks = [rail.network_at(ledger, port, service["gauge"], side) for port in ends]
                if None in networks or networks[0] != networks[1]:
                    return "Review the same rail network on both sides before using this river rail ferry."
        if los or kind in OPEN_WATER:
            from game.sea_ice import sea_ice_conditions
            from rules.sea_ice import FULL_ICE

            ice = sea_ice_conditions(view)
            if any(ice.get(site) in (*FULL_ICE, "coastal") for site in sites):
                return "Sea ice closes this ferry route."
        if los:
            return "Three hits close the ferry LOS." if self.ledger.hits(service) >= 3 else ""
        if supply:
            hits = self.ledger.hits(service)
            if kind in RAIL_FERRIES and hits == 3:
                return "The rail ferry is sunk and cannot carry a LOC."
            if kind == "open_general" and hits:
                return ("Three hits close the ferry LOS." if hits >= 3 else
                        f"Ferry damage limits Continental supply to E{hits}. Review the status manually.")
            return ""
        return self.ledger.transport_block(service)


class WaterTransport:
    def __init__(self, view):
        self.view = view

    def register(self, kind, destination, *, theatre, group, gauge, navigation_review=False,
                 heavy_allowed=False, derrick=False, continental=False, ruling):
        view, side = self.view, phasing_side(self.view.turn_state)
        origin = view.selected_hex_key
        self.require_campaign()
        routes = WaterRoutes(view)
        if any(view.hexes.get(site, {}).get("owner_side") != side for site in (origin, destination)):
            raise ValueError("Review a service between ports with confirmed friendly ownership.")
        path = routes.route(origin, destination, kind, navigation_review=navigation_review)
        if kind in RAIL_FERRIES and gauge not in GAUGES:
            raise ValueError("Confirm the gauge of the rail ferry.")
        if kind not in RAIL_FERRIES:
            gauge = None
        ends = tuple(sorted((origin, destination)))
        if origin != ends[0]:
            path = path[::-1]
        # A service is a pair of ports for each carriage type. Route spurs
        # and navigable reaches share a separately reviewed group identity.
        service = f"{kind}:{ends[0]}:{ends[1]}"
        self.record(WATER_SERVICE, {
            "service": service, "kind": kind, "ends": ends, "path": path, "gauge": gauge,
            "theatre": nationality_key(theatre), "group": nationality_key(group),
            "heavy_allowed": heavy_allowed, "derrick": derrick, "continental": continental,
            "navigation_review": navigation_review,
        }, f"Reviewed {WATER_KINDS[kind].lower()} to {view.mapped_hex_reference(destination)}", ruling)

    def require_campaign(self):
        view = self.view
        if not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]:
            raise ValueError("Open a campaign and finish the active map action before recording ferry operations.")

    def damage(self, service, action, *, nms=1, hits=1, ruling):
        self.require_campaign()
        window = self.view.movement_window()
        if action == "hit" and window[2] not in NAVAL_WINDOWS:
            raise ValueError("Record resolved ferry hits in a naval movement segment.")
        if action != "hit" and window[2] not in ("initial_supply_and_events", "initial_administration"):
            raise ValueError("Review repair and replacement in the owning Initial Phase.")
        self.record(WATER_DAMAGE, {"service": service, "action": action, "nms": nms, "hits": hits},
                    "Ferry " + action.replace("_", " "), ruling)

    def plan(self, service_id, *, stock=None, heavy=None, confirm_start=False):
        self.require_campaign()
        view = self.view
        routes = WaterRoutes(view)
        service = routes.ledger.services.get(service_id)
        origin = view.selected_hex_key
        if not service or origin not in tuple(tuple(site) for site in service["ends"]):
            raise ValueError("Select a reviewed service from this port.")
        target = next(tuple(site) for site in service["ends"] if tuple(site) != origin)
        side, window = phasing_side(view.turn_state), view.movement_window()
        kind = service["kind"]
        permitted = NAVAL_WINDOWS if kind in OPEN_WATER else ("movement_ground_and_air",)
        if window[2] not in permitted:
            raise ValueError("Use open-water ferries in the owning naval segment and river ferries in owning Ground Movement.")
        if kind in OPEN_WATER:
            from game.movement_sequence import require_naval_side

            require_naval_side(view, side)
        if reason := routes.issue(service, side):
            raise ValueError(reason)
        row = {"service": service_id, "kind": kind, "origin": origin, "destination": target,
               "side": side, "window": window}
        if kind in RAIL_FERRIES:
            owners, verified_start = routes.rail.start_owners()
            if not verified_start and not confirm_start:
                raise ValueError("Turn-start ownership of the rail ferry ports needs evidence.")
            if verified_start and any(owners.get(site, view.hexes[site].get("owner_side")) != side
                                      for site in (origin, target)):
                raise ValueError("A rail ferry port was not friendly-owned at the start of the Player Turn.")
            definitions = view.load_unit_definitions_lookup()
            occupants = defaultdict(list)
            for resident in view.units.values():
                occupants[resident["hex_key"]].append(resident)
            moving_id = view.selected_unit_id if stock is None else None
            for site in (origin, target):
                if reason := rail_influence_issue(view, site, side, definitions, occupants, moving_id=moving_id):
                    raise ValueError(reason)
            row["start_ruling"] = confirm_start
        unit = before = after = None
        if stock is not None:
            from game.resource_logistics import port_delivery
            from game.supply_profiles import emplaced_terminal

            nation = stock["nation"]
            if nation not in {nationality_key(n["name"]) for n in view.campaign_identity().nations_on(side)}:
                raise ValueError("Choose a stockpile of the phasing side.")
            row.update(stock)
            row.pop("convert_lp", None)
            row.update(port_delivery(view, nation, target, stock["lp_thirds"],
                                     from_terminal=emplaced_terminal(view, nation, origin), convert=stock.get("convert_lp", False)))
            load = ferry_load(stock)
            heavy = bool(stock["lp_thirds"])
            lp, gsp = view.supply_stock(nation, origin)
            if kind in OPEN_WATER:
                for entry in routes.rail.entries:
                    receipt = entry["payload"] if entry["kind"] == WATER_CARGO else None
                    if (receipt and receipt["window"] == window and receipt["nation"] == nation
                            and tuple(receipt["destination"]) == origin):
                        lp -= 0 if receipt.get("delay_lp") or receipt.get("convert_lp") else receipt["lp_thirds"]
                        gsp -= to_fraction(receipt["gsp"]) + (7 * receipt["lp_thirds"] if receipt.get("convert_lp") else 0)
            if lp < stock["lp_thirds"] or gsp < to_fraction(stock["gsp"]):
                raise ValueError("The departure port lacks stock eligible to load in this movement segment.")
            if kind in RAIL_FERRIES:
                if stock.get("stock_entrained") is not True:
                    raise ValueError("Confirm that the supplies were already loaded on a freight train at departure.")
                self.freight_booking(row, routes, service, load)
        else:
            unit = view.units.get(view.selected_unit_id)
            if not unit or unit["hex_key"] != origin:
                raise ValueError("Select a ground counter at the departure port.")
            from game.resource_logistics import qm_freight_issue

            if reason := qm_freight_issue(view, unit, "Ferry"):
                raise ValueError(reason)
            if reason := factory_engineer_assignment_issue(view, unit["unit_id"]):
                raise ValueError(reason)
            if kind in OPEN_WATER and any(
                entry["kind"] == WATER_MOVE and entry["payload"]["window"] == window
                and entry["payload"]["counter_change"]["unit_id"] == unit["unit_id"] for entry in routes.rail.entries
            ):
                raise ValueError("A unit must already be at its departure port at the start of the naval segment.")
            definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
            if (definition.get("counter_category") != "Ground unit" or definition.get("review_status") != "Verified"
                    or view.campaign_unit_side(definition) != side):
                raise ValueError("Select a verified ground counter of the phasing side.")
            if reason := opening_movement_restriction(unit, view.turn_state, by_rail=kind in RAIL_FERRIES):
                raise ValueError(reason)
            if view.overrun_movement_ended(unit):
                raise ValueError("The unit's movement has ended after an overrun.")
            entrained = bool(unit.get("entrained"))
            if entrained != (kind in RAIL_FERRIES):
                raise ValueError("Rail ferries require an entrained unit. General ferries require ground units off the train.")
            face = view.effective_unit_face(unit)
            movement = classify_ground_unit_movement(definition, active_face=face)
            rated_battery = is_positional_aa(definition, face)
            stacking = unit_stacking_points(definition, active_face=face, for_transport=rated_battery, unit=unit)
            printed = definition.get("ground", {}).get(face, {}).get("movement")
            legacy_battery = definition.get("unit_type") == "Light Antiaircraft" and str(printed).upper() in ("0", "N/A")
            positional_aa = kind not in RAIL_FERRIES and (rated_battery or legacy_battery)
            if not positional_aa and (movement["status"] != "allowed" or stacking["status"] != "allowed"):
                raise ValueError("Review printed MA and SP load for this ferry.")
            info, value = movement.get("value") or {}, stacking.get("value")
            if positional_aa:
                rating = positional_aa_points(definition, face, unit) if rated_battery else 1
                if not rating or window[2] == "pursuit_movement":
                    raise ValueError("Review the positional AA rating and move it during the Movement Phase.")
                points = Fraction(rating, 4)
                if rated_battery:
                    row["positional_aa_rating"] = rating
            else:
                points = to_fraction(value["sp"] if isinstance(value, dict) else value)
            if points <= 0:
                raise ValueError("Review the transport SP size for this counter before ferrying it.")
            load = (capacity_load(points, cavalry=info.get("is_cavalry"), semi_motorised=info.get("is_semi_motorised"),
                                  motorised=info.get("is_motorised")) if kind in OPEN_WATER else points)
            if info.get("is_motorised") or info.get("is_semi_motorised"):
                heavy = True
            pursuit = window[2] == "pursuit_movement"
            if pursuit:
                from game.pursuit import present_at_segment_start

                if not present_at_segment_start(view, side, unit["unit_id"], origin):
                    raise ValueError("A ferry passenger must already be in port at the start of the segment.")
            ground_window = window if pursuit else [*window[:2], "movement_ground_and_air"]
            prior = view.committed_movement(unit, window=ground_window) or {}
            spent = view.movement_points_spent(unit, window=ground_window)
            if pursuit:
                if info.get("is_rail_only"):
                    raise ValueError("Rail-only units cannot move during Pursuit (R16a 7.G.7.c).")
                mode = prior.get("mode", "Pursuit")
                finding = view.pursuit_allowance_for_unit(unit, definition)
                total = finding["value"]["movement_points"] if finding["status"] == "allowed" else 0
                row["pursuit_handling"] = True
            elif info.get("is_rail_only"):
                total, mode = 6 * ground_supply_effects(view.ground_supply_status(unit))[0], "Tactical"
            else:
                total, mode = view.counter_movement_allowance(unit, window=ground_window)
                if positional_aa:
                    total = 0
                if mode == "Administrative":
                    context = {"definitions": view.load_unit_definitions_lookup()}
                    for site in (origin, target):
                        if issue := view.administrative_site_issue(site, side, context):
                            raise ValueError(issue)
            if kind == "river_general":
                if info.get("is_rail_only") and not positional_aa:
                    raise ValueError("Rail-only units may not travel on general ferries.")
                river_sides = len(service["path"])
                if positional_aa and river_sides > 120:
                    raise ValueError("Positional AA uses the R allowance of 120 river hexsides.")
                printed_ma = "1" if positional_aa else info["printed_ma"]
                price = 0 if positional_aa else 2 + river_mp(river_sides, printed_ma)
                row.update(river_sides=river_sides, printed_ma=printed_ma)
            elif kind == "river_rail":
                price = Fraction(2 if routes.river_edge(origin, target)[0] == "Major River" else 1)
            else:
                price = Fraction(0) if positional_aa else Fraction(2)
                path = ferry_hex_path(service, origin)
                extra = ferry_interdiction_cost(active_zones(routes.rail.entries, window[:2]), path)
                price += extra
                row.update(bai_ferry_path=[list(site) for site in path], bai_mp=str(extra))
            mode_mp = price * MOVEMENT_MODE_MULTIPLIERS.get(mode, 1)
            if total - spent < mode_mp:
                raise ValueError(f"The trip costs {mode_mp} {mode} MP and the counter has {total - spent} MP left.")
            before, after = deepcopy(unit), deepcopy(unit)
            order = max((view.units[uid]["stack_order"] for uid in stack_ids(view.units, target)), default=-1) + 1
            after.update(hex_key=target, stack_order=order,
                         ground_movement={"window": ground_window, "mode": mode, "spent": str(spent + mode_mp)})
            row.update(mp=str(price), mode_mp=str(mode_mp), ground_window=ground_window, positional_aa=positional_aa)
            if kind in RAIL_FERRIES:
                gauge = service["gauge"]
                travel = unit.get("rail_travel", {})
                if travel.get("gauge", gauge) != gauge:
                    raise ValueError("The train's gauge differs from the rail ferry.")
                rail = RailWork(view)
                train_load = capacity_load(points, exempt=bool(info.get("is_rail_only") or
                                           definition.get("unit_type") == "Railway Engineer"),
                                           cavalry=info.get("is_cavalry"), semi_motorised=info.get("is_semi_motorised"),
                                           motorised=info.get("is_motorised"))
                quote = rail.assess_capacity((origin, target), gauge, train_load, window=ground_window)
                if quote["problems"]:
                    raise ValueError("\n".join(quote["problems"]))
                if kind == "river_rail" and len(set(quote["capacity_networks"])) != 1:
                    raise ValueError("River rail ferry needs the same rail network on both shores. Use a general ferry to change trains.")
                row.update({field: quote[field] for field in ("capacity_nation", "capacity_networks", "capacity_charges")})
                if quote["legacy_networks"]:
                    row["legacy_networks"] = quote["legacy_networks"]
                row.update(gauge=gauge, capacity_sp=str(train_load))
                bank = travel["bank"] if travel.get("window") == ground_window else 0
                after["rail_travel"] = {"gauge": gauge, "window": ground_window, "bank": bank,
                                        "networks": quote["journey"], "load_sp": str(train_load)}
            row["counter_change"] = {"unit_id": unit["unit_id"], "before": before, "after": after}
        if kind != "river_rail":
            if heavy is None:
                raise ValueError("Review whether the load has heavy equipment.")
            if heavy and not service["heavy_allowed"]:
                raise ValueError("Heavy equipment is outside the reviewed permitted seas for this ferry.")
        if heavy and kind in OPEN_WATER and not service.get("derrick") and any(
            self.view.map_definitions[site]["port"]["type"] == "Small Port" for site in (origin, target)
        ):
            raise ValueError("Heavy equipment and LP at a Small Port require a reviewed derrick exception.")
        row["ferry_sp"] = str(load)
        key, limit = routes.ledger.allowance(service, row)
        if key and load + routes.ledger.used[key] > limit:
            raise ValueError(f"The ferry pool has {max(0, limit - routes.ledger.used[key])} SP left and needs {load} SP.")
        return row, None if key is None else limit - routes.ledger.used[key]

    def freight_booking(self, row, routes, service, load):
        rail = RailWork(self.view)
        ledger = CapacityLedger(routes.rail.entries)
        gauge, side, turn = service["gauge"], row["side"], row["window"][0]
        nation = rail.roster_id(row["nation"])
        networks = [rail.network_at(ledger, site, gauge, side) for site in (row["origin"], row["destination"])]
        if None in networks or nation is None:
            raise ValueError("Review the freight train's gauge, nation and network at both ferry ports.")
        _, charges = extend_journey([], networks)
        row.update(gauge=gauge, capacity_sp=str(load), capacity_nation=nation,
                   capacity_networks=networks, capacity_charges=charges)
        ledger.book(row)

    def move(self, service, *, stock=None, heavy=None, confirm_start=False, ruling):
        row, _ = self.plan(service, stock=stock, heavy=heavy, confirm_start=confirm_start)
        destination = self.view.mapped_hex_reference(row["destination"])
        name = "Supplies" if stock is not None else row["counter_change"]["before"]["name"]
        self.record(WATER_CARGO if stock is not None else WATER_MOVE, row, f"{name} by ferry to {destination}", ruling)

    def record(self, kind, row, title, ruling):
        view = self.view
        row.update(window=view.movement_window(), side=phasing_side(view.turn_state), ruling=ruling.strip())
        change = row.get("counter_change")
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)} if change else {}
        append_event(view.action_history, kind, row, title)
        if change:
            view.selected_hex_key = change["after"]["hex_key"]
            view.apply_combat_counter_snapshots([change], "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
