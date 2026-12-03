"""Reviewed surface task groups with per-segment movement and cruising fuel."""
from copy import deepcopy
from uuid import uuid4

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.naval_routes import NavalRoutes
from maps.mapping_fields import terrain_component_verified
from rules.foundations import to_fraction
from rules.infrastructure_strike import port_capacity, port_hits
from rules.national_surrender import NATIONAL_SURRENDER, pending_naval_orders
from rules.romanian_defection import ROMANIAN_DEFECTION
from rules.national_operations import check_dkm_departure, dkm_operation_interval, record_dkm_departure
from rules.naval_combat import HIT_POINTS, SURFACE_SHIPS
from rules.naval_service import (CAPITAL_SHIPS, EMERGENCY_SUPPORT, MAJOR_COMBATANTS, emergency_capability, emergency_return_due,
                                 emergency_support_committed, fuel_damage_duration,
                                 needs_emergency_service, port_fuel_limit, prepare_cruising_leg, refuel_duration,
                                 require_full_departure_ammunition)
from rules.naval_task_groups import (TASK_GROUP_WINDOWS, cruising_allowance, finish_cruising_leg, group_station_cost,
                                     naval_segment, naval_zone_cost, reorganized_groups, require_depleted_return,
                                     search_sailing, sea_time_available, surface_group_type, with_fuel)
from rules.opening_setup import PORT_BASING_CAPACITY, on_map_location_id, opening_port_basing
from rules.river_operations import RIVER_OPERATION
from rules.sides import nationality_key
from rules.turn_sequence import phasing_side


class NavalTaskGroups:
    def __init__(self, view):
        self.view = view

    def entries(self):
        history = self.view.action_history
        rows = []
        for entry in history["entries"][:history["cursor"]]:
            row = entry["payload"] if "payload" in entry else {}
            if entry["kind"] == "naval_task_group":
                rows.append(row)
            elif entry["kind"] == "naval_reorganize":
                rows.extend({"group_id": uid, "side": row["side"], "window": row["window"], "zones": []}
                            for uid in row["after_groups"] if uid not in row["before_groups"])
            elif entry["kind"] == ROMANIAN_DEFECTION and row["operation"] == "peace":
                rows.extend({"group_id": uid, "side": side, "window": row["window"], "zones": [], "political": True}
                            for uid, side in row["group_sides"].items())
        return rows

    def group_side(self, group):
        return next((row["side"] for row in reversed(self.entries()) if row["group_id"] == group), None)

    def states(self):
        states = {}
        history = self.view.action_history
        for entry in history["entries"][:history["cursor"]]:
            row = entry.get("payload")
            if entry["kind"] == "naval_task_group":
                states[row["group_id"]] = row["after_group"]
            elif entry["kind"] in ("naval_transit", "convoy_engagement"):
                states.update(zip(row["groups"], row["after_groups"]))
            elif (entry["kind"] in ("naval_refuel", "naval_cargo", "naval_gunfire", "coastal_fire")
                  or entry["kind"] == "amphibious_evacuation" and row["operation"] in ("embark", "arrive")):
                states[row["group_id"]] = row["after_group"]
            elif entry["kind"] == RIVER_OPERATION and row["operation"] == "coastal":
                states[row["group_id"]] = row["after_group"]
            elif (entry["kind"] in ("naval_reorganize", "naval_ras", "partisan_allocation")
                  or (entry["kind"] == ROMANIAN_DEFECTION and row["operation"] == "peace")
                  or (entry["kind"] == NATIONAL_SURRENDER and row["operation"] in ("fleet_arrival", "national_terms"))):
                for uid in row["before_groups"].keys() - row["after_groups"].keys():
                    states.pop(uid, None)
                states.update(row["after_groups"])
        return states

    def engagements(self):
        active = {}
        history = self.view.action_history
        for entry in history["entries"][:history["cursor"]]:
            if entry["kind"] == "naval_transit":
                row = entry["payload"]
                for uid in row["groups"]:
                    if row["status"] == "engaged":
                        active[uid] = row
                    else:
                        active.pop(uid, None)
        return active

    def verified_port(self, key, side):
        view = self.view
        props = view.map_definitions.get(key, {})
        return (view.hexes.get(key, {}).get("owner_side") == side and
                (props.get("port") or {}).get("type") in PORT_BASING_CAPACITY and
                bool(props.get("port_component_verification_source")))

    def emergency_support(self, site, side):
        """Friendly reviewed tenders or replenishment ships actually in port."""
        if not self.verified_port(site, side):
            return {}
        view = self.view
        definitions, groups = view.load_unit_definitions_lookup(), self.states()
        support = {}
        for uid, unit in view.units.items():
            if unit["hex_key"] != site or unit.get("naval_readiness") or unit.get("naval_emergency_required"):
                continue
            definition = definitions.get(unit["type_id"], {})
            if (definition.get("counter_category") != "Naval unit" or definition.get("review_status") != "Verified"
                    or view.campaign_unit_side(definition) != side):
                continue
            face = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
            code = (face.get("ship_type") or "").strip().upper()
            if code not in EMERGENCY_SUPPORT:
                continue
            if group_id := unit.get("naval_task_group"):
                group = groups.get(group_id, {})
                if not group.get("port") or tuple(group["site"]) != site or uid not in group["members"]:
                    continue
            support[uid] = code
        return support

    def candidates(self, site):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        for uid, unit in view.units.items():
            definition = definitions.get(unit["type_id"], {})
            if (unit["hex_key"] == site and definition.get("counter_category") == "Naval unit"
                    and definition.get("review_status") == "Verified" and not unit.get("naval_task_group")
                    and not (unit.get("naval_readiness") or unit.get("naval_port_work"))):
                yield uid, unit, definition

    def needs_emergency(self, ships):
        damaged = [unit for unit in ships if unit and unit.get("naval_hits")]
        if not damaged:
            return False
        definitions = self.view.load_unit_definitions_lookup()
        for unit in damaged:
            if unit.get("naval_emergency_required"):
                return True
            definition = definitions.get(unit["type_id"], {})
            face = definition.get("naval", {}).get(self.view.effective_unit_face(unit), {})
            try:
                protection = to_fraction(face.get("protection"))
            except ValueError:
                continue
            if protection.denominator == 1 and 1 <= protection <= len(HIT_POINTS):
                if needs_emergency_service(unit, (face.get("ship_type") or "").strip().upper(), int(protection)):
                    return True
        return False

    def require_window(self):
        if self.view.history_blocked() or self.view.movement_window()[2] not in TASK_GROUP_WINDOWS:
            raise ValueError("Use task groups during the Movement or Pursuit naval segment.")
        return self.view.movement_window()

    def check_side_order(self, side, window):
        history = self.view.action_history
        if side == phasing_side(self.view.turn_state) and any(
                entry["kind"] in ("naval_task_group", "naval_port_service", "naval_refuel", "naval_reorganize", "naval_ras", "naval_cargo", "naval_gunfire")
                and entry["payload"]["window"] == window
                and entry["payload"]["side"] != side for entry in history["entries"][:history["cursor"]]):
            raise ValueError("The non-phasing naval segment has already begun.")

    def form(self, ids, name, fuel, ruling):
        view, window = self.view, self.require_window()
        key = view.selected_hex_key
        candidates = {uid: (unit, definition) for uid, unit, definition in self.candidates(key)}
        if not ids or len(ids) != len(set(ids)) or any(uid not in candidates for uid in ids):
            raise ValueError("Select distinct, available surface ship counters in this port.")
        ships = [candidates[uid] for uid in ids]
        side = view.campaign_unit_side(ships[0][1])
        if side not in ("axis", "allied") or not self.verified_port(key, side) or any(view.campaign_unit_side(row) != side for _, row in ships):
            raise ValueError("Form a task group of ships on one side at a verified friendly port.")
        self.check_side_order(side, window)
        if type(fuel) is not int or fuel <= 0 or not name.strip():
            raise ValueError("Enter a task-group name and the limiting ship's reviewed remaining SMA points.")
        ratings = []
        for unit, definition in ships:
            face = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
            ratings.append(((face.get("ship_type") or "").strip().upper(), to_fraction(face.get("tactical_speed"))))
        kind, allowance = surface_group_type(ratings)
        group = uuid4().hex
        state = {"name": name.strip(), "members": list(ids), "kind": kind, "allowance": allowance, "fuel": fuel,
                 "site": list(key), "zone": "", "port": True, "at_sea_since": None, "segment": None, "spent": 0}
        changes = [{"unit_id": unit["unit_id"], "before": unit, "after": {**unit, "naval_task_group": group}} for unit, _ in ships]
        self.commit(group, side, window, None, state, changes, ruling=ruling, zones=[], cost=0,
                    ratings=[{"code": code, "speed": str(speed)} for code, speed in ratings])
        return group

    def sail(self, group, destination, zones, *, arrive, ruling, emergency_port_confirmed=False, search=False,
             full_supply=False, extend_supply=False, manual_faces=None, dkm_orders=""):
        view, window = self.view, self.require_window()
        state = self.states().get(group)
        if state is None or not state["members"]:
            raise ValueError("Select a formed task group.")
        if group in self.engagements():
            raise ValueError("Resolve the active transit combat before sailing.")
        ships = [view.units.get(uid) for uid in state["members"]]
        origin = tuple(state["site"])
        if any(not ship or ship.get("naval_task_group") != group or ship["hex_key"] != origin for ship in ships):
            raise ValueError("The task group's composition or location has changed.")
        if state.get("refueling") or state.get("depleted_refuel_segments") or any(ship.get("naval_port_work") for ship in ships):
            raise ValueError("Complete the task group's port work before sailing.")
        if emergency_support_committed(view.units.values(), state["members"]):
            raise ValueError("Complete the emergency work supported by this tender before sailing.")
        if state["port"] and any(ship.get("naval_fuel_repair_turns") for ship in ships):
            target_port = view.map_definitions.get(destination, {}).get("port") or {}
            if not (arrive and emergency_port_confirmed is True and not search and target_port.get("facilities") == "Present"):
                raise ValueError("Finish fuel damage repairs or confirm a direct transfer to a friendly dockyard or shipyard.")
        side = self.group_side(group)
        if any(emergency_return_due(ship, window[0]) for ship in ships):
            port = view.map_definitions.get(destination, {}).get("port") or {}
            if not (arrive and not search and emergency_port_confirmed is True and port.get("facilities") == "Present"):
                raise ValueError("The emergency-repaired ship is due at a Naval Dockyard. Confirm a direct arrival there.")
        dkm = self.dkm_departure(ships, window, dkm_orders) if state["port"] else None
        if self.needs_emergency(ships):
            if state["port"]:
                raise ValueError("Make the damaged ship seaworthy before leaving port.")
            port = view.map_definitions.get(destination, {}).get("port") or {}
            suitable = port.get("type") in ("Great Port", "Large Port", "General Port") or port.get("facilities") == "Present"
            if arrive and not suitable:
                suitable = bool(self.emergency_support(destination, side))
            if not (arrive and suitable and emergency_port_confirmed is True and not search):
                raise ValueError("Confirm an immediate return to the nearest suitable friendly port for emergency work.")
        self.check_side_order(side, window)
        if arrive:
            target_owner = view.hexes.get(destination, {}).get("owner_side")
            history = view.action_history
            orders = pending_naval_orders(history["entries"][:history["cursor"]])
            surrender = all(uid in orders and orders[uid][1] == target_owner for uid in state["members"])
            if surrender and any(orders[uid][0] == "extended_to_friendly_neutral" for uid in state["members"]) and not (
                    extend_supply or state.get("extended_supply")):
                raise ValueError("Use extended movement for a naval surrender escape.")
            if not self.verified_port(destination, target_owner if surrender else side):
                raise ValueError("Choose a verified friendly port for arrival.")
            definitions = view.load_unit_definitions_lookup()
            residents = [unit for unit in view.units.values() if unit["hex_key"] == destination]
            printed = PORT_BASING_CAPACITY[view.map_definitions[destination]["port"]["type"]]
            available = port_capacity(printed, port_hits(history["entries"][:history["cursor"]], destination, window[0]))
            status, reason = opening_port_basing(view.map_definitions[destination], [
                {"definition": definitions.get(unit["type_id"], {}), "active_face": view.effective_unit_face(unit)}
                for unit in [*residents, *ships]
            ], capacity_override=available)
            if status != "Ready":
                raise ValueError(reason)
        else:
            props = view.map_definitions.get(destination, {})
            if not terrain_component_verified(props) or props.get("surface") != "Water":
                raise ValueError("Choose a verified open-water hex as the group's sea-zone anchor.")
        if destination == origin:
            raise ValueError("Choose a different destination. Remaining on station uses separate rules.")
        cost = naval_zone_cost(zones, not state["port"], state["zone"])
        NavalRoutes(view).require(origin, destination, zones)
        search_plan = search_sailing(state["kind"], self.ship_codes(ships), zones, not state["port"]) if search else None
        search_fuel = search_plan["fuel"] if search_plan else 0
        if cost <= 0 and not arrive:
            raise ValueError("Remain at the current anchor when the group has not entered a new sea zone.")
        segment = naval_segment(window)
        if full_supply:
            require_full_departure_ammunition(ships)
        extended_codes = self.ship_codes(ships) if extend_supply else None
        cruising = prepare_cruising_leg(state, segment, full_supply=full_supply, extended_codes=extended_codes)
        if state.get("held_segment") == segment:
            raise ValueError("Holding station used this entire naval movement segment.")
        spent = cost + (state["spent"] if segment == state["segment"] else 0)
        idle_fuel = 0 if state["port"] else max(0, segment - state["segment"] - 1) * group_station_cost(state)
        depleted = not state["port"] and state["fuel"] == 0
        if depleted:
            require_depleted_return(state, arrive=arrive, confirmed=emergency_port_confirmed, spent=spent, search=search)
            if self.ship_codes(ships)[0] not in SURFACE_SHIPS:
                raise ValueError("Depleted return is available for individual ordinary surface combatants.")
            idle_fuel = 0
        elif (spent > cruising_allowance(cruising) * min(emergency_capability(ship) for ship in ships)
              or cost + idle_fuel + search_fuel > cruising["fuel"]):
            raise ValueError("This route exceeds the remaining segment movement or fuel allowance.")
        if not arrive and not sea_time_available(cruising, segment):
            raise ValueError("The task group must return to port. Its four-segment sea time has expired.")
        fuel_spent = 0 if depleted else cost + idle_fuel + search_fuel
        after_group = {**finish_cruising_leg(cruising, segment, arrive, fuel_spent),
                       "site": list(destination), "zone": "" if arrive else zones[-1], "port": arrive,
                       "at_sea_since": None if arrive else cruising["at_sea_since"], "segment": segment, "spent": spent}
        emergency = None
        repair_turns = 0
        if depleted:
            if not ruling.strip() or manual_faces is not None and len(manual_faces) != 1 + bool(cost):
                raise ValueError("Record a direct return route and one die per emergency result.")
            damage = view.dice_service.roll("1D10", purpose="Fuel-depleted sailing damage",
                                            manual_faces=manual_faces[:1] if manual_faces is not None else None) if cost else None
            refuel = view.dice_service.roll("1D10", purpose="Depleted ship replenishment",
                                            manual_faces=manual_faces[-1:] if manual_faces is not None else None)
            repair_turns = fuel_damage_duration(cost, damage["value"]) if damage else 0
            after_group["depleted_refuel_segments"] = refuel["value"]
            after_group.pop("fuel_fraction", None)
            emergency = {"damage": damage, "refuel": refuel}
        order = max((unit["stack_order"] for unit in view.units.values() if unit["hex_key"] == destination), default=-1) + 1
        changes = []
        for index, unit in enumerate(ships):
            after = {**unit, "hex_key": destination, "stack_order": order + index}
            if arrive:
                after["naval_home_port"] = on_map_location_id("port", destination)
            if repair_turns:
                after["naval_fuel_repair_turns"] = unit.get("naval_fuel_repair_turns", 0) + repair_turns
            changes.append({"unit_id": unit["unit_id"], "before": unit, "after": after})
        self.commit(group, side, window, state, after_group, changes, ruling=ruling, zones=zones, cost=cost, idle_fuel=idle_fuel,
                    emergency_port_confirmed=emergency_port_confirmed, search_plan=search_plan,
                    full_supply=full_supply, extended_codes=extended_codes, fuel_emergency=emergency, dkm=dkm)

    def dkm_ships(self, ships):
        definitions = self.view.load_unit_definitions_lookup()
        covered = []
        for ship in ships:
            definition = definitions.get(ship["type_id"], {})
            face = definition.get("naval", {}).get(self.view.effective_unit_face(ship), {})
            code = (face.get("ship_type") or "").strip().upper()
            if (code in CAPITAL_SHIPS | MAJOR_COMBATANTS and definition.get("review_status") == "Verified"
                    and nationality_key(definition.get("nationality") or "") == "germany"
                    and self.view.campaign_unit_side(definition) == "axis"):
                covered.append(ship["unit_id"])
        return covered

    def dkm_departure(self, ships, window, orders):
        date = [self.view.turn_state[key] for key in ("year", "month", "half")]
        interval = dkm_operation_interval(*date)
        if not interval:
            return None
        covered = sorted(self.dkm_ships(ships))
        if not covered:
            return None
        previous = {}
        for entry in self.entries():
            if (not entry.get("dkm") and (entry.get("before_group") or {}).get("port")
                    and not entry.get("hold")):
                previous.update(dict.fromkeys(entry["after_group"]["members"], entry["window"][0]))
            record_dkm_departure(previous, entry.get("dkm"), entry["window"][0])
        row = {"date": date, "interval": interval, "ships": covered, "orders": orders.strip()}
        check_dkm_departure(previous, row, window[0])
        return row

    def ship_codes(self, ships):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        codes = []
        for ship in ships:
            definition = definitions.get(ship["type_id"], {})
            face = definition.get("naval", {}).get(view.effective_unit_face(ship), {})
            code = (face.get("ship_type") or "").strip().upper()
            if definition.get("review_status") != "Verified" or not code:
                raise ValueError("Review each ship's type before recording this operation.")
            codes.append(code)
        return codes

    def search_modifier(self, group, window, zone):
        return max((row["search"]["modifier"] for row in self.entries() if row["group_id"] == group
                    and row["window"] == window and row.get("search") and zone.upper() in row["search"]["zones"]), default=0)

    def refuel(self, group, *, facility, supplied, ruling, full_fuel=None, fuel_points=None):
        view, window = self.view, self.require_window()
        state = self.states().get(group)
        site = view.selected_hex_key
        if not state or not state["port"] or tuple(state["site"]) != site or not state["members"] or not ruling.strip():
            raise ValueError("Select an intact task group at its port and record the refueling evidence.")
        side = self.group_side(group)
        self.check_side_order(side, window)
        if not self.verified_port(site, side) or supplied is not True:
            raise ValueError("Confirm that the group's verified friendly port is supplied.")
        port = view.map_definitions[site]["port"]
        if facility != "None" and port.get("facilities") != "Present":
            raise ValueError("Confirm any enhanced fuel service against a verified naval facility symbol.")
        ships = [view.units.get(uid) for uid in state["members"]]
        if any(not ship or ship.get("naval_task_group") != group or ship["hex_key"] != site for ship in ships):
            raise ValueError("The task group's composition or location has changed.")
        codes = self.ship_codes(ships)
        limit = port_fuel_limit(port["type"], codes, facility)
        if work := state.get("refueling"):
            if naval_segment(window) < work["segment"] + refuel_duration(state):
                raise ValueError("Refueling requires the recorded full naval movement segments in port.")
            after = with_fuel(state, work["full_fuel"])
            after.pop("refueling")
            after.pop("depleted_refuel_segments", None)
            operation = "complete"
        else:
            points = to_fraction(fuel_points)
            if type(full_fuel) is not int or full_fuel <= state["fuel"] or not 0 < points <= limit:
                raise ValueError("Record the reviewed higher full-tank SMA and the required Fuel Points.")
            segment = naval_segment(window)
            service_segment = segment + (state["segment"] == segment)
            after = {**state, "refueling": {"segment": service_segment, "full_fuel": full_fuel,
                                            "points": str(points), "facility": facility}}
            operation = "start"
        payload = {"group_id": group, "side": side, "site": list(site), "window": window, "supplied": supplied,
                   "port_type": port["type"], "facility": facility, "codes": codes, "operation": operation,
                   "before_group": state, "after_group": after, "ruling": ruling.strip(), "counter_changes": [],
                   "fuel_budget": "game_turn"}
        append_event(view.action_history, "naval_refuel", payload,
                     f"{state['name']} · {'started' if operation == 'start' else 'completed'} port refueling")
        view.stack_changed.emit()
        view.history_changed.emit()
        return after

    def reorganize(self, group, *, detach=(), join=None, name="", ruling):
        view, window = self.view, self.require_window()
        states = self.states()
        if group not in states or bool(detach) == bool(join) or not ruling.strip():
            raise ValueError("Select ships to detach or one group to recombine, and record the evidence.")
        source = states[group]
        if tuple(source["site"]) != view.selected_hex_key or not source["members"]:
            raise ValueError("Select the task group at this hex.")
        sides = {row["group_id"]: row["side"] for row in self.entries()}
        side = sides[group]
        self.check_side_order(side, window)
        before = {group: source}
        if join:
            if join == group or join not in states or sides.get(join) != side or not states[join]["members"]:
                raise ValueError("Recombine two intact friendly task groups.")
            before[join] = states[join]
            manifests = {group: {"name": name.strip() or source["name"], "members": [*source["members"], *states[join]["members"]]}}
        else:
            if not name.strip() or len(set(detach)) != len(detach) or not set(detach) < set(source["members"]):
                raise ValueError("Name a new group and detach a proper subset of the source manifest.")
            new = uuid4().hex
            manifests = {group: {"name": source["name"], "members": [uid for uid in source["members"] if uid not in detach]},
                         new: {"name": name.strip(), "members": [uid for uid in source["members"] if uid in detach]}}
        if before.keys() & self.engagements().keys():
            raise ValueError("Finish active transit combat before reorganizing its task groups.")
        if any(state.get("cargo") for state in before.values()):
            raise ValueError("Unload the convoy's cargo before reorganizing it.")
        definitions = view.load_unit_definitions_lookup()
        ratings = {}
        for key, state in before.items():
            for uid in state["members"]:
                ship = view.units.get(uid)
                if (not ship or ship["hex_key"] != tuple(state["site"]) or ship.get("naval_task_group") != key
                        or ship.get("naval_port_work")):
                    raise ValueError("Reorganizing needs complete manifests of available ships.")
                definition = definitions.get(ship["type_id"], {})
                face = definition.get("naval", {}).get(view.effective_unit_face(ship), {})
                if definition.get("review_status") != "Verified" or not face.get("ship_type"):
                    raise ValueError("Review each ship's type and speed before reorganizing.")
                ratings[uid] = {"code": face["ship_type"].strip().upper(), "speed": str(to_fraction(face.get("tactical_speed")))}
        after = reorganized_groups(before, manifests, ratings)
        changes = []
        site = tuple(source["site"])
        order = max((unit["stack_order"] for unit in view.units.values() if unit["hex_key"] == site), default=-1)
        for key, state in after.items():
            for uid in state["members"]:
                ship = view.units[uid]
                updated = {**ship, "naval_task_group": key}
                if ship["hex_key"] != site:
                    order += 1
                    updated.update(hex_key=site, stack_order=order)
                if updated != ship:
                    changes.append({"unit_id": uid, "before": ship, "after": updated})
        self.record_group_change("naval_reorganize", window, side, before, after, changes, ruling,
                                 f"{source['name']} · {'recombined' if join else 'split'}", ratings=ratings, primary=group)
        return group if join else new

    def record_group_change(self, kind, window, side, before, after, changes, ruling, description, **evidence):
        view = self.view
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir) for change in changes}
        append_event(view.action_history, kind, {"window": window, "side": side, "before_groups": before, "after_groups": after,
                                                "counter_changes": changes, "ruling": ruling.strip(), **evidence}, description)
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()

    def hold(self, group, ruling):
        window = self.require_window()
        state = self.states().get(group)
        if not state or state["port"]:
            raise ValueError("Only a group at sea can hold station.")
        if not state["members"] or group in self.engagements():
            raise ValueError("Holding station requires an intact group outside transit combat.")
        if self.needs_emergency([self.view.units.get(uid) for uid in state["members"]]):
            raise ValueError("The damaged ship must return to port for emergency work.")
        if any(emergency_return_due(self.view.units.get(uid) or {}, window[0]) for uid in state["members"]):
            raise ValueError("The emergency-repaired ship is due at a Naval Dockyard and may not hold station.")
        side = self.group_side(group)
        self.check_side_order(side, window)
        segment = naval_segment(window)
        cost = group_station_cost(state)
        idle_fuel = max(0, segment - state["segment"] - 1) * cost
        if state["segment"] == segment or state["fuel"] < cost + idle_fuel or not sea_time_available(state, segment):
            raise ValueError("Holding station needs a fresh segment, sufficient fuel and sea time remaining.")
        after = {**state, "fuel": state["fuel"] - cost - idle_fuel, "segment": segment, "spent": cost, "held_segment": segment}
        self.commit(group, side, window, state, after, [], ruling=ruling, zones=[state["zone"]], cost=cost, hold=True,
                    idle_fuel=idle_fuel)

    def commit(self, group, side, window, before, after, changes, *, ruling, zones, cost, ratings=None, hold=False, idle_fuel=0,
               emergency_port_confirmed=False, search_plan=None, full_supply=False, extended_codes=None,
               fuel_emergency=None, dkm=None):
        view = self.view
        if not ruling.strip():
            raise ValueError("Record the reviewed ship ratings or printed route and port-access evidence.")
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir) for change in changes}
        site = tuple(after["site"])
        new_hex = view.movement_hex_record(site) if site not in view.hexes else None
        append_event(view.action_history, "naval_task_group", {
            "group_id": group, "side": side, "window": window, "before_group": before, "after_group": after,
            "zones": zones, "cost": cost, "ratings": ratings, "ruling": ruling.strip(), "hold": hold, "idle_fuel": idle_fuel,
            "emergency_port_confirmed": emergency_port_confirmed,
            **({"search": search_plan} if search_plan else {}),
            **({"full_supply": full_supply} if full_supply else {}),
            **({"extended_codes": extended_codes} if extended_codes is not None else {}),
            **({"fuel_emergency": fuel_emergency} if fuel_emergency is not None else {}),
            **({"dkm": dkm} if dkm is not None else {}),
            "counter_changes": deepcopy(changes),
        }, f"{after['name']} · {'held station' if hold else 'formed' if before is None else 'arrived' if after['port'] else 'sailed'}")
        if new_hex is not None:
            view.hexes[site] = new_hex
        view.selected_hex_key = site
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
