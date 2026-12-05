"""Reviewed surface task groups with per-segment movement and cruising fuel."""
from copy import deepcopy
from uuid import uuid4

from counters.counter_faces import face_pixmap
from game.action_history import append_event, counter_changes
from game.defection_escape import DEFECTION_ESCAPE
from game.naval_routes import NavalRoutes, local_sea_variations, naval_weather
from maps.mapping_fields import terrain_component_verified
from rules.foundations import effective_option, to_fraction
from rules.infrastructure_strike import port_damage_history
from rules.air_asw import AIR_ASW
from rules.naval_air_strike import naval_deck_launches
from rules.naval_cargo import convoy_load, lost_barge_passengers, nsp_capacity
from rules.national_surrender import NATIONAL_SURRENDER, pending_naval_orders
from rules.national_defection import DEFECTION_NAMES
from rules.national_operations import check_dkm_departure, dkm_operation_interval, record_dkm_departure
from rules.naval_combat import HIT_POINTS, SURFACE_SHIPS
from rules.naval_ice import winter_route_zones
from rules.naval_divisions import DIVISION_ROUND, DIVISION_SPLIT, after_division_split, convoy_screens
from rules.carrier_air import CARRIER_AIR
from rules.naval_service import (CAPITAL_SHIPS, EMERGENCY_SUPPORT, MAJOR_COMBATANTS, emergency_capability, emergency_return_due,
                                 emergency_support_committed, fuel_damage_duration,
                                 needs_emergency_service, port_fuel_limit, prepare_cruising_leg, refuel_duration,
                                 require_full_departure_ammunition)
from rules.naval_task_groups import (ESCORT_GROUP, ESCORT_GROUP_FIELDS, TASK_GROUP_WINDOWS, active_escort_groups,
                                     cruising_allowance, escort_group_formation, finish_cruising_leg, group_idle_fuel, group_station_cost, hold_station,
                                     joint_contact_stop, joint_departure, naval_segment, naval_zone_cost, reorganized_groups, require_depleted_return, require_reviewed_route,
                                     reviewed_tank_balances, search_sailing, sea_time_available, surface_group_type,
                                     ship_fuel, sailing_loss_survivors, validate_joint_sailings, with_fuel, with_ship_fuel)
from rules.opening_setup import PORT_BASING_CAPACITY, on_map_location_id, opening_port_basing, port_basing_entry
from rules.port_capture import PORT_SHIPPING, port_capture
from rules.river_operations import RIVER_OPERATION
from rules.sides import nationality_key
from rules.strategic_map import (APPROACH_HULLS, STRATEGIC_SWITCH, port_approach_result, port_approach_shipping_losses,
                                 state as strategic_map_state)
from rules.submarine_patrol import SUBMARINE_PATROL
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
            elif entry["kind"] in ("naval_reorganize", DIVISION_SPLIT):
                rows.extend({"group_id": uid, "side": row["side"], "window": row["window"], "zones": []}
                            for uid in row["after_groups"] if uid not in row["before_groups"])
            elif entry["kind"] == PORT_SHIPPING and row["operation"] == "resolve":
                side = "allied" if row["side"] == "axis" else "axis"
                rows.extend({"group_id": uid, "side": side, "window": row["window"], "zones": []}
                            for uid in row["after_groups"] if uid not in row["before_groups"])
            elif entry["kind"] in DEFECTION_NAMES and row["operation"] == "peace":
                rows.extend({"group_id": uid, "side": side, "window": row["window"], "zones": [], "political": True}
                            for uid, side in row["group_sides"].items())
            elif entry["kind"] == DEFECTION_ESCAPE and row["before_group"] is None and row["group_id"] is not None:
                rows.append({"group_id": row["group_id"], "side": "allied", "window": row["window"], "zones": []})
        return rows

    def group_side(self, group):
        return next((row["side"] for row in reversed(self.entries()) if row["group_id"] == group), None)

    def states(self):
        from rules.river_qm_interdiction import RIVER_QM_INTERDICTION

        states = {}
        history = self.view.action_history
        for entry in history["entries"][:history["cursor"]]:
            row = entry.get("payload")
            if entry["kind"] in ("naval_task_group", DEFECTION_ESCAPE):
                if row["group_id"] is not None:
                    states[row["group_id"]] = row["after_group"]
                states.update({uid: storm["after_group"] for uid, storm in row.get("offshore_storms", {}).items()})
            elif entry["kind"] == "weather_roll":
                states.update({uid: storm["after_group"] for uid, storm in row.get("storm_barges", {}).items()})
            elif entry["kind"] == STRATEGIC_SWITCH and (loss := row.get("naval_group_loss")):
                states[loss["group_id"]] = loss["after"]
            elif entry["kind"] == "infrastructure_strike":
                states.update(row.get("facility_strike", {}).get("after_groups", {}))
            elif entry["kind"] in ("naval_transit", "convoy_engagement"):
                states.update(zip(row["groups"], row["after_groups"]))
            elif entry["kind"] in (DIVISION_ROUND, DIVISION_SPLIT):
                states.update(row["after_groups"])
            elif entry["kind"] in (CARRIER_AIR, RIVER_QM_INTERDICTION):
                states[row["group_id"]] = row["after_group"]
            elif entry["kind"] == AIR_ASW and (deck := row.get("carrier")):
                states[deck["group_id"]] = deck["after_group"]
            elif entry["kind"] == "air_recovery" and row.get("deck"):
                states[row["deck"]["group_id"]] = row["deck"]["after_group"]
            elif (entry["kind"] in ("naval_refuel", "naval_cargo", "naval_gunfire", "coastal_fire", "naval_air_strike", SUBMARINE_PATROL)
                  or entry["kind"] == "amphibious_evacuation" and row["operation"] in ("embark", "arrive")):
                if entry["kind"] == "naval_air_strike":
                    for carrier in naval_deck_launches(row):
                        states[carrier["group_id"]] = carrier["after_group"]
                if row.get("group_id") is not None:
                    states[row["group_id"]] = row["after_group"]
                if entry["kind"] == "naval_gunfire":
                    states.update(row.get("after_defending_groups", {}))
            elif entry["kind"] == RIVER_OPERATION and row["operation"] == "coastal":
                states[row["group_id"]] = row["after_group"]
            elif (entry["kind"] in ("naval_reorganize", "naval_ras", "partisan_allocation")
                  or (entry["kind"] == PORT_SHIPPING and row["operation"] == "resolve")
                  or (entry["kind"] in DEFECTION_NAMES and row["operation"] == "peace")
                  or (entry["kind"] == NATIONAL_SURRENDER and row["operation"] in
                      ("fleet_arrival", "national_terms", "finnish_internment"))):
                for uid in row["before_groups"].keys() - row["after_groups"].keys():
                    states.pop(uid, None)
                states.update(row["after_groups"])
        return states

    def engagements(self):
        active = {}
        history = self.view.action_history
        for entry in history["entries"][:history["cursor"]]:
            if entry["kind"] == DIVISION_ROUND:
                row = entry["payload"]
                for uid in row["after_groups"]:
                    if uid in row["active"]:
                        active[uid] = row
                    else:
                        active.pop(uid, None)
            elif entry["kind"] == DIVISION_SPLIT:
                row = entry["payload"]
                updated = after_division_split(active.get(row["primary"]), row)
                active.update(dict.fromkeys(updated["active"], updated))
            elif entry["kind"] == "naval_transit":
                row = entry["payload"]
                for uid in row["groups"]:
                    if row["status"] == "engaged":
                        active[uid] = row
                    else:
                        active.pop(uid, None)
        return active

    def pending_convoy_screens(self):
        history = self.view.action_history
        return convoy_screens(history["entries"][:history["cursor"]], self.view.movement_window())

    def verified_port(self, key, side):
        view = self.view
        props = view.map_definitions.get(key, {})
        from game.port_capture import port_access_issue

        return (view.hexes.get(key, {}).get("owner_side") == side and
                (props.get("port") or {}).get("type") in PORT_BASING_CAPACITY and
                bool(props.get("port_component_verification_source")) and not port_access_issue(view, key, side))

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
                    or view.campaign_unit_side(definition, unit) != side):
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
        from game.movement_sequence import orders, require_naval_side

        state = orders(self.view)
        if state is not None and state.naval:
            require_naval_side(self.view, side)
            return
        history = self.view.action_history
        if side == phasing_side(self.view.turn_state) and any(
                entry["kind"] in ("naval_task_group", "naval_port_service", "naval_refuel", "naval_reorganize", "naval_ras", "naval_cargo", "naval_gunfire")
                and entry["payload"]["window"] == window
                and entry["payload"]["side"] != side for entry in history["entries"][:history["cursor"]]):
            raise ValueError("The non-phasing naval segment has already begun.")

    def form(self, ids, name, fuel, ruling, *, ship_balances=None, fast_ships=(), escort_group=False, escort_overrides=None):
        view, window = self.view, self.require_window()
        key = view.selected_hex_key
        candidates = {uid: (unit, definition) for uid, unit, definition in self.candidates(key)}
        if not ids or len(ids) != len(set(ids)) or any(uid not in candidates for uid in ids):
            raise ValueError("Select distinct, available surface ship counters in this port.")
        ships = [candidates[uid] for uid in ids]
        side = view.campaign_unit_side(ships[0][1], ships[0][0])
        if (side not in ("axis", "allied") or not self.verified_port(key, side)
                or any(view.campaign_unit_side(definition, unit) != side for unit, definition in ships)):
            raise ValueError("Form a task group of ships on one side at a verified friendly port.")
        self.check_side_order(side, window)
        if type(fuel) is not int or fuel <= 0 or not name.strip():
            raise ValueError("Enter a task-group name and the limiting ship's reviewed remaining SMA points.")
        ratings, escort_reviews = [], {}
        escort_overrides = escort_overrides or {}
        if escort_overrides.keys() - set(ids) or escort_overrides and not escort_group:
            raise ValueError("Enter supplemental ratings only for ships in the Escort/Support Group.")
        for unit, definition in ships:
            face = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
            code = (face.get("ship_type") or "").strip().upper()
            ratings.append((code, to_fraction(face.get("tactical_speed"))))
            if escort_group:
                review = {"code": code}
                for field in ESCORT_GROUP_FIELDS:
                    try:
                        review[field] = str(to_fraction(face.get(field)))
                    except (ValueError, ZeroDivisionError):
                        review[field] = None
                overrides = escort_overrides.get(unit["unit_id"], {})
                if overrides.keys() - {"radar", "hfdf", "fuel_multiplier"}:
                    raise ValueError("Review only supplemental radar, HF/DF and fuel range ratings here.")
                review.update((field, str(to_fraction(value))) for field, value in overrides.items())
                escort_reviews[unit["unit_id"]] = review
        if set(fast_ships) - set(ids):
            raise ValueError("Review a fast cruising exception only for a ship in this manifest.")
        kind, allowance = surface_group_type(ratings, fast_exceptions={i for i, uid in enumerate(ids) if uid in fast_ships})
        group = uuid4().hex
        escort_groups = escort_group_formation(group, name.strip(), escort_reviews) if escort_group else {}
        if escort_groups:
            if fast_ships:
                raise ValueError("Escort/Support Groups have a fixed 14 SMP cruising allowance.")
            kind, allowance = ESCORT_GROUP, 14
        state = {"name": name.strip(), "members": list(ids), "kind": kind, "allowance": allowance, "fuel": fuel,
                 "site": list(key), "zone": "", "port": True, "at_sea_since": None, "segment": None, "spent": 0}
        if escort_groups:
            state["escort_groups"] = escort_groups
        if ship_balances:
            if ship_balances.keys() - set(ids):
                raise ValueError("Review fuel only for ships in this manifest.")
            balances = {uid: to_fraction(ship_balances.get(uid, fuel)) for uid in ids}
            if min(balances.values()) != fuel:
                raise ValueError("The lowest reviewed ship balance must match the limiting SMA.")
            state = with_ship_fuel(state, balances)
        if fast_ships:
            state["fast_cruising_ships"] = [uid for uid in ids if uid in fast_ships]
        changes = [{"unit_id": unit["unit_id"], "before": unit, "after": {**unit, "naval_task_group": group}} for unit, _ in ships]
        self.commit(group, side, window, None, state, changes, ruling=ruling, zones=[], cost=0,
                    ratings=[{"code": code, "speed": str(speed), **({"fast_cruising": True} if uid in fast_ships else {})}
                             for uid, (code, speed) in zip(ids, ratings)],
                    escort_reviews=escort_reviews if escort_groups else None)
        return group

    def sail(self, group, destination, zones, *, arrive, ruling, **orders):
        row = self.sailing_order(group, destination, zones, arrive=arrive, ruling=ruling, **orders)
        self.commit_movement([row])

    def sailing_companions(self, group):
        states = self.states()
        source = states.get(group)
        if not source:
            return {}
        side = self.group_side(group)
        free = self.engagements()
        result = {}
        for uid, state in states.items():
            if uid == group or uid in free or not state["members"] or self.group_side(uid) != side:
                continue
            try:
                joint_departure([source, state])
            except ValueError:
                continue
            result[uid] = state
        return result

    def sail_together(self, groups, destination, zones, *, arrive, ruling, group_orders=None):
        """R16a 9.A.2 and 9.D.1.b. Resolve every group's leg before changing the map."""
        from game.naval_routes import naval_route_state
        from game.sea_ice import sea_ice_conditions
        from game.submarine_patrol import contact_patrols
        from rules.submarine_patrol import coverage

        view = self.view
        self.require_window()
        if len(groups) < 2 or len(set(groups)) != len(groups):
            raise ValueError("Select two or more distinct task groups to sail together.")
        lead, *companions = groups
        states = self.states()
        available = self.sailing_companions(lead)
        if lead not in states or any(uid not in available for uid in companions):
            raise ValueError("Select available friendly task groups at the same port or in the same offshore zone.")
        side = self.group_side(lead)
        source = states[lead]
        if not source["port"] and any(states[uid]["fuel"] == 0 for uid in groups):
            raise ValueError("A fuel-depleted emergency return needs an individual direct sailing order.")
        if source["port"] and sea_ice_conditions(view).get(tuple(source["site"])) == "coastal":
            raise ValueError("Review and sail icebreaker-assisted departures separately.")
        if not zones or any(not isinstance(zone, str) or not zone.strip() for zone in zones):
            raise ValueError("Enter the shared printed sea-zone route.")
        zones = [zone.strip().upper() for zone in zones]
        anchors, edges = naval_route_state(view)
        # Check the entire proposed route before recording a shorter shared leg.
        for uid in groups:
            start = states[uid]
            naval_zone_cost(zones, not start["port"], start["zone"])
            require_reviewed_route(tuple(start["site"]), destination, zones, anchors, edges)
        hostile = {state["zone"].upper() for uid, state in states.items() if not state["port"] and state["members"]
                   and self.group_side(uid) != side}
        if any("Convoy" in states[uid]["kind"] for uid in groups):
            for patrol in contact_patrols(view).values():
                if patrol["side"] != side and patrol["active"]:
                    hostile.update(coverage(patrol, edges))
        stop = joint_contact_stop(zones, not source["port"], arrive, hostile)
        moved_to, sailed, docking = destination, zones, arrive
        if stop is not None:
            zone = zones[stop]
            sites = [site for site, name in anchors.items() if name == zone and NavalRoutes(view).anchor_available(site)
                     and view.map_definitions.get(site, {}).get("surface") == "Water"]
            if len(sites) != 1:
                raise ValueError(f"Review one open-water stopping anchor in {zone}, or choose its offshore anchor as the end of this leg.")
            moved_to, sailed, docking = sites[0], zones[:stop + 1], False
        orders = group_orders or {}
        if orders.keys() - set(groups) or any(set(item) - {"search", "floatplanes", "full_supply", "extend_supply",
                "long_sea_time", "dkm_orders", "emergency_port_confirmed"} for item in orders.values()):
            raise ValueError("Review sailing options only for groups in the shared order.")
        batch = {"id": uuid4().hex, "groups": list(groups), "zones": zones, "destination": list(destination),
                 "arrive": arrive, "interrupted": stop is not None}
        rows, offset = [], 0
        for index, uid in enumerate(groups):
            peers = [member for group in groups if group != uid for member in states[group]["members"]] if docking else ()
            row = self.sailing_order(uid, moved_to, sailed, arrive=docking, ruling=ruling,
                                     arrival_peers=peers, stack_offset=offset, sea_review=False,
                                     **orders.get(uid, {}))
            row["joint_sailing"] = {**batch, "index": index}
            rows.append(row)
            offset += len(row["counter_changes"])
        if weather := local_sea_variations(view, rows[0]["window"], tuple(source["site"]), moved_to, sailed):
            rows[0]["sea_variations"] = weather
        self.commit_movement(rows)
        return rows

    def joint_continuation(self, group):
        latest = {}
        for row in self.entries():
            if row.get("before_group") and row.get("zones"):
                latest[row["group_id"]] = row
        row = latest.get(group, {})
        batch = row.get("joint_sailing")
        if (not batch or not batch["interrupted"] or row["window"] != self.view.movement_window()
                or any(latest.get(uid, {}).get("joint_sailing", {}).get("id") != batch["id"] for uid in batch["groups"])):
            return None
        available = self.sailing_companions(group)
        if (set(batch["groups"]) - {group}) - available.keys() or group in self.engagements():
            return None
        return {**batch, "zones": batch["zones"][len(row["zones"]) - 1:]}

    def sailing_order(self, group, destination, zones, *, arrive, ruling, emergency_port_confirmed=False, search=False,
                      full_supply=False, extend_supply=False, manual_faces=None, dkm_orders="", long_sea_time=False,
                      floatplanes=False, arrival_peers=(), stack_offset=0, sea_review=True):
        view, window = self.view, self.require_window()
        state = self.states().get(group)
        if state is None or not state["members"]:
            raise ValueError("Select a formed task group.")
        if group in self.engagements():
            raise ValueError("Resolve the active transit combat before sailing.")
        if any(group in (row["anchors"][0], row["scattering"]["convoy"]) for row in self.pending_convoy_screens().values()):
            raise ValueError("Record the convoy's screened scattering losses before sailing.")
        from game.submarine_patrol import mandatory_convoy_checks, patrol_states

        if mandatory_convoy_checks(view, group):
            raise ValueError("Resolve the convoy's submarine detection before continuing its route.")
        if "Convoy" in state["kind"] and any(patrol["active"] for patrol in patrol_states(view).values()):
            from game.naval_routes import naval_route_state
            from rules.submarine_patrol import coverage

            _, edges = naval_route_state(view)
            side = self.group_side(group)
            intermediate = {zone.strip().upper() for zone in zones[int(not state["port"]):-1]}
            if any(patrol["active"] and patrol["side"] != side and
                   intermediate.intersection(patrol_zones := coverage(patrol, edges)) and
                   (state["port"] or state["zone"] not in patrol_zones or not intermediate <= patrol_zones)
                   for patrol in patrol_states(view).values()):
                raise ValueError("End the convoy's leg at the entered submarine patrol zone to resolve detection.")
        ships = [view.units.get(uid) for uid in state["members"]]
        if any(entry["kind"] == "naval_cargo" and (beach := entry["payload"].get("beach_support"))
               and entry["payload"]["window"][:2] == window[:2] and set(state["members"]) & beach["craft"].keys()
               for entry in self.entries_for_beach()):
            raise ValueError("Landing craft committed to beach supply must remain on station this Player Turn.")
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
        identity = view.campaign_identity()
        if identity.finnish_withdrawal.get(destination) is not None:
            definitions = view.load_unit_definitions_lookup()
            if any(view.territorial_access(identity.nation_id(definitions.get(ship["type_id"], {}).get("nationality")),
                                           destination, "naval", identity=identity) == "blocked" for ship in ships):
                raise ValueError("The Finnish armistice closes this destination to the task group.")
        if state["port"] and view.hexes.get(origin, {}).get("owner_side") not in (None, side):
            if port_capture(view.action_history["entries"][:view.action_history["cursor"]], origin):
                raise ValueError("Resolve the enemy port capture before moving the docked ships.")
        if state["port"] and not emergency_port_confirmed:
            from game.resource_logistics import require_site_provisions

            require_site_provisions(view, origin, side, "naval", state["members"])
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
            ledger = port_damage_history(history["entries"][:history["cursor"]])
            available = ledger.military_capacity(destination, window[0], printed)
            status, reason = opening_port_basing(view.map_definitions[destination], [
                port_basing_entry(definitions.get(unit["type_id"], {}), view.effective_unit_face(unit), unit)
                for unit in [*residents, *ships, *(view.units[uid] for uid in arrival_peers)]
            ], capacity_override=available)
            if status != "Ready":
                raise ValueError(reason)
        else:
            props = view.map_definitions.get(destination, {})
            if not terrain_component_verified(props) or props.get("surface") != "Water":
                raise ValueError("Choose a verified open-water hex as the group's sea-zone anchor.")
        if destination == origin:
            raise ValueError("Choose a different destination. Remaining on station uses separate rules.")
        from game.naval_ice import naval_ice_state
        from game.sea_ice import sea_ice_conditions

        cost = naval_zone_cost(zones, not state["port"], state["zone"])
        winter_zones, breakers = naval_ice_state(view)
        ice_zones = winter_route_zones(zones, not state["port"], winter_zones)
        cost += len(ice_zones)
        icing = {"winter_zones": ice_zones} if ice_zones else {}
        if state["port"] and sea_ice_conditions(view).get(origin) == "coastal":
            distances = view.hex_distances([origin], 4)
            ends = [(distances[site], site) for zone in ice_zones if (site := winter_zones[zone]) in distances]
            eligible = sorted(key for key, review in breakers.items() if review["site"] == list(origin)
                              and review["side"] == side and not review.get("depleted"))
            if not eligible or not ends or not full_supply:
                raise ValueError("A frozen departure needs a replenished icebreaker, full replenishment and a reviewed W-line within four hexes.")
            distance, anchor = min(ends)
            icing.update(icebreaker=eligible[0], distance=distance, anchor=list(anchor))
        barges = self.landing_barges(state) if "Convoy" in state["kind"] else []
        routes = NavalRoutes(view)
        routes.require(origin, destination, zones, winter_zones=winter_zones,
                                  icebreaker=bool(icing.get("icebreaker")), barges=bool(barges), underway=not state["port"])
        barge_ports = routes.barge_range(origin, destination, zones, side, underway=not state["port"], arrive=arrive) if barges else None
        search_plan = search_sailing(state["kind"], self.ship_codes(ships), zones, not state["port"]) if search else None
        search_fuel = search_plan["fuel"] if search_plan else 0
        floatplane_plan, floatplane_fuel = None, 0
        if floatplanes:
            from rules.naval_spotting import floatplane_leg

            if arrive or not any(label in state["kind"] for label in ("Task Force", "Battle Group")):
                raise ValueError("Use Code F scouting when a task force or carrier battle group sails to sea.")
            entered = naval_zone_cost(zones, not state["port"], state["zone"])
            prior = sum(naval_zone_cost(row["zones"], not row["before_group"]["port"], row["before_group"]["zone"])
                        for row in self.entries() if row["group_id"] == group and row["window"] == window
                        and row.get("floatplane_search"))
            floatplane_plan = floatplane_leg(self.floatplane_ships(ships), entered, prior)
            floatplane_fuel = floatplane_plan["fuel"]
        if cost <= 0 and not arrive:
            raise ValueError("Remain at the current anchor when the group has not entered a new sea zone.")
        segment = naval_segment(window)
        if full_supply:
            require_full_departure_ammunition(ships)
        extended_codes = self.ship_codes(ships) if extend_supply else None
        if long_sea_time and (not effective_option(view.turn_state["rules_profile"]["options"], "naval_long_sea_time")
                              or not ruling.strip()):
            raise ValueError("Enable the eight-segment campaign option and review each ship's fuel before departure.")
        cruising = prepare_cruising_leg(state, segment, full_supply=full_supply, extended_codes=extended_codes,
                                        long_sea_time=long_sea_time)
        if state.get("held_segment") == segment:
            raise ValueError("Holding station used this entire naval movement segment.")
        spent = cost + floatplane_fuel + (state["spent"] if segment == state["segment"] else 0)
        idle_fuel = group_idle_fuel(state, segment)
        depleted = not state["port"] and state["fuel"] == 0
        if depleted:
            require_depleted_return(state, arrive=arrive, confirmed=emergency_port_confirmed, spent=spent, search=search or floatplanes)
            if self.ship_codes(ships)[0] not in SURFACE_SHIPS:
                raise ValueError("Depleted return is available for individual ordinary surface combatants.")
            idle_fuel = 0
        elif (spent > cruising_allowance(cruising) * min(emergency_capability(ship) for ship in ships)
              or cost + idle_fuel + search_fuel + floatplane_fuel > cruising["fuel"]):
            raise ValueError("This route exceeds the remaining segment movement or fuel allowance.")
        if (not arrive or cruising.get("long_sea_time")) and not sea_time_available(cruising, segment):
            raise ValueError("The task group must return to port. Its four-segment sea time has expired.")
        fuel_spent = 0 if depleted else cost + idle_fuel + search_fuel + floatplane_fuel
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
        order = max((unit["stack_order"] for unit in view.units.values() if unit["hex_key"] == destination), default=-1) + 1 + stack_offset
        changes = []
        for index, unit in enumerate(ships):
            after = {**unit, "hex_key": destination, "stack_order": order + index}
            if arrive:
                after["naval_home_port"] = on_map_location_id("port", destination)
            if repair_turns:
                after["naval_fuel_repair_turns"] = unit.get("naval_fuel_repair_turns", 0) + repair_turns
            changes.append({"unit_id": unit["unit_id"], "before": unit, "after": after})
        return self.movement_row(group, side, window, state, after_group, changes, ruling=ruling, zones=zones, cost=cost, idle_fuel=idle_fuel,
                    emergency_port_confirmed=emergency_port_confirmed, search_plan=search_plan,
                    full_supply=full_supply, extended_codes=extended_codes, fuel_emergency=emergency, dkm=dkm,
                    long_sea_time=long_sea_time,
                    sea_variations=local_sea_variations(view, window, origin, destination, [zone.strip().upper() for zone in zones]) if sea_review else (),
                    naval_ice=icing, floatplane_plan=floatplane_plan, barges=barges, barge_ports=barge_ports)

    def floatplane_ships(self, ships):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        eligible = []
        for ship in ships:
            definition = definitions.get(ship["type_id"], {})
            face = definition.get("naval", {}).get(view.effective_unit_face(ship), {})
            code = (face.get("capacity_code") or "").strip().upper()
            if definition.get("review_status") == "Verified" and "F" in code:
                eligible.append(ship["unit_id"])
        return eligible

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

    def refuel(self, group, *, facility, supplied, ruling, full_fuel=None, fuel_points=None, fuel_nation=None,
               ship_tanks=None):
        view, window = self.view, self.require_window()
        state = self.states().get(group)
        site = view.selected_hex_key
        if not state or not state["port"] or tuple(state["site"]) != site or not state["members"] or not ruling.strip():
            raise ValueError("Select an intact task group at its port and record the refueling evidence.")
        side = self.group_side(group)
        self.check_side_order(side, window)
        work = state.get("refueling")
        from game.port_capture import captured_port_service_issue
        from game.resource_logistics import ResourceLogistics

        port = view.map_definitions.get(site, {}).get("port") or {}
        ships = [view.units.get(uid) for uid in state["members"]]
        if any(not ship or ship.get("naval_task_group") != group or ship["hex_key"] != site for ship in ships):
            raise ValueError("The task group's composition or location has changed.")
        codes = self.ship_codes(ships)
        small_nsp = bool(work.get("small_nsp")) if work else False
        if not work and port.get("type") == "Small Port" and codes == ["NSP"]:
            from game.naval_cargo import NavalCargo

            if sum(NavalCargo(view).shipping_lift(state).values()) != 1:
                raise ValueError("The Small Port exception services one Naval Shipping Point per segment.")
            small_nsp = True
        # Rule 15.X.6.b.iii lets one NSP use the port without the ship-support facilities.
        if not (small_nsp and facility == "None"):
            if issue := captured_port_service_issue(view, site, side):
                raise ValueError(issue)

        logistics = ResourceLogistics(view)
        ledger = logistics.stock()
        if not work and not small_nsp:
            logistics.check_naval_route_supply(site, ledger.naval_reviews.get((side, site)))
        segment = naval_segment(window)
        service_segment = segment + (state["segment"] == segment)
        phasing = phasing_side(view.turn_state)
        restriction = None if small_nsp else ledger.fuel_restriction(side, site, service_segment // 4 + 1,
                                                                    from_stock=bool(fuel_nation), window=window, phasing=phasing)
        if work:
            fuel_nation = work.get("fuel_nation")
            restriction = work.get("fuel_restriction")
        if fuel_nation and view.campaign_unit_side({"nationality": fuel_nation}) != side:
            raise ValueError("Choose the friendly nation supplying the reserved Fuel Points.")
        if not self.verified_port(site, side) or supplied is not True and not (
                small_nsp or fuel_nation or restriction and restriction.get("grace_port")):
            raise ValueError("Confirm that the group's verified friendly port is supplied.")
        if facility != "None" and port.get("facilities") != "Present":
            raise ValueError("Confirm any enhanced fuel service against a verified naval facility symbol.")
        limit = None if small_nsp else port_fuel_limit(port["type"], codes, facility, from_stock=bool(fuel_nation),
                                                       restriction=restriction)
        if limit is None and not small_nsp and port.get("facilities") != "Absent":
            raise ValueError("Review the Small Port's naval facility before booking a delivered-stock transfer.")
        if work:
            if naval_segment(window) < work["segment"] + refuel_duration(state):
                raise ValueError("Refueling requires the recorded full naval movement segments in port.")
            if "ship_tanks" in work:
                after = with_ship_fuel(state, reviewed_tank_balances(state, work["full_fuel"], work["ship_tanks"]))
            else:
                after = with_fuel(state, work["full_fuel"])
            after.pop("refueling")
            after.pop("depleted_refuel_segments", None)
            operation = "complete"
        else:
            points = to_fraction(fuel_points)
            if type(full_fuel) is not int or full_fuel <= 0 or points <= 0 or limit is not None and points > limit:
                raise ValueError("Record the reviewed higher full-tank SMA and the required Fuel Points.")
            tanks = reviewed_tank_balances(state, full_fuel, ship_tanks or {})
            if not any(value > ship_fuel(state, uid) for uid, value in tanks.items()):
                raise ValueError("At least one ship needs fuel to reach its reviewed full tank.")
            after = {**state, "refueling": {"segment": service_segment, "full_fuel": full_fuel,
                                            "points": str(points), "facility": facility}}
            if ship_tanks or state.get("ship_fuel_surplus"):
                after["refueling"]["ship_tanks"] = tanks
            if fuel_nation:
                after["refueling"]["fuel_nation"] = fuel_nation
            if restriction:
                after["refueling"]["fuel_restriction"] = restriction
            if small_nsp:
                after["refueling"]["small_nsp"] = True
            operation = "start"
        payload = {"group_id": group, "side": side, "site": list(site), "window": window, "supplied": supplied,
                   "port_type": port["type"], "facility": facility, "codes": codes, "operation": operation,
                   "before_group": state, "after_group": after, "ruling": ruling.strip(), "counter_changes": [],
                   "fuel_budget": "game_turn", "phasing_side": phasing}
        if fuel_nation:
            payload["fuel_nation"] = fuel_nation
        if restriction:
            payload["fuel_restriction"] = restriction
        if small_nsp:
            payload["small_nsp"] = True
        append_event(view.action_history, "naval_refuel", payload,
                     f"{state['name']} · {'started' if operation == 'start' else 'completed'} port refueling")
        view.stack_changed.emit()
        view.history_changed.emit()
        return after

    def reorganize(self, group, *, detach=(), join=None, name="", ruling, detached_cargo=None, escort_refit_due=None):
        view = self.view
        if view.history_blocked():
            raise ValueError("Finish the active map action before reorganizing naval divisions.")
        window = view.movement_window()
        states = self.states()
        if group not in states or bool(detach) == bool(join) or not ruling.strip():
            raise ValueError("Select ships to detach or one group to recombine, and record the evidence.")
        source = states[group]
        if tuple(source["site"]) != view.selected_hex_key or not source["members"]:
            raise ValueError("Select the task group at this hex.")
        sides = {row["group_id"]: row["side"] for row in self.entries()}
        side = sides[group]
        if window[2] in TASK_GROUP_WINDOWS:
            self.check_side_order(side, window)
        if escort_refit_due is not None and (
                join or source["kind"] != ESCORT_GROUP or type(escort_refit_due) is not int or escort_refit_due != window[0] + 1):
            raise ValueError("Release ships from the standalone Escort/Support Group one Game Turn before their reviewed upgrade.")
        before = {group: source}
        if join:
            if source["kind"] == ESCORT_GROUP:
                raise ValueError("Select the convoy as the primary group before attaching its Escort/Support Group.")
            if join == group or join not in states or sides.get(join) != side or not states[join]["members"]:
                raise ValueError("Recombine two intact friendly task groups.")
            before[join] = states[join]
            manifests = {group: {"name": name.strip() or source["name"], "members": [*source["members"], *states[join]["members"]]}}
        else:
            if not name.strip() or len(set(detach)) != len(detach) or not set(detach) < set(source["members"]):
                raise ValueError("Name a new group and detach a proper subset of the source manifest.")
            escort_id = next((uid for uid, entry in active_escort_groups(source).items()
                              if set(detach) == entry["ships"].keys()), None)
            new = escort_id if escort_id and escort_id not in states else uuid4().hex
            manifests = {group: {"name": source["name"], "members": [uid for uid in source["members"] if uid not in detach]},
                         new: {"name": name.strip(), "members": [uid for uid in source["members"] if uid in detach]}}
        if before.keys() & self.engagements().keys():
            raise ValueError("Finish active transit combat before reorganizing its task groups.")
        destinations = {uid: gid for gid, manifest in manifests.items() for uid in manifest["members"]}
        if any(unit.get("deck_partner") and unit["naval_air_home"] in destinations
               and destinations[unit["naval_air_home"]] != destinations.get(unit["deck_partner"])
               for unit in view.units.values()):
            raise ValueError("Keep both carriers of a shared quarter-capacity deck together while an aircraft uses it.")
        if any(before.keys() & {row["anchors"][0], row["scattering"]["convoy"]}
               for row in self.pending_convoy_screens().values()):
            raise ValueError("Record the convoy's screened scattering losses before reorganizing.")
        from game.submarine_patrol import mandatory_convoy_checks

        if any(mandatory_convoy_checks(view, key) for key in before):
            raise ValueError("Resolve pending submarine detection before reorganizing a convoy.")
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
                if ratings[uid]["code"] == "NSP":
                    original = to_fraction((face.get("capacity_code") or "").removesuffix("D"))
                    if original.denominator == 1 and original > 0:
                        ratings[uid]["lift"] = max(0, int(original) - ship.get("nsp_losses", 0))
                elif ratings[uid]["code"] == "LC":
                    capacity = to_fraction((face.get("capacity_code") or "").removesuffix("D"))
                    if capacity.denominator == 1 and capacity > 0:
                        ratings[uid]["evacuation_lift"] = int(capacity)
        cargo_origin = {cid: key for key, state in before.items() for cid in state.get("cargo", {})}
        if detached_cargo is not None and (join or set(detached_cargo) - cargo_origin.keys()):
            raise ValueError("Choose consignments aboard the group being split.")
        if join:
            cargo_destinations = dict.fromkeys(cargo_origin, group)
        else:
            cargo_destinations = dict.fromkeys(cargo_origin, group)
            selected = detached_cargo
            if selected is None and not any(ratings[uid].get("lift") for uid in manifests[group]["members"]):
                selected = cargo_origin
            cargo_destinations.update(dict.fromkeys(selected or (), new))
        after = reorganized_groups(before, manifests, ratings, individual=True, cargo_destinations=cargo_destinations,
                                   escort_refit=escort_refit_due)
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
        for cid, old_group in cargo_origin.items():
            target = cargo_destinations[cid]
            uid = before[old_group]["cargo"][cid].get("unit_id")
            if uid and target != old_group:
                unit = view.units.get(uid)
                if not unit or unit.get("naval_cargo") != old_group or unit["hex_key"] is not None:
                    raise ValueError("The embarked counter must match its recorded convoy.")
                changes.append({"unit_id": uid, "before": unit, "after": {**unit, "naval_cargo": target}})
        self.record_group_change("naval_reorganize", window, side, before, after, changes, ruling,
                                 f"{source['name']} · {'recombined' if join else 'split'}", ratings=ratings, primary=group,
                                 cargo_destinations=cargo_destinations,
                                 **({"escort_refit_due": escort_refit_due} if escort_refit_due is not None else {}))
        return group if join else new

    def record_group_change(self, kind, window, side, before, after, changes, ruling, description, **evidence):
        view = self.view
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir) for change in changes}
        append_event(view.action_history, kind, {"window": window, "side": side, "before_groups": before, "after_groups": after,
                                                "counter_changes": changes, "ruling": ruling.strip(), **evidence}, description)
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()

    def entries_for_beach(self):
        history = self.view.action_history
        return history["entries"][:history["cursor"]]

    def hold(self, group, ruling, *, beach_support=None):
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
        if beach_support:
            from game.engineer_support import live_engineer_support
            support = live_engineer_support(self.view).get(beach_support)
            beach = tuple(support["site"]) if support else None
            if (not support or support["operation"] != "base_beach_craft" or support["side"] != side
                    or side != phasing_side(self.view.turn_state) or state["segment"] == segment
                    or tuple(state["site"]) not in {end for end, _ in self.view.movement_neighbors(beach, {})}
                    or any(code not in ("LC", "LB") for code in self.ship_codes([self.view.units[uid] for uid in state["members"]]))):
                raise ValueError("Use a fresh segment to base an LC/LB group off a friendly engineer-supported beach.")
            updated = hold_station(state, segment, 0, 0, beach=True)
            self.commit(group, side, window, state, updated, [], ruling=ruling, zones=[state["zone"]], cost=0,
                        hold=True, beach_support=beach_support)
            return
        cost = group_station_cost(state)
        idle_fuel = group_idle_fuel(state, segment)
        if state.get("long_sea_time") and segment - state["at_sea_since"] == 7:
            raise ValueError("Return to port during the last optional sea-time segment.")
        if state["segment"] == segment or state["fuel"] < cost + idle_fuel or not sea_time_available(state, segment):
            raise ValueError("Holding station needs a fresh segment, sufficient fuel and sea time remaining.")
        after = hold_station(state, segment, cost, idle_fuel)
        self.commit(group, side, window, state, after, [], ruling=ruling, zones=[state["zone"]], cost=cost, hold=True,
                    idle_fuel=idle_fuel)

    def commit(self, *args, **options):
        self.commit_movement([self.movement_row(*args, **options)])

    def movement_row(self, group, side, window, before, after, changes, *, ruling, zones, cost, ratings=None, hold=False, idle_fuel=0, escort_reviews=None,
               emergency_port_confirmed=False, search_plan=None, full_supply=False, extended_codes=None,
               fuel_emergency=None, dkm=None, beach_support=None, sea_variations=(), naval_ice=None, long_sea_time=False,
                     floatplane_plan=None, barges=(), barge_ports=None):
        if not ruling.strip():
            raise ValueError("Record the reviewed ship ratings or printed route and port-access evidence.")
        return {
            "group_id": group, "side": side, "window": window, "before_group": before, "after_group": after,
            "zones": zones, "cost": cost, "ratings": ratings, "ruling": ruling.strip(), "hold": hold, "idle_fuel": idle_fuel,
            "emergency_port_confirmed": emergency_port_confirmed,
            **({"escort_reviews": escort_reviews} if escort_reviews is not None else {}),
            **({"search": search_plan} if search_plan else {}),
            **({"floatplane_search": floatplane_plan} if floatplane_plan else {}),
            **({"full_supply": full_supply} if full_supply else {}),
            **({"long_sea_time": True} if long_sea_time else {}),
            **({"extended_codes": extended_codes} if extended_codes is not None else {}),
            **({"fuel_emergency": fuel_emergency} if fuel_emergency is not None else {}),
            **({"dkm": dkm} if dkm is not None else {}),
            **({"beach_base": beach_support} if beach_support is not None else {}),
            **({"sea_variations": sea_variations} if sea_variations else {}),
            **({"naval_ice": naval_ice} if naval_ice else {}),
            **({"landing_barges": barges} if barges else {}),
            **({"barge_ports": barge_ports} if barge_ports is not None else {}),
            "counter_changes": deepcopy(changes),
        }

    def landing_barges(self, group):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        barges = []
        for uid in group["members"]:
            ship = view.units.get(uid)
            if ship is None or ship["hex_key"] != tuple(group["site"]):
                continue
            definition = definitions.get(ship["type_id"], {})
            ratings = definition.get("naval", {}).get(view.effective_unit_face(ship), {})
            if definition.get("review_status") == "Verified" and (ratings.get("ship_type") or "").strip().upper() == "LB":
                barges.append(uid)
        return barges

    def storm_passenger_losses(self, barge_changes):
        changes = []
        for uid, shipment in lost_barge_passengers(barge_changes).items():
            unit = self.view.units.get(uid)
            if unit is None or unit.get("naval_cargo") != shipment:
                raise ValueError("Review the missing embarked ground counter before resolving the barge loss.")
            changes.append({"unit_id": uid, "before": unit, "after": None})
        return changes

    def civilian_barge_costs(self, group, barges):
        from rules.sides import nationality_key

        view = self.view
        definitions = view.load_unit_definitions_lookup()
        side = self.group_side(group)
        costs = {}
        for uid in barges:
            ship = view.units[uid]
            definition = definitions[ship["type_id"]]
            rating = definition["naval"][view.effective_unit_face(ship)]
            nation = nationality_key(definition.get("nationality") or "")
            try:
                points = to_fraction((rating.get("capacity_code") or "").removesuffix("D")) - ship.get("nsp_losses", 0)
            except ValueError:
                continue
            if side in ("axis", "allied") and nation and points > 0:
                costs[uid] = {"side": side, "nation": nation, "name": ship["name"], "points": str(points)}
        return costs

    def offshore_storm_losses(self, weather_state=None, *, variations=(), excluding=()):
        storms = {}
        active_engagements = self.engagements()
        storm_zones = {row["zone"].casefold() for row in variations if row["sea"] == "Stormy"}
        for uid, group in self.states().items():
            if (uid in excluding or uid in active_engagements or group["port"]
                    or not group["members"] or "Convoy" not in group["kind"]
                    or variations and group["zone"].casefold() not in storm_zones):
                continue
            barges = self.landing_barges(group)
            if barges and naval_weather(self.view, tuple(group["site"]), zone=group["zone"],
                                        weather_state=weather_state,
                                        pending_variations=variations).get("sea_condition") == "Stormy":
                changes = [{"unit_id": barge, "before": self.view.units[barge], "after": None} for barge in barges]
                storm = {"before_group": group, "after_group": sailing_loss_survivors(group, barges),
                         "counter_changes": changes}
                if costs := self.civilian_barge_costs(uid, barges):
                    storm["civilian_barges"] = costs
                if cargo := self.storm_passenger_losses(changes):
                    storm["cargo_losses"] = cargo
                storms[uid] = storm
        return storms

    def apply_storm_exposure(self, row, variations):
        before, sailed = row["before_group"], row["after_group"]
        if before is None or "Convoy" not in before["kind"]:
            return
        lost = self.landing_barges(before)
        if not lost:
            return
        zones = row["zones"]
        unknown_zones = []
        for index, zone in enumerate(zones):
            if index == len(zones) - 1:
                site = tuple(sailed["site"])
            else:
                site = tuple(before["site"]) if not index else None
            weather = naval_weather(self.view, site, zone=zone, pending_variations=variations)
            sea = weather.get("sea_condition")
            if sea not in ("Calm", "Rough", "Stormy"):
                unknown_zones.append(zone)
            if sea == "Stormy":
                row["storm_barges"] = {"zone": zone, "members": lost, "before_losses": sailed}
                if costs := self.civilian_barge_costs(row["group_id"], lost):
                    row["storm_barges"]["civilian_barges"] = costs
                row["after_group"] = sailing_loss_survivors(sailed, lost)
                if row["hold"]:
                    row["counter_changes"] = [{"unit_id": uid, "before": self.view.units[uid], "after": None} for uid in lost]
                else:
                    for change in row["counter_changes"]:
                        if change["unit_id"] in lost:
                            change["after"] = None
                if cargo := self.storm_passenger_losses(row["counter_changes"]):
                    row["storm_barges"]["cargo_losses"] = cargo
                break
        if unknown_zones:
            row["unreviewed_barge_weather"] = list(dict.fromkeys(unknown_zones))

    def apply_strategic_port_approach(self, row):
        after = row["after_group"]
        if not row["before_group"] or not after["port"] or not row["zones"]:
            return
        from game.naval_cargo import roll_convoy_lift_losses
        from game.pursuit import active_entries

        view = self.view
        site = tuple(after["site"])
        bases, _ = strategic_map_state(active_entries(view))
        base = next((base for base in bases.values() if base.get("navigation_hazard")
                     and tuple(base["location"]["hex_key"]) == site), None)
        if base is None:
            return
        if "storm_barges" in row:
            row["unreviewed_strategic_approach"] = base["id"]
            return
        arrivals = row["counter_changes"]
        occupied_decks = {ship for unit in view.units.values()
                          for ship in (unit.get("naval_air_home"), unit.get("deck_partner")) if ship}
        definitions = view.load_unit_definitions_lookup()
        ratings, shipping, unresolved_shipping = {}, {}, False
        for change in arrivals:
            uid, unit = change["unit_id"], change["before"]
            definition = definitions.get(unit["type_id"], {})
            face = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
            code = (face.get("ship_type") or "").strip().upper()
            if code == "NSP":
                try:
                    capacity = nsp_capacity(face)
                except (ValueError, ZeroDivisionError):
                    capacity = 0
                lift = capacity - unit.get("nsp_losses", 0)
                if definition.get("review_status") == "Verified" and lift > 0:
                    shipping[uid] = lift
                    ratings[uid] = {"code": code, "capacity": capacity}
                else:
                    unresolved_shipping = True
                continue
            if (definition.get("review_status") != "Verified" or code not in APPROACH_HULLS
                    or "flotilla" in (definition.get("unit_type") or "").casefold() or uid in occupied_decks):
                continue
            try:
                protection = to_fraction(face.get("protection"))
            except (ValueError, ZeroDivisionError):
                protection = 0
            if not 1 <= protection <= len(HIT_POINTS) or protection != int(protection):
                continue
            ratings[uid] = {"code": code, "protection": int(protection)}
        cargo = after.get("cargo", {})
        if cargo and (unresolved_shipping or any(item.get("terminal") for item in cargo.values())
                      or sum(convoy_load(item)[0] for item in cargo.values()) > sum(shipping.values())):
            for uid in shipping:
                ratings.pop(uid)
        if not ratings:
            row["unreviewed_strategic_approach"] = base["id"]
            return
        checks = {}
        for uid, rating in ratings.items():
            die = view.dice_service.roll("percentile", purpose="Strategic port approach")
            checks[uid] = {"approach": die, **rating}
            if die["value"] >= 98:
                checks[uid]["effect"] = view.dice_service.roll("1D10", purpose="Strategic port approach damage")
        unreviewed = [uid for uid in after["members"] if uid not in checks]
        row["after_group"], row["counter_changes"] = port_approach_result(after, arrivals, checks, unreviewed=unreviewed)
        row["strategic_approach"] = {"base_id": base["id"], "before_damage": after, "arrivals": arrivals, "checks": checks}
        if unreviewed:
            row["strategic_approach"]["unreviewed"] = unreviewed
        capacity, lost = port_approach_shipping_losses(checks, row["counter_changes"])
        if cargo and lost:
            remaining, rolls, ground, changes = roll_convoy_lift_losses(
                view, row["group_id"], cargo, capacity, lost,
                lambda: view.dice_service.roll("1D10", purpose="Navigation cargo loss allocation"),
            )
            row["after_group"] = {**row["after_group"], "cargo": remaining}
            row["strategic_approach"]["cargo_loss"] = {"remaining": remaining, "rolls": rolls, "ground_losses": ground,
                                                      "counter_changes": changes}

    def commit_movement(self, rows):
        view = self.view
        history = view.action_history
        staged = {**history, "entries": list(history["entries"])}
        changes = []
        variations = rows[0].get("sea_variations", ())
        if any(item["sea"] == "Stormy" for item in variations):
            offshore = self.offshore_storm_losses(variations=variations, excluding={row["group_id"] for row in rows})
            if offshore:
                rows[0]["offshore_storms"] = offshore
        for row in rows:
            self.apply_storm_exposure(row, variations)
            self.apply_strategic_port_approach(row)
            after = row["after_group"]
            action = ("sailed together" if "joint_sailing" in row else "held station" if row["hold"] else
                      "formed" if not row["before_group"] else "arrived" if after["port"] else "sailed")
            description = f"{after['name']} \u00b7 {action}"
            if storm := row.get("storm_barges"):
                description += f" \u00b7 {len(storm['members'])} landing barge counter(s) lost in {storm['zone']}"
            if unknown := row.get("unreviewed_barge_weather"):
                description += f" \u00b7 landing barge exposure unreviewed in {', '.join(unknown)}"
            if offshore := row.get("offshore_storms"):
                count = sum(len(storm["counter_changes"]) for storm in offshore.values())
                description += f" \u00b7 {count} additional offshore landing barge counter(s) lost"
            if approach := row.get("strategic_approach"):
                sunk = len(approach["arrivals"]) - len(after["members"])
                damaged = sum(change["after"] is not None
                              and any(change["after"].get(field, 0) > change["before"].get(field, 0)
                                      for field in ("naval_hits", "nsp_losses"))
                              for change in row["counter_changes"])
                description += f" \u00b7 strategic approach: {damaged} damaged, {sunk} sunk"
                if count := len(approach.get("unreviewed", ())):
                    description += f" \u00b7 {count} require approach review"
            if "unreviewed_strategic_approach" in row:
                description += " \u00b7 strategic approach damage requires review"
            append_event(staged, "naval_task_group", row, description)
            changes.extend(counter_changes(staged["entries"][staged["cursor"] - 1]))
        if len(rows) > 1:
            validate_joint_sailings(staged["entries"], staged["cursor"])
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir) for change in changes if change["after"] is not None}
        site = tuple(rows[-1]["after_group"]["site"])
        new_hex = view.movement_hex_record(site) if site not in view.hexes else None
        history.update(staged)
        if new_hex is not None:
            view.hexes[site] = new_hex
        view.selected_hex_key = site
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        if not changes and view.units.get(view.selected_unit_id, {}).get("hex_key") != site:
            view.select_unit(None)
        view.stack_changed.emit()
        view.history_changed.emit()
