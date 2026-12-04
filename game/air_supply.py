"""Campaign air supply flights and staged Infantry SRPs."""
from copy import deepcopy

from counters.counter_faces import face_pixmap
from game.movement_sequence import sortie
from game.action_history import append_event, replacement_history
from game.air_transfer import AirMission
from game.air_mission_defense import AirMissionDefense
from game.air_contact_route import AirContactRoute, LEGS, route_points
from maps.mapping_fields import terrain_component_verified
from rules.air_supply import air_supply_capacity, air_supply_ratings, drop_groups
from rules.foundations import format_fraction, to_fraction
from rules.logistics import air_supply_available, infantry_air_stock, supply_balances
from rules.turn_sequence import phasing_side


class AirSupply(AirMission):
    def entries(self):
        history = self.view.action_history
        return history["entries"][:history["cursor"]]

    def stock_choices(self, site):
        side = phasing_side(self.view.turn_state)
        entries = self.entries()
        result = [(resource, nation, "") for (owner, nation, key), (lp, gsp) in supply_balances(entries).items()
                  if owner == side and key == site for resource, amount in (("gsp", gsp), ("lp", lp)) if amount > 0]
        result.extend(("infantry", nation, service) for (owner, nation, service, key), srps in infantry_air_stock(entries).items()
                      if owner == side and key == site and srps > 0)
        return sorted(result)

    def resolve_drop_reference(self, reference):
        ref = reference.strip().casefold()
        if ":" not in ref:
            raise ValueError("Enter the printed drop-zone reference with its region, such as HP-A:2130.")
        view = self.view
        region = ref.rsplit(":", 1)[0]
        keys = [key for key in view.map_definitions if key[1].casefold() == region
                and view.movement_hex_record(key)["game_reference"].casefold() == ref]
        if len(keys) != 1:
            raise ValueError("The drop-zone reference must identify exactly one mapped hex.")
        return keys[0]

    def quote(self, aircraft_ids, operation, identity, amount, destination, *, aqm=False, waypoint=None, contacts=()):
        view = self.view
        window = view.movement_window()
        side = phasing_side(view.turn_state)
        if not aircraft_ids or len(set(aircraft_ids)) != len(aircraft_ids):
            raise ValueError("Select one or more distinct supply aircraft.")
        if type(aqm) is not bool:
            raise ValueError("Confirm whether the aircraft are assigned to an Air Quartermaster.")
        resource, nation, service = identity
        amount = to_fraction(amount)
        if amount <= 0 or resource == "lp" and amount.denominator != 1 or (
                operation == "airdrop" and (resource != "gsp" or amount.denominator != 1)):
            raise ValueError("Enter a positive supply load. Airdrops carry whole GSPs only.")
        origin = view.selected_hex_key
        aircraft, loads = [], []
        for uid in aircraft_ids:
            unit, allegiance, definition, face = self.ready_aircraft(uid)
            if allegiance != side or unit["hex_key"] != origin:
                raise ValueError("Use phasing-side aircraft based at the departure stockpile.")
            aircraft.append(unit)
            loads.append({"unit_id": uid, **air_supply_ratings(definition, face, aqm)})
        self.check_launch_capacity(origin, side, aircraft_ids)
        if destination == origin:
            raise ValueError("Choose a different destination.")
        if operation == "airlift":
            if destination not in self.airbases() or not self.can_land(destination, side):
                raise ValueError("Airlift supplies to a known friendly owned airbase.")
        else:
            props = view.map_definitions.get(destination, {})
            if not terrain_component_verified(props) or props.get("surface") not in ("Land", "Mixed land/water"):
                raise ValueError("Select a verified land or mixed land/water drop zone.")
        eligible = air_supply_available(self.entries(), side, nation, service, origin, window[:2], resource)
        if amount > eligible:
            raise ValueError(f"Only {format_fraction(eligible)} at this base is eligible to load this Player Turn.")
        maximum = 2 * min(to_fraction(load["printed_range"]) for load in loads)
        points = route_points(origin, destination, contacts, "outbound") if contacts else (
            [origin, waypoint, destination] if waypoint and waypoint not in (origin, destination) else [origin, destination])
        distance = 0
        for left, right in zip(points, points[1:]):
            segment = self.flight_distances(left, [right], maximum, aircraft).get(right)
            if segment is None:
                raise ValueError("Review aircraft range and neutral overflight permission along the supply route.")
            distance += segment
        weather = view.evaluate_hex_weather(destination).get("value") or {}
        if weather.get("temperature") not in ("H", "C", "F"):
            raise ValueError("The destination needs a confirmed temperature for air cargo accounting.")
        freezing = weather["temperature"] == "F"
        _, capacity = air_supply_capacity(distance, loads, freezing, operation, resource)
        if amount > capacity:
            raise ValueError(f"These aircraft can carry {format_fraction(capacity)} to this destination.")
        row = {"side": side, "nation": nation, "service": service, "window": window, "operation": operation,
               "resource": resource, "amount": str(amount), "capacity": str(capacity), "distance": distance,
               "freezing": freezing, "aqm_assignment": aqm, "aircraft_loads": loads,
               "origin": list(origin), "destination": list(destination)}
        if resource == "lp":
            from game.supply_profiles import emplaced_terminal

            row["delay_lp"] = bool(emplaced_terminal(view, nation, origin) and emplaced_terminal(view, nation, destination))
        return aircraft, row

    def fly(self, aircraft_ids, operation, identity, amount, destination, *, ruling, modifier=0, aqm=False,
            manual_faces=None, defense=None, defense_faces=None, contacts=None, escort=None):
        view = self.view
        if defense is not None and not isinstance(defense, dict):
            raise ValueError("Record the reviewed escort and defense contact.")
        waypoint = defense.get("waypoint") if defense else None
        if waypoint is not None:
            if not isinstance(waypoint, (list, tuple)) or len(waypoint) != 4:
                raise ValueError("Choose a mapped mid-course waypoint.")
            waypoint = view.canonical_hex_key(waypoint)
            defense = {**defense, "waypoint": waypoint}
        if waypoint is not None and waypoint in (view.selected_hex_key, destination):
            raise ValueError("A mid-course waypoint must be between the departure base and destination.")
        if contacts is not None:
            if defense is not None or operation != "airdrop" or len(aircraft_ids) != 1:
                raise ValueError("Use an ordered defense route with one GSP-drop aircraft.")
            contacts = self.contact_settings(contacts, destination)
        aircraft, row = self.quote(aircraft_ids, operation, identity, amount, destination, aqm=aqm, waypoint=waypoint,
                                   contacts=contacts or ())
        escort_id = escort if contacts is not None else (defense or {}).get("escort")
        flight_ids = [*aircraft_ids, escort_id] if escort_id else aircraft_ids
        order = sortie(view, row["side"], f"air_supply:{operation}", flight_ids, destination)
        if not ruling.strip() or type(modifier) is not int:
            raise ValueError("Record the reviewed route, operating conditions and any disruption DRM.")
        mission = {"kind": "airlift" if operation == "airlift" else "airdrop", "player_turn": row["window"][:2]}
        snapshots = [(unit, unit, mission) for unit in aircraft]
        new_hex = view.movement_hex_record(destination) if destination not in view.hexes else None
        delivered = to_fraction(amount)
        rolls = []

        def release(attempted):
            nonlocal delivered
            delivered = to_fraction(attempted)
            groups = drop_groups(int(delivered)) if delivered else []
            if manual_faces is not None and groups and len(manual_faces) != len(groups):
                raise ValueError("Supply one manual die face per group of up to three GSPs.")
            for index, group in enumerate(groups):
                faces = None if manual_faces is None else [manual_faces[index]]
                roll = view.dice_service.roll("1D10", manual_faces=faces, purpose="GSP airdrop disruption")
                rolls.append(roll)
                if roll["value"] + modifier < 2:
                    delivered -= group

        if contacts is not None:
            plan = AirContactRoute(self, aircraft[0], destination, contacts, escort, row)
            current, launched, spent, attempted, evidence = plan.resolve(release, defense_faces)
            snapshots = [(plan.units[uid], current[uid], {**mission, "kind": kind}) for uid, kind in launched.items()]
            row.update(requested_amount=row["amount"], amount=spent, attempted=attempted, contact_route=evidence)
        elif defense is not None:
            if operation != "airdrop" or len(aircraft) != 1:
                raise ValueError("Live defense currently supports one GSP-drop aircraft and an optional fighter escort.")
            plan = AirMissionDefense(view, destination, aircraft[0], defense)
            surviving_plane, fighter, escort, attempted, evidence = plan.resolve(row, manual_faces=defense_faces)
            delivered = to_fraction(attempted)
            snapshots = [(aircraft[0], surviving_plane, mission)]
            if plan.fighter is not None:
                snapshots.append((plan.fighter, fighter, {**mission, "kind": "interception"}))
            if plan.escort is not None:
                snapshots.append((plan.escort, escort, {**mission, "kind": "escort"}))
            row.update(requested_amount=row["amount"], attempted=attempted, defense=evidence)
            if surviving_plane is not None:
                row["amount"] = attempted
        changes = [{"unit_id": before["unit_id"], "before": deepcopy(before),
                    "after": None if after is None else {**deepcopy(after), "last_air_mission": used}}
                   for before, after, used in snapshots]
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                   for change in changes if change["after"] is not None}
        if operation == "airdrop" and contacts is None:
            release(delivered)
        payload = {**row, "delivered": str(delivered), "modifier": modifier, "rolls": rolls,
                   "ruling": ruling.strip(), "counter_changes": changes, **order}
        planned = row.get("requested_amount", row["amount"])
        description = f"{format_fraction(delivered)} of {planned} {identity[0].upper()} delivered to {view.mapped_hex_reference(destination)}"
        append_event(view.action_history, "air_supply", payload, description)
        if new_hex is not None:
            view.hexes[destination] = new_hex
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
        return payload

    def contact_settings(self, contacts, destination):
        origin = self.view.selected_hex_key
        if not isinstance(contacts, list) or not contacts:
            raise ValueError("Add at least one outbound, target, or return contact.")
        checked = []
        for row in contacts:
            if (not isinstance(row, dict) or row.get("leg") not in LEGS
                    or not isinstance(row.get("fighters"), list)
                    or any(not isinstance(fighter, dict) or not isinstance(fighter.get("id"), str) for fighter in row["fighters"])):
                raise ValueError("Record the contact's leg and assigned interceptors.")
            leg = row["leg"]
            adjacent = row.get("dtm_adjacent_aa")
            if adjacent is not None and (leg != "target" or type(adjacent) is not int or adjacent < 0):
                raise ValueError("Review the strongest single adjacent AA hex for a determined drop at the target.")
            raw = row.get("site")
            if leg != "target" and (not isinstance(raw, (list, tuple)) or len(raw) != 4):
                raise ValueError("Choose an on-map hex for the mid-course contact.")
            site = destination if leg == "target" else self.view.canonical_hex_key(raw)
            if (leg != "target" and site in (origin, destination)
                    or not row["fighters"] and not row.get("aa") and adjacent is None
                    or checked and LEGS.index(leg) < LEGS.index(checked[-1]["leg"])):
                raise ValueError("Order mid-course contacts before or after the target, and assign at least one defense per contact.")
            if checked and (leg, site) == (checked[-1]["leg"], checked[-1]["site"]):
                prior = checked[-1]
                if prior.get("aa") and row.get("aa"):
                    raise ValueError("Record AA once for each contact hex.")
                prior["fighters"] = [*prior["fighters"], *row["fighters"]]
                if row.get("aa"):
                    prior.update(aa=row["aa"], aa_drm=row.get("aa_drm"))
                if adjacent is not None:
                    if prior.get("dtm_adjacent_aa", adjacent) != adjacent:
                        raise ValueError("Use one adjacent AA review for the determined drop.")
                    prior["dtm_adjacent_aa"] = adjacent
            else:
                checked.append({**row, "site": site})
        return checked

    def infantry_stock(self, site, scope, amount, operation, ruling):
        view = self.view
        side, nation, service, theatre = scope
        if (view.history_blocked() or view.movement_window()[2] != "initial_administration"
                or side != phasing_side(view.turn_state) or not self.friendly_owned(site, side) or site not in self.airbases()):
            raise ValueError("Stage or release Infantry SRPs at a friendly airbase during owning Initial Phase administration.")
        if scope not in replacement_history(self.entries())[0]:
            raise ValueError("Choose an existing theatre replacement pool for the Infantry SRPs.")
        append_event(view.action_history, "infantry_air_stock", {
            "site": list(site), "side": side, "nation": nation, "service": service, "theatre": theatre,
            "operation": operation, "amount": str(to_fraction(amount)), "player_turn": view.movement_window()[:2],
            "ruling": ruling.strip(),
        }, f"{operation.title()} Infantry SRPs at {view.mapped_hex_reference(site)}")
        view.history_changed.emit()
