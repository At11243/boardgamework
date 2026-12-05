"""Read and commit railway actions through the campaign counter history."""

from copy import deepcopy
from fractions import Fraction
from itertools import pairwise

from counters.counter_faces import face_pixmap
from counters.counter_state import stack_ids
from game.action_history import append_event, ownership_changes
from game.soviet_politics import stavka_constraint
from maps.mapping_fields import reconcile_hexsides, terrain_component_verified
from rules.foundations import to_fraction
from rules.infrastructure_strike import port_damage_history, port_repair_rate
from rules.movement import MOVEMENT_MODE_MULTIPLIERS, classify_ground_unit_movement
from rules.opening_setup import opening_movement_restriction
from rules.port_capture import port_capture
from rules.rail import (BRIDGE_RULINGS, GAUGES, NATIONAL_GAUGES, RAIL_TYPES, RailState, player_window,
                        rail_paths, rail_points_per_mp, rail_segment, rail_trip_cost)
from rules.rail_capacity import (CAPACITY_EVENT, CAPTURED_SOVIET_RAIL, CHART_NETWORKS, INVADED_RAIL_NETWORK, INVADED_RAIL_YARD, RAIL_CITIES,
                                 SOVIET_RAIL_CAPTURE,
                                 CapacityLedger, capacity_load, charged_networks,
                                 compact_networks, extend_journey, invaded_yard_capacity, network_label, valid_network)
from rules.rail_marshalling import is_yard_work, yard_hits_remaining, yard_repair_cost
from rules.sides import nationality_key
from rules.soviet_northern_supply import ONEGA_CROSSINGS, ONEGA_RAIL, ONEGA_ROUTE, onega_project
from rules.soviet_rail import factory_engineer_assignment_issue
from rules.supply import ground_supply_effects
from rules.terminal_supply import TERMINAL_TRANSIT, quartermaster_movement_issue, terminal_faces, terminal_origin_lost
from rules.turn_sequence import phasing_side, unit_stacking_points


def resolve_terminal_transit_losses(view, phase):
    window, phasing = view.movement_window(), phasing_side(view.turn_state)
    history = view.action_history
    entries = history["entries"][:history["cursor"]]
    for uid, unit in list(view.units.items()):
        state = unit.get("terminal_transit")
        if not state:
            continue
        lost_origin = terminal_origin_lost(entries, uid, state)
        deadline = (phase == "movement_ground_and_air" and phasing == state["side"] and window[0] >= state["start_turn"] + 1)
        if not (lost_origin or deadline):
            continue
        reason = "Starting hex captured" if lost_origin else "Did not arrive or return by the second Ground Movement phase"
        changes = [{"unit_id": uid, "before": unit, "after": None}]
        append_event(history, TERMINAL_TRANSIT, {"operation": "lost", "side": state["side"], "window": window,
                     "ruling": f"{reason} under 15.K.1.a.ii.", "counter_changes": changes}, f"Lost ST · {unit['name']}")
        view.apply_combat_counter_snapshots(changes, "after", {})
        view.stack_changed.emit()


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
        self._engineered_loc = None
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
        edge, conflicts = reconcile_hexsides(*sides, ("waterway", "high_mountain", "escarpment"))
        if conflicts:
            return "pending"
        if edge.get("high_mountain") == "Present":
            return "prohibited"
        if edge.get("escarpment") != "None" or edge.get("high_mountain") != "None":
            return "pending"
        if edge.get("waterway") == "None":
            return "clear"
        if edge.get("waterway") in ("Minor River", "Major River", "Canal", "Wadi", "Narrow Strait"):
            return "river"
        return "pending"

    def use(self, a, b, kind, *, support_side=None):
        if (crossing := self.onega_crossing(a, b)) is not None and kind == ONEGA_RAIL:
            return self.state.use(a, b, kind, crossing=crossing, printed_bridge="intact")
        use = self.state.use(a, b, kind, crossing=self.crossing(a, b))
        if (support_side and use.supply == "Destroyed Soviet major bridge blocks the rail LOC."
                and self.engineered_loc(a, b, support_side)):
            from dataclasses import replace
            return replace(use, supply="")
        return use

    def engineered_loc(self, a, b, side):
        if self._engineered_loc is None:
            from game.engineer_support import live_engineer_support
            self._engineered_loc = {(row["side"], frozenset((tuple(row["site"]), tuple(row["end"])))): row
                                    for row in live_engineer_support(self.view, entries=self.entries,
                                                                     windows=self.state.turn_starts).values()
                                    if row["operation"] == "support_bridge_loc"}
        edge = frozenset((a, b))
        if self.state.bridge_condition(self.state.bridge_works.get(edge)) != "soviet_major":
            return None
        return self._engineered_loc.get((side, edge))

    def bridge_msr_loss(self, path, side):
        from rules.engineer_support import BRIDGE_MSR_LOSS
        loss = Fraction(0)
        for a, b in zip(path, path[1:]):
            if row := self.engineered_loc(a, b, side):
                weather = (self.view.evaluate_hex_weather(tuple(row["site"])).get("value") or {}).get("weather")
                if weather not in BRIDGE_MSR_LOSS:
                    return None
                loss += BRIDGE_MSR_LOSS[weather]
        return loss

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
        if network := ledger.invaded_network_at(site, gauge, side):
            return network
        if (assignment := ledger.assignments.get((site, gauge))) and assignment[1] == side:
            return assignment[0]
        nation = self.roster_id(self.view.map_definitions.get(site, {}).get("starting_nation"))
        if (side == "axis" and gauge == "broad" and nation == "ussr"
                and self.view.hexes.get(site, {}).get("owner_side") == "axis" and ledger.soviet_captures):
            return CAPTURED_SOVIET_RAIL
        if nation is None or self.view.campaign_identity().side(nation) != side:
            return None
        network = "ussr_on_map" if nation == "ussr" else nation
        if network in CHART_NETWORKS and CHART_NETWORKS[network][2] == gauge:
            return network
        return None

    def record_invaded_yard(self, invader, gauge, railhead, *, section="", ruling):
        view, site = self.view, self.view.selected_hex_key
        window, side = view.movement_window(), phasing_side(view.turn_state)
        if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
                or not ruling.strip()):
            raise ValueError("Review the captured yard during the owning Player Turn.")
        identity = view.campaign_identity()
        props = view.map_definitions.get(site, {})
        invaded = self.roster_id(view.starting_nationality(site))
        defender = "ussr_on_map" if invaded == "ussr" else invaded
        if (not invader or identity.side(invader) != side or invader == invaded or defender not in CHART_NETWORKS
                or defender == CAPTURED_SOVIET_RAIL):
            raise ValueError("Choose the invading nation and a yard in an opposing listed railway network.")
        if side == "axis" and defender == "ussr_on_map":
            raise ValueError("Use Captured Soviet Rail Capacity for the Axis in the USSR.")
        native_gauges = {chart[2] for name, chart in CHART_NETWORKS.items()
                         if chart[1] == invader and name != CAPTURED_SOVIET_RAIL}
        if gauge not in native_gauges:
            raise ValueError("Use the invading nation's applicable railway gauge.")
        city = (props.get("settlement") or {}).get("type")
        if "Verified" not in (props.get("review_status"), props.get("details_review_status")):
            raise ValueError("Verify the captured settlement and its marshalling yard.")
        amount = invaded_yard_capacity(city, defender)
        rail = RailNetwork(view)
        capture = port_capture(rail.entries, site)
        if not capture or capture[1] != side or capture[2] >= tuple(window[:2]):
            raise ValueError("Wait until the owning Player Turn after a durable capture.")
        if railhead is None or railhead == site:
            raise ValueError("Choose a different friendly railhead joined to this yard.")
        definitions = view.load_unit_definitions_lookup()
        enemies = view.enemy_ground_hexes(side, definitions)
        prior_owners, _ = rail.start_owners()
        occupants = {}
        for unit in view.units.values():
            occupants.setdefault(unit["hex_key"], []).append(unit)

        def open_site(key):
            owner = view.hexes.get(key, {}).get("owner_side")
            return (owner == side and prior_owners.get(key, owner) == side and key not in enemies
                    and not rail_influence_issue(view, key, side, definitions, occupants))

        def edges(key):
            if not open_site(key):
                return
            for end, kind in rail.links.get(key, ()):
                if rail.reviewed(key, end) and open_site(end):
                    use = rail.use(key, end, kind)
                    if not use.movement and use.gauge == gauge:
                        yield end, kind, 1

        route = rail_paths(railhead, edges, len(rail.links), destination=site).get(site)
        if not route:
            raise ValueError("Trace reviewed, turn-start friendly rail on the invader's gauge to the captured yard.")
        path = route[0]
        sites = [list(key) for key in path if self.roster_id(view.starting_nationality(key)) == invaded]
        nation = next(row["name"] for row in view.player_setup["nations"] if row["nation_id"] == invader)
        suffix = f" ({section.strip()})" if section.strip() else ""
        network = f"reviewed:{nation} in {network_label(defender)}{suffix}"
        row = {"side": side, "window": window, "capture_id": capture[0], "site": list(site), "city": city,
               "defender": defender, "invader": invader, "network": network, "gauge": gauge, "sites": sites,
               "path": [list(key) for key in path], "ruling": ruling.strip()}
        append_event(view.action_history, INVADED_RAIL_YARD, row,
                     f"{view.mapped_hex_reference(site)} railway yard · {amount} SP to {network_label(network)}")
        view.history_changed.emit()
        view.stack_changed.emit()
        return row

    def record_invaded_network(self, network, *, roster_confirmed, ruling):
        view = self.view
        if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
                or roster_confirmed is not True or not ruling.strip()):
            raise ValueError("Confirm the complete railway city roster and cite its evidence.")
        side, window = phasing_side(view.turn_state), view.movement_window()
        rail = RailNetwork(view)
        ledger = CapacityLedger(rail.entries)
        if network not in ledger.invaded_networks or ledger.identity[network][1] != side:
            raise ValueError("Choose a recorded invaded network belonging to the phasing side.")
        _, defender = ledger.invaded_networks[network]
        homeland = CHART_NETWORKS[defender][1]
        cities = sorted(site for site, props in view.map_definitions.items()
                        if (props.get("settlement") or {}).get("type") in RAIL_CITIES
                        and self.roster_id(view.starting_nationality(site)) == homeland
                        and rail.links.get(site))
        if not cities:
            raise ValueError("Review at least one railway city before confirming the network's capture.")
        yards = [ledger.invaded_yards.get(site) for site in cities]
        if any(not yard or yard["network"] != network for yard in yards):
            raise ValueError("Review each railway city's capture before transferring the whole network.")
        gauge = ledger.identity[network][0]
        heads = {tuple(yard["path"][0]) for yard in yards}
        if len(heads) != 1:
            raise ValueError("Review one connected railhead for all the captured network's cities.")
        head = next(iter(heads))
        for yard in yards:
            path = list(map(tuple, yard["path"]))
            if (path[0] != head or any(view.hexes.get(key, {}).get("owner_side") != side for key in path)
                    or any(not any(end == second and rail.reviewed(first, second)
                                   and not (use := rail.use(first, second, kind)).movement and use.gauge == gauge
                                   for end, kind in rail.links.get(first, ())) for first, second in pairwise(path))):
                raise ValueError("Every captured city needs a working friendly railway from the common railhead.")
        row = {"side": side, "window": window, "network": network, "defender": defender, "cities": list(map(list, cities)),
               "ruling": ruling.strip()}
        append_event(view.action_history, INVADED_RAIL_NETWORK, row,
                     f"{network_label(network)} · full {CHART_NETWORKS[defender][3]} SP railway capacity")
        view.history_changed.emit()
        view.stack_changed.emit()
        return row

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
            owner = view.campaign_identity().side(chart[1])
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
        if grant_access and view.campaign_identity().side(access) != side:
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

    def counter(self, *, work=False, demolition=False):
        from game.movement_sequence import pursuit_ground_issue

        view = self.view
        phase = view.movement_window()[2]
        pursuit = demolition and phase == "pursuit_movement"
        if pursuit and (reason := pursuit_ground_issue(view)):
            raise ValueError(reason)
        if not view.board_records or view.history_blocked() or phase != "movement_ground_and_air" and not pursuit:
            raise ValueError("Select and operate a ground counter during its owning Movement Phase.")
        unit = self.selected()
        from game.resource_logistics import qm_freight_issue

        if reason := qm_freight_issue(view, unit, "Rail"):
            raise ValueError(reason)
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
        face = view.effective_unit_face(unit)
        if reason := quartermaster_movement_issue(unit, definition, face):
            raise ValueError(reason)
        ratings = definition.get("ground", {}).get(face, {})
        kind = ratings.get("unit_type_override") or definition.get("unit_type")
        if kind == "Supply Terminal":
            if work or pursuit or unit.get("terminal_emplacement") or (ratings.get("printed_rating") or "").strip().upper() != "ST":
                raise ValueError("Rail relocation requires the terminal's transport face during Ground Movement (15.K.1).")
            # 7.F.2.a uses the R row for cargo with no printed movement rating.
            return unit, definition, {"is_rail_only": True, "printed_ma": "0"}, kind, side, "Tactical", (
                6 - view.movement_points_spent(unit))
        result = classify_ground_unit_movement(definition, active_face=face)
        if result["status"] != "allowed":
            raise ValueError(result["explanation"])
        info = result["value"]
        kind = result["inputs"].get("unit_type") or definition.get("unit_type") or ""
        allowance, mode = view.counter_movement_allowance(unit)
        if pursuit:
            if info.get("is_rail_only"):
                raise ValueError("A rail-only engineer has no ground Pursuit MP to spend.")
            if not view.committed_movement(unit):
                allowance = view.pursuit_allowance_for_unit(unit, definition)
                allowance = allowance["value"]["movement_points"] if allowance["status"] == "allowed" else 0
                mode = "Pursuit"
        if info.get("is_rail_only"):
            # A Railway Engineer with R has six work MPs. Rail travel uses
            # the same allowance proportionally (14.B.6 and C16 p9).
            allowance = 6 * ground_supply_effects(view.ground_supply_status(unit))[0]
            mode = "Tactical"
            if kind != "Railway Engineer" and work:
                raise ValueError("This rail-only unit has no reviewed railway work capability.")
        elif work and unit.get("entrained"):
            raise ValueError("Detrain before spending ground MPs on railway work.")
        if work and mode not in (("Tactical", "Pursuit", "Road Pursuit") if pursuit else ("Tactical",)):
            raise ValueError("Railway work needs Tactical Movement (R16a 7.D.2.b.iii, 7.D.2.c).")
        # Rail uses tactical MPs even when combined with a higher ground mode.
        # R16a 7.D.2.b.iv–v and c.ii, iv, printed p39 / PDF p41.
        available = (allowance - view.movement_points_spent(unit)) / MOVEMENT_MODE_MULTIPLIERS.get(mode, 1)
        if pursuit and mode == "Road Pursuit":
            ordinary = view.pursuit_allowance_for_unit(unit, definition)
            limit = ordinary["value"]["movement_points"] if ordinary["status"] == "allowed" else 0
            available = min(available, limit - view.movement_points_spent(unit))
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
        if info.get("is_rail_only") and kind != "Supply Terminal" and national_gauge and gauge != national_gauge:
            raise ValueError("This rail-only counter needs its country's correctly gauged railway.")
        prior_bank = travel["bank"] if unit.get("entrained") and travel.get("window") == view.movement_window() else 0
        rail_only = bool(info.get("is_rail_only"))
        rate = rail_points_per_mp(info["printed_ma"], rail_only)
        budget = available * rate / 6 if rail_only else (available // 1) * rate + prior_bank
        network = RailNetwork(view)
        from game.interdiction import zone_levels
        from rules.interdiction import BAI_RAIL_COST

        bai = zone_levels(view)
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
        identity = view.campaign_identity()
        nation = identity.nation_id(definition.get("nationality"))
        if issue := identity.control_issue(nation):
            raise ValueError(issue)

        def permission(key):
            if view.territorial_access(nation, key, "ground", identity=identity) == "blocked":
                return "Neutral territory requires reviewed transit permission (R16a 2.F.3)."
            props = view.map_definitions.get(key, {})
            owner = view.hexes.get(key, {}).get("owner_side")
            if owner is None or start_owners.get(key, owner) is None:
                return "Friendly ownership now and at the start of the turn needs evidence."
            if owner != side or start_owners.get(key, owner) != side:
                return "Rail line was not friendly-owned at the start of the turn or is no longer friendly."
            if key in enemies:
                return "Enemy ground counter occupies the hex."
            if mode == "Administrative":
                if issue := view.administrative_site_issue(key, side, admin_context):
                    return issue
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
                    yield end, line, use.movement_cost + BAI_RAIL_COST[bai.get(end, 0)]

        if initial := permission(origin):
            raise ValueError(initial)
        routes = rail_paths(origin, edges, budget)
        if stavka := stavka_constraint(view, unit["unit_id"]):
            for destination, (path, _, _) in tuple(routes.items()):
                if reason := stavka(path):
                    issues.add((destination, reason))
                    del routes[destination]
        stacking = unit_stacking_points(definition, active_face=view.effective_unit_face(unit), for_transport=True, unit=unit)
        capacity = None
        if kind == "Supply Terminal":
            capacity = Fraction(10)  # R16a 15.K.1.b. Ground stacking is a separate calculation.
        elif kind == "Railway Engineer" or rail_only:
            capacity = capacity_load(0, exempt=True)
        elif stacking["status"] == "allowed":
            value = stacking["value"]
            capacity = capacity_load(value["sp"] if isinstance(value, dict) else value,
                                     cavalry=info.get("is_cavalry"), semi_motorised=info.get("is_semi_motorised"),
                                     motorised=info.get("is_motorised"))
        return routes, sorted(issues), rate, prior_bank, rail_only, mode, capacity

    def move(self, destination, gauge, ruling, *, confirm_start=False):
        view = self.view
        if (self.selected() or {}).get("terminal_transit"):
            raise ValueError("Finish the two-turn terminal relocation through the dedicated rail action.")
        routes, _, rate, prior_bank, rail_only, mode, capacity = self.preview(gauge, confirm_start=confirm_start)
        if destination not in routes:
            raise ValueError("The destination is outside the supported rail route. Refresh the preview.")
        if capacity is None:
            raise ValueError("Review the unit's stacking points before charging rail capacity.")
        unit = self.selected()
        path, lines, points = routes[destination]
        from game.interdiction import zone_levels

        bai = zone_levels(view)
        bai_levels = [bai.get(site, 0) for site in path[1:]]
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
        if any(bai_levels):
            payload["bai_levels"] = bai_levels
        if quote["legacy_networks"]:
            payload["legacy_networks"] = quote["legacy_networks"]
        self.commit("rail_move", payload, f"{unit['name']} by rail to {view.mapped_hex_reference(destination)}",
                    mp, ruling, unit, after)

    def terminal_quote(self, destination, gauge, *, confirm_start=False):
        view, unit = self.view, self.selected()
        window, side = view.movement_window(), phasing_side(view.turn_state)
        definition = view.load_unit_definitions_lookup().get((unit or {}).get("type_id"), {})
        if (not unit or view.history_blocked() or window[2] != "movement_ground_and_air"
                or view.campaign_unit_side(definition) != side
                or not (transport_face := terminal_faces(definition).get("ST"))
                or transport_face != view.effective_unit_face(unit)
                or unit.get("entrained") or unit.get("terminal_emplacement") or gauge not in GAUGES):
            raise ValueError("Select a packed, friendly Supply Terminal in the owning Ground Movement phase.")
        state, origin = unit.get("terminal_transit"), unit["hex_key"]
        history = RailNetwork(view).entries
        if state:
            if terminal_origin_lost(history, unit["unit_id"], state):
                raise ValueError("The starting hex was captured. The terminal is lost under 15.K.1.a.ii.")
            if window[0] != state["start_turn"] + 1 or gauge != state["gauge"]:
                raise ValueError("Finish the relocation next Game Turn on its recorded gauge.")
            if destination not in (origin, tuple(state["destination"])):
                raise ValueError("Choose the recorded destination or return to the starting hex.")
        if state and destination == origin:
            path = (origin,)
        else:
            routes, *_ = self.preview(gauge, confirm_start=confirm_start)
            if destination not in routes:
                raise ValueError("The terminal needs a verified route to its chosen destination.")
            path = routes[destination][0]
        if view.hexes.get(origin, {}).get("owner_side") != side:
            raise ValueError("The starting hex must still be friendly owned.")
        quote = self.assess_capacity(path, gauge, Fraction(5))
        if quote["problems"]:
            raise ValueError("\n".join(quote["problems"]))
        if not state and not any(limit is not None and 5 <= limit < 10 and debit for _, limit, _, debit in quote["rows"]):
            raise ValueError("Use an ordinary 10-SP move unless the route's rated capacity is at least 5 and below 10 SP.")
        return path, quote, "start" if state is None else "return" if destination == origin else "arrive"

    def relocate_terminal(self, destination, gauge, ruling, *, confirm_start=False):
        view, unit = self.view, self.selected()
        path, quote, operation = self.terminal_quote(destination, gauge, confirm_start=confirm_start)
        window, side = view.movement_window(), phasing_side(view.turn_state)
        after = dict(unit)
        if operation == "start":
            after["terminal_transit"] = {"origin": list(unit["hex_key"]), "destination": list(destination),
                                         "start_turn": window[0], "side": side, "gauge": gauge}
        else:
            after.pop("terminal_transit")
            if operation == "arrive":
                after["hex_key"] = destination
                after["stack_order"] = 1 + max((other["stack_order"] for other in view.units.values()
                                                 if other["hex_key"] == destination), default=-1)
        change = {"unit_id": unit["unit_id"], "before": unit, "after": after}
        row = {"operation": operation, "window": window, "side": side, "path": [list(site) for site in path],
               "gauge": gauge, "capacity_sp": "5", "ruling": ruling.strip(), "counter_changes": [change]}
        row.update({key: quote[key] for key in ("capacity_nation", "capacity_networks", "capacity_charges")})
        label = {"start": "Started two-turn ST relocation", "arrive": "Completed ST relocation", "return": "Returned ST to starting hex"}[operation]
        pixmap = face_pixmap(after, view.counter_project_dir)
        append_event(view.action_history, TERMINAL_TRANSIT, row, label)
        view.apply_combat_counter_snapshots([change], "after", {unit["unit_id"]: pixmap})
        view.stack_changed.emit()
        view.history_changed.emit()
        return label

    def spend(self, unit, mode, mp):
        return {**unit, "ground_movement": {"window": self.view.movement_window(), "mode": mode,
                                           "spent": str(self.view.movement_points_spent(unit) + mp)}}

    def repair_yard(self, ruling, *, reviewed_weather=None, bai_level=0):
        from game.interdiction import local_level
        from rules.engineering import engineering_bai_cost
        view, window = self.view, self.view.movement_window()
        unit, _, info, kind, side, mode, available = self.counter(work=True)
        site = view.selected_hex_key
        bai_level = local_level(view, site, bai_level)
        rail = RailNetwork(view)
        if (not ruling.strip() or unit["hex_key"] != site or view.hexes.get(site, {}).get("owner_side") != side
                or not yard_hits_remaining([entry["payload"] for entry in rail.entries if is_yard_work(entry)], site, window)):
            raise ValueError("Select a damaged friendly rail marshalling yard occupied by an eligible engineer.")
        rail_only = bool(info.get("is_rail_only"))
        allowance = available + view.movement_points_spent(unit)
        weather = (view.evaluate_hex_weather(site).get("value") or {}).get("weather") or reviewed_weather
        cost = yard_repair_cost(kind, rail_only, allowance) * (2 if weather == "S" else 1) + engineering_bai_cost(bai_level)
        if available < cost:
            raise ValueError(f"The selected engineer needs {cost} Tactical MP to repair a yard hit.")
        after = self.spend(unit, mode, cost)
        change = {"unit_id": unit["unit_id"], "before": unit, "after": after}
        row = {"site": list(site), "window": window, "side": side, "repair_yard": True,
               "engineer": kind, "rail_only": rail_only, "allowance": str(allowance), "mp": str(cost),
               "ruling": ruling.strip(), "counter_changes": [change], "weather": weather, "bai_level": bai_level}
        pixmap = face_pixmap(after, view.counter_project_dir)
        append_event(view.action_history, "yard_repair", row, f"Marshalling-yard hit repaired at {view.mapped_hex_reference(site)}")
        view.apply_combat_counter_snapshots([change], "after", {unit["unit_id"]: pixmap})
        view.stack_changed.emit()
        view.history_changed.emit()

    def repair_port(self, ruling, *, mp=None, reviewed_weather=None, bai_level=0):
        from game.interdiction import local_level
        from rules.engineering import engineering_bai_cost
        view, window = self.view, self.view.movement_window()
        unit, _, info, kind, side, mode, available = self.counter(work=True)
        site = view.selected_hex_key
        bai_level = local_level(view, site, bai_level)
        from game.naval_task_groups import NavalTaskGroups
        if (not ruling.strip() or unit["hex_key"] != site or not NavalTaskGroups(view).verified_port(site, side)):
            raise ValueError("Select a verified friendly port occupied by the engineer and record repair evidence.")
        size = info.get("unit_size_symbol")
        weather = (view.evaluate_hex_weather(site).get("value") or {}).get("weather") or reviewed_weather
        rate = port_repair_rate(kind, size, weather) + engineering_bai_cost(bai_level)
        history = view.action_history
        ledger = port_damage_history(history["entries"][:history["cursor"]])
        outstanding, progress = ledger.repair_quote(site, window)
        if not outstanding:
            raise ValueError("This port has no hits awaiting repair.")
        required = (1 - progress) * rate
        amount = to_fraction(mp) if mp and str(mp).strip() else min(available, required)
        if not 1 <= amount <= min(available, required):
            raise ValueError(f"Contribute at least one Tactical MP. {required} MP at this engineer's rate completes the hit.")
        after = self.spend(unit, mode, amount)
        change = {"unit_id": unit["unit_id"], "before": unit, "after": after}
        row = {"site": list(site), "window": window, "side": side, "engineer": kind, "size": size,
               "allowance": str(available + view.movement_points_spent(unit)), "mp": str(amount), "rate": str(rate),
               "weather": weather, "bai_level": bai_level,
               "ruling": ruling.strip(), "counter_changes": [change]}
        picture = face_pixmap(after, view.counter_project_dir)
        description = ("Port hit repaired for next Game Turn" if amount == required else "Port repair work contributed")
        append_event(history, "port_repair", row, f"{description} at {view.mapped_hex_reference(site)}")
        view.apply_combat_counter_snapshots([change], "after", {unit["unit_id"]: picture})
        view.stack_changed.emit()
        view.history_changed.emit()

    def work(self, operation, ruling, *, segment=None, gauge=None, bridge=None, cost=None, reviewed_weather=None, bai_level=0):
        from game.interdiction import local_level
        from rules.engineering import engineering_bai_cost
        bai_level = local_level(self.view, self.view.selected_hex_key, bai_level)
        bai = engineering_bai_cost(bai_level)
        if operation == "yard_repair":
            return self.repair_yard(ruling, reviewed_weather=reviewed_weather, bai_level=bai_level)
        if operation == "port_repair":
            return self.repair_port(ruling, mp=cost, reviewed_weather=reviewed_weather, bai_level=bai_level)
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
            unit, _, info, kind, side, mode, available = self.counter(work=True, demolition=operation == "break")
            if unit["hex_key"] != key or view.hexes[key].get("owner_side") != side:
                raise ValueError("The working counter must occupy the selected friendly hex.")
            if operation == "break":
                if any(word in kind.casefold() for word in ("artillery", "mortar", "anti tank", "antiaircraft", "hq")):
                    raise ValueError("A non-artillery ground counter must spend the MP to break the line.")
                mp = Fraction(1)
            elif operation == "repair":
                rates = {"Railway Engineer": Fraction(1, 4), "Construction Engineer": Fraction(1, 2),
                         "Combat Engineer": Fraction(1, 2)}
                if kind not in rates:
                    raise ValueError("Select a verified railway or construction-capable engineer.")
                findings = view.evaluate_hex_weather(key).get("value") or {}
                weather = findings.get("weather") or reviewed_weather
                mud = findings.get("mud") is True
                mp = rates[kind] * (2 if weather == "S" else 1) * (2 if mud else 1) + bai
                payload.update(repair_engineer=kind, repair_weather=weather, repair_mud=mud, bai_level=bai_level)
            else:
                if kind != "Railway Engineer":
                    raise ValueError("Select a verified Railway Engineer for regauging.")
                if view.ground_supply_status(unit) not in ("General", "Offensive"):
                    raise ValueError("Confirm the railway engineer is in General Supply before regauging.")
                if any(view.get_hex_ezoi_level(end, side) != "None" for end in payload["segment"][:2]):
                    raise ValueError("Regauging needs confirmed freedom from enemy ZOI on the worked line.")
                known = {"germany": "1/4", "german": "1/4", "italy": "1", "italian": "1"}.get(self.selected_nation())
                mp = to_fraction(known or cost)
                if mp <= 0:
                    raise ValueError("Record the applicable positive P&E MP cost per hex.")
                mp += bai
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
