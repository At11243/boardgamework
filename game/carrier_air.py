"""Campaign entry points for deck readiness, basing and launch."""
from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.air_readiness import AirReadiness
from game.airbases import floatplane_base
from game.air_transfer import AirMission, winter_air_issue
from game.naval_task_groups import NavalTaskGroups
from rules.air_operations import aircraft_wing_size, printed_air_range
from rules.carrier_air import (
    CARRIER_AIR, DECK_TYPES, FLIGHT_DECKS, SHIP_LAUNCH_FACILITIES, cap_orders, carrier_air_outcome, deck_capacity,
    deck_fuel, deck_load, deck_mission_type, eligible_deck_aircraft, operating_deck_capacity, require_ready_deck,
    ship_launch_only,
)
from rules.foundations import to_fraction
from rules.naval_task_groups import TASK_GROUP_WINDOWS
from rules.naval_air_strike import NAVAL_AIR_STRIKE, naval_flights
from rules.naval_air_spotting import BANDS
from rules.sides import nationality_key


def naval_atac_efficiency(view, definition):
    """Use NEM for air arms of a navy under R16a 11.A.7."""
    from game.soviet_recovery import soviet_food_effects
    from rules.naval_combat import surface_gunnery_drms

    service = nationality_key(definition.get("service") or "")
    navy = {"faa": "Britain & Australia", "fleet air arm": "Britain & Australia", "royal navy": "Britain & Australia", "usn": "USA",
            "us navy": "USA", "united states navy": "USA", "usmc": "USA", "usmcas": "USA",
            "us marine corps": "USA", "vmf": "USSR", "soviet navy": "USSR", "soviet naval aviation": "USSR"}.get(service)
    if navy is None:
        return None
    return surface_gunnery_drms(view.turn_state["year"], "Calm", {"navy": navy, "radar": False},
                                soviet_famine=soviet_food_effects(view).famine)["efficiency"]


def patrol_gci(view, definition, carrier_face):
    if "R" not in (carrier_face.get("capacity_code") or ""):
        return False
    state = view.turn_state
    service = nationality_key(definition.get("service") or "")
    date = state["year"], state["month"]
    return (date >= (1942, 1) and service in ("fleet air arm", "faa", "royal navy")
            or date >= (1943, 3) and service in ("usn", "us navy", "united states navy"))


class CarrierAir:
    def __init__(self, view):
        self.view = view
        self.groups = NavalTaskGroups(view)
        self.air = AirMission(view)

    def ships(self, site=None):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        for gid, group in self.groups.states().items():
            if not group.get("site") or (site is not None and tuple(group["site"]) != site):
                continue
            for uid in group["members"]:
                unit = view.units.get(uid)
                if not unit or unit.get("hex_key") != tuple(group["site"]):
                    continue
                definition = definitions.get(unit["type_id"], {})
                face = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
                if definition.get("review_status") == "Verified" and face.get("ship_type") in DECK_TYPES:
                    yield uid, (unit, gid, group, face)

    def patrols(self, side, zone):
        if not zone:
            return {}
        view = self.view
        window = view.movement_window()
        history = view.action_history
        assigned = cap_orders(history["entries"][:history["cursor"]], window[:2])
        ships = dict(self.ships())
        definitions = view.load_unit_definitions_lookup()
        patrols = {}
        for uid, order in assigned.items():
            ship = order["ship"]
            if order["side"] != side or ship not in ships or uid not in view.units:
                continue
            vessel, gid, group, carrier_face = ships[ship]
            unit = view.units[uid]
            if (group["port"] or group["zone"].upper() != zone.upper() or self.groups.group_side(gid) != side
                    or carrier_face["ship_type"] not in FLIGHT_DECKS or vessel.get("naval_port_work")
                    or vessel.get("naval_emergency_required") or unit.get("naval_air_home") != ship
                    or unit.get("air_base") or unit.get("deck_transport") or unit.get("mission")):
                continue
            definition = definitions.get(unit["type_id"], {})
            face = view.effective_unit_face(unit)
            ratings = definition.get("aircraft", {}).get(face, {})
            kind = deck_mission_type((ratings.get("aircraft_type_code") or "").strip().upper(), "cap")
            if (not kind or not aircraft_wing_size(definition, face)
                    or not eligible_deck_aircraft(carrier_face["ship_type"], kind, ratings.get("capacity_code") or "")):
                continue
            patrols[uid] = {**order, "group": gid, "site": group["site"], "zone": group["zone"],
                            "type": kind, "gci": patrol_gci(view, definition, carrier_face)}
        return patrols

    def exclusive_assignment(self, uid):
        from game.initial_phase import naval_air_assignments

        role = naval_air_assignments(self.view).get(uid, {}).get("role")
        return {"cap": "The aircraft has a CAP assignment for this Player Turn.",
                "convoy_protection": "This aircraft is committed to convoy protection for the Game Turn."}.get(role)

    def occupants(self, ship, partner=None):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        return {uid: {"wings": str(aircraft_wing_size(definitions.get(unit["type_id"], {}), view.effective_unit_face(unit))),
                      "transport": unit.get("deck_transport", False)}
                for uid, unit in view.units.items()
                if unit.get("naval_air_home") == ship
                or partner and {ship, partner}.intersection((unit.get("naval_air_home"), unit.get("deck_partner")))}

    def partners(self, ship):
        ships = dict(self.ships())
        if ship not in ships:
            return {}
        _, gid, _, face = ships[ship]
        try:
            if deck_capacity(face.get("capacity_code")) != to_fraction("1/4"):
                return {}
        except ValueError:
            return {}
        return {uid: info for uid, info in ships.items()
                if uid != ship and info[1] == gid and (info[3].get("capacity_code") or "").startswith("*")
                and not info[0].get("naval_port_work") and not info[0].get("naval_emergency_required")}

    def support(self, ship, partner):
        if partner is None:
            return None
        info = self.partners(ship).get(partner)
        if not info:
            raise ValueError("Both quarter-capacity carriers must be operational in the same task group.")
        return {"ship": partner, "capacity": info[3]["capacity_code"]}

    def shore_candidates(self, ship, *, transport=False):
        view = self.view
        record = dict(self.ships()).get(ship)
        if record is None:
            return {}
        _, gid, _, profile = record
        side = self.groups.group_side(gid)
        definitions = view.load_unit_definitions_lookup()
        result = {}
        for uid, unit in view.units.items():
            site = unit["hex_key"]
            definition = definitions.get(unit["type_id"], {})
            face = view.effective_unit_face(unit)
            ratings = definition.get("aircraft", {}).get(face, {})
            if (site and (unit.get("air_base") or {}).get("kind") == "airbase"
                    and aircraft_wing_size(definition, face) and view.campaign_unit_side(definition, unit) == side
                    and eligible_deck_aircraft(profile["ship_type"], ratings.get("aircraft_type_code", ""),
                                               ratings.get("capacity_code") or "", transport=transport)):
                result[uid] = unit
        return result

    def available_sites(self, ship, side):
        return {key: base for key, base in self.air.airbases().items()
                if self.air.can_land(key, side)}

    def record(self, ship, uid, operation, *, ruling, shore=None, mission=None, target=None, transport=False, partner=None):
        if operation == "turnaround":
            return self.turnaround(ship, uid, ruling)
        view, window = self.view, self.view.movement_window()
        record = dict(self.ships()).get(ship)
        unit = view.units.get(uid)
        if not record or not unit or not ruling.strip() or view.history_blocked():
            raise ValueError("Select a verified carrier, aircraft and reviewed operating evidence.")
        if operation != "review" and (restriction := self.exclusive_assignment(uid)):
            raise ValueError(restriction)
        carrier, gid, group, profile = record
        side = self.groups.group_side(gid)
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
        face = view.effective_unit_face(unit)
        rating = definition.get("aircraft", {}).get(face, {})
        wings = aircraft_wing_size(definition, face)
        kind, codes = rating.get("aircraft_type_code") or "", rating.get("capacity_code") or ""
        if not wings or view.campaign_unit_side(definition, unit) != side or view.campaign_control_issue(definition):
            raise ValueError("Choose a verified aircraft of the ship's side.")
        if carrier.get("naval_port_work") or carrier.get("naval_emergency_required") or gid in self.groups.engagements():
            raise ValueError("The ship must be clear of active combat and emergency port work.")
        if operation != "board":
            transport = unit.get("deck_transport", False)
        if not eligible_deck_aircraft(profile["ship_type"], kind, codes, transport=transport):
            raise ValueError("The aircraft's active codes are unsuitable for this ship and operation.")
        site = tuple(group["site"])
        ship_launched = ship_launch_only(profile["ship_type"], codes)
        partner = partner if operation == "board" else unit.get("deck_partner")
        support = self.support(ship, partner) if operation != "fly_off" else None
        if group["port"] and not self.groups.verified_port(site, side):
            raise ValueError("Review the friendly port before operating its carrier.")
        if window[2] in TASK_GROUP_WINDOWS and operation in ("board", "fly_off"):
            self.groups.check_side_order(side, window)
        reach = printed_air_range(rating)
        row = {"operation": operation, "ship": ship, "aircraft": uid, "deck_type": profile["ship_type"],
               "aircraft_type": kind, "codes": codes, "wings": str(wings), "capacity": profile.get("capacity_code"),
               "site": list(site), "window": window, "ruling": ruling.strip(), "side": side,
               "group_id": gid, "before_group": group, "occupants": self.occupants(ship, partner),
               "transport": transport, "range": str(reach), "distance": 0, "ship_condition": carrier.get("naval_hits", 0)}
        if support:
            row["support_deck"] = support
        if operation in ("board", "fly_off"):
            ashore = view.canonical_hex_key(shore) if shore else unit["hex_key"]
            known = self.available_sites(ship, side)
            if ashore not in known:
                raise ValueError("Select a friendly accessible shore airbase in range.")
            if issue := floatplane_base(view, ashore, rating, incoming=unit if operation == "fly_off" else None)[0]:
                raise ValueError(issue)
            if operation == "board" and (unit.get("air_base") or {}).get("hex_key") != list(ashore):
                raise ValueError("The aircraft needs an active shore-base assignment at the departure site.")
            if ship_launched:
                if operation == "board":
                    from rules.engineering import naval_facility_works

                    history = view.action_history
                    works = naval_facility_works(history["entries"][:history["cursor"]])
                    facility = next((name for name in sorted(SHIP_LAUNCH_FACILITIES) if (site, name) in works), "")
                    row["ship_launch_facility"] = facility
                elif (issue := winter_air_issue(view, site, definition, face)) or (issue := winter_air_issue(view, ashore, definition, face)):
                    raise ValueError(issue)
            row["shore"] = known[ashore]
            row["distance"] = self.distance(site, ashore, reach, unit)
            if operation == "board":
                ready = AirReadiness(view, ashore).saved(side) or {}
                row["shore_ready"] = any(item["unit_id"] == uid and to_fraction(item["wings"]) == wings
                                         for item in ready.get("aircraft", ()))
            else:
                row["stack_order"] = max((item["stack_order"] for item in view.units.values()
                                          if item["hex_key"] == ashore), default=-1) + 1
        elif operation == "launch":
            from rules.air_operations import air_supply_allows_mission

            if not air_supply_allows_mission(view.ground_supply_status(unit), mission):
                raise ValueError("Aircraft in severely restricted supply may only fly Transfer missions.")
            if issue := winter_air_issue(view, site, definition, face):
                raise ValueError(issue)
            if "F" in codes:
                from game.sea_ice import sea_ice_conditions
                from rules.sea_ice import FULL_ICE

                if sea_ice_conditions(view).get(site) in (*FULL_ICE, "coastal"):
                    raise ValueError("Code F aircraft cannot operate from frozen water (R16a 5.B.4.f).")
            if profile["ship_type"] == "CVS":
                from rules.naval_task_groups import naval_segment

                if window[2] not in TASK_GROUP_WINDOWS or group["segment"] == naval_segment(window):
                    raise ValueError("A CVS needs to remain stationary at a coastal site while operating floatplanes.")
                props = view.map_definitions.get(site, {})
                if props.get("surface") != "Mixed land/water":
                    raise ValueError("A CVS needs a reviewed port, anchorage, atoll or coastal hex for flight operations.")
            target = view.canonical_hex_key(target) if target else site
            row.update(mission=mission, mission_type=deck_mission_type(kind, mission), target=list(target),
                       distance=self.distance(site, target, reach, unit))
        updated, after, cost = carrier_air_outcome(row, unit)
        row.update(after_group=after, cost=cost, counter_changes=[{"unit_id": uid, "before": unit, "after": updated}])
        append_event(view.action_history, CARRIER_AIR, row, f"{unit['name']} · {operation.replace('_', ' ')} · {carrier['name']}")
        pictures = {uid: face_pixmap(updated, view.counter_project_dir)} if updated["hex_key"] is not None else {}
        view.apply_combat_counter_snapshots(row["counter_changes"], "after", pictures)
        view.history_changed.emit()
        view.stack_changed.emit()
        return row

    def distance(self, origin, destination, reach, unit):
        distance = 0 if origin == destination else self.air.flight_distances(origin, [destination], reach, (unit,)).get(destination)
        if distance is None:
            raise ValueError("The aircraft needs a reviewed in-range flight between the ship and the selected hex.")
        return distance

    def strike_deck(self, unit, side, definition, face, *, cost=1, continuing_asw=False):
        if restriction := self.exclusive_assignment(unit["unit_id"]):
            raise ValueError(restriction)
        ship = unit.get("naval_air_home")
        record = dict(self.ships()).get(ship)
        if not record:
            raise ValueError("Select an aircraft aboard a surviving reviewed carrier.")
        carrier, gid, group, profile = record
        rating = definition.get("aircraft", {}).get(face, {})
        codes = rating.get("capacity_code") or ""
        kind = rating.get("aircraft_type_code") or ""
        if (self.groups.group_side(gid) != side or carrier.get("naval_port_work")
                or carrier.get("naval_emergency_required") or gid in self.groups.engagements()
                or not eligible_deck_aircraft(profile["ship_type"], kind, codes) or "I" in codes):
            raise ValueError("An offensive sortie needs a friendly operating deck and eligible aircraft.")
        site = tuple(group["site"])
        if issue := winter_air_issue(self.view, site, definition, face):
            raise ValueError(issue)
        if "F" in codes:
            from game.sea_ice import sea_ice_conditions
            from rules.sea_ice import FULL_ICE

            if sea_ice_conditions(self.view).get(site) in (*FULL_ICE, "coastal"):
                raise ValueError("Code F aircraft cannot operate from frozen water.")
        partner = unit.get("deck_partner")
        evidence = {"ship": ship, "group_id": gid, "before_group": group, "origin": list(site),
                    "capacity": profile.get("capacity_code"), "occupants": self.occupants(ship, partner),
                    "support_deck": self.support(ship, partner), "deck_type": profile["ship_type"],
                    "printed_type": kind}
        wings = str(aircraft_wing_size(definition, face))
        sortie, landing = self.recent_strike(unit["unit_id"])
        repeat = bool(sortie and landing and landing["payload"]["sortie"] == sortie["action_id"])
        require_ready_deck(evidence, unit, self.view.movement_window(), wings, repeat=repeat or continuing_asw)
        if repeat and not continuing_asw:
            evidence["turnaround"] = landing["action_id"]
        evidence["after_group"] = deck_fuel(group, ship, cost)
        if not cost:
            evidence["launch_cost"] = 0
        return evidence

    def recent_strike(self, uid):
        view = self.view
        history, turn = view.action_history, view.movement_window()[:2]
        landing = None
        for entry in reversed(history["entries"][:history["cursor"]]):
            kind, row = entry["kind"], entry.get("payload")
            if kind not in (NAVAL_AIR_STRIKE, CARRIER_AIR) or row["window"][:2] != turn:
                continue
            if kind == CARRIER_AIR and row["aircraft"] == uid and row["operation"] == "turnaround":
                landing = landing or entry
            elif kind == NAVAL_AIR_STRIKE and naval_flights(row).get(uid, {}).get("carrier"):
                return entry, landing
        return None, None

    def turnaround(self, ship, uid, ruling):
        view, window = self.view, self.view.movement_window()
        sortie, landing = self.recent_strike(uid)
        if (not ruling.strip() or view.history_blocked() or window[2] not in TASK_GROUP_WINDOWS
                or not sortie or landing or uid not in view.units):
            raise ValueError("Review a carrier strike that has not already recovered in this Player Turn.")
        strike = sortie["payload"]
        member = naval_flights(strike)[uid]
        plane, carrier = member["aircraft"], member["carrier"]
        if plane["type"] not in ("A", "D") or carrier["ship"] != ship:
            raise ValueError("Only Type A or D naval strike aircraft can recover for a second naval-segment attempt.")
        reach = to_fraction(plane["range"]) * to_fraction(BANDS[plane["band"]][0])
        unit = view.units[uid]
        evidence = self.recovery(uid, ship, {"side": strike["side"], "position": carrier["target_site"], "range": str(reach)})
        row = {**evidence, "operation": "turnaround", "ship": ship, "aircraft": uid, "sortie": sortie["action_id"],
               "site": evidence["before_group"]["site"], "window": window, "side": strike["side"], "cost": 1,
               "ruling": ruling.strip(), "counter_changes": [{"unit_id": uid, "before": unit, "after": unit}]}
        append_event(view.action_history, CARRIER_AIR, row, f"{unit['name']} · recovered for naval turnaround")
        view.history_changed.emit()
        view.stack_changed.emit()
        return row

    def recovery(self, uid, ship, flight, unit=None):
        record = dict(self.ships()).get(ship)
        if not record:
            raise ValueError("The assigned carrier is unavailable for recovery.")
        carrier, gid, group, face = record
        side = self.groups.group_side(gid)
        if (side != flight["side"] or group["port"] or carrier.get("naval_port_work")
                or carrier.get("naval_emergency_required") or gid in self.groups.engagements()):
            raise ValueError("Recover aboard the friendly operating carrier at sea.")
        site = tuple(group["site"])
        unit = unit or self.view.units[uid]
        definition = self.view.load_unit_definitions_lookup().get(unit["type_id"], {})
        active = self.view.effective_unit_face(unit)
        codes = definition.get("aircraft", {}).get(active, {}).get("capacity_code") or ""
        if ship_launch_only(face.get("ship_type"), codes):
            raise ValueError("Code Y aircraft land at a friendly airbase (R16a 5.B.4.s).")
        if issue := winter_air_issue(self.view, site, definition, active):
            raise ValueError(issue)
        wings = aircraft_wing_size(definition, active)
        if not wings or flight.get("position") is None or flight.get("range") is None:
            raise ValueError("Review the returning aircraft's face, position and available range.")
        partner = unit.get("deck_partner")
        support = self.support(ship, partner)
        occupants = self.occupants(ship, partner)
        capacity = operating_deck_capacity(face.get("capacity_code"), group, ship, support)
        deck_load(capacity, occupants, uid, wings)
        reach = to_fraction(flight["range"])
        distance = self.distance(tuple(flight["position"]), site, reach, unit)
        return {"group_id": gid, "before_group": group, "after_group": deck_fuel(group, ship, 1),
                "capacity": face["capacity_code"], "occupants": occupants, "range": str(reach),
                "wings": str(wings), "distance": distance, "support_deck": support}
