"""Air Return assignments and release of the actual transport counters."""

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.air_transfer import AirMission, winter_air_issue
from game.airbases import (AirbaseOperations, airbase_access_issue, available_engineered_air_capacity, floatplane_base,
                           installed_air_qm_capacity)
from game.supply_graph import SupplyGraph
from game.turn_handoff import AirRecovery
from rules.air_operations import aircraft_wing_size, basic_transfer_range
from rules.air_quartermaster import AIR_QM_ASSIGNMENT, AIR_QM_COMBAT, assignment_ratings, held_by, holding_location
from rules.foundations import to_fraction
from rules.sides import nationality_key
from rules.terminal_supply import printed_qm_capacities
from rules.turn_handoff import AIR_RETURN
from rules.turn_sequence import phasing_side


def assignment_for(view, marker):
    history = view.action_history
    return next((entry["payload"] for entry in reversed(history["entries"][:history["cursor"]])
                 if entry["kind"] == AIR_QM_ASSIGNMENT and entry["payload"]["marker"] == marker), None)


def assigned_lift(view, marker, assignment):
    if (assignment["operation"] != "form" or view.turn_state["game_turn"] <= assignment["window"][0]
            or tuple(assignment["site"]) != view.units[marker]["hex_key"]):
        return 0
    history = view.action_history
    lost = {}
    for entry in reversed(history["entries"][:history["cursor"]]):
        if entry["kind"] == AIR_QM_ASSIGNMENT and entry["payload"]["marker"] == marker:
            break
        if entry["kind"] in AIR_QM_COMBAT and entry["payload"]["marker"] == marker:
            for uid, outcome in entry["payload"]["losses"].items():
                lost.setdefault(uid, outcome["lift"])
    return sum(to_fraction(lost.get(uid, capacity)) for uid, capacity in assignment["lift"].items()
               if held_by(view.units.get(uid, {}), marker))


def runway_reservation(view, site, capacity=None):
    """Share the usable runway using lift before transport efficiency and range."""
    reserved = 0
    seen = set()
    history = view.action_history
    for entry in reversed(history["entries"][:history["cursor"]]):
        if entry["kind"] != AIR_QM_ASSIGNMENT:
            continue
        row = entry["payload"]
        uid = row["marker"]
        if uid in seen:
            continue
        seen.add(uid)
        unit = view.units.get(uid)
        if unit is not None and unit["hex_key"] == site and (lift := assigned_lift(view, uid, row)):
            definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
            if view.hexes.get(site, {}).get("owner_side") == view.campaign_unit_side(definition, unit):
                reserved += min((lift, *printed_qm_capacities(definition.get("ground", {}))))
    return min(reserved, capacity) if capacity is not None else reserved


class AirQuartermasters:
    def __init__(self, view):
        self.view = view
        self.definitions = view.load_unit_definitions_lookup()
        self.air = AirMission(view)

    def markers(self):
        side = phasing_side(self.view.turn_state)
        for uid, unit in self.view.units.items():
            definition = self.definitions.get(unit["type_id"], {})
            if (definition.get("review_status") == "Verified" and definition.get("unit_type") == "Air Quarter Master"
                    and self.view.campaign_unit_side(definition, unit) == side
                    and (unit["hex_key"] is not None or held_by(unit, uid)) and not unit.get("entrained")):
                yield uid

    def sites(self, marker, *, crossing=None, ruling=""):
        from game.air_qm_supply import AirQuartermasterSupply

        location = self.view.units[marker]["hex_key"]
        side = phasing_side(self.view.turn_state)
        graph = SupplyGraph(self.view, marker)
        supply = AirQuartermasterSupply(graph)
        assignment = assignment_for(self.view, marker)
        formed = assignment and assignment["operation"] == "form"
        return {site: base for site, base in self.air.airbases().items()
                if (location is None or location == site) and self.air.friendly_owned(site, side)
                and not graph.air_qm_base_issue(site)
                and (formed or supply.site_can_form(site, crossing=crossing, ruling=ruling))}

    def candidates(self, marker, site):
        definition = self.definitions[self.view.units[marker]["type_id"]]
        nation = nationality_key(definition.get("nationality") or "")
        reach = SupplyGraph.printed_movement(definition.get("ground", {}))
        pending = AirRecovery(self.view).pending()
        side = phasing_side(self.view.turn_state)
        for uid, unit in self.view.units.items():
            aircraft = self.definitions.get(unit["type_id"], {})
            base = unit.get("air_base") or {}
            if (unit["hex_key"] != site or tuple(base.get("hex_key") or ()) != site or uid in pending
                    or unit.get("mission") or self.view.turn_state["game_turn"] < unit.get("air_escape_until", 0)
                    or aircraft.get("review_status") != "Verified" or aircraft.get("counter_category") != "Air unit"
                    or nationality_key(aircraft.get("nationality") or "") != nation
                    or self.view.campaign_unit_side(aircraft, unit) != side):
                continue
            face = self.view.effective_unit_face(unit)
            try:
                aircraft_reach, capacity = assignment_ratings(aircraft, face)
            except ValueError:
                continue
            if aircraft_reach >= reach:
                yield uid, capacity

    def runway_roster(self, site, side):
        pending = AirRecovery(self.view).pending()
        for uid, unit in self.view.units.items():
            if (unit["hex_key"] != site or uid in pending
                    or tuple((unit.get("air_base") or {}).get("hex_key") or ()) != site):
                continue
            definition = self.definitions.get(unit["type_id"], {})
            if self.view.campaign_unit_side(definition, unit) != side:
                continue
            face = self.view.effective_unit_face(unit)
            if definition.get("review_status") != "Verified" or (wings := aircraft_wing_size(definition, face)) is None:
                raise ValueError(f"Review the based aircraft face and size for {unit['name']}.")
            ratings = definition.get("aircraft", {}).get(face, {})
            if not floatplane_base(self.view, site, ratings)[1]:
                yield uid, wings

    def transfer_options(self, uid, site, side, wings, incoming):
        view = self.view
        state = AirbaseOperations(view, site).initial()
        if not state or not available_engineered_air_capacity(view, site, state):
            return {}
        unit = view.units[uid]
        definition = self.definitions[unit["type_id"]]
        face = view.effective_unit_face(unit)
        ratings = definition["aircraft"][face]
        try:
            reach = basic_transfer_range(definition, face)
        except ValueError:
            return {}
        candidates = {}
        for destination, base in self.air.airbases().items():
            if (destination == site or not self.air.friendly_owned(destination, side)
                    or winter_air_issue(view, destination, definition, face)
                    or self.air.landing_issue(destination, side, ratings, unit)):
                continue
            state = AirbaseOperations(view, destination).initial()
            if not state:
                continue
            capacity = available_engineered_air_capacity(view, destination, state)
            reserved = runway_reservation(view, destination, capacity)
            resident = sum(size for _, size in self.runway_roster(destination, side))
            if capacity >= reserved + resident + incoming.get(destination, 0) + wings:
                candidates[destination] = base
        distances = self.air.flight_distances(site, candidates, reach, (unit,))
        return {destination: (candidates[destination], distance, reach) for destination, distance in distances.items()}

    def displacement(self, marker, site, aircraft):
        view = self.view
        capacity = installed_air_qm_capacity(AirbaseOperations(view, site).initial())
        if not capacity:
            raise ValueError("The Air Quartermaster needs an existing airbase with a reviewed installed capacity.")
        definition = self.definitions[view.units[marker]["type_id"]]
        eligible = dict(self.candidates(marker, site))
        assigned = sum(eligible[uid] for uid in aircraft)
        reserved = min((assigned, *printed_qm_capacities(definition.get("ground", {})), capacity))
        side = phasing_side(view.turn_state)
        residents = {uid: wings for uid, wings in self.runway_roster(site, side) if uid not in aircraft}
        return residents, capacity - reserved

    def record(self, marker, site, *, aircraft=(), release=False, destinations=None, ruling, crossing=None):
        from game.air_qm_supply import AirQuartermasterSupply

        view = self.view
        window = view.movement_window()
        if window[2] != AIR_RETURN or view.history_blocked() or marker not in self.markers() or not ruling.strip():
            raise ValueError("Select a phasing Air Quartermaster and review the assignment during Air Return.")
        assignment = assignment_for(view, marker)
        formed = bool(assignment and assignment["operation"] == "form")
        unit = view.units[marker]
        if release != formed:
            raise ValueError("Release the current roster first." if formed else "This Air Quartermaster has no assigned roster.")
        if crossing and (release or len(crossing) != 1):
            raise ValueError("Choose one River Quartermaster crossing when forming the Air Quartermaster.")
        if site not in self.sites(marker, crossing=crossing, ruling=ruling):
            raise ValueError("Choose a friendly Air Quartermaster airbase with eligible terrain, city and supply access.")
        access = None
        if not release:
            supply = AirQuartermasterSupply(SupplyGraph(view, marker))
            if crossing or not supply.nearby_connection(site):
                access = supply.formation_feeders(site, crossing=crossing, ruling=ruling)
                if access is None:
                    raise ValueError("The reviewed Quartermaster route no longer reaches this base.")
        state = AirbaseOperations(view, site).initial()
        if not installed_air_qm_capacity(state):
            raise ValueError("The Air Quartermaster needs an existing airbase with a reviewed installed capacity.")
        base = self.air.airbases()[site]
        side = phasing_side(view.turn_state)
        holding = holding_location(marker, unit["name"] + " holding box")
        stack_order = max((other["stack_order"] for other in view.units.values() if other["hex_key"] == site), default=-1) + 1
        if release:
            if tuple(assignment["site"]) != site:
                raise ValueError("Release the assigned aircraft at their recorded base.")
            lift = {uid: capacity for uid, capacity in assignment["lift"].items() if held_by(view.units.get(uid, {}), marker)}
            marker_after = {**unit, "hex_key": None, "off_map_location": holding}
        else:
            eligible = dict(self.candidates(marker, site))
            if not aircraft or len(set(aircraft)) != len(aircraft) or any(uid not in eligible for uid in aircraft):
                raise ValueError("Choose distinct verified transports based here with at least the Quartermaster's printed range.")
            if any(other != marker and (previous := assignment_for(view, other))
                   and previous["operation"] == "form" and tuple(previous["site"]) == site
                   for other in self.markers()):
                raise ValueError("This base already has an assigned Air Quartermaster.")
            lift = {uid: str(eligible[uid]) for uid in aircraft}
            marker_after = {**unit, "hex_key": site}
            if unit["hex_key"] is None:
                marker_after["stack_order"] = stack_order
            marker_after.pop("off_map_location", None)
        changes = [{"unit_id": marker, "before": unit, "after": marker_after}]
        for index, uid in enumerate(lift, start=stack_order + 1):
            before = view.units[uid]
            if release:
                definition = self.definitions[before["type_id"]]
                face = view.effective_unit_face(before)
                ratings = definition["aircraft"][face]
                floatplane_issue, water = floatplane_base(view, site, ratings, incoming=before)
                if issue := (winter_air_issue(view, site, definition, face) or floatplane_issue
                             or airbase_access_issue(view, site, side, landing=True, water=water)):
                    raise ValueError(issue)
                after = {**before, "hex_key": site, "air_base": base, "stack_order": index}
                after.pop("off_map_location", None)
            else:
                after = {**before, "hex_key": None, "off_map_location": holding, "air_base": None}
            changes.append({"unit_id": uid, "before": before, "after": after})
        payload = {"window": window, "site": list(site), "side": side, "marker": marker, "lift": lift,
                   "operation": "release" if release else "form", "ruling": ruling.strip(), "counter_changes": changes}
        if access:
            nation, source, chain, approach, transfers = access
            if approach or transfers:
                first = approach or next(iter(transfers.values()))
                rail = {key: first[key] for key in ("path", "network", "gauge")}
                payload["regional_rail_access"] = {**rail, "nation": nation, "source": list(source), "feeders": list(chain)}
                if transfers:
                    payload["regional_rail_access"]["handoffs"] = list(transfers.values())
            if crossing:
                water_qm, water = next(iter(crossing.items()))
                payload["river_access"] = {"nation": nation, "source": list(source), "feeders": list(chain),
                                           "water_qm": water_qm, "water_link": list(map(list, water))}
        if not release:
            residents, room = self.displacement(marker, site, aircraft)
            destinations = destinations or {}
            staying = sum(size for uid, size in residents.items() if uid not in destinations)
            if set(destinations) - residents.keys() or staying > room:
                raise ValueError(f"Review transfers or EFT for excess aircraft. The base has {room} wings of remaining runway capacity.")
            if any(staying + residents[uid] <= room for uid in destinations):
                raise ValueError("Displace only the aircraft needed to bring the base within its runway capacity.")
            if destinations:
                incoming = {}
                displaced = {}
                for uid, destination in sorted(destinations.items(), key=lambda choice: choice[1] is None):
                    before = view.units[uid]
                    options = self.transfer_options(uid, site, side, residents[uid], incoming)
                    if destination is None:
                        if options:
                            raise ValueError(f"{before['name']} can transfer to a friendly base and cannot go to EFT.")
                        after = None
                        displaced[uid] = {"disposition": "EFT", "combat_credit": False}
                    else:
                        if destination not in options:
                            raise ValueError(f"Choose a legal destination with space for {before['name']}.")
                        base, distance, reach = options[destination]
                        order = max((unit["stack_order"] for unit in view.units.values() if unit["hex_key"] == destination), default=-1)
                        order += 1 + sum(row.get("site") == list(destination) for row in displaced.values())
                        after = {**before, "hex_key": destination, "air_base": base, "stack_order": order,
                                 "last_air_mission": {"kind": "transfer", "player_turn": window[:2]}}
                        incoming[destination] = incoming.get(destination, 0) + residents[uid]
                        displaced[uid] = {"site": list(destination), "distance": distance, "range": str(reach)}
                    changes.append({"unit_id": uid, "before": before, "after": after})
                payload["displaced"] = displaced
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                   for change in changes if change["after"] and change["after"]["hex_key"] is not None}
        action = "Released" if release else "Assigned"
        append_event(view.action_history, AIR_QM_ASSIGNMENT, payload, f"{action} {len(lift)} transports · {unit['name']}")
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
        return payload
