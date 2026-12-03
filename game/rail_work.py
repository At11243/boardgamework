"""Read and commit railway actions through the campaign counter history."""

from copy import deepcopy
from fractions import Fraction
from itertools import pairwise

from counters.counter_faces import face_pixmap
from counters.counter_state import stack_ids
from game.action_history import append_event, ownership_changes
from game.soviet_politics import stavka_constraint
from maps.mapping_fields import terrain_component_verified
from rules.foundations import to_fraction
from rules.infrastructure_strike import port_damage_history, port_repair_rate
from rules.movement import MOVEMENT_MODE_MULTIPLIERS, classify_ground_unit_movement
from rules.opening_setup import opening_movement_restriction
from rules.rail import (BRIDGE_RULINGS, GAUGES, NATIONAL_GAUGES, RAIL_TYPES, RailState, player_window,
                        rail_paths, rail_points_per_mp, rail_segment, rail_trip_cost)
from rules.rail_capacity import (CAPACITY_EVENT, CAPTURED_SOVIET_RAIL, CHART_NETWORKS, SOVIET_RAIL_CAPTURE,
                                 CapacityLedger, capacity_load, charged_networks,
                                 compact_networks, extend_journey, network_label, valid_network)
from rules.rail_marshalling import is_yard_work, yard_hits_remaining, yard_repair_cost
from rules.sides import nationality_key
from rules.soviet_northern_supply import ONEGA_CROSSINGS, ONEGA_RAIL, ONEGA_ROUTE, onega_project
from rules.soviet_rail import factory_engineer_assignment_issue
from rules.supply import ground_supply_effects
from rules.turn_sequence import phasing_side, unit_stacking_points


def rail_influence_issue(view, key, side, definitions, occupants, *, moving_id=None):
    level, contested = view.hex_zoi_contest(key, side, supply_evidence=(definitions, occupants))
    if level == "Unknown":
        return "Enemy influence needs verified units, supply and terrain."
    if level == "None" or contested:
        return ""
    points = Fraction(0)
    for occupant in occupants.get(key, ()):
        if occupant["unit_id"] == moving_id:
            continue
        definition = definitions.get(occupant["type_id"], {})
        if view.campaign_unit_side(definition) != side:
            continue
        face = view.effective_unit_face(occupant)
        movement = classify_ground_unit_movement(definition, active_face=face)
        stacking = unit_stacking_points(definition, active_face=face)
        if (movement["status"] == stacking["status"] == "allowed"
                and not movement["value"].get("is_support_unit") and not movement["value"].get("is_rail_only")):
            value = stacking["value"]
            points += to_fraction(value["sp"] if isinstance(value, dict) else value)
    return "" if points >= 4 else "Uncontested or unequal EZOI needs 4 friendly non-support SP remaining in the hex."


class RailNetwork:
    def __init__(self, view):
        self.view = view
        history = view.action_history
        self.entries = history["entries"][:history["cursor"]]
        self.state = RailState(self.entries, view.turn_state)
        self.links, self.geometry = {}, {}
        project_map = getattr(view, "map_definitions", {})
        self.onega_ready = all(site in project_map for site in ONEGA_ROUTE) and onega_project(view.turn_state)["ready"]
        for segment in view.transport_segments.values():
            kind = segment.get("type")
            if kind in RAIL_TYPES:
                a, b = segment["source_key"], segment["target_key"]
                if frozenset((a, b)) not in ONEGA_CROSSINGS:
                    self.add_link(a, b, kind)
        if self.onega_ready:
            for a, b in pairwise(ONEGA_ROUTE):
                self.add_link(a, b, ONEGA_RAIL)

    def add_link(self, a, b, kind):
        self.links.setdefault(a, set()).add((b, kind))
        self.links.setdefault(b, set()).add((a, kind))

    def onega_crossing(self, a, b):
        return ONEGA_CROSSINGS.get(frozenset((a, b))) if self.onega_ready else None

    def onega_land(self, site):
        return (self.onega_ready and site in ONEGA_ROUTE
                and self.view.map_definitions.get(site, {}).get("surface") in ("Land", "Mixed land/water"))

    def neighbors(self, key):
        if key not in self.geometry:
            self.geometry[key] = {end: side for end, side in self.view.movement_neighbors(key, {})}
        return self.geometry[key]

    def reviewed(self, a, b):
        return b in self.neighbors(a) and (self.onega_crossing(a, b) is not None or all(
            self.view.map_definitions.get(key, {}).get("transport_review_status") == "Verified" for key in (a, b)
        ))

    def crossing(self, a, b):
        sides = []
        for start, end in ((a, b), (b, a)):
            props = self.view.map_definitions.get(start, {})
            side = self.neighbors(start).get(end)
            sides.append(props.get("hexsides", {}).get(str(side), {}))
        absent = ("None", "Absent")
        if any(side.get("high_mountain") == "Present" for side in sides):
            return "prohibited"
        if any(side.get("escarpment") == "Present" for side in sides):
            return "pending"
        water = {side["waterway"] for side in sides if side.get("waterway") not in (None, "Unknown")}
        if water and water <= set(absent):
            if any(all(side.get(field) in absent for field in ("waterway", "escarpment", "high_mountain")) for side in sides):
                return "clear"
        elif len(water) == 1 and any(all(side.get(field) in absent for field in ("escarpment", "high_mountain"))
                                      and side.get("waterway") in water for side in sides):
            return "river"
        return "pending"

    def use(self, a, b, kind):
        if (crossing := self.onega_crossing(a, b)) is not None and kind == ONEGA_RAIL:
            return self.state.use(a, b, kind, crossing=crossing, printed_bridge="intact")
        return self.state.use(a, b, kind, crossing=self.crossing(a, b))

    def start_owners(self):
        """Rewind recorded ownership changes since the current Player Turn began."""
        owners = {}
        window = player_window(self.view.turn_state)
        for entry in reversed(self.entries):
            if entry["kind"] == "turn_advance":
                before, after = (entry["payload"][field] for field in ("before_turn", "after_turn"))
                if player_window(after) == window and (player_window(before) != window or before["at_game_turn_start"]):
                    return owners, True
                if player_window(after) < window:
                    break
            for change in ownership_changes(entry):
                owners[tuple(change["key"])] = change["before"]
        return {}, False


class RailWork:
    def __init__(self, view):
        self.view = view

    def selected(self):
        return self.view.units.get(self.view.selected_unit_id)

    def selected_nation(self):
        unit = self.selected()
        definition = self.view.load_unit_definitions_lookup().get(unit["type_id"], {}) if unit else {}
        return nationality_key(definition.get("nationality") or "")

    def roster_id(self, label):
        name = nationality_key(label or "")
        return next((row["nation_id"] for row in self.view.player_setup["nations"]
                     if any(name == nationality_key(value) for value in (row["name"], *row.get("aliases", ())))), None)

    def network_at(self, ledger, site, gauge, side):
        if (assignment := ledger.assignments.get((site, gauge))) and assignment[1] == side:
            return assignment[0]
        nation = self.roster_id(self.view.map_definitions.get(site, {}).get("starting_nation"))
        if (side == "axis" and gauge == "broad" and nation == "ussr"
                and self.view.hexes.get(site, {}).get("owner_side") == "axis" and ledger.soviet_captures):
            return CAPTURED_SOVIET_RAIL
        if nation is None or not any(row["nation_id"] == nation and row["allegiance"] == side
                                     for row in self.view.player_setup["nations"]):
            return None
        network = "ussr_on_map" if nation == "ussr" else nation
        if network in CHART_NETWORKS and CHART_NETWORKS[network][2] == gauge:
            return network
        return None

    def record_soviet_yard_capture(self, *, isolated_turn, capture_turn, ruling):
        view = self.view
        turn = view.turn_state
        site = view.selected_hex_key
        if (not view.board_records or not site or view.history_blocked() or turn["at_game_turn_start"]
                or phasing_side(turn) != "axis" or view.hexes.get(site, {}).get("owner_side") != "axis"):
            raise ValueError("Select a captured, Axis-controlled yard during the Axis Player Turn.")
        props = view.map_definitions.get(site, {})
        city = (props.get("settlement") or {}).get("type")
        if (self.roster_id(view.starting_nationality(site)) != "ussr"
                or "Verified" not in (props.get("review_status"), props.get("details_review_status"))
                or city not in ("Major City", "Great City")):
            raise ValueError("The yard must be in a verified Major or Great City in the USSR.")
        rail = RailNetwork(view)
        if not any(rail.reviewed(site, end) and rail.use(site, end, kind).gauge == "broad"
                   for end, kind in rail.links.get(site, ())):
            raise ValueError("Confirm at least one reviewed broad-gauge rail crossing at the yard.")
        row = {"side": "axis", "window": view.movement_window(), "site": list(site), "city": city,
               "date": [turn[field] for field in ("year", "month", "half")],
               "isolated_turn": isolated_turn, "capture_turn": capture_turn, "ruling": ruling.strip()}
        append_event(view.action_history, SOVIET_RAIL_CAPTURE, row,
                     f"Captured Soviet rail capacity · {view.mapped_hex_reference(site)} · 1½ SP")
        view.history_changed.emit()
        view.stack_changed.emit()

    def rule_network(self, network, gauge, sites, *, limit=None, carry_in=None, grant_access=False, ruling):
        view = self.view
        side = phasing_side(view.turn_state)
        if not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]:
            raise ValueError("Record network rulings during the controlling Player Turn.")
        if not valid_network(network) or gauge not in GAUGES:
            raise ValueError("Choose a chart network or enter a distinct name for a reviewed network.")
        chart = CHART_NETWORKS.get(network)
        if chart:
            owner = next((row["allegiance"] for row in view.player_setup["nations"]
                          if row["nation_id"] == chart[1]), None)
            if owner != side or chart[2] != gauge:
                raise ValueError("The chart network belongs to a different side or gauge. Review captured rail separately.")
        rail = RailNetwork(view)
        sites = list(dict.fromkeys(sites))
        for site in sites:
            if (view.hexes.get(site, {}).get("owner_side") != side
                    or not any(rail.reviewed(site, end) and rail.use(site, end, kind).gauge == gauge
                               for end, kind in rail.links.get(site, ()))):
                raise ValueError(f"{view.mapped_hex_reference(site)} needs friendly ownership and reviewed rail on this gauge.")
            native = self.roster_id(view.map_definitions[site].get("starting_nation"))
            if (chart and native is not None and native != chart[1]
                    and (network, native) not in (("ussr_poland", "poland"), (CAPTURED_SOVIET_RAIL, "ussr"))):
                raise ValueError("The starting nation differs from this chart network. Record invaded rail as a reviewed network.")
        access = self.roster_id(self.selected_nation()) if grant_access else None
        if grant_access and not any(row["nation_id"] == access and row["allegiance"] == side
                                    for row in view.player_setup["nations"]):
            raise ValueError("Select a counter of the controlling side to confirm its nation's access.")
        if not (sites or access or limit is not None or carry_in is not None):
            raise ValueError("Choose rail hexes, enter a balance ruling, or confirm access for the selected nation.")
        append_event(view.action_history, CAPACITY_EVENT, {
            "network": network, "gauge": gauge, "side": side, "window": view.movement_window(),
            "sites": sites, "limit": limit, "carry_in": carry_in, "access": access, "ruling": ruling.strip(),
        }, f"Rail network ruling for {network_label(network)}")
        view.history_changed.emit()

    def legacy_journey(self, entries, unit, window):
        if unit.get("rail_travel", {}).get("window") != window or not unit.get("entrained"):
            return []
        sections = []
        for entry in reversed(entries):
            if entry["kind"] == "detrain" and entry.get("unit_id") == unit["unit_id"]:
                break
            if entry["kind"] != "rail_move":
                continue
            row = entry["payload"]
            change = row["counter_change"]
            if change["unit_id"] != unit["unit_id"]:
                continue
            if row["window"] != window:
                break
            sections.append(row["path"][:-1])
            before = change["before"]
            if not before.get("entrained") or before.get("rail_travel", {}).get("window") != window:
                break
        if not sections:
            return []
        return [tuple(key) for section in reversed(sections) for key in section] + [unit["hex_key"]]

    def assess_capacity(self, path, gauge, load, *, window=None):
        """Price a physical path and expose each unresolved network or limit."""
        view, unit = self.view, self.selected()
        window = window or view.movement_window()
        turn, side = window[0], phasing_side(view.turn_state)
        nation = self.roster_id(self.selected_nation())
        rail = RailNetwork(view)
        ledger = CapacityLedger(rail.entries)
        problems, networks, rows, legacy = [], [], [], []
        if load is None:
            problems.append("Review the unit's stacking points before charging rail capacity.")
        travel = unit.get("rail_travel", {})
        continuing = unit.get("entrained") and travel.get("window") == window
        previous = travel.get("networks", []) if continuing else []
        earlier_sites = self.legacy_journey(rail.entries, unit, window) if continuing and not previous else []
        if continuing and not (previous or earlier_sites):
            problems.append("The earlier train route is missing. Review the recorded trip before continuing.")
        resolved = {site: self.network_at(ledger, site, gauge, side) for site in (*earlier_sites, *path)}
        missing = [self.view.mapped_hex_reference(site) for site, network in resolved.items() if network is None]
        if missing:
            problems.append("Network review needed at " + ", ".join(missing) + ".")
        else:
            networks = [resolved[site] for site in path]
            if earlier_sites:
                legacy = compact_networks([resolved[site] for site in earlier_sites])
                previous = legacy
                for network in charged_networks(legacy):
                    if load and ledger.carry_in.get((turn, network), 0) < load:
                        problems.append(f"Include the earlier train's charge in {network_label(network)} prior spending.")
        charges = []
        journey = []
        if networks and load is not None:
            journey, charges = extend_journey(previous, networks)
            charges = charges if load else []
            if previous and previous[-1] != networks[0]:
                problems.append("The network at the departure hex differs from the network of the current train.")
            if continuing and travel.get("load_sp") is not None and to_fraction(travel["load_sp"]) != load:
                problems.append("Detrain and review capacity for the changed load before continuing.")
            for network in dict.fromkeys(journey):
                if network in networks and not ledger.permits(turn, side, network, nation):
                    problems.append(f"{network_label(network)} needs a network access ruling for this nation.")
                spend = load if network in charges else Fraction(0)
                if network in networks and (reason := ledger.reason(turn, side, network, spend, window=window)):
                    problems.append(reason)
                rows.append((network, ledger.limit(turn, network, window=window), ledger.spent(turn, network), spend))
        return {
            "problems": problems, "rows": rows, "capacity_networks": networks,
            "capacity_charges": charges, "capacity_nation": nation, "journey": journey,
            "legacy_networks": legacy, "sites": resolved,
        }

    def counter(self, *, work=False):
        view = self.view
        if not view.board_records or view.history_blocked() or view.movement_window()[2] != "movement_ground_and_air":
            raise ValueError("Select and operate a ground counter during its owning Movement Phase.")
        unit = self.selected()
        if unit and (reason := factory_engineer_assignment_issue(view, unit["unit_id"])):
            raise ValueError(reason)
        definitions = view.load_unit_definitions_lookup()
        definition = definitions.get(unit["type_id"], {}) if unit else {}
        side = phasing_side(view.turn_state)
        if (not unit or definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit"
                or view.campaign_unit_side(definition) != side):
            raise ValueError("Select a verified ground counter of the phasing side.")
        if reason := opening_movement_restriction(unit, view.turn_state, by_rail=True):
            raise ValueError(reason)
        if view.overrun_movement_ended(unit):
            raise ValueError("This unit must stop after its overrun.")
        result = classify_ground_unit_movement(definition, active_face=view.effective_unit_face(unit))
        if result["status"] != "allowed":
            raise ValueError(result["explanation"])
        info = result["value"]
        kind = result["inputs"].get("unit_type") or definition.get("unit_type") or ""
        allowance, mode = view.counter_movement_allowance(unit)
        if info.get("is_rail_only"):
            # A Railway Engineer with R has six work MPs. Rail travel uses
            # the same allowance proportionally (14.B.6 and C16 p9).
            allowance = 6 * ground_supply_effects(view.ground_supply_status(unit))[0]
            mode = "Tactical"
            if kind != "Railway Engineer" and work:
                raise ValueError("This rail-only unit has no reviewed railway work capability.")
        elif work and unit.get("entrained"):
            raise ValueError("Detrain before spending ground MPs on railway work.")
        if work and mode != "Tactical":
            raise ValueError("Railway work needs Tactical Movement (R16a 7.D.2.b.iii, 7.D.2.c).")
        # Rail uses tactical MPs even when combined with a higher ground mode.
        # R16a 7.D.2.b.iv–v and c.ii, iv, printed p39 / PDF p41.
        available = (allowance - view.movement_points_spent(unit)) / MOVEMENT_MODE_MULTIPLIERS[mode]
        return unit, definition, info, kind, side, mode, available

    def preview(self, gauge, *, confirm_start=False):
        view = self.view
        unit, definition, info, kind, side, mode, available = self.counter()
        if gauge not in GAUGES:
            raise ValueError("Choose the gauge of the railway network being used.")
        national_gauge = NATIONAL_GAUGES.get(self.selected_nation())
        travel = unit.get("rail_travel", {})
        if unit.get("entrained") and travel.get("gauge", gauge) != gauge:
            raise ValueError("This counter is entrained on a different gauge. Detrain before changing trains.")
        if info.get("is_rail_only") and national_gauge and gauge != national_gauge:
            raise ValueError("This rail-only counter needs its country's correctly gauged railway.")
        prior_bank = travel["bank"] if unit.get("entrained") and travel.get("window") == view.movement_window() else 0
        rail_only = bool(info.get("is_rail_only"))
        rate = rail_points_per_mp(info["printed_ma"], rail_only)
        budget = available * rate / 6 if rail_only else (available // 1) * rate + prior_bank
        network = RailNetwork(view)
        start_owners, verified_start = network.start_owners()
        if not verified_start and not confirm_start:
            raise ValueError("Turn-start ownership is missing from history. Record a player ruling before previewing.")
        definitions = view.load_unit_definitions_lookup()
        enemies = view.enemy_ground_hexes(side, definitions)
        occupants = {}
        for resident in view.units.values():
            occupants.setdefault(resident["hex_key"], []).append(resident)
        origin = unit["hex_key"]
        issues, checked = set(), {}
        admin_context = {"definitions": definitions, "administrative_units": occupants}

        def permission(key):
            props = view.map_definitions.get(key, {})
            owner = view.hexes.get(key, {}).get("owner_side")
            if owner is None or start_owners.get(key, owner) is None:
                return "Friendly ownership now and at the start of the turn needs evidence."
            if owner != side or start_owners.get(key, owner) != side:
                return "Rail line was not friendly-owned at the start of the turn or is no longer friendly."
            if key in enemies:
                return "Enemy ground counter occupies the hex."
            if mode == "Administrative":
                proximity = view.administrative_enemy_proximity(key, side, admin_context)
                if proximity == "enemy":
                    return "Administrative Movement cannot pass adjacent to enemy forces."
                if proximity == "unknown":
                    return "Verify nearby counter allegiance for Administrative Movement."
            if (props.get("surface") not in ("Land", "Mixed land/water")
                    or not (terrain_component_verified(props) or network.onega_land(key))):
                return "Rail hex needs verified land-bearing terrain."
            return rail_influence_issue(view, key, side, definitions, occupants, moving_id=unit["unit_id"])

        def edges(key):
            for end, line in sorted(network.links.get(key, ())):
                if not network.reviewed(key, end):
                    issues.add((end, "Rail connection requires adjacent verified transport endpoints."))
                    continue
                if end not in checked:
                    checked[end] = permission(end)
                use = network.use(key, end, line)
                reason = checked[end] or use.movement
                if not reason and use.gauge != gauge:
                    reason = f"{use.gauge.title()} gauge. This route needs {gauge} gauge."
                if reason:
                    issues.add((end, reason))
                else:
                    yield end, line, use.movement_cost

        if initial := permission(origin):
            raise ValueError(initial)
        routes = rail_paths(origin, edges, budget)
        if stavka := stavka_constraint(view, unit["unit_id"]):
            for destination, (path, _, _) in tuple(routes.items()):
                if reason := stavka(path):
                    issues.add((destination, reason))
                    del routes[destination]
        stacking = unit_stacking_points(definition, active_face=view.effective_unit_face(unit))
        capacity = None
        if kind == "Railway Engineer" or rail_only:
            capacity = capacity_load(0, exempt=True)
        elif stacking["status"] == "allowed":
            value = stacking["value"]
            capacity = capacity_load(value["sp"] if isinstance(value, dict) else value,
                                     cavalry=info.get("is_cavalry"), semi_motorised=info.get("is_semi_motorised"),
                                     motorised=info.get("is_motorised"))
        return routes, sorted(issues), rate, prior_bank, rail_only, mode, capacity

    def move(self, destination, gauge, ruling, *, confirm_start=False):
        view = self.view
        routes, _, rate, prior_bank, rail_only, mode, capacity = self.preview(gauge, confirm_start=confirm_start)
        if destination not in routes:
            raise ValueError("The destination is outside the supported rail route. Refresh the preview.")
        if capacity is None:
            raise ValueError("Review the unit's stacking points before charging rail capacity.")
        unit = self.selected()
        path, lines, points = routes[destination]
        quote = self.assess_capacity(path, gauge, capacity)
        if quote["problems"]:
            raise ValueError("\n".join(quote["problems"]))
        mp, bank = rail_trip_cost(sum(points), rate, prior_bank, rail_only)
        mode_mp = mp * MOVEMENT_MODE_MULTIPLIERS[mode]
        after = self.spend(unit, mode, mode_mp)
        stack = stack_ids(view.units, destination)
        order = max((view.units[uid]["stack_order"] for uid in stack), default=-1) + 1
        after.update(hex_key=destination, stack_order=order, entrained=True,
                     rail_travel={"gauge": gauge, "window": view.movement_window(), "bank": bank,
                                  "networks": quote["journey"], "load_sp": str(capacity)})
        payload = {"path": path, "lines": lines, "points": points, "rate": rate, "rail_only": rail_only,
                   "gauge": gauge, "capacity_sp": str(capacity), "start_ruling": confirm_start,
                   "mode_mp": str(mode_mp)}
        payload.update({field: quote[field] for field in ("capacity_nation", "capacity_networks", "capacity_charges")})
        if quote["legacy_networks"]:
            payload["legacy_networks"] = quote["legacy_networks"]
        self.commit("rail_move", payload, f"{unit['name']} by rail to {view.mapped_hex_reference(destination)}",
                    mp, ruling, unit, after)

    def spend(self, unit, mode, mp):
        return {**unit, "ground_movement": {"window": self.view.movement_window(), "mode": mode,
                                           "spent": str(self.view.movement_points_spent(unit) + mp)}}

    def repair_yard(self, ruling):
        view, window = self.view, self.view.movement_window()
        unit, _, info, kind, side, mode, available = self.counter(work=True)
        site = view.selected_hex_key
        rail = RailNetwork(view)
        if (not ruling.strip() or unit["hex_key"] != site or view.hexes.get(site, {}).get("owner_side") != side
                or not yard_hits_remaining([entry["payload"] for entry in rail.entries if is_yard_work(entry)], site, window)):
            raise ValueError("Select a damaged friendly rail marshalling yard occupied by an eligible engineer.")
        rail_only = bool(info.get("is_rail_only"))
        allowance = available + view.movement_points_spent(unit)
        cost = yard_repair_cost(kind, rail_only, allowance)
        if available < cost:
            raise ValueError(f"The selected engineer needs {cost} Tactical MP to repair a yard hit.")
        after = self.spend(unit, mode, cost)
        change = {"unit_id": unit["unit_id"], "before": unit, "after": after}
        row = {"site": list(site), "window": window, "side": side, "repair_yard": True,
               "engineer": kind, "rail_only": rail_only, "allowance": str(allowance), "mp": str(cost),
               "ruling": ruling.strip(), "counter_changes": [change]}
        pixmap = face_pixmap(after, view.counter_project_dir)
        append_event(view.action_history, "yard_repair", row, f"Marshalling-yard hit repaired at {view.mapped_hex_reference(site)}")
        view.apply_combat_counter_snapshots([change], "after", {unit["unit_id"]: pixmap})
        view.stack_changed.emit()
        view.history_changed.emit()

    def repair_port(self, ruling, *, mp=None, reviewed_weather=None):
        view, window = self.view, self.view.movement_window()
        unit, _, info, kind, side, mode, available = self.counter(work=True)
        site = view.selected_hex_key
        from game.naval_task_groups import NavalTaskGroups
        if (not ruling.strip() or unit["hex_key"] != site or not NavalTaskGroups(view).verified_port(site, side)):
            raise ValueError("Select a verified friendly port occupied by the engineer and record repair evidence.")
        size = info.get("unit_size_symbol")
        weather = (view.evaluate_hex_weather(site).get("value") or {}).get("weather") or reviewed_weather
        rate = port_repair_rate(kind, size, weather)
        history = view.action_history
        ledger = port_damage_history(history["entries"][:history["cursor"]])
        outstanding, progress = ledger.repair_quote(site, window)
        if not outstanding:
            raise ValueError("This port has no hits awaiting repair.")
        required = (1 - progress) * rate
        amount = to_fraction(mp) if mp and str(mp).strip() else min(available // 1, required)
        if amount.denominator != 1 or not 1 <= amount <= min(available, required):
            raise ValueError(f"Contribute whole Tactical MPs. {required} MP at this engineer's rate completes the hit.")
        amount = int(amount)
        after = self.spend(unit, mode, amount)
        change = {"unit_id": unit["unit_id"], "before": unit, "after": after}
        row = {"site": list(site), "window": window, "side": side, "engineer": kind, "size": size,
               "allowance": str(available + view.movement_points_spent(unit)), "mp": amount, "rate": rate, "weather": weather,
               "ruling": ruling.strip(), "counter_changes": [change]}
        picture = face_pixmap(after, view.counter_project_dir)
        description = ("Port hit repaired for next Game Turn" if amount == required else "Port repair work contributed")
        append_event(history, "port_repair", row, f"{description} at {view.mapped_hex_reference(site)}")
        view.apply_combat_counter_snapshots([change], "after", {unit["unit_id"]: picture})
        view.stack_changed.emit()
        view.history_changed.emit()

    def work(self, operation, ruling, *, segment=None, gauge=None, bridge=None, cost=None, reviewed_weather=None):
        if operation == "yard_repair":
            return self.repair_yard(ruling)
        if operation == "port_repair":
            return self.repair_port(ruling, mp=cost, reviewed_weather=reviewed_weather)
        view = self.view
        if not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]:
            raise ValueError("Open a campaign and finish any map action before reviewing rail work.")
        key = view.selected_hex_key
        network = RailNetwork(view)
        if key not in view.hexes or not any(network.reviewed(key, end) for end, _ in network.links.get(key, ())):
            raise ValueError("Select a hex with an adjacent reviewed railway.")
        unit = after = None
        mp = Fraction(0)
        payload = {"operation": "break" if operation == "record_break" else operation}
        if operation in ("break", "record_break", "repair"):
            last = network.state.breaks.get(key)
            broken = network.state.hex_break(key)
            if operation == "repair" and (not last or last["operation"] != "break"):
                raise ValueError("Select a hex with an unrepaired rail break.")
            if operation != "repair" and last and last["operation"] == "break":
                raise ValueError(broken)
            payload["hex"] = key
        if operation in ("regauge", "bridge"):
            if not segment:
                raise ValueError("Select an adjoining rail line.")
            a, b, line = segment
            if (key not in (a, b) or (b, line) not in network.links.get(a, ()) or not network.reviewed(a, b)
                    or a not in view.hexes or b not in view.hexes):
                raise ValueError("The selected segment needs reviewed rail and campaign hexes at both ends.")
            payload["segment"] = rail_segment(a, b, line)
            if operation == "bridge":
                if network.crossing(a, b) != "river" or bridge not in BRIDGE_RULINGS:
                    raise ValueError("Review the waterway and bridge class before recording a rail crossing ruling.")
                payload["bridge"] = bridge
            else:
                use = network.use(a, b, line)
                if use.movement:
                    raise ValueError(use.movement)
                if view.hexes[b].get("owner_side") != phasing_side(view.turn_state) or view.hexes[a].get("owner_side") != phasing_side(view.turn_state):
                    raise ValueError("Regauging needs confirmed friendly ownership at both ends.")
                if gauge not in GAUGES or gauge == use.gauge:
                    raise ValueError("Choose a different gauge for the selected line.")
                national = NATIONAL_GAUGES.get(self.selected_nation())
                if national and national != gauge:
                    raise ValueError("Regauge the line to the engineer's national network gauge.")
                payload["gauge"] = gauge
        if operation in ("break", "repair", "regauge"):
            unit, _, info, kind, side, mode, available = self.counter(work=True)
            if unit["hex_key"] != key or view.hexes[key].get("owner_side") != side:
                raise ValueError("The working counter must occupy the selected friendly hex.")
            if operation == "break":
                if any(word in kind.casefold() for word in ("artillery", "mortar", "anti tank", "antiaircraft", "hq")):
                    raise ValueError("A non-artillery ground counter must spend the MP to break the line.")
                mp = Fraction(1)
            elif kind != "Railway Engineer":
                raise ValueError("Select a verified Railway Engineer for this operation.")
            elif operation == "repair":
                mp = Fraction(1, 2)
            else:
                if view.ground_supply_status(unit) not in ("General", "Offensive"):
                    raise ValueError("Confirm the railway engineer is in General Supply before regauging.")
                if any(view.get_hex_ezoi_level(end, side) != "None" for end in payload["segment"][:2]):
                    raise ValueError("Regauging needs confirmed freedom from enemy ZOI on the worked line.")
                known = {"germany": "1/4", "german": "1/4", "italy": "1", "italian": "1"}.get(self.selected_nation())
                mp = to_fraction(known or cost)
                if mp <= 0:
                    raise ValueError("Record the applicable positive P&E MP cost per hex.")
            if mp > available:
                raise ValueError("The selected counter has insufficient remaining MPs.")
            after = self.spend(unit, mode, mp)
        note = {"break": "Rail break", "record_break": "Reviewed rail break", "repair": "Rail break repaired",
                "regauge": f"Rail regauged to {gauge}", "bridge": "Rail bridge ruling"}[operation]
        self.commit("rail_work", payload, f"{note} at {view.mapped_hex_reference(key)}", mp, ruling, unit, after)

    def commit(self, kind, payload, title, mp, ruling, before, after):
        view = self.view
        payload.update(window=view.movement_window(), side=phasing_side(view.turn_state), mp=str(mp), ruling=ruling.strip())
        if before is not None:
            uid = before["unit_id"]
            change = {"unit_id": uid, "before": deepcopy(before), "after": deepcopy(after)}
            payload["counter_change"] = change
            pixmap = face_pixmap(after, view.counter_project_dir)
        append_event(view.action_history, kind, payload, title)
        if before is not None:
            view.selected_hex_key = after["hex_key"]
            view.apply_combat_counter_snapshots([change], "after", {uid: pixmap})
        view.stack_changed.emit()
        view.history_changed.emit()
