"""Move existing Soviet counters over reviewed strategic and industrial rail routes."""

from itertools import pairwise
from fractions import Fraction

from counters.counter_faces import face_pixmap, identified_face, validate_assignment
from game.action_history import append_event
from game.rail_work import RailNetwork, rail_influence_issue
from game.soviet_campaign import factory_review
from game.soviet_fuel import fuel_state
from maps.mapping_fields import terrain_component_verified
from rules.air_replacements import SOVIET_AIR_PRODUCTION, SOVIET_ENGINE_FACTORIES, soviet_air_factory_credit
from rules.engineering import production_hits
from rules.foundations import to_fraction
from rules.factory_supply import captured_factory_last_connection, factory_supply_scale
from rules.movement import MOVEMENT_MODE_MULTIPLIERS, classify_campaign_movement
from rules.opening_setup import opening_movement_restriction
from rules.rail import rail_paths, rail_points_per_mp, rail_segment
from rules.rail_capacity import SOVIET_FACTORY_CAPTURE, SOVIET_FACTORY_EVACUATION, SOVIET_RAIL_TRANSFER, CapacityLedger, capacity_load
from rules.replacements import (FACTORY_SRP_PRODUCTION, NATIONAL_SRP_POOL, SOVIET_SRP_FACTORIES,
                                ground_factory_credits, soviet_factory_credit)
from rules.sides import nationality_key
from rules.soviet_rail import (
    FACTORY_COMMISSION_PHASE, FACTORY_RAIL_BUDGET, SOVIET_FACTORY_COMMISSION, SOVIET_FACTORY_TYPES, SOVIET_RAIL_MOVEMENT,
    assigned_factory_engineers, commission_finish_result, commission_start_result, factory_engineer_assignment_issue,
    factory_capture_result, factory_work_result, interior_factory_location, interrupt_commission_result,
    transfer_counter_result, transfer_rail_quote,
)
from rules.strategic_map import at_base, omsk_base, strategic_rail_quote
from rules.turn_sequence import phasing_side


def factory_rail_usable(use, gauge):
    return not (use.stage or use.movement or use.supply) and use.movement_cost == 1 and use.gauge == gauge


class SovietRailOperations:
    def __init__(self, view):
        self.view = view

    def require_movement(self, ruling):
        view = self.view
        if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
                or phasing_side(view.turn_state) != "allied" or view.movement_window()[2] != SOVIET_RAIL_MOVEMENT
                or not ruling.strip()):
            raise ValueError("Record the reviewed rail operation during the Soviet Ground Movement substep.")
        return view.movement_window()

    def soviet_counters(self, category):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        for uid, unit in view.units.items():
            definition = definitions.get(unit["type_id"], {})
            if (definition.get("review_status") == "Verified" and definition.get("counter_category") == category
                    and nationality_key(definition.get("nationality") or "") in ("soviet union", "soviet", "ussr")
                    and view.campaign_unit_side(definition) == "allied"):
                yield uid, unit, definition

    def factories(self):
        return {
            uid: (unit, definition) for uid, unit, definition in self.soviet_counters("Marker")
            if (unit["hex_key"] is not None or (unit.get("soviet_factory_evacuation") or {}).get("stage") == "in_transit")
            and definition.get("unit_type") in SOVIET_FACTORY_TYPES
            and (definition.get("designation") or "").strip().casefold() != "engine"
        }

    def recorded_factory_mark(self, uid):
        history = self.view.action_history
        return next((row["factory_mark"] for entry in reversed(history["entries"][:history["cursor"]])
                     if entry["kind"] == FACTORY_SRP_PRODUCTION and (row := entry["payload"])["unit_id"] == uid
                     and row.get("factory_mark")), None)

    def ground_producers(self):
        if phasing_side(self.view.turn_state) == "axis":
            return self.captured_ground_producers()
        return self.operating_factories(SOVIET_SRP_FACTORIES)

    def captured_ground_producers(self):
        return {uid: (unit, definition) for uid, unit, definition in self.soviet_counters("Marker")
                if definition.get("unit_type") in SOVIET_SRP_FACTORIES and unit["hex_key"] is not None
                and (capture := unit.get("soviet_factory_capture", {})).get("owner") == "axis"
                and self.view.hexes.get(unit["hex_key"], {}).get("owner_side") == "axis"
                and self.view.turn_state["game_turn"] >= capture["ready"]}

    def factory_rail_link(self, site, *, side="axis", source=None):
        """Trace the high-capacity LOC from a reviewed National Supply Source under R16a 4.F.3."""
        view = self.view
        source = source or view.national_supply_origin
        if source is None or view.hexes.get(source, {}).get("owner_side") != side:
            raise ValueError("Mark the reviewed National Supply Source for the producing side.")
        if source == site and side == "allied":
            return [list(site)]
        if source == site:
            raise ValueError("Mark the reviewed German National Supply Source outside the captured factory.")
        rail = RailNetwork(view)
        definitions = view.load_unit_definitions_lookup()
        occupants = {}
        for unit in view.units.values():
            occupants.setdefault(unit["hex_key"], []).append(unit)

        gauge = "standard" if side == "axis" else "broad"

        def edges(origin):
            for end, kind in rail.links.get(origin, ()):
                if (kind in ("High Capacity Railway", "Broad Gauge High Cap RR")
                        and view.hexes.get(end, {}).get("owner_side") == side
                        and not rail_influence_issue(view, end, side, definitions, occupants)
                        and rail.reviewed(origin, end)):
                    use = rail.use(origin, end, kind, support_side=side)
                    if factory_rail_usable(use, gauge):
                        yield end, kind, 1

        routes = rail_paths(source, edges, len(rail.links), destination=site)
        if site not in routes:
            raise ValueError(f"Trace a working high-capacity {gauge}-gauge rail route to the factory.")
        return [list(key) for key in routes[site][0]]

    def captured_factory_cut(self, site, linked, *, side):
        """Require an observed break in the prior route and rule out a live route from the reviewed sources."""
        view = self.view
        route = tuple(map(tuple, linked["payload"]["rail_path"]))
        rail = RailNetwork(view)
        gauge = "standard" if side == "axis" else "broad"
        for source in {route[0], view.national_supply_origin} - {None}:
            try:
                self.factory_rail_link(site, side=side, source=source)
            except ValueError:
                continue
            raise ValueError("The recovered factory still has a working railway to a reviewed supply source.")
        if any(view.hexes.get(key, {}).get("owner_side") in {"axis", "allied", "neutral"} - {side} for key in route):
            return
        for a, b in pairwise(route):
            uses = [rail.use(a, b, kind, support_side=side) for end, kind in rail.links.get(a, ())
                    if end == b and rail.reviewed(a, b)]
            if uses and all(not use.pending and not factory_rail_usable(use, gauge) for use in uses):
                return
        raise ValueError("Confirm a known break or change of ownership on the prior captured-factory route.")

    def record_recovered_factory_supply(self, row, entries, site, isolated_since):
        uid, side = row["unit_id"], row["side"]
        capture = next((entry for entry in reversed(entries) if entry["kind"] == SOVIET_FACTORY_CAPTURE
                        and entry["payload"]["counter_changes"][0]["unit_id"] == uid), None)
        if not capture or capture["payload"]["side"] != side:
            raise ValueError("Record the factory capture before posting its recovered output.")
        capture_id = capture["action_id"]
        row.update(capture_id=capture_id, site=list(site))
        if isolated_since is None:
            row["rail_path"] = self.factory_rail_link(site, side=side)
        else:
            linked = captured_factory_last_connection(entries, uid, capture_id, site)
            if not linked:
                raise ValueError("Confirm an earlier connected production posting for this capture before using local output.")
            self.captured_factory_cut(site, linked, side=side)
            row.update(isolated_since=isolated_since, isolated_link_id=linked["action_id"])

    def operating_factories(self, kinds):
        return {
            uid: (unit, definition) for uid, unit, definition in self.soviet_counters("Marker")
            if definition.get("unit_type") in kinds
            and (not unit.get("soviet_factory_evacuation") or unit["soviet_factory_evacuation"]["stage"] == "operational")
            and self.factory_capture_cleared(unit)
            and (unit["hex_key"] is None and (unit.get("off_map_location") or {}).get("kind") in ("holding", "strategic")
                 or self.view.hexes.get(unit["hex_key"], {}).get("owner_side") == "allied")
        }

    def factory_capture_cleared(self, unit):
        capture = unit.get("soviet_factory_capture") or {}
        return capture.get("owner", "allied") == "allied" and self.view.turn_state["game_turn"] >= capture.get("ready", 0)

    def capture_candidates(self):
        found = {}
        for uid, unit, definition in self.soviet_counters("Marker"):
            if unit["hex_key"] is None or definition.get("unit_type") not in (*SOVIET_FACTORY_TYPES, "Artillery Arsenal"):
                continue
            owner = self.view.hexes.get(unit["hex_key"], {}).get("owner_side")
            previous = (unit.get("soviet_factory_capture") or {}).get("owner", "allied")
            if owner in ("axis", "allied") and owner != previous:
                found[uid] = unit, definition, owner
        return found

    def capture_factory(self, uid, *, isolated, confirmed, ruling):
        view = self.view
        choice = self.capture_candidates().get(uid)
        if (not choice or not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
                or confirmed is not True or not ruling.strip()):
            raise ValueError("Confirm the factory's new owner and isolation during its capture Game Turn.")
        before, definition, owner = choice
        window = view.movement_window()
        after = factory_capture_result(before, owner=owner, turn=window[0], isolated=isolated)
        pixmaps = {uid: face_pixmap(after, view.counter_project_dir)} if after is not None else {}
        change = {"unit_id": uid, "before": before, "after": after}
        row = {"window": window, "side": owner, "site": list(before["hex_key"]), "factory_type": definition["unit_type"],
               "isolated": isolated, "ruling": ruling.strip(), "counter_changes": [change]}
        fate = "entrained factory eliminated" if after is None else f"production from Game Turn {after['soviet_factory_capture']['ready']}"
        append_event(view.action_history, SOVIET_FACTORY_CAPTURE, row, f"{before['name']} · {owner.title()} capture · {fate}")
        view.apply_combat_counter_snapshots([change], "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row

    def production(self, uid, *, basis, service, theatre, confirmed, ruling, isolated_since=None, factory_mark=None, heavy_basis=None):
        view = self.view
        window = view.movement_window()
        if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
                or window[2] != FACTORY_COMMISSION_PHASE):
            raise ValueError("Post factory production during the owning Initial Administration substep.")
        if factory_mark is None:
            factory_mark = self.recorded_factory_mark(uid)
        if phasing_side(view.turn_state) == "axis":
            return self.captured_ground_production(uid, basis=basis, confirmed=confirmed, ruling=ruling,
                                                   isolated_since=isolated_since, factory_mark=factory_mark, heavy_basis=heavy_basis)
        factory = self.ground_producers().get(uid)
        service, theatre = nationality_key(service), nationality_key(theatre)
        recovered = factory and factory[0]["hex_key"] is not None and factory[0].get("soviet_factory_capture")
        if not factory or confirmed is not True or not ruling.strip() or not service or not (theatre or factory_mark or recovered):
            raise ValueError("Confirm the operating factory, its printed output and rail access, and enter the receiving pool.")
        unit, definition = factory
        if factory_mark or recovered:
            theatre = NATIONAL_SRP_POOL
        gross = to_fraction(basis)
        reduced = (unit.get("soviet_factory_evacuation") or {}).get("reduced_armour_srp")
        if reduced is not None and gross != to_fraction(reduced):
            raise ValueError(f"Use this combined factory's recorded reduced output of {reduced} SRP.")
        rebuilt = unit.get("factory_reconstructed_capacity")
        if rebuilt is not None and reduced is None and gross != to_fraction(rebuilt):
            raise ValueError(f"Use this factory's reconstructed output of {rebuilt} SRP.")
        heavy = to_fraction(heavy_basis) if heavy_basis is not None else Fraction()
        gross += heavy
        date = [view.turn_state[key] for key in ("year", "month", "half")]
        _, capture, _ = fuel_state(view)
        review = factory_review(view, unit, date)
        credit = soviet_factory_credit(gross, window[:2], date, baku_capture=capture,
                                      don_shortfall=review["don_shortfall"] and definition["unit_type"] == "Armour Factory")
        history = view.action_history
        credit = max(0, credit - Fraction(production_hits(history["entries"][:history["cursor"]], uid), 3))
        row = {"side": "allied", "nation": "soviet union", "service": service, "theatre": theatre, "unit_id": uid,
               "player_turn": window[:2], "date": date, "factory_type": definition["unit_type"], "basis": str(gross),
               "ruling": ruling.strip(), **review}
        if heavy_basis is not None:
            row["heavy_basis"] = str(heavy)
        if factory_mark:
            row["factory_mark"] = factory_mark
        if recovered:
            self.record_recovered_factory_supply(row, history["entries"][:history["cursor"]], unit["hex_key"], isolated_since)
        elif isolated_since is not None:
            row["isolated_since"] = isolated_since
        elif factory_mark:
            if unit["hex_key"] is None:
                raise ValueError("Review off-map Heavy Armour production separately until its national rail link is supported.")
            row["rail_path"] = self.factory_rail_link(unit["hex_key"], side="allied")
        credit *= factory_supply_scale(row)
        row["credit"] = str(credit)
        destination = "its local factory stock" if isolated_since is not None else theatre
        output = self.ground_output_text(row)
        append_event(view.action_history, FACTORY_SRP_PRODUCTION, row, f"{unit['name']} produced {output} for {destination} · {service}")
        view.history_changed.emit()
        return row

    @staticmethod
    def ground_output_text(row):
        return " and ".join(f"{amount} {branch.replace('_', ' ').title()} SRP"
                            for branch, amount in ground_factory_credits(row).items())

    def captured_ground_production(self, uid, *, basis, confirmed, ruling, isolated_since=None,
                                   factory_mark=None, heavy_basis=None):
        view = self.view
        factory = self.captured_ground_producers().get(uid)
        if not factory or confirmed is not True or not ruling.strip():
            raise ValueError("Confirm the operating captured factory and its German General Supply railway.")
        unit, definition = factory
        site = unit["hex_key"]
        gross = to_fraction(basis)
        fixed = (unit.get("soviet_factory_evacuation") or {}).get("reduced_armour_srp")
        if fixed is None:
            fixed = unit.get("factory_reconstructed_capacity")
        if fixed is not None and gross != to_fraction(fixed):
            raise ValueError(f"Use this factory's recorded output of {fixed} SRP.")
        history = view.action_history
        entries = history["entries"][:history["cursor"]]
        heavy = to_fraction(heavy_basis) if heavy_basis is not None else Fraction()
        gross += heavy
        row = {"side": "axis", "nation": "germany", "service": "german army", "theatre": NATIONAL_SRP_POOL,
               "unit_id": uid, "player_turn": view.movement_window()[:2],
               "date": [view.turn_state[field] for field in ("year", "month", "half")],
               "factory_type": definition["unit_type"], "basis": str(gross),
               "ruling": ruling.strip()}
        if heavy_basis is not None:
            row["heavy_basis"] = str(heavy)
        if factory_mark:
            row["factory_mark"] = factory_mark
        self.record_recovered_factory_supply(row, entries, site, isolated_since)
        credit = max(0, gross - Fraction(production_hits(entries, uid), 3)) * factory_supply_scale(row)
        row["credit"] = str(credit)
        destination = "local stock" if isolated_since is not None else "the German national pool"
        output = self.ground_output_text(row)
        append_event(history, FACTORY_SRP_PRODUCTION, row, f"{unit['name']} produced {output} for {destination}")
        view.history_changed.emit()
        return row

    def air_producers(self):
        return {uid: (unit, definition) for uid, (unit, definition) in self.operating_factories(("Aircraft Factory",)).items()
                if nationality_key(definition.get("designation") or "") not in SOVIET_ENGINE_FACTORIES}

    def engine_factory_connections(self, producer):
        return self.engine_factory_network(producer)[0]

    def engine_factory_network(self, producer):
        """R16a 4.F.1, printed p23 / PDF p25."""
        from game.factory_intermodal import mixed_factory_paths
        from game.river_movement import inland_river_waterway
        from game.water_transport import WaterRoutes

        factory = self.air_producers().get(producer)
        if factory is None:
            return {}, {}
        view = self.view
        origin = factory[0]["hex_key"]
        if origin is None:
            return {}, {}  # Use a reviewed strategic link for off-map factories.
        engines = {uid: unit["hex_key"] for uid, (unit, definition) in self.operating_factories(("Aircraft Factory",)).items()
                   if unit["hex_key"] is not None
                   and nationality_key(definition.get("designation") or "") in SOVIET_ENGINE_FACTORIES
                   and view.ground_supply_status(unit) in (None, "General", "Offensive")}
        if not engines:
            return {}, {}
        targets = set(engines.values())
        seen, queued = {origin}, [origin]
        routes = WaterRoutes(view)
        rail = routes.rail
        while queued and not targets <= seen:
            site = queued.pop()
            for end, kind in rail.links.get(site, ()):
                if (end not in seen and view.hexes.get(end, {}).get("owner_side") == "allied"
                        and rail.reviewed(site, end) and not rail.use(site, end, kind).supply):
                    queued.append(end)
                    seen.add(end)
        connected = {uid: "rail" if site != origin else "same hex" for uid, site in engines.items() if site in seen}
        if len(connected) == len(engines):
            return connected, {}

        water_sites = set()
        checked_edges = set()
        edges = list(routes.river_sides(origin, False))
        remaining_sites = {site for uid, site in engines.items() if uid not in connected}
        enemies = view.enemy_ground_hexes("allied", view.load_unit_definitions_lookup())
        while edges and not remaining_sites <= water_sites:
            edge = edges.pop()
            if edge in checked_edges:
                continue
            checked_edges.add(edge)
            if any(site in enemies or view.hexes.get(site, {}).get("owner_side") != "allied" for site in edge):
                continue
            try:
                inland_river_waterway(view, routes, edge, False, shoreline=True)
            except ValueError:
                continue
            water_sites.update(edge)
            edges.extend(routes.linked_sides(edge, False))
        connected.update({uid: "river" for uid, site in engines.items() if uid not in connected and site in water_sites})
        remaining = {site for uid, site in engines.items() if uid not in connected}
        paths = mixed_factory_paths(view, routes, origin, remaining, enemies) if remaining else {}
        mixed = {uid: paths[site] for uid, site in engines.items() if uid not in connected and site in paths}
        connected.update(dict.fromkeys(mixed, "mixed"))
        return connected, mixed

    def connected_engine_factories(self, producer):
        local = set(self.engine_factory_connections(producer))
        omsk = self.omsk_engine_route(producer)
        return local | {omsk["engine"]} if omsk else local

    def omsk_engine_route(self, producer):
        from game.strategic_map import StrategicMap

        factory = self.air_producers().get(producer)
        if not factory:
            return None
        strategic = StrategicMap(self.view)
        bases, corridors = strategic.reviewed()
        available = {key: base for key, base in bases.items()
                     if "ground" in base["services"] and strategic.usable_base(base, "allied")}
        origin = next((key for key, base in available.items() if at_base(factory[0], base)), None)
        destination = next((key for key, base in available.items() if omsk_base(base)), None)
        if origin is None or destination is None or origin == destination:
            return None
        engine = next((uid for uid, (unit, definition) in self.operating_factories(("Aircraft Factory",)).items()
                       if at_base(unit, available[destination])
                       and nationality_key(definition.get("designation") or "") in SOVIET_ENGINE_FACTORIES
                       and self.view.ground_supply_status(unit) in (None, "General", "Offensive")), None)
        if not engine:
            return None
        high_rail = {key: row for key, row in corridors.items() if not row["low_hexes"]}
        limit = sum(row["high_hexes"] for row in high_rail.values())
        for gauge in ("broad", "standard"):
            try:
                path, _, _ = strategic_rail_quote(high_rail, origin, destination, gauge, limit,
                                                  allowed=available.__contains__)
            except ValueError:
                continue
            return {"engine": engine, "location": available[destination]["location"]["id"],
                    "bases": list(path), "gauge": gauge}
        return None

    def air_production(self, uid, *, model, service, theatre, engines, confirmed, ruling, isolated_since=None):
        view = self.view
        window = view.movement_window()
        if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
                or phasing_side(view.turn_state) != "allied" or window[2] != "initial_air_and_naval_coop"):
            raise ValueError("Post Soviet aircraft factory production during Soviet Initial Air Pool Balancing.")
        factory = self.air_producers().get(uid)
        service, theatre, model = (nationality_key(value) for value in (service, theatre, model))
        recovered = factory and factory[0]["hex_key"] is not None and factory[0].get("soviet_factory_capture")
        if not factory or confirmed is not True or not ruling.strip() or not all((service, theatre or recovered, model)):
            raise ValueError("Confirm an active factory, an eligible aircraft variant, and the receiving air pool.")
        unit, definition = factory
        if model.replace("-", "").replace(" ", "") == "mbr2":
            self.review_mbr2_producer(unit, definition)
            model = "mbr-2"
        connections, mixed = self.engine_factory_network(uid)
        omsk = self.omsk_engine_route(uid)
        if omsk:
            connections[omsk["engine"]] = "omsk"
            mixed.pop(omsk["engine"], None)
        if type(engines) is not int or engines < len(connections):
            raise ValueError("Include the qualifying engine factories connected by reviewed rail or navigable waterways.")
        face = identified_face(unit, unit.get("face_assignment") or definition, view.counter_project_dir)
        capacity = (definition.get("factory", {}).get(face, {}).get("capacity_status") or "").casefold()
        if capacity not in ("full capacity", "half capacity"):
            raise ValueError("Review the factory's full or half-capacity face before posting.")
        date = [view.turn_state[key] for key in ("year", "month", "half")]
        half = capacity == "half capacity"
        review = factory_review(view, unit, date)
        amount = soviet_air_factory_credit(window[:2], date, engines=engines, half_capacity=half,
                                         don_shortfall=review["don_shortfall"])
        history = view.action_history
        hits = production_hits(history["entries"][:history["cursor"]], uid)
        amount = max(0, amount - Fraction(hits, 2))
        row = {"side": "allied", "nation": "soviet union", "service": service, "theatre": theatre, "unit_id": uid,
               "player_turn": window[:2], "date": date, "engines": engines, "half_capacity": half, "model": model,
               "production_hits": hits, "connected_engines": sorted(connections), "ruling": ruling.strip(), **review}
        if river_engines := sorted(uid for uid, route in connections.items() if route == "river"):
            row["river_engines"] = river_engines
        if mixed:
            row["mixed_engine_links"] = mixed
        if omsk:
            row["omsk_engine_link"] = omsk
        if recovered:
            row["theatre"] = "national pool"
            self.record_recovered_factory_supply(row, history["entries"][:history["cursor"]], unit["hex_key"], isolated_since)
        elif isolated_since is not None:
            row["isolated_since"] = isolated_since
        amount *= factory_supply_scale(row)
        row["amount"] = str(amount)
        append_event(view.action_history, SOVIET_AIR_PRODUCTION, row, f"{unit['name']} posted {amount} ARP for {model}")
        view.history_changed.emit()
        return row

    def review_mbr2_producer(self, unit, definition):
        """R16a 4.F.2.c, printed p23, and SU-OB v1.7, printed p9."""
        site = unit["hex_key"]
        if (site is None or nationality_key(definition.get("designation") or "") != "lavochkin"
                or self.view.mapped_hex_reference(site).upper() not in {"QF:1908", "FB-QF:1908"}):
            raise ValueError("Only the Lavochkin factory at Taganrog (QF:1908) produces MBR-2 ARPs.")
        if not any(row.get("counter_category") == "Air unit" and row.get("review_status") == "Verified"
                   and nationality_key(row.get("designation") or "") == "mbr-2"
                   and nationality_key(row.get("nationality") or "") == "soviet union"
                   for row in self.view.load_unit_definitions_lookup().values()):
            raise ValueError("The MBR-2 requires a verified Soviet aircraft counter in the catalogue.")

    def next_order(self, site):
        return max((unit["stack_order"] for unit in self.view.units.values() if unit["hex_key"] == site), default=-1) + 1

    def soviet_rail_end(self, rail, site):
        view = self.view
        return (site in view.hexes and view.hexes[site].get("owner_side") == "allied"
                and nationality_key(view.starting_nationality(site) or "") in ("soviet union", "soviet", "ussr")
                and any(rail.reviewed(site, end) and not (use := rail.use(site, end, line)).movement and use.gauge == "broad"
                        for end, line in rail.links.get(site, ())))

    def commit(self, kind, row, message, before, after):
        view = self.view
        uid = before["unit_id"]
        pixmap = face_pixmap(after, view.counter_project_dir)
        change = {"unit_id": uid, "before": before, "after": after}
        append_event(view.action_history, kind, {**row, "counter_change": change}, message)
        if after["hex_key"] is not None:
            view.selected_hex_key = after["hex_key"]
        view.apply_combat_counter_snapshots([change], "after", {uid: pixmap})
        view.stack_changed.emit()
        view.history_changed.emit()

    def transfer(self, uid, site, *, points, ruling, confirmed):
        view, window = self.view, self.require_movement(ruling)
        if confirmed is not True or type(points) is not int or points <= 0:
            raise ValueError("Confirm the off-map origin and rail access point, and enter the reviewed rail points.")
        units = {key: (unit, definition) for key, unit, definition in self.soviet_counters("Ground unit")
                 if not unit.get("naval_cargo") and not unit.get("mission")}
        if uid not in units:
            raise ValueError("Select an eligible verified Soviet ground counter.")
        before, definition = units[uid]
        inbound = before["hex_key"] is None
        location = before.get("off_map_location") or {}
        if inbound and location.get("kind") not in ("holding", "strategic"):
            raise ValueError("The Soviet off-map origin must be a named interior holding or strategic location.")
        if not inbound and before["hex_key"] != site or not site:
            raise ValueError("Select the unit's on-map rail hex for departure or its reviewed arrival hex.")
        if reason := opening_movement_restriction(before, view.turn_state, by_rail=True):
            raise ValueError(reason)
        if view.overrun_movement_ended(before):
            raise ValueError("This unit must stop following its overrun or airborne landing.")
        if reason := factory_engineer_assignment_issue(view, uid):
            raise ValueError(reason)
        rail = RailNetwork(view)
        if any(entry["kind"] == SOVIET_RAIL_TRANSFER and entry["payload"]["window"] == window
               and entry["payload"]["counter_change"]["unit_id"] == uid for entry in rail.entries):
            raise ValueError("This unit has already made its Soviet off-map rail handoff this Movement Phase.")
        if not self.soviet_rail_end(rail, site):
            raise ValueError("The handoff needs a Soviet-held map hex with verified operating broad-gauge rail.")
        start_owners, _ = rail.start_owners()
        if start_owners.get(site, "allied") != "allied":
            raise ValueError("The handoff rail hex was not friendly at the start of the turn.")
        definitions = view.load_unit_definitions_lookup()
        if site in view.enemy_ground_hexes("allied", definitions):
            raise ValueError("Enemy forces occupy the rail handoff site.")
        occupants = {site: [unit for unit in view.units.values() if unit["hex_key"] == site]}
        if reason := rail_influence_issue(view, site, "allied", definitions, occupants, moving_id=uid):
            raise ValueError(reason)
        face = view.effective_unit_face(before)
        movement = classify_campaign_movement(definition, before, active_face=face)
        info = movement.get("value") or {}
        if movement["status"] != "allowed" or info.get("is_rail_only"):
            raise ValueError("The strategic ground handoff needs a reviewed ordinary ground movement rating.")
        rate = rail_points_per_mp(info["printed_ma"])
        sp = view.combat_stacking_points(definition, face, before["name"])
        load = capacity_load(sp, cavalry=info["is_cavalry"], semi_motorised=info["is_semi_motorised"],
                             motorised=info["is_motorised"])
        networks, journey, charges, mp, bank = transfer_rail_quote(before, window, rate, points, load)
        allowance, mode = view.counter_movement_allowance(before)
        if mode == "Administrative" and (issue := view.administrative_site_issue(site, "allied")):
            raise ValueError(issue)
        spending = mp * MOVEMENT_MODE_MULTIPLIERS[mode]
        if spending > allowance - view.movement_points_spent(before):
            raise ValueError("The reviewed off-map rail distance exceeds this unit's remaining movement allowance.")
        finish = site if inbound else None
        row = {"window": window, "side": "allied", "gauge": "broad", "capacity_nation": "ussr", "capacity_sp": str(load),
               "capacity_networks": networks, "capacity_charges": charges, "points": points, "rate": rate,
               "mode": mode, "ruling": ruling.strip()}
        result = transfer_counter_result(before, window=window, site=finish, order=self.next_order(finish),
                                         mode=mode, load=load, journey=journey, bank=bank, mp=spending)
        place = view.mapped_hex_reference(finish) if inbound else "Soviet interior"
        self.commit(SOVIET_RAIL_TRANSFER, row, f"Soviet strategic rail · {before['name']} to {place}", before, result)
        return row

    def checked_factory_destination(self, uid, definition, rail, goal, interior):
        view = self.view
        if interior:
            if not self.soviet_rail_end(rail, goal):
                raise ValueError("An off-map factory needs a verified Soviet broad-gauge handoff.")
            if definition["unit_type"] == "Armour Factory" and not any(
                key != uid and unit["hex_key"] is None and factory.get("unit_type") == "Armour Factory"
                and not unit.get("soviet_factory_evacuation")
                and str((unit.get("off_map_location") or {}).get("name", "")).strip().casefold()
                == interior["location"]["name"].casefold()
                for key, unit, factory in self.soviet_counters("Marker")
            ):
                raise ValueError("An off-map Armour Factory needs an unmoved same-type host in the destination city.")
            return
        props = view.map_definitions.get(goal, {})
        if (not self.soviet_rail_end(rail, goal)
                or "Verified" not in (props.get("review_status"), props.get("details_review_status"))
                or (props.get("settlement") or {}).get("type") not in ("Small City", "Major City", "Great City")):
            raise ValueError("Choose a Soviet-held verified city on a broad-gauge railway.")
        if definition.get("unit_type") == "Armour Factory" and not any(
            key != uid and unit["hex_key"] == goal and factory.get("unit_type") == "Armour Factory"
            and not unit.get("soviet_factory_evacuation") for key, (unit, factory) in self.factories().items()
        ):
            raise ValueError("An Armour Factory needs an existing, unmoved Armour Factory at its destination.")

    def factory_route(self, rail, origin, goal):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        enemy = view.enemy_ground_hexes("allied", definitions)
        owners, _ = rail.start_owners()
        occupants = {}
        for unit in view.units.values():
            occupants.setdefault(unit["hex_key"], []).append(unit)
        allowed = {}

        def site_allowed(key):
            if key not in allowed:
                properties = view.map_definitions.get(key, {})
                allowed[key] = (
                    view.hexes.get(key, {}).get("owner_side") == "allied" and owners.get(key, "allied") == "allied"
                    and key not in enemy and properties.get("surface") in ("Land", "Mixed land/water")
                    and (terrain_component_verified(properties) or rail.onega_land(key))
                    and not rail_influence_issue(view, key, "allied", definitions, occupants)
                )
            return allowed[key]

        def edges(key, *, use_required):
            for end, line in sorted(rail.links.get(key, ())):
                if not site_allowed(end) or not rail.reviewed(key, end):
                    continue
                use = rail.use(key, end, line)
                if use.gauge != "broad":
                    continue
                if use.movement:
                    record = rail.state.bridges.get(rail_segment(key, end, line), {})
                    if use_required or record.get("bridge") not in ("destroyed", "soviet_major"):
                        continue
                yield end, line, 1

        if not site_allowed(origin) or not site_allowed(goal):
            raise ValueError("Confirm friendly access and review the factory's rail endpoints.")
        if origin == goal:
            return (origin,), ()
        budget = len(rail.links)
        nominal = rail_paths(origin, lambda key: edges(key, use_required=False), budget, destination=goal).get(goal)
        route = rail_paths(origin, lambda key: edges(key, use_required=True), budget, destination=goal).get(goal)
        if route is None:
            raise ValueError("No reviewed operating Soviet broad-gauge route reaches that city.")
        if nominal and len(nominal[0]) < len(route[0]):
            for (a, b), line in zip(pairwise(nominal[0]), nominal[1]):
                if rail.use(a, b, line).movement and rail.state.bridges.get(rail_segment(a, b, line), {}).get("side") != "axis":
                    raise ValueError("The shortest route has a destroyed bridge. A detour needs recorded Axis responsibility.")
        route_keys, lines, _ = route
        return route_keys, tuple(3 * rail.use(a, b, line).movement_cost for (a, b), line in zip(pairwise(route_keys), lines))

    def factory(self, uid, operation, *, goal=None, interior_city="", interior_points=0, ruling):
        view, window = self.view, self.require_movement(ruling)
        rail = RailNetwork(view)
        factories = self.factories()
        if uid not in factories or operation not in ("entrain", "move", "cancel"):
            raise ValueError("Select an eligible Soviet aircraft or Armour Factory and a valid evacuation step.")
        before, definition = factories[uid]
        site = before["hex_key"]
        state = before.get("soviet_factory_evacuation") or {}
        route, cost, interior_cost = ([site] if site is not None else []), 0, 0
        turn = window[0]
        interior = state.get("interior")
        if operation == "entrain":
            if state:
                raise ValueError("The factory already has evacuation or commissioning work recorded.")
            city = interior_city.strip()
            if bool(city) != bool(interior_points) or type(interior_points) is not int or interior_points < 0:
                raise ValueError("Enter the reviewed off-map city and positive rail distance together.")
            if city:
                interior = {"location": interior_factory_location(city), "remaining": 3 * interior_points}
            if goal is None or (goal == site and not interior):
                raise ValueError("Select a destination city or the on-map broad-gauge handoff.")
            enemies = view.enemy_ground_hexes("allied", view.load_unit_definitions_lookup())
            if not enemies.intersection(view.hex_distances((site,), 10)):
                raise ValueError("An Axis ground force must be within ten hexes before the factory can entrain.")
            self.checked_factory_destination(uid, definition, rail, goal, interior)
            self.factory_route(rail, site, goal)
        else:
            goal = tuple(state.get("goal", ()))
            if not goal:
                raise ValueError("Start the factory's evacuation first.")
        if operation == "move":
            if turn <= state["started"]:
                raise ValueError("The factory needs one full Game Turn to entrain.")
            budget = FACTORY_RAIL_BUDGET - (state["spent"] if state["spent_turn"] == turn else 0)
            if site is None:
                route.append(goal)
            else:
                self.checked_factory_destination(uid, definition, rail, goal, interior)
                path, costs = self.factory_route(rail, site, goal)
                for end, step in zip(path[1:], costs):
                    if step > budget - cost:
                        break
                    route.append(end)
                    cost += step
            if route[-1] == goal:
                remaining = interior["remaining"] if interior else 0
                interior_cost = min(remaining, (budget - cost) // 3 * 3)
                cost += interior_cost
                if remaining == interior_cost:
                    operation = "arrive"
        if not route:
            raise ValueError("Continue the factory's off-map rail journey to its recorded city.")
        finish = route[-1]
        final_site = None if interior_cost else finish
        row = {"window": window, "side": "allied", "operation": operation, "factory_type": definition["unit_type"],
               "goal": list(goal), "path": [list(key) for key in route], "rail_cost": cost, "ruling": ruling.strip()}
        if operation == "entrain" and interior:
            row["interior"] = interior
        if interior_cost:
            row["interior_cost"] = interior_cost
        result = factory_work_result(before, operation=operation, turn=turn, goal=goal, site=finish,
                                     order=self.next_order(final_site), cost=cost, interior=interior, interior_cost=interior_cost)
        self.commit(SOVIET_FACTORY_EVACUATION, row, f"Soviet factory · {operation} · {before['name']}", before, result)
        return row

    def factory_hosts(self, uid, site, definition):
        kind = definition["unit_type"]
        engine = (definition.get("designation") or "").casefold() == "multi-engine"
        engines = {"engine", "multi-engine"}
        return {
            key: unit for key, unit, candidate in self.soviet_counters("Marker")
            if key != uid and unit["hex_key"] == site and candidate.get("unit_type") == kind
            and ((candidate.get("designation") or "").casefold() in engines) == engine
            and (not unit.get("soviet_factory_evacuation") or kind == "Aircraft Factory"
                 and unit["soviet_factory_evacuation"].get("stage") == "operational")
        }

    def commissioning_engineers(self, site):
        from game.engineer_support import live_engineer_support

        view = self.view
        committed = {member["unit_id"] for order in live_engineer_support(view).values() for member in order["engineers"]}
        choices = {}
        for uid, unit, definition in self.soviet_counters("Ground unit"):
            face = view.effective_unit_face(unit)
            kind = (definition.get("ground", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type"))
            if (unit["hex_key"] != site or unit.get("entrained") or uid in committed
                    or kind not in ("Construction Engineer", "Combat Engineer")):
                continue
            try:
                choices[uid] = view.combat_stacking_points(definition, face, unit["name"])
            except ValueError:
                continue
        return choices

    def commission(self, uid, operation, *, host=None, engineers=(), reduced_sp=None, ruling):
        view = self.view
        window = view.movement_window()
        if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
                or phasing_side(view.turn_state) != "allied" or window[2] != FACTORY_COMMISSION_PHASE or not ruling.strip()):
            raise ValueError("Commission Soviet factories during Soviet Initial Phase administration.")
        factories = self.factories()
        if uid not in factories:
            raise ValueError("Select a reviewed evacuated Soviet factory.")
        before, definition = factories[uid]
        site, kind = before["hex_key"], definition["unit_type"]
        if view.hexes.get(site, {}).get("owner_side") != "allied":
            raise ValueError("Commissioning requires a friendly destination city.")
        hosts = self.factory_hosts(uid, site, definition)
        available = self.commissioning_engineers(site)
        row = {"window": window, "side": "allied", "site": list(site), "factory_type": kind, "operation": operation,
               "ruling": ruling.strip(), "lp_thirds": 0}
        if operation == "start":
            if host is not None and host not in hosts or host is None and hosts:
                raise ValueError("Select the existing compatible factory at this city, when one is present.")
            engineers = sorted(engineers)
            if host:
                assigned = assigned_factory_engineers(view.units)
                if (len(set(engineers)) != len(engineers) or any(
                        key not in available or key in assigned or factory_engineer_assignment_issue(view, key) for key in engineers
                    )
                        or sum(available[key] for key in engineers) < 2):
                    raise ValueError("Assign at least two available Soviet construction-engineer SP at the destination.")
                row["lp_thirds"] = 3
            elif engineers:
                raise ValueError("Standalone aircraft factory commissioning does not use combination engineers.")
            row.update(host=host, engineers=engineers, engineer_sp=str(sum(available[key] for key in engineers)))
            after = commission_start_result(before, factory_type=kind, host=host, engineers=engineers, turn=window[0])
        elif operation == "finish":
            after = commission_finish_result(before, factory_type=kind, turn=window[0], reduced_sp=reduced_sp)
            state = before["soviet_factory_evacuation"]
            if state["host"] and (state["host"] not in hosts or sum(available.get(key, 0) for key in state["engineers"]) < 2
                                  or any(key not in available for key in state["engineers"])):
                raise ValueError("The combining factory and its assigned construction engineers must still be present.")
            row["reduced_sp"] = reduced_sp
            if not state["host"]:
                faces = [face for face, meta in (definition.get("factory") or {}).items()
                         if face in ("front", "back") and (meta.get("capacity_status") or "").casefold() == "half capacity"]
                if len(faces) != 1:
                    raise ValueError("Review the factory's printed half-capacity face before standalone commissioning.")
                face = faces[0]
                assignment = before.get("face_assignment") or {field: definition.get(field) for field in (
                    "front_image", "back_image", "back_appearance", "blank_back_color",
                )}
                validate_assignment(assignment)
                after.update(active_face=face, face_assignment=assignment, image_path=assignment[f"{face}_image"])
        elif operation == "interrupt":
            after = interrupt_commission_result(before)
        else:
            raise ValueError("Choose a valid factory commissioning operation.")
        pixmap = face_pixmap(after, view.counter_project_dir)
        change = {"unit_id": uid, "before": before, "after": after}
        row["counter_changes"] = [change]
        append_event(view.action_history, SOVIET_FACTORY_COMMISSION, row, f"Soviet factory commissioning · {operation} · {before['name']}")
        view.apply_combat_counter_snapshots([change], "after", {uid: pixmap})
        view.stack_changed.emit()
        view.history_changed.emit()
        return after["soviet_factory_evacuation"]
