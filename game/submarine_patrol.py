"""Reviewed submarine deployments and encounters on the campaign sea network."""

from counters.counter_faces import face_pixmap, flipped_instance
from game.action_history import append_event
from game.movement_sequence import orders, require_naval_side
from game.naval_ice import naval_ice_state
from game.naval_routes import NavalRoutes, naval_route_state, naval_weather
from game.naval_task_groups import NavalTaskGroups
from game.naval_transit import NavalTransit
from game.sea_ice import sea_ice_conditions
from rules.foundations import floor_whole, to_fraction
from rules.air_asw import AIR_ASW
from rules.air_operations import aircraft_wing_size
from rules.initial_phase import convoy_protection_points
from rules.naval_combat import SEA_EFFECTS_DRM, sea_torpedo_factors, torpedo_damage
from rules.naval_intelligence import NavalIntelligenceContacts
from rules.naval_service import transit_counter_result
from rules.naval_task_groups import escort_asw, screened_escort_carriers, TASK_GROUP_WINDOWS, fuel_available, naval_segment, require_reviewed_route, with_fuel
from rules.port_capture import pending_submarine_escape, submarine_escape_side
from rules.sea_ice import FULL_ICE
from rules.sides import nationality_key
from rules.submarine_patrol import (SUBMARINE_PATROL, asw_rating, coverage, range_limit, refit_release, spotting_result,
                                   contact_legs, coordination_candidate, coordination_open, patrol_group_leg, patrol_members, patrol_updates,
                                   recovered_escape_patrol, survivor_patrol, torpedo_defect, torpedo_factors, update_pair, zone_distances)
from rules.turn_sequence import phasing_side


ASW_NAVIES = {"united kingdom": "british", "australia": "british", "new zealand": "british",
             "canada": "commonwealth", "india": "commonwealth", "united states": "usa",
             "united states of america": "usa", "germany": "germany", "soviet union": "soviet union",
             "free french": "free_allied"}
NAVAL_FACILITIES = ("Naval base", "Naval dockyard", "Shipyard", "Shipbuilding centre")


def patrol_rows(view):
    history = view.action_history
    return [entry["payload"] for entry in history["entries"][:history["cursor"]] if entry["kind"] in (SUBMARINE_PATROL, AIR_ASW)]


def patrol_book(view):
    states, pairs = {}, {}
    for row in patrol_rows(view):
        update_pair(pairs, states, row)
    states = {uid: row for uid, row in states.items() if uid in view.units and row is not None}
    return states, {uid: partner for uid, partner in pairs.items() if uid in states and partner in states}


def patrol_states(view):
    return patrol_book(view)[0]


def contact_patrols(view):
    states, pairs = patrol_book(view)
    return {uid: ({**row, "reduced": False} if uid in pairs else row)
            for uid, row in states.items() if uid not in pairs.values()}


def consolidations(view):
    spent = set()
    pending = {}
    for row in patrol_rows(view):
        uid = row["uid"]
        if row["operation"] == "consolidate":
            spent.add(uid)
            pending.pop(uid, None)
        elif row["operation"] in ("asw", AIR_ASW):
            for member, before, after in patrol_updates(row):
                if after is None and member not in spent:
                    pending[member] = {**row, "before_patrol": before}
    return {uid: row for uid, row in pending.items() if uid not in view.units}


def route_names(raw):
    return [zone.strip().upper() for zone in raw if zone.strip()]


def frozen_port(view, site):
    return sea_ice_conditions(view).get(site) == "coastal"


def current_mover(view):
    state = orders(view)
    return state.current if state and state.naval else phasing_side(view.turn_state)


def active_encounter(rows, uid, group_id, zone, window, mover, leg, *, members=None):
    legs = contact_legs(rows, uid, group_id, window, mover, leg)
    return {row["operation"]: row for row in rows if (members or {uid}) & patrol_members(row) and row.get("group_id") == group_id
            and row["window"] == window and row.get("mover") == mover and row.get("leg") in legs
            and ((row.get("zone") or "").upper() == zone.upper() or row["operation"] in ("detect", "spot", "evade"))}


def submarine_intelligence(view):
    history = view.action_history
    return NavalIntelligenceContacts(history["entries"][:history["cursor"]])


def mandatory_convoy_checks(view, group_id):
    model = SubmarinePatrols(view)
    group = model.groups.states().get(group_id)
    if not group or group["port"] or "Convoy" not in group["kind"] or not group["members"]:
        return []
    window, mover = view.movement_window(), current_mover(view)
    if model.groups.group_side(group_id) != mover or window[2] not in TASK_GROUP_WINDOWS:
        return []
    rows = patrol_rows(view)
    states, pairs = patrol_book(view)
    intelligence = submarine_intelligence(view)
    return [uid for uid, state in contact_patrols(view).items()
            if group_id in model.targets(uid)
            and not (group["zone"].upper() == state["zone"] and intelligence.submarine_contact(window, mover, (uid, pairs.get(uid))))
            and all(group_id not in states[member]["initial_groups"]
                    or naval_segment(window) > naval_segment(states[member]["deployed"]) + 1
                    for member in (uid, pairs.get(uid)) if member)
            and "detect" not in active_encounter(rows, uid, group_id, group["zone"], window, mover,
                                                 model.group_leg(group_id, state), members={uid, pairs.get(uid)})]


def require_submarine_returns(view):
    window = view.movement_window()
    if window[2] != "pursuit_movement":
        return
    for uid, patrol in patrol_states(view).items():
        if patrol["active"] and (frozen_port(view, tuple(patrol["home"])) or
                                 patrol["mode"] == "extended_range" and patrol["deployed"][:2] <= window[:2]):
            raise ValueError(f"Resolve the mandatory port return of {view.units[uid]['name']} before ending Pursuit.")


class SubmarinePatrols:
    def __init__(self, view):
        self.view = view
        self.groups = NavalTaskGroups(view)

    def rating(self, uid):
        view = self.view
        unit = view.units.get(uid)
        if not unit or unit.get("naval_task_group") or unit["hex_key"] is None:
            raise ValueError("Select a reviewed on-map submarine flotilla.")
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
        face = view.effective_unit_face(unit)
        profile = definition.get("naval", {}).get(face, {})
        if definition.get("review_status") != "Verified" or profile.get("ship_type") != "SSF":
            raise ValueError("Select a verified operational face of a submarine flotilla.")
        side = view.campaign_unit_side(definition, unit)
        if side not in ("axis", "allied"):
            raise ValueError("Review the submarine's campaign side.")
        return unit, definition, profile, side

    def available(self):
        return bool(self.view.board_records) and not self.view.history_blocked() and self.view.movement_window()[2] in TASK_GROUP_WINDOWS

    def coordination_options(self, uid):
        states, pairs = patrol_book(self.view)
        if (not self.available() or uid not in states or uid in pairs or uid in pairs.values()):
            return []
        rows = patrol_rows(self.view)
        window = self.view.movement_window()
        return [other for other, state in states.items() if other != uid and other not in pairs and other not in pairs.values()
                and coordination_candidate(states[uid], state) and coordination_open(rows, {uid, other}, window)
                and not frozen_port(self.view, tuple(state["home"]))]

    def coordinate(self, uid, other, ruling):
        if other not in self.coordination_options(uid) or not ruling.strip():
            raise ValueError("Coordinate two eligible reduced flotillas when they first share the patrol zone.")
        states = patrol_states(self.view)
        if frozen_port(self.view, tuple(states[uid]["home"])):
            raise ValueError("A recalled flotilla cannot coordinate a patrol.")
        self.rating(uid)
        self.rating(other)
        return self.commit(uid, "coordinate", states[uid], states[uid], ruling,
                           partner={"uid": other, "before": states[other], "after": states[other]})

    def port(self, site, side, *, tender=None, allow_tender=True):
        if not self.groups.verified_port(site, side):
            raise ValueError("Choose a verified friendly owned submarine port.")
        facilities = (self.view.map_definitions[site].get("port") or {}).get("facilities")
        if facilities not in ("Present", *NAVAL_FACILITIES):
            if not tender or not allow_tender:
                raise ValueError("Review the submarine port's naval facility or its stationed Submarine Tender.")
        if tender:
            self.support_ship(tender, site, side, {"ST"})

    def support_ship(self, uid, site, side, codes):
        view = self.view
        tender = view.units.get(uid, {})
        definition = view.load_unit_definitions_lookup().get(tender.get("type_id"), {})
        profile = definition.get("naval", {}).get(view.effective_unit_face(tender), {}) if tender else {}
        if (tender.get("hex_key") != site or definition.get("review_status") != "Verified"
                or view.campaign_unit_side(definition, tender) != side or profile.get("ship_type") not in codes):
            raise ValueError("Record a friendly verified supply vessel at the submarine's location.")

    def deploy(self, uid, destination, route, mode, ruling, *, support=None, reduced=False):
        view = self.view
        unit, definition, rating, side = self.rating(uid)
        if not self.available() or not ruling.strip():
            raise ValueError("Deploy during a naval segment with reviewed route and counter strength.")
        require_naval_side(view, side)
        window = view.movement_window()
        before = patrol_states(view).get(uid)
        if before and (before["active"] or window[:2] < before["refit_release"]):
            raise ValueError("Return the deployed flotilla and complete its recorded refit first.")
        origin = unit["hex_key"]
        self.port(origin, side, tender=support if mode == "forward" else None)
        if frozen_port(view, origin):
            raise ValueError("A submarine cannot depart an iced-up port (R16a 3.B.5.b.iv).")
        if mode == "extended_supply":
            self.support_ship(support, origin, side, {"ST", "ASR"})
        if mode == "forward" and (destination != origin or not support):
            raise ValueError("A forward patrol remains at the port with its verified Submarine Tender.")
        anchors, edges = naval_route_state(view)
        zones = route_names(route)
        raw = to_fraction(rating.get("patrol_range"))
        if raw.denominator != 1:
            raise ValueError("Review the whole printed submarine patrol range.")
        limit = range_limit(int(raw), mode)
        if (not zones or anchors.get(origin) != zones[0] or anchors.get(destination) != zones[-1]
                or len(set(zones)) != len(zones) or len(zones) - 1 > limit):
            raise ValueError("Review both sea-zone anchors and enter a route within the flotilla's printed patrol range.")
        if mode != "forward":
            if (view.map_definitions.get(destination, {}).get("surface") != "Water"
                    or not NavalRoutes(view).anchor_available(destination)):
                raise ValueError("Choose a verified offshore sea-zone anchor.")
            NavalRoutes(view).require(origin, destination, zones, winter_zones=naval_ice_state(view)[0])
        else:
            require_reviewed_route(origin, destination, zones, anchors, edges)
        recorded_strength = definition.get("faces", {}).get(view.effective_unit_face(unit), {}).get("status")
        if recorded_strength in ("Full strength", "Reduced"):
            reduced = recorded_strength == "Reduced"
        record = {"active": True, "side": side, "mode": mode, "home": list(origin), "home_zone": zones[0],
                  "site": list(destination), "zone": zones[-1], "range": int(raw), "route": zones,
                  "reduced": bool(reduced), "deployed": window, "attacks": 0, "support": support}
        record["initial_groups"] = sorted(group_id for group_id, group in self.groups.states().items()
                                         if not group["port"] and self.groups.group_side(group_id) != side
                                         and group["zone"].upper() in coverage(record, edges))
        return self.commit(uid, "deploy", before, record, ruling, changes=[self.move(unit, destination)])

    def return_to_port(self, uid, destination, route, ruling):
        view = self.view
        unit, _, rating, side = self.rating(uid)
        before = patrol_states(view).get(uid)
        if escape := self.port_escape(uid):
            return self.recover_escape(unit, rating, side, before, destination, route, ruling, escape)
        if not self.available() or not before or not before["active"] or not ruling.strip():
            raise ValueError("Select a deployed flotilla and record the return during a naval segment.")
        window = view.movement_window()
        forced = frozen_port(view, tuple(before["home"]))
        if not forced and before["mode"] != "extended_range":
            require_naval_side(view, side)
        if forced and destination != tuple(before["home"]):
            raise ValueError("Return to the iced-up home port (R16a 3.B.5.b.iv).")
        tender = before["support"] if before["mode"] == "forward" and destination == tuple(before["home"]) else None
        self.port(destination, side, tender=tender)
        anchors, edges = naval_route_state(view)
        zones = route_names(route)
        origin = unit["hex_key"]
        if (not zones or zones[0] != before["zone"] or anchors.get(destination) != zones[-1]
                or len(zones) - 1 > range_limit(before["range"], before["mode"])):
            raise ValueError("Review a mapped return route within the operating range.")
        if forced:
            require_reviewed_route(origin, destination, zones, anchors, edges)
        elif origin != destination:
            NavalRoutes(view).require(origin, destination, zones, winter_zones=naval_ice_state(view)[0])
        after = {**before, "active": False, "site": list(destination), "zone": zones[-1],
                 "refit_release": refit_release(window, before["mode"])}
        return self.commit(uid, "return", before, after, ruling, changes=[self.move(unit, destination)], return_route=zones)

    def port_escape(self, uid):
        view = self.view
        history = view.action_history
        escape = pending_submarine_escape(history["entries"][:history["cursor"]], uid)
        unit = view.units.get(uid)
        return escape if escape and unit and unit["hex_key"] == tuple(escape["payload"]["anchor"]) else None

    def recover_escape(self, unit, rating, side, before, destination, route, ruling, escape):
        view = self.view
        row = escape["payload"]
        if not self.available() or side != submarine_escape_side(escape) or not ruling.strip():
            raise ValueError("Recover the escaped flotilla during its side's naval segment.")
        require_naval_side(view, side)
        self.port(destination, side)
        if frozen_port(view, destination):
            raise ValueError("Choose an operating submarine port clear of coastal ice.")
        zones = route_names(route)
        anchors, _ = naval_route_state(view)
        patrol_range = to_fraction(rating.get("patrol_range"))
        if (not zones or zones[0] != row["zone"].upper() or zones[0] != anchors.get(unit["hex_key"])
                or zones[-1] != anchors.get(destination) or len(set(zones)) != len(zones)
                or patrol_range.denominator != 1 or patrol_range < 1 or len(zones) - 1 > patrol_range):
            raise ValueError("Review the route from the escape sea zone within the flotilla's printed patrol range.")
        NavalRoutes(view).require(unit["hex_key"], destination, zones, winter_zones=naval_ice_state(view)[0])
        after = recovered_escape_patrol(before, view.movement_window(), destination, zones[-1])
        return self.commit(unit["unit_id"], "recover_escape", before, after, ruling, changes=[self.move(unit, destination)],
                           escape_id=escape["action_id"], escape_range=int(patrol_range), side=side, return_route=zones)

    def consolidate(self, uid, site, ruling):
        view = self.view
        row = consolidations(view).get(uid)
        window = view.movement_window()
        if (not row or view.history_blocked() or not ruling.strip() or window[2] != "initial_administration"
                or window[0] < row["window"][0] + 3 or phasing_side(view.turn_state) != row["before_patrol"]["side"]):
            raise ValueError("Recover the flotilla once in its own Initial Administration, three Game Turns after loss.")
        side = row["before_patrol"]["side"]
        self.port(site, side)
        old = next(change["before"] for change in row["counter_changes"] if change["unit_id"] == uid)
        rebuilt = self.move(old, site)["after"]
        if not row["before_patrol"]["reduced"]:
            rebuilt, _ = flipped_instance(rebuilt, view.counter_project_dir)
        return self.commit(uid, "consolidate", None, None, ruling,
                           changes=[{"unit_id": uid, "before": None, "after": rebuilt}],
                           lost=row["window"], side=side, name=old["name"])

    def replenish(self, uid, support, ruling):
        from game.naval_spotting import NavalSpotting
        from rules.naval_task_groups import cruising_allowance

        view = self.view
        _, _, _, side = self.rating(uid)
        patrol = patrol_states(view).get(uid)
        if (not self.available() or not patrol or not patrol["active"] or patrol.get("replenished")
                or patrol["mode"] not in ("extended_range", "extended_supply") or not ruling.strip()):
            raise ValueError("Only a deployed extended patrol can replenish once before it returns.")
        require_naval_side(view, side)
        tender = view.units.get(support, {})
        group_id = tender.get("naval_task_group")
        group = self.groups.states().get(group_id, {})
        enemy = "allied" if side == "axis" else "axis"
        self.support_ship(support, tuple(group.get("site", ())), side, {"ST", "ASR"})
        if (not group or group["port"] or group["zone"].upper() != patrol["zone"] or support not in group["members"]
                or group_id in self.groups.engagements() or group_id in NavalSpotting(view).spotted_groups(enemy)):
            raise ValueError("Use an unspotted tender or replenishment ship at sea in the patrol's station zone.")
        segment = naval_segment(view.movement_window())
        spent = (group["spent"] if group["segment"] == segment else 0) + 6
        if spent > cruising_allowance(group):
            raise ValueError("Replenishing SSF fuel and torpedoes costs the vessel six SMPs.")
        after_group = {**group, "spent": spent, "segment": segment}
        return self.commit(uid, "replenish", patrol, {**patrol, "replenished": True, "supply_attacks": 4}, ruling,
                           support=support, group_id=group_id, before_group=group, after_group=after_group,
                           zone=group["zone"], mover=side)

    def move(self, unit, site):
        order = max((counter["stack_order"] for counter in self.view.units.values() if counter["hex_key"] == site), default=-1)
        after = unit if unit["hex_key"] == site else {**unit, "hex_key": site, "stack_order": order + 1}
        return {"unit_id": unit["unit_id"], "before": unit, "after": after}

    def reduced_stations(self, patrol):
        if patrol["mode"] == "forward":
            return {}
        anchors, edges = naval_route_state(self.view)
        area = coverage(patrol, edges)
        routes = NavalRoutes(self.view)
        return {site: zone for site, zone in anchors.items() if zone in area and routes.anchor_available(site)
                and self.view.map_definitions.get(site, {}).get("surface") == "Water"}

    def reduced_station(self, patrol, site):
        zone = self.reduced_stations(patrol).get(site)
        if zone is None:
            raise ValueError("Choose an offshore anchor in the original patrol area for the reduced flotilla.")
        return zone

    def targets(self, uid):
        states, pairs = patrol_book(self.view)
        patrol = contact_patrols(self.view).get(uid)
        members = [states[member] for member in (uid, pairs.get(uid)) if member in states]
        if not patrol or not patrol["active"] or any(frozen_port(self.view, tuple(member["home"])) for member in members):
            return {}
        if self.view.units[uid]["hex_key"] != tuple(patrol["site"]) and self.port_escape(uid):
            return {}
        _, edges = naval_route_state(self.view)
        zones = coverage(patrol, edges)
        return {group_id: group for group_id, group in self.groups.states().items()
                if group["members"] and group_id not in self.groups.engagements()
                and not group["port"] and group["zone"].upper() in zones and self.groups.group_side(group_id) != patrol["side"]}

    def group_leg(self, group_id, patrol):
        history = self.view.action_history
        _, edges = naval_route_state(self.view)
        return patrol_group_leg(history["entries"][:history["cursor"]], group_id, patrol, edges)

    def group_asw(self, group, date):
        view = self.view
        from game.initial_phase import naval_air_assignments

        definitions = view.load_unit_definitions_lookup()
        ratings, protection = {}, {}
        for uid in group["members"]:
            unit = view.units[uid]
            definition = definitions.get(unit["type_id"], {})
            code = definition.get("naval", {}).get(view.effective_unit_face(unit), {}).get("ship_type")
            nation = ASW_NAVIES.get(nationality_key(definition.get("nationality") or ""), "minor")
            value = asw_rating(nation, code, date[0], flotilla=code == "DEF",
                               reduced=view.effective_unit_face(unit) == "back")
            if value:
                ratings[uid] = (nation, value, unit.get("naval_asw_spent", 0))
        if "Convoy" in group["kind"] and not group["port"]:
            for uid, assignment in naval_air_assignments(view).items():
                unit, carrier = view.units.get(uid), assignment["carrier"]
                if (assignment["role"] != "convoy_protection" or carrier not in group["members"]
                        or not unit or unit.get("naval_air_home") != carrier or unit.get("mission")):
                    continue
                definition = definitions[unit["type_id"]]
                wings = aircraft_wing_size(definition, view.effective_unit_face(unit))
                if not wings:
                    continue
                profile = {**assignment["protection"], "ship": carrier, "wings": str(wings)}
                previous = ratings.get(carrier)
                vessel = view.units[carrier]
                owner = definitions[vessel["type_id"]].get("nationality") or ""
                navy = ASW_NAVIES.get(nationality_key(owner), "minor")
                value = (previous[1] if previous else 0) + convoy_protection_points(profile)
                ratings[carrier] = (navy, value, vessel.get("naval_asw_spent", 0))
                protection[uid] = profile
        return ratings, protection

    def encounter(self, uid, group_id, operation, ruling, *, sea=None, modifier=0, target=None,
                  attacks=0, critical_drm=0, manual_faces=None, reduced_site=None, loss_uid=None):
        view = self.view
        unit, definition, face, side = self.rating(uid)
        states, pairs = patrol_book(view)
        before = states.get(uid)
        partner = pairs.get(uid)
        peer = states.get(partner)
        peer_after = peer
        members = {uid, partner} if partner else {uid}
        group = self.targets(uid).get(group_id)
        if not self.available() or not group or not ruling.strip() or type(modifier) is not int:
            raise ValueError("Choose a task group in the eligible patrol zone and review the encounter.")
        window, mover = view.movement_window(), current_mover(view)
        group_side = self.groups.group_side(group_id)
        convoy = "Convoy" in group["kind"]
        immediate = convoy and all(state["mode"] == "extended_range" and state["deployed"][:2] == window[:2]
                                   for state in (before, peer) if state)
        if any(group_id in state["initial_groups"]
               and not (convoy and state["mode"] == "extended_range" and state["deployed"][:2] == window[:2])
               and naval_segment(window) <= naval_segment(state["deployed"]) + 1
               for state in (before, peer) if state):
            raise ValueError("Both sides must wait until after the group's next naval movement segment.")
        if orders(view) and mover != group_side and not (immediate and mover == side):
            raise ValueError("Resolve submarine encounters during the surface group's movement segment.")
        zone, leg = group["zone"], self.group_leg(group_id, {**before, "reduced": False} if partner else before)
        rows = patrol_rows(view)
        prior = active_encounter(rows, uid, group_id, zone, window, mover, leg, members=members)
        if operation in prior or "evade" in prior:
            raise ValueError("This decision has already been made for the contact.")
        sea = naval_weather(view, tuple(group["site"]), zone=zone).get("sea_condition") or sea
        if sea not in SEA_EFFECTS_DRM:
            raise ValueError("Record the sea condition in the encounter zone.")
        date = tuple(view.turn_state[key] for key in ("year", "month", "half"))
        naval, protection = self.group_asw(group, date)
        winter = zone.upper() in naval_ice_state(view)[0]
        intel = (submarine_intelligence(view).submarine_contact(window, group_side, members)
                 if zone.upper() == before["zone"] else None)
        exposed = (prior.get("detect") or {}).get("result") == "S" or bool(intel)
        shadowed = any(row["operation"] == "shadow" and row.get("result") in ("S", "F*")
                       and members & patrol_members(row) and row.get("group_id") == group_id
                       and (row["window"][:2] == window[:2] if row["result"] == "S" else row["window"] == window)
                       for row in rows)
        sighting = prior.get("spot") or {}
        spotted = (sighting.get("result") == "S" and sighting.get("zone") == zone) or "asw" in prior or shadowed
        if not spotted:
            from game.naval_spotting import NavalSpotting

            spotted = group_id in NavalSpotting(view).spotted_groups(side)
        dice = iter(manual_faces) if manual_faces is not None else None

        def roll(purpose):
            return view.dice_service.roll("1D10", purpose=purpose,
                                         manual_faces=None if dice is None else [next(dice, None)])

        after, updated, changes = before, group, []
        detail = {}
        asw_points = None
        if operation == "spot":
            if exposed or convoy and "detect" not in prior and not immediate:
                raise ValueError("The convoy first checks for submarines. A detected flotilla cannot initiate spotting here.")
            navy = ASW_NAVIES.get(nationality_key(definition.get("nationality") or ""))
            if partner:
                if (before["mode"] == "extended_range") != (peer["mode"] == "extended_range"):
                    raise ValueError("Review the Extended Range modifier for this pair's shared spotting roll.")
                peer_navy = ASW_NAVIES.get(nationality_key(self.rating(partner)[1].get("nationality") or ""))
                if (navy == "usa") != (peer_navy == "usa") and date[0] >= 1943:
                    raise ValueError("Review which nationality modifier applies to the pair's shared spotting roll.")
            index = date[0] - 1939
            if not 0 <= index < 7:
                raise ValueError("Review the submarine spotting chart year.")
            yearly = (-2, -2, -2, -1, 0, 1, 1) if navy == "usa" else (-2, -2, -2, -1, -1, -2, -2)
            drms = {"reviewed": modifier, "sea": sea, "yearly": yearly[index],
                    "extended": before["mode"] == "extended_range"}
        elif operation == "detect":
            if intel:
                raise ValueError("Naval intelligence has already spotted this patrol at its station.")
            if not naval and not convoy:
                raise ValueError("A surface group needs ASW capability to detect this submarine.")
            search = any(row["group_id"] == group_id and row["window"] == window
                         and zone in row.get("search", {}).get("zones", ()) for row in self.groups.entries())
            if not convoy and not search:
                updated = self.spend_sma(group)
            asw_points = {ship: str(points) for ship, (_, points, _) in naval.items()}
            totals = escort_asw(group, {ship: to_fraction(value) for ship, value in asw_points.items()})
            drms = {"reviewed": modifier, "sea": sea, "asw": totals["points"], "winter_line": winter}
        elif operation == "asw":
            if partner and (loss_uid not in members or reduced_site is not None):
                raise ValueError("The submarine owner must choose which paired member takes a possible loss.")
            if not exposed:
                raise ValueError("Detect the submarine before engaging it with naval ASW.")
            armed = {ship: (navy, points, spent) for ship, (navy, points, spent) in naval.items() if spent < 4}
            if not armed:
                raise ValueError("The group's ASW ships have no ammunition left for an attack.")
            updated = self.spend_sma(group)
            period = sum(date >= boundary for boundary in ((1941, 7, "I"), (1942, 7, "I"), (1943, 7, "I")))
            yearly = {"british": (1, 2, 3, 3), "commonwealth": (1, 2, 3, 3), "usa": (0, 0, 1, 3)}
            bonuses = {yearly.get(navy, (0, 0, 1, 1) if group_side == "axis" else (0, 0, 0, 0))[period]
                       for navy, _, _ in armed.values()}
            if len(bonuses) > 1:
                raise ValueError("The participating navies have different ASW modifiers. Review the mixed-nationality attack separately.")
            bonus = next(iter(bonuses))
            asw_points = {ship: str(points) for ship, (_, points, _) in armed.items()}
            totals = escort_asw(group, {ship: to_fraction(value) for ship, value in asw_points.items()})
            drms = {"reviewed": modifier, "sea": sea, "yearly": bonus, "asw": totals["points"]}
            if totals["bonus"]:
                drms["escort_group"] = totals["bonus"]
            changes.extend({"unit_id": ship, "before": view.units[ship],
                            "after": {**view.units[ship], "naval_asw_spent": spent + 1}}
                           for ship, (_, _, spent) in armed.items())
        elif operation == "shadow":
            if not convoy or not spotted or exposed or "attack" in prior:
                raise ValueError("Only an undetected submarine can begin shadowing a spotted convoy.")
            die = roll("Submarine convoy shadowing")
            result = "S" if die["value"] >= 9 else "F*" if die["value"] >= 6 else "F"
            detail = {"roll": die, "result": result}
        elif operation == "evade":
            if not exposed or "attack" in prior or "asw" in prior:
                raise ValueError("Choose the response to a detected submarine before it attacks.")
        elif operation == "attack":
            if sea_ice_conditions(view).get(tuple(group["site"])) in (*FULL_ICE, "coastal"):
                raise ValueError("A submarine cannot attack iced-up ships (R16a 3.B.5.b.iv).")
            air_screen = [row for row in rows if row["operation"] == AIR_ASW and members & patrol_members(row)
                          and row["window"] == window and row["mover"] == mover
                          and (row["group_id"] == group_id or row["group_id"] is None and row["zone"].upper() == zone.upper())]
            torpedo_multiplier = min((to_fraction(row["effect"]["torpedo_multiplier"]) for row in air_screen), default=1)
            if not torpedo_multiplier:
                raise ValueError("Air ASW drove the flotilla under and prevented its attack.")
            if not spotted or "shadow" in prior or exposed and "asw" not in prior:
                raise ValueError("Spot the target and resolve any defending ASW decision before attacking.")
            if not immediate and not intel and "detect" not in prior and (naval or convoy):
                raise ValueError("Resolve the opposing group's counter-detection before the attack.")
            if (prior.get("asw") or {}).get("result") == "S":
                raise ValueError("The defender drove off the submarine this encounter.")
            if any(row["operation"] == "attack" and members & patrol_members(row) and row.get("group_id") == group_id
                   and row["window"] == window and row.get("mover") == mover for row in rows):
                raise ValueError("An SSF can attack a group only once in a naval movement segment.")
            if any(state["mode"] == "extended_supply" and state["attacks"] >= state.get("supply_attacks", 2)
                   for state in (before, peer) if state):
                raise ValueError("Extended Supply torpedoes are depleted. Replenish or return the flotilla.")
            if target not in group["members"] or (convoy and exposed and target not in naval):
                raise ValueError("Choose a current target. After convoy detection only its ASW escorts may be attacked.")
            if target in screened_escort_carriers(group):
                raise ValueError("The Escort/Support Group screens its CVE while escorts survive.")
            detail, changes = self.attack(unit, definition, face, before, group, target, date, sea, winter,
                                          modifier, critical_drm, attacks, roll, torpedo_multiplier=torpedo_multiplier,
                                          partner=(peer, *self.rating(partner)[1:3]) if partner else None)
            updated = {**group, "members": [ship for ship in group["members"]
                                           if not changes or ship != target or changes[0]["after"] is not None]}
            if "cargo_loss" in detail:
                updated["cargo"] = detail["cargo_loss"]["remaining"]
            after = {**before, "attacks": before["attacks"] + 1}
            if peer:
                peer_after = {**peer, "attacks": peer["attacks"] + 1}
        else:
            raise ValueError("Choose a supported submarine contact decision.")
        if operation in ("spot", "detect", "asw"):
            die = roll(f"Submarine {operation}")
            result = spotting_result(die["value"], operation, drms)
            detail = {"roll": die, "result": result, "drms": drms}
            if operation == "asw" and result != "F" and partner:
                detail["loss_uid"] = loss_uid
                changes.append({"unit_id": loss_uid, "before": view.units[loss_uid], "after": None})
                if loss_uid == uid:
                    after = None
                else:
                    peer_after = None
            elif operation == "asw" and result != "F":
                reduced = None
                after = None
                if not before["reduced"]:
                    reduced, _ = flipped_instance(unit, view.counter_project_dir)
                    alternate = definition.get("naval", {}).get(reduced["active_face"], {})
                    if alternate.get("ship_type") != "SSF" or to_fraction(alternate.get("torpedo")) >= to_fraction(face.get("torpedo")):
                        raise ValueError("Review the flotilla's reduced side before resolving the ASW hit.")
                    after = {**before, "reduced": True}
                    if reduced_site is not None and reduced_site != unit["hex_key"] and before["mode"] != "forward":
                        center = self.reduced_station(before, reduced_site)
                        reduced = self.move(reduced, reduced_site)["after"]
                        after.update(site=list(reduced_site), zone=center)
                changes.append({"unit_id": uid, "before": unit, "after": reduced})
        if intel:
            detail["nim_contact"] = intel
        if asw_points is not None:
            protection = {uid: profile for uid, profile in protection.items() if profile["ship"] in asw_points}
            if protection:
                detail["convoy_air_asw"] = protection
            if group.get("escort_groups") or protection:
                detail["escort_asw_points"] = asw_points
        if partner:
            detail["partner"] = {"uid": partner, "before": peer, "after": peer_after}
        survivor = survivor_patrol({"uid": uid, "after_patrol": after, "group_id": group_id, "zone": zone, **detail})
        if survivor:
            detail["survivor_leg"] = self.group_leg(group_id, survivor)
        if operation == "detect":
            detail["spend_sma"] = updated != group
        if operation in ("spot", "detect", "attack"):
            detail["winter_line"] = winter
        return self.commit(uid, operation, before, after, ruling, changes=changes, group_id=group_id,
                           before_group=group, after_group=updated, zone=zone, leg=leg, mover=mover, **detail)

    def spend_sma(self, group):
        if fuel_available(group) < 1:
            raise ValueError("The surface group needs one available SMA for this ASW operation.")
        return with_fuel(group, fuel_available(group) - 1)

    def attack(self, unit, definition, face, patrol, group, target, date, sea, winter, modifier, critical_drm, attacks, roll,
               *, torpedo_multiplier=1, partner=None):
        from game.naval_cargo import NavalCargo, reduced_embarked_unit
        from rules.convoy_scatter import lose_lift_step
        from rules.naval_cargo import embarked_points
        from rules.naval_combat import HIT_POINTS, SURFACE_SHIPS

        view = self.view
        other = view.units[target]
        target_definition = view.load_unit_definitions_lookup()[other["type_id"]]
        printed = target_definition.get("naval", {}).get(view.effective_unit_face(other), {})
        code = printed.get("ship_type")
        if code == "NSP":
            protection = to_fraction(printed.get("protection"))
            if protection.denominator != 1 or not 1 <= protection <= len(HIT_POINTS):
                raise ValueError("Review the printed protection on this shipping counter.")
            lift = NavalCargo(view).shipping_lift(group)
            combatants = SURFACE_SHIPS | {"CV", "CVL", "CVF", "CVE", "CVES", "DEF", "TB", "TBF"}
            escorted = bool(set(self.groups.ship_codes([view.units[ship] for ship in group["members"]])) & combatants)
            effective = int(protection) if escorted else (int(protection) + 1) // 2
            victim = {"protection": effective, "code": code, "lift": lift[target]}
        else:
            victim = NavalTransit(view).ship_ratings({**group, "members": [target]})[target]
        peer_factors = torpedo_factors(partner[2].get("torpedo"), partner[0]["mode"]) if partner else 0
        factors = sea_torpedo_factors(torpedo_factors(face.get("torpedo"), patrol["mode"]) + peer_factors, sea) * torpedo_multiplier
        maximum = floor_whole(factors)
        if type(attacks) is not int or type(critical_drm) is not int or maximum < 1 or not 0 <= attacks <= maximum:
            raise ValueError(f"The flotilla can roll up to {maximum} whole torpedo attempts at this rating.")
        nation = nationality_key(definition.get("nationality") or "")
        if ASW_NAVIES.get(nation) == "usa":
            nation = "usa"
        _, edges = naval_route_state(view)
        zone = group["zone"].upper()
        distance = zone_distances(patrol["home_zone"], edges, range_limit(patrol["range"], patrol["mode"]) + 8).get(zone)
        if distance is None:
            raise ValueError("Review the target's sea-zone distance from the submarine's base.")
        defect = torpedo_defect(date, nation, distance, patrol["range"])
        peer_torpedo = None
        if partner:
            peer, peer_definition, peer_face = partner
            peer_nation = nationality_key(peer_definition.get("nationality") or "")
            if ASW_NAVIES.get(peer_nation) == "usa":
                peer_nation = "usa"
            peer_distance = zone_distances(peer["home_zone"], edges, range_limit(peer["range"], peer["mode"]) + 8).get(zone)
            if peer_distance is None or torpedo_defect(date, peer_nation, peer_distance, peer["range"]) != defect:
                raise ValueError("Review how the differing torpedo defects apply to this combined attack.")
            peer_torpedo = {"printed": str(to_fraction(peer_face["torpedo"])), "nation": peer_nation,
                            "distance": peer_distance}
        order = {"attacks": attacks or maximum, "modifier": modifier + SEA_EFFECTS_DRM[sea] - int(winter),
                 "critical_drm": critical_drm}
        result = torpedo_damage(order, victim["protection"], code, defect, roll)
        hits = result["hits"]
        changes = []
        if hits:
            if code == "NSP":
                damaged = {**other, "nsp_losses": other.get("nsp_losses", 0) + hits} if hits < victim["lift"] else None
            else:
                damaged = transit_counter_result(other, victim, hits)
            changes.append({"unit_id": target, "before": other, "after": damaged})
        detail = {"target": target, "victim": victim, "order": order, "defect": defect, "factors": str(factors),
                  "torpedo_environment": {"reviewed": modifier, "sea": sea},
                  "torpedoes": result, "nation": nation, "date": list(date), "distance": distance,
                  "printed_torpedo": str(to_fraction(face["torpedo"]))}
        if peer_torpedo:
            detail["partner_torpedo"] = peer_torpedo
        if torpedo_multiplier != 1:
            detail["air_asw_multiplier"] = str(torpedo_multiplier)
        if code == "NSP" and hits and group.get("cargo"):
            capacity = sum(lift.values())
            lost = min(victim["lift"], hits)
            remaining = dict(group["cargo"])
            affected, cargo_rolls, ground = {}, [], []

            def digit():
                die = roll("Submarine cargo loss allocation")
                cargo_rolls.append(die)
                return die["faces"][0]

            def ground_loss(item):
                uid = item["unit_id"]
                before = view.units[uid]
                current = affected.get(uid, {}).get("after", before)
                if current.get("naval_cargo") != before.get("naval_cargo") or current["hex_key"] is not None:
                    raise ValueError("The embarked counter must match the naval convoy manifest.")
                new, cargo = (None, None) if lost == capacity else reduced_embarked_unit(view, current, item)
                affected[uid] = {"unit_id": uid, "before": before, "after": new}
                ground.append({"unit_id": uid, "cargo": cargo, "counter": new,
                               "sp": str(to_fraction(item["sp"]) - embarked_points(cargo))})
                return cargo

            for step in range(lost):
                lose_lift_step(remaining, capacity - step, digit, ground_loss)
            detail.update(cargo_loss={"lift": lift, "remaining": remaining, "rolls": cargo_rolls}, ground_losses=ground)
            changes.extend(affected.values())
        return detail, changes

    def commit(self, uid, operation, before, after, ruling, *, changes=(), **fields):
        view = self.view
        row = {"uid": uid, "window": view.movement_window(), "operation": operation, "before_patrol": before,
               "after_patrol": after, "counter_changes": list(changes), "ruling": ruling.strip(), **fields}
        pictures = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                    for change in changes if change["after"] is not None and change["after"]["hex_key"] is not None}
        name = fields.get("name") or view.units[uid]["name"]
        append_event(view.action_history, SUBMARINE_PATROL, row, f"Submarine patrol · {operation} · {name}")
        if changes:
            view.apply_combat_counter_snapshots(changes, "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
