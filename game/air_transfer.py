"""Basic no-cargo transfer missions under R16a 8.D (printed p48 / PDF p50)."""
from copy import deepcopy

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.air_readiness import AirReadiness
from game.initial_phase import naval_air_role
from game.airbases import (airbase_access_issue, airbase_launch_capacity, airbase_launches, airbase_updates,
                           commando_landing_allowed, floatplane_base)
from game.soviet_fuel import check_fuel_launches
from game.soviet_opening_air import SovietOpeningAir
from maps.hex_model import projected_hex_distance
from rules.air_operations import (
    AIR_TRANSFER_PHASE, air_supply_allows_mission, aircraft_wing_size, basic_transfer_range, dedicated_interceptor,
)
from rules.arctic_sorties import summer_interceptions
from rules.foundations import effective_option, format_fraction, to_fraction
from rules.weather import arctic_air_season, parse_climate_zone_parts


def polar_night(view, site):
    zone = view.map_definitions.get(site, {}).get("weather_zone", "")
    return arctic_air_season(zone, view.turn_state["month"]) == "night_only"


def winter_air_issue(view, site, definition, face):
    if not polar_night(view, site):
        return ""
    labels = definition.get("faces", {}).get(face, {}).get("descriptors") or ()
    aircraft = definition.get("aircraft", {}).get(face, {})
    kind = (aircraft.get("aircraft_type_code") or "").strip().upper()
    if (kind.startswith("N") and kind not in ("N/A", "NONE")) or "N" in labels:
        return ""
    return "Only night-capable aircraft may operate in this Arctic climate this month (R16a 3.B.2.b)."


class AirMission:
    opening_mission = "escort"

    def __init__(self, view):
        self.view = view

    def winter_order_issue(self, target, night_region):
        if polar_night(self.view, target) and night_region != "Arctic and Sub-Arctic":
            return "Select the C16 Arctic and Sub-Arctic night region for this mission (R16a 3.B.2.b, C16 p27)."
        return ""

    def available(self):
        view = self.view
        return (bool(view.board_records) and not view.history_blocked()
                and view.movement_window()[2] == AIR_TRANSFER_PHASE)

    def airbases(self):
        """Use permanent markers and airbase assignments already known to the campaign."""
        bases = {}
        for unit in self.view.units.values():
            site = unit["hex_key"]
            base = unit.get("airfield") or unit.get("air_base") or {}
            if site is not None and base.get("kind") == "airbase" and tuple(base.get("hex_key") or ()) == site:
                bases[site] = {key: value for key, value in base.items() if key != "facility"}
        history = self.view.action_history
        for entry in history["entries"][:history["cursor"]]:
            for site, state in airbase_updates(entry):
                if state.get("removed"):
                    bases.pop(site, None)
                else:
                    bases[site] = state["base"]
        return bases

    def ready_aircraft(self, uid, *, naval=False, repeat_naval_bombing=False, continuing_asw=False, towed=False, crash=False,
                       mission_role=None, target=None):
        from game.movement_sequence import reviewed_launches

        view = self.view
        mission_role = mission_role or self.opening_mission
        from rules.airborne import CRASH_WINDOWS

        if not self.available() and not (crash and view.board_records and not view.history_blocked()
                                         and view.movement_window()[2] in CRASH_WINDOWS):
            raise ValueError("Use aircraft during Ground Movement and Non-CAS Air Missions.")
        unit = view.units.get(uid)
        if unit is None:
            raise ValueError("Select an aircraft at a friendly owned on-map airbase.")
        if view.movement_window()[0] < unit.get("air_escape_until", 0):
            raise ValueError("This aircraft is inactive after escaping its captured airbase.")
        if not air_supply_allows_mission(view.ground_supply_status(unit), mission_role):
            raise ValueError("Aircraft at E2, U2 or U3 may only fly Transfer missions (R16a 15.I.3).")
        origin = unit["hex_key"]
        base = unit.get("air_base") or {}
        if origin is None or base.get("kind") != "airbase" or tuple(base.get("hex_key") or ()) != origin:
            raise ValueError("This aircraft needs an ordinary on-map airbase assignment.")
        last = unit.get("last_air_mission") or {}
        summer = summer_interceptions(view, origin, uid)
        if summer and summer[0]:
            raise ValueError("This aircraft has flown an interception. An Arctic summer turnaround is needed for a different sortie.")
        turned_around = bool(summer and summer[1] == 1)
        if turned_around and mission_role == "transfer":
            raise ValueError("Aircraft flying Transfer may not conduct another mission this Player Turn (R16a 8.D).")
        repeat = naval and (repeat_naval_bombing and last.get("kind") == "naval_unit_bombing"
                            or continuing_asw and last.get("kind") == "air_asw")
        if (unit.get("mission") or last.get("player_turn") == view.movement_window()[:2] and not repeat
                or uid in reviewed_launches(view)):
            raise ValueError("This aircraft has already flown or is assigned to a mission this Player Turn.")
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
        if issue := view.campaign_control_issue(definition):
            raise ValueError(issue)
        SovietOpeningAir(view).check_mission(unit, definition, mission_role)
        face = view.effective_unit_face(unit)
        ratings = definition.get("aircraft", {}).get(face, {})
        issue, water = floatplane_base(view, origin, ratings)
        if issue:
            raise ValueError(issue)
        if dedicated_interceptor(ratings) and mission_role not in ("interception", "transfer"):
            raise ValueError("Code I aircraft may fly only Interception and Transfer (R16a 5.B.4.h).")
        if issue := (winter_air_issue(view, origin, definition, face)
                     or (target is not None and winter_air_issue(view, target, definition, face))):
            raise ValueError(issue)
        side = view.campaign_unit_side(definition)
        if side not in ("axis", "allied") or not self.friendly_owned(origin, side):
            raise ValueError("The aircraft must take off from a friendly owned, friendly accessible airbase.")
        if issue := airbase_access_issue(view, origin, side, facility=base.get("facility"), water=water):
            raise ValueError(issue)
        role = naval_air_role(view, unit, definition, face)
        if naval and role != "cooperation":
            raise ValueError("Choose aircraft available for this Naval Cooperation mission (R16a 8.K).")
        if not naval and role != "ordinary":
            raise ValueError("This aircraft is committed to Naval Cooperation this Player Turn (R16a 6.3.a.iii and 8.K).")
        ready = AirReadiness(view, origin).saved(side) or {}
        selected = {row["unit_id"]: to_fraction(row["wings"]) for row in ready.get("aircraft", ())}
        wings = aircraft_wing_size(definition, face)
        if wings is None or (selected.get(uid) != wings and not ((repeat or turned_around) and 0 < wings <= selected.get(uid, 0))):
            raise ValueError("This aircraft and its current strength need a matching availability review for this Player Turn.")
        if (definition.get("aircraft", {}).get(face, {}).get("aircraft_type_code") or "").strip().upper() != "G":
            from game.resource_logistics import require_site_provisions

            require_site_provisions(view, origin, side, "air", (uid,))
        if not towed:
            self.check_launch_capacity(origin, side, [] if repeat else [unit["unit_id"]])
        return unit, side, definition, face

    def check_launch_capacity(self, origin, side, ids):
        from game.airbases import recorded_airbase, tender_capacity

        view = self.view
        if side == "allied":
            check_fuel_launches(view, ids)
        readiness = AirReadiness(view, origin)
        ready = readiness.launch_supply(readiness.saved(side) or {})
        if ids:
            definitions = view.load_unit_definitions_lookup()
            for row in ready.get("aircraft", ()):
                if row["unit_id"] not in ids:
                    continue
                unit = view.units[row["unit_id"]]
                ratings = definitions.get(unit["type_id"], {}).get("aircraft", {}).get(view.effective_unit_face(unit), {})
                if "Q" in (ratings.get("capacity_code") or "").strip().upper():
                    _, port = floatplane_base(view, origin, ratings)
                    if port != row.get("port_floatplane", False):
                        raise ValueError("Review the Code Q amphibian's availability after its water or runway access changed.")
        if (recorded_airbase(view, origin) or {}).get("water_tender"):
            requested = set(ids)
            wings = sum(to_fraction(row["wings"]) for row in ready.get("aircraft", ()) if row["unit_id"] in requested)
            if wings > tender_capacity(view, origin, side):
                raise ValueError("The flight exceeds the capacity of the DAV tenders still present.")
        capacity = airbase_launch_capacity(view, origin, side, ready)
        if capacity is None:
            return
        if airbase_launches(view, origin, ready, including=ids) > capacity:
            raise ValueError("The selected flight exceeds the airbase's remaining launch capacity after damage and supply.")

    def can_land(self, key, side):
        return ((self.friendly_owned(key, side) or commando_landing_allowed(self.view, key, side))
                and not airbase_access_issue(self.view, key, side, landing=True))

    def landing_issue(self, key, side, ratings, unit):
        from game.air_quartermaster import AirQuartermasters, runway_reservation
        from game.airbases import AirbaseOperations, installed_air_qm_capacity

        issue, water = floatplane_base(self.view, key, ratings, incoming=unit)
        if issue:
            return issue
        if not water and (reserved := runway_reservation(self.view, key)) and (state := AirbaseOperations(self.view, key).initial()):
            capacity = installed_air_qm_capacity(state)
            definition = self.view.load_unit_definitions_lookup().get(unit["type_id"], {})
            wings = aircraft_wing_size(definition, self.view.effective_unit_face(unit))
            try:
                residents = sum(size for uid, size in AirQuartermasters(self.view).runway_roster(key, side)
                                if uid != unit["unit_id"])
            except ValueError as error:
                return str(error)
            if wings is None or residents + wings > capacity - reserved:
                return "The Air Quartermaster leaves too little basing capacity for this aircraft."
        return airbase_access_issue(self.view, key, side, landing=True, water=water)

    def friendly_owned(self, key, side):
        view = self.view
        if view.hexes.get(key, {}).get("owner_side") != side:
            return False
        control, claimant = view.assess_hex_occupation(key)
        if (control or claimant or side) != side:
            return False
        definitions = view.load_unit_definitions_lookup()
        return key not in view.enemy_ground_hexes(side, definitions)

    def distances(self, origin, sites, limit):
        view = self.view
        grid, x, y = view.hex_key_geometry(origin)
        distances, uncertain = {}, []
        for site in sites:
            dest_grid, dx, dy = view.hex_key_geometry(site)
            distance = projected_hex_distance(grid, (x, y), (dx, dy))
            if distance and distance == projected_hex_distance(dest_grid, (dx, dy), (x, y)):
                if distance <= limit:
                    distances[site] = distance
            else:
                uncertain.append(site)
        if uncertain:
            by_grid = view.hex_distances({origin}, int(limit))
            distances.update((site, by_grid[site]) for site in uncertain if site in by_grid)
        return distances

    def flight_distances(self, origin, sites, limit, aircraft):
        """Find in-range routes that can be flown by every member of the mission."""
        candidates = self.distances(origin, sites, limit)
        if not candidates:
            return {}
        view = self.view
        identity = view.campaign_identity()
        definitions = view.load_unit_definitions_lookup()
        nations = {identity.nation_id(definitions.get(unit["type_id"], {}).get("nationality")) for unit in aircraft}
        state = view.turn_state["weather_state"]
        if state.get("require_subzones"):
            candidates = {site: distance for site, distance in candidates.items()
                          if (subzone := parse_climate_zone_parts(view.map_definitions.get(site, {}).get("weather_zone", ""))[1])
                          is None or subzone in state["subzones"]}
        candidates = {site: distance for site, distance in candidates.items() if not any(
            winter_air_issue(view, site, definitions.get(unit["type_id"], {}), view.effective_unit_face(unit))
            for unit in aircraft)}

        def can_enter(site):
            return all(view.territorial_access(nation, site, "air", identity=identity) != "blocked"
                       for nation in nations)

        if not (any(record.get("owner_side") == "neutral" for record in view.hexes.values())
                or any(side == "neutral" for side, _ in identity.allegiance.values())):
            return candidates
        routes = view.hex_distances({origin}, int(limit), can_enter=can_enter)
        return {site: routes[site] for site in candidates if site in routes}


class AirTransfer(AirMission):
    opening_mission = "transfer"
    def available(self):
        options = self.view.turn_state["rules_profile"]["options"]
        return super().available() and not effective_option(options, "tactical_rebasing")

    def launch_limit(self, uid):
        if not self.available():
            raise ValueError("Use basic Transfer during Ground Movement and Non-CAS Air Missions, with Tactical Rebasing off.")
        unit, side, definition, face = self.ready_aircraft(uid)
        if self.aircraft_type(definition, face) == "G":
            raise ValueError("A glider must transfer with a Type T tug (R16a 8.D).")
        return unit, side, basic_transfer_range(definition, face)

    @staticmethod
    def aircraft_type(definition, face):
        return (definition.get("aircraft", {}).get(face, {}).get("aircraft_type_code") or "").strip().upper()

    def tow(self, uid, glider_id):
        tug, side, definition, face = self.ready_aircraft(uid)
        glider, owner, glider_definition, glider_face = self.ready_aircraft(glider_id, towed=True)
        wings = aircraft_wing_size(definition, face)
        if (uid == glider_id or self.aircraft_type(definition, face) != "T" or owner != side
                or glider["hex_key"] != tug["hex_key"] or self.aircraft_type(glider_definition, glider_face) != "G"
                or wings != aircraft_wing_size(glider_definition, glider_face)
                or self.view.movement_window()[0] < glider.get("glider_recovery_turn", 0)):
            raise ValueError("Select a ready, equal-sized Type G glider and Type T transport at the same friendly base.")
        return glider, {"tug_type": "T", "glider_type": "G", "wings": str(wings)}

    def gliders(self, uid):
        unit = self.view.units.get(uid, {})
        definition = self.view.load_unit_definitions_lookup().get(unit.get("type_id"), {})
        if not unit or self.aircraft_type(definition, self.view.effective_unit_face(unit)) != "T":
            return []
        found = []
        for glider_id, instance in self.view.units.items():
            if instance["hex_key"] != unit["hex_key"]:
                continue
            try:
                glider, _ = self.tow(uid, glider_id)
            except ValueError:
                continue
            found.append(glider)
        return found

    def destinations(self, uid, glider_id=None):
        unit, side, maximum = self.launch_limit(uid)
        flight = (unit,)
        if glider_id is not None:
            glider, _ = self.tow(uid, glider_id)
            maximum /= 4
            flight += (glider,)
        origin = unit["hex_key"]
        definition = self.view.load_unit_definitions_lookup()[unit["type_id"]]
        ratings = definition["aircraft"][self.view.effective_unit_face(unit)]
        bases = {key: base for key, base in self.airbases().items()
                 if key != origin and (self.friendly_owned(key, side) or commando_landing_allowed(self.view, key, side))
                 and not self.landing_issue(key, side, ratings, unit)}
        return {key: (bases[key], distance) for key, distance in self.flight_distances(origin, bases, maximum, flight).items()}

    def fly(self, uid, destination, *, ruling, glider_id=None):
        from game.movement_sequence import sortie

        before, side, maximum = self.launch_limit(uid)
        view = self.view
        printed_range = maximum / 6
        flight, tow = (before,), None
        if glider_id is not None:
            glider, tow = self.tow(uid, glider_id)
            flight += (glider,)
            maximum = 3 * printed_range / 2
        origin = before["hex_key"]
        base = self.airbases().get(destination)
        if (destination == origin or base is None or not (self.friendly_owned(destination, side)
                or commando_landing_allowed(view, destination, side))):
            raise ValueError("Select a different known airbase in a friendly owned hex.")
        distance = self.flight_distances(origin, [destination], maximum, flight).get(destination)
        if distance is None:
            raise ValueError(f"That base is outside the {format_fraction(maximum)}-hex legal transfer range or needs neutral overflight review.")
        definition = view.load_unit_definitions_lookup().get(before["type_id"], {})
        if issue := self.landing_issue(destination, side,
                                       definition.get("aircraft", {}).get(view.effective_unit_face(before), {}), before):
            raise ValueError(issue)
        order = sortie(view, side, "air_transfer", [unit["unit_id"] for unit in flight], destination)
        window = view.movement_window()
        next_order = max((unit["stack_order"] for unit in view.units.values()
                          if unit["hex_key"] == destination), default=-1) + 1
        changes, images = [], {}
        for index, unit in enumerate(flight):
            old = deepcopy(unit)
            after = {**old, "hex_key": destination, "air_base": deepcopy(base), "stack_order": next_order + index,
                     "last_air_mission": {"kind": "transfer", "player_turn": window[:2]}}
            changes.append({"unit_id": old["unit_id"], "before": old, "after": after})
            images[old["unit_id"]] = face_pixmap(after, view.counter_project_dir)
        if tow:
            tow["glider"] = changes[1]
        append_event(view.action_history, "air_transfer", {
            "window": window, "side": side, "distance": distance, "printed_range": str(printed_range),
            "ruling": ruling.strip(), "counter_change": changes[0], **({"tow": tow} if tow else {}), **order,
        }, f"{before['name']}{' and ' + glider['name'] if tow else ''} transferred to {base['name']} · {distance} hexes")
        view.selected_hex_key = destination
        view.apply_combat_counter_snapshots(changes, "after", images)
        view.stack_changed.emit()
        view.history_changed.emit()
