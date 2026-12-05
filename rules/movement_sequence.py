"""History-backed Movement timing under R16a 6.3.b (pp. 34–35) and 8.B.1 (p. 47)."""
from dataclasses import dataclass, field

from rules.arctic_sorties import ARCTIC_TURNAROUND

RAIDS = "movement_pre_airbase_attacks"
SPOTTING = "movement_pre_naval_spotting"
NAVAL = "movement_naval_segments"
AIR = "movement_ground_and_air"
PURSUIT = "pursuit_movement"
NAVAL_ORDER_WINDOWS = (NAVAL, PURSUIT)
WINDOWS = (RAIDS, SPOTTING, NAVAL, AIR, PURSUIT)
ORDER = "movement_order"
SIDES = ("axis", "allied")
NAVAL_GROUP_ACTIONS = ("naval_task_group", "naval_cargo", "naval_refuel", "naval_reorganize", "naval_ras")


def opposite(side):
    return SIDES[1 - SIDES.index(side)]


def ground_bombing_order(kind):
    from rules.infrastructure_strike import INFRASTRUCTURE_PHASES

    prefix = "infrastructure_strike:"
    return kind.startswith(prefix) and AIR in INFRASTRUCTURE_PHASES.get(kind.removeprefix(prefix), ())


def validate_order(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict):
        raise ValueError("Invalid Movement order.")
    window, side, op = (row.get(key) for key in ("window", "side", "operation"))
    if (not isinstance(window, (list, tuple)) or len(window) != 3 or window[2] not in WINDOWS
            or any(type(value) is not int or value < 0 for value in window[:2]) or side not in SIDES
            or op not in ("declare", "seal", "defend", "ready", "finish", "coin", "review", "patrol", "naval_raid")):
        raise ValueError("Invalid Movement order window, side or operation.")
    result = {**row, "window": list(window)}
    if "naval_station_reviewed" in row and (op != "finish" or window[2] not in NAVAL_ORDER_WINDOWS
                                             or row["naval_station_reviewed"] is not True):
        raise ValueError("Station fuel review belongs to the end of a naval movement segment.")
    if op in ("declare", "defend", "review", "patrol", "naval_raid"):
        if not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
            raise ValueError("Record the reviewed orders or ruling.")
    if op in ("declare", "defend") or op == "review" and row.get("mission"):
        if not isinstance(row.get("mission"), str) or not row["mission"]:
            raise ValueError("Invalid declared sortie ID.")
    if op == "declare":
        ids = row.get("aircraft")
        if (not isinstance(ids, list) or not ids or any(not isinstance(uid, str) or not uid for uid in ids)
                or len(ids) != len(set(ids)) or not isinstance(row.get("kind"), str) or not row["kind"]):
            raise ValueError("Declare distinct aircraft and a mission.")
        site = row.get("target")
        if not isinstance(site, (list, tuple)) or not site:
            raise ValueError("Declare a mapped target.")
        site = canonical_key(tuple(site))
        if not site or hexes is not None and site not in hexes:
            raise ValueError("The declared target is outside the campaign map.")
        result["target"] = list(site)
        if window[2] == RAIDS:
            from rules.foundations import to_fraction
            loads = row.get("loads")
            if (row["kind"] != "airbase_strike" or not isinstance(loads, dict) or set(loads) != set(ids)
                    or any(to_fraction(value) <= 0 for value in loads.values())):
                raise ValueError("Declare the factors for each aircraft committed to the raid.")
        if "night_region" in row:
            from rules.air_engagement import NIGHT_RANGES

            if (window[2] != RAIDS and not (window[2] == AIR and ground_bombing_order(row["kind"]))
                    or not isinstance(row["night_region"], str) or row["night_region"] not in NIGHT_RANGES):
                raise ValueError("Declare a C16 night region for an airbase attack or ground-phase operational bombing sortie.")
    if op == "defend":
        defense = row.get("defense")
        validate_interception_plan(defense)
    if op == "review":
        if window[2] == SPOTTING:
            raise ValueError("Use the recorded Naval Spotting workflow in this window.")
        spent = row.get("launched")
        if (not isinstance(spent, list) or any(not isinstance(uid, str) or not uid for uid in spent)
                or len(spent) != len(set(spent)) or bool(spent) != row.get("flew")):
            raise ValueError("Record the distinct aircraft which flew under the ruling.")
        if type(row.get("flew")) is not bool:
            raise ValueError("Record whether the reviewed sortie flew.")
        if window[2] in NAVAL_ORDER_WINDOWS:
            aircraft, site = row.get("aircraft"), row.get("target")
            if (not isinstance(aircraft, list) or not aircraft or any(not isinstance(uid, str) or not uid for uid in aircraft)
                    or len(aircraft) != len(set(aircraft)) or not isinstance(site, (list, tuple))):
                raise ValueError("Identify the aircraft and target for Naval Cooperation.")
            site = canonical_key(tuple(site))
            if not site or hexes is not None and site not in hexes:
                raise ValueError("The Naval Cooperation target must be mapped.")
            result["target"] = list(site)
    if op == "patrol":
        from rules.naval_air_spotting import validate_patrol

        validate_patrol(row)
    if op == "naval_raid":
        from rules.naval_air_spotting import BANDS
        from rules.naval_air_strike import naval_contact_order

        forces, station = row.get("forces"), row.get("station")
        if (window[2] not in NAVAL_ORDER_WINDOWS or not isinstance(forces, dict) or not forces
                or any(not isinstance(row.get(key), str) or not row[key] for key in ("mission", "target", "zone"))
                or row.get("mover") not in SIDES or not isinstance(station, (tuple, list))):
            raise ValueError("Declare the attacking forces, spotted target and printed sea-zone centre.")
        station = canonical_key(tuple(station))
        if not station or hexes is not None and station not in hexes:
            raise ValueError("Choose a mapped sea-zone centre.")
        result["station"] = list(station)
        declared = set(forces)
        formations = {}
        for uid, force in forces.items():
            validate_naval_force_aircraft(uid, force, BANDS)
            contact = naval_contact_order(validate_target_location(force.get("locate"))["value"])
            wingmen = force.get("wingmen", {})
            if not isinstance(wingmen, dict) or declared.intersection(wingmen) or force.get("role"):
                raise ValueError("Each aircraft belongs to one declared force led by a bomber.")
            declared.update(wingmen)
            if "formation" in force:
                name = force["formation"]
                if not isinstance(name, str) or not name or contact in formations.setdefault(name, {}):
                    raise ValueError("Keep aircraft with the same contact together in each formation.")
                formations[name][contact] = (uid, wingmen)
            elif wingmen:
                raise ValueError("Identify the original formation for grouped aircraft.")
            for air_id, flight in wingmen.items():
                validate_naval_force_aircraft(air_id, flight, BANDS)
                escort = flight.get("role") == "escort"
                if (bool(flight["ship"]) != bool(force["ship"]) or flight.get("role") not in (None, "escort")
                        or not escort and flight["method"] != force["method"]):
                    raise ValueError("Use one source and bombing method per formation, with designated escorts.")
                if (escort and "locate" in flight or not escort
                        and naval_contact_order(validate_target_location(flight.get("locate"))["value"]) != contact):
                    raise ValueError("Only the bombers roll for location. Resolve different contacts separately.")
        for name, waves in formations.items():
            members = {uid for lead, wingmen in waves.values() for uid in (lead, *wingmen)}
            if name not in members or any(flight.get("role") == "escort" for contact, (_, wingmen) in waves.items()
                                          for flight in wingmen.values() if contact != min(waves)):
                raise ValueError("Keep escorts with the declared formation's first contact.")
    if op == "coin":
        if row.get("call") not in ("heads", "tails") or row.get("face") not in ("heads", "tails"):
            raise ValueError("Record the nominated face and result of the coin toss.")
    return result


def validate_naval_force_aircraft(uid, flight, bands):
    if (not isinstance(uid, str) or not uid or not isinstance(flight, dict)
            or flight.get("band") not in bands or flight.get("method") not in ("Bombing", "Torpedo bombing")
            or type(flight.get("distance")) is not int or flight["distance"] < 0
            or not isinstance(flight.get("type"), str) or not flight["type"]
            or "ship" not in flight or flight["ship"] is not None and not isinstance(flight["ship"], str)):
        raise ValueError("Record an aircraft, legal range, and attack method for each force.")


def validate_target_location(value):
    from rules.dice import validate_roll

    die = validate_roll(value)
    if die["roll_type"] != "1D10" or die["purpose"] != "Naval bombing target location":
        raise ValueError("Roll once for each declared bomber to locate the target.")
    return die


def validate_interception_plan(defense):
    if not isinstance(defense, dict):
        raise ValueError("Record the raid's interception and AA plan.")
    pairs = defense.get("interceptions")
    if (not isinstance(pairs, dict) or any(not isinstance(uid, str) or not isinstance(fighter, str)
                                           or uid == fighter for uid, fighter in pairs.items())
            or len(set(pairs.values())) != len(pairs)):
        raise ValueError("Assign distinct interceptors to incoming aircraft.")
    if (type(defense.get("return_fire")) is not bool
            or any(type(defense.get(key)) is not int for key in ("aa", "aa_drm", "intercept_drm", "return_drm"))
            or defense["aa"] < 0):
        raise ValueError("Invalid reviewed raid defense ratings.")
    if "formation" in defense and (pairs or not isinstance(defense["formation"], dict)):
        raise ValueError("Choose one interception procedure for the sortie.")


def plan_interceptors(defense):
    formation = defense.get("formation") or {}
    return [*defense["interceptions"].values(), *formation.get("superiority", []), *formation.get("destroyers", [])]


@dataclass
class MovementOrders:
    phase: str
    phasing: str
    random: bool = False
    sealed: set = field(default_factory=set)
    ready: set = field(default_factory=set)
    finished: set = field(default_factory=set)
    missions: dict = field(default_factory=dict)
    defenses: dict = field(default_factory=dict)
    resolved: set = field(default_factory=set)
    patrols: dict = field(default_factory=dict)
    last: str = ""
    coin: dict = field(default_factory=dict)
    turned_around: dict = field(default_factory=dict)
    naval_raid: dict | None = None
    naval_resolved: set = field(default_factory=set)
    naval_cap_used: set = field(default_factory=set)
    naval_targets: set = field(default_factory=set)
    naval_launches: set = field(default_factory=set)

    def additional_aircraft(self, side):
        return {uid for uid, owner in self.turned_around.items() if owner == side}

    @property
    def sides(self):
        return self.phasing, opposite(self.phasing)

    @property
    def air(self):
        return self.phase in (RAIDS, AIR)

    @property
    def current(self):
        return next((side for side in self.sides if side not in self.finished), None)

    @property
    def naval(self):
        return self.phase in NAVAL_ORDER_WINDOWS

    def can_cooperate(self, side):
        return (self.naval and self.current is not None and side in SIDES
                and (self.phase == PURSUIT or side == opposite(self.current)))

    def pending_naval_raid(self):
        return self.naval_raid if self.naval_raid and self.naval_raid["forces"].keys() - self.naval_resolved else None

    def naval_force(self, uid, mission):
        from rules.naval_air_strike import naval_contact_order

        raid = self.pending_naval_raid()
        if not raid or mission != raid["mission"] or uid not in raid["forces"] or uid in self.naval_resolved:
            raise ValueError("Resolve a pending force from the shared naval attack declaration.")
        force = raid["forces"][uid]
        formation = force.get("formation")
        if formation and any(other not in self.naval_resolved and candidate.get("formation") == formation
                             and naval_contact_order(candidate["locate"]["value"]) < naval_contact_order(force["locate"]["value"])
                             for other, candidate in raid["forces"].items()):
            raise ValueError("Resolve the preceding contact for this formation before moving to this group.")
        return raid, force

    def naval_launch_cost(self, force, ship):
        return int((force.get("formation"), ship) not in self.naval_launches)

    def apply_naval_strike(self, row):
        from rules.naval_air_strike import naval_deck_launches

        uid = row["aircraft"]["unit_id"]
        target = self.current, row["side"], row["target"], row.get("target_zone")
        if row.get("naval_raid") is None:
            if (self.pending_naval_raid() or target in self.naval_targets
                    or any(deck.get("launch_cost", 1) != 1 for deck in naval_deck_launches(row))):
                raise ValueError("Resolve the existing naval attack declaration.")
            if target[-1]:
                self.naval_targets.add(target)
            return
        raid, force = self.naval_force(uid, row["naval_raid"])
        carrier, shore = row.get("carrier") or {}, row.get("shore_sortie") or {}
        if (target != (raid["mover"], raid["side"], raid["target"], raid["zone"])
                or row["locate"] != force["locate"] or row["method"] != force["method"]
                or any(row["aircraft"][key] != force[key] for key in ("distance", "band", "type"))
                or (carrier.get("target_site") or shore.get("station")) != raid["station"]
                or carrier.get("ship") != force["ship"]):
            raise ValueError("The naval strike must use its declared route, aircraft and location roll.")
        wingmen = row.get("wingmen", {})
        if wingmen.keys() != force.get("wingmen", {}).keys():
            raise ValueError("Resolve every aircraft in the declared formation together.")
        for aid, item in wingmen.items():
            order = force["wingmen"][aid]
            deck, base = item.get("carrier") or {}, item.get("shore_sortie") or {}
            if (any(item["aircraft"][key] != order[key] for key in ("distance", "band", "type"))
                    or item.get("locate") != order.get("locate")
                    or (deck.get("target_site") or base.get("station")) != raid["station"]
                    or deck.get("ship") != order["ship"] or item["role"] != order.get("role", "bomber")):
                raise ValueError("Use each aircraft's declared route and role.")
        cap = set((row.get("defense") or {}).get("cap") or {})
        if cap.intersection(self.naval_cap_used):
            raise ValueError("A CAP fighter can engage only one attacking force in this resolution.")
        for deck in naval_deck_launches(row):
            if deck.get("launch_cost", 1) != self.naval_launch_cost(force, deck["ship"]):
                raise ValueError("Charge each carrier once for launching the original formation.")
            if formation := force.get("formation"):
                self.naval_launches.add((formation, deck["ship"]))
        self.naval_cap_used.update(cap)
        self.naval_resolved.add(uid)

    def pending(self, side=None):
        return [row for mid, row in self.missions.items() if mid not in self.resolved
                and (side is None or row["side"] == side)]

    @property
    def next_sortie(self):
        if not self.random:
            return self.current
        if len(self.sealed) != 2 or self.phase == RAIDS and len(self.ready) != 2 or not self.coin:
            return None
        first = opposite(self.last) if self.last else self.coin["winner"]
        return next((side for side in (first, opposite(first)) if self.pending(side)), None)

    def require_resolution(self, mission):
        row = self.missions.get(mission)
        if (row is None or mission in self.resolved or row["side"] != self.next_sortie
                or row["side"] not in self.sealed
                or self.phase == RAIDS and opposite(row["side"]) not in self.ready):
            raise ValueError("Complete declarations and interceptor assignments and resolve the side whose sortie is due.")
        return row

    def apply(self, row):
        side, op = row["side"], row["operation"]
        mid = row.get("mission")
        if side in self.finished and op not in ("defend", "ready", "naval_raid") and not (op == "review" and self.naval):
            raise ValueError("That side has already finished this Movement window.")
        if self.pending_naval_raid():
            raise ValueError("Finish the declared naval attack before taking other Movement Orders.")
        if op == "naval_raid":
            target = self.current, side, row["target"], row["zone"]
            if (not self.naval or self.current is None or row["mover"] != self.current or target in self.naval_targets
                    or not self.can_cooperate(side) and any(not force["ship"] for force in row["forces"].values())):
                raise ValueError("All forces against the target in this segment must share one declaration.")
            self.naval_raid = row
            self.naval_resolved.clear()
            self.naval_cap_used.clear()
            self.naval_launches.clear()
            self.naval_targets.add(target)
        elif op in ("declare", "seal"):
            if (op == "declare" and row.get("kind") == "air_transfer"
                    and self.additional_aircraft(side).intersection(row["aircraft"])):
                raise ValueError("Aircraft flying Transfer may not conduct another mission this Player Turn (R16a 8.D).")
            additional = (op == "declare" and self.phase == AIR
                          and set(row["aircraft"]) <= self.additional_aircraft(side))
            if not self.air or (side in self.sealed and not additional) or not self.random and side != self.current:
                raise ValueError("Orders may only be declared by the side currently declaring.")
            if op == "seal":
                self.sealed.add(side)
            else:
                used = {uid for order in self.pending(side) for uid in order["aircraft"]}
                committed = {uid for defense in self.defenses.values() for uid in plan_interceptors(defense)}
                if mid in self.missions or used.intersection(row["aircraft"]) or committed.intersection(row["aircraft"]):
                    raise ValueError("An aircraft can belong to only one declared sortie or intercept.")
                self.missions[mid] = row
                for uid in row["aircraft"]:
                    self.turned_around.pop(uid, None)
        elif op in ("defend", "ready"):
            attacker = opposite(side)
            if (self.phase != RAIDS or attacker not in self.sealed or side in self.ready
                    or self.random and len(self.sealed) != 2 or not self.random and attacker != self.current):
                raise ValueError("Assign defenders after the attacking side has completed all raid declarations.")
            if op == "ready":
                if any(order["mission"] not in self.defenses for order in self.pending(attacker)):
                    raise ValueError("Review the interception and AA plan for every declared raid.")
                self.ready.add(side)
            else:
                order = self.missions.get(mid)
                pairs = row["defense"]["interceptions"]
                reserved = {uid for other, defense in self.defenses.items() if other != mid
                            for uid in plan_interceptors(defense)}
                reserved.update(uid for order in self.pending(side) for uid in order["aircraft"])
                if not order or order["side"] != attacker or not set(pairs) <= set(order["aircraft"]):
                    raise ValueError("Assign interceptors only against aircraft committed to this incoming raid.")
                flight = order.get("night_region")
                formation = row["defense"].get("formation") or {}
                if bool(flight) != bool(formation.get("night")) or flight != formation.get("night_region"):
                    raise ValueError("Set defenses using the flight conditions declared by the attacker.")
                if (formation := row["defense"].get("formation")) is not None:
                    from rules.air_engagement import validate_formation

                    validate_formation(formation, order["aircraft"])
                    if formation.get("escorts") or formation.get("jettison") or formation.get("cancelled"):
                        raise ValueError("The defending player cannot change the committed raid aircraft's orders.")
                if reserved.intersection(plan_interceptors(row["defense"])):
                    raise ValueError("An aircraft can belong to only one declared sortie or intercept.")
                self.defenses[mid] = row["defense"]
        elif op == "patrol":
            if self.phase != SPOTTING or side != self.current or row["aircraft"] in self.patrols:
                raise ValueError("Set one patrol center per aircraft during its side's pre-movement spotting.")
            self.patrols[row["aircraft"]] = row
        elif op == "coin":
            if (not self.air or not self.random or self.coin or side != self.phasing or len(self.sealed) != 2
                    or self.phase == RAIDS and len(self.ready) != 2):
                raise ValueError("Toss once after both sides have finalized orders and any raid defenses.")
            self.coin = {**row, "winner": side if row["face"] == row["call"] else opposite(side)}
        elif op == "review":
            if self.air:
                if not mid or self.require_resolution(mid)["side"] != side:
                    raise ValueError("Select the pending sortie due to resolve.")
                grounding = row.get("grounded_aircraft")
                if not row["flew"] and (not isinstance(grounding, dict) or set(grounding) != set(self.missions[mid]["aircraft"])
                                       or any(not isinstance(reason, str) or not reason for reason in grounding.values())):
                    raise ValueError("Record why each aircraft in the sortie could not fly.")
                if row["flew"] and set(row["launched"]) != set(self.missions[mid]["aircraft"]):
                    raise ValueError("A table resolution must use the aircraft declared for the sortie.")
                self.resolve(mid)
            elif not self.can_cooperate(side):
                raise ValueError("Use the active spotting side or the non-moving Naval Cooperation side.")
            if self.naval and row["flew"] and set(row["launched"]) != set(row["aircraft"]):
                raise ValueError("A table resolution must use the identified Naval Cooperation aircraft.")
        elif op == "finish":
            if not self.random and side != self.current:
                raise ValueError("Finish the current side before handing over.")
            if self.air and (side not in self.sealed or self.pending(side)
                             or self.phase == RAIDS and opposite(side) not in self.ready
                             or self.random and not self.coin):
                raise ValueError("Finalize declarations, defenses and outstanding sorties before finishing.")
            self.finished.add(side)

    def resolve(self, mission):
        row = self.require_resolution(mission)
        self.resolved.add(mission)
        self.last = row["side"]


def _order_state(turn, phase):
    from rules.foundations import effective_option
    from rules.turn_sequence import phasing_side

    return MovementOrders(phase, phasing_side(turn), phase in (RAIDS, AIR)
                          and effective_option(turn["rules_profile"]["options"], "air_order_randomisation"))


def _window(turn):
    from rules.turn_sequence import current_substep

    return [turn["game_turn"], turn["player_turn_index"], current_substep(turn)["substep_id"]]


def movement_orders(entries, turn):
    """Return the active window, or None for a turn that entered Movement in an older save."""
    window = _window(turn)
    if window[2] not in WINDOWS:
        return None
    for index in range(len(entries) - 1, -1, -1):
        entry = entries[index]
        if entry["kind"] != "turn_advance":
            continue
        transition = entry["payload"]
        if _window(transition["after_turn"])[:2] != window[:2]:
            break
        marker = "pursuit_orders" if window[2] == PURSUIT else "movement_orders"
        if transition.get(marker) is True:
            state = _order_state(transition["after_turn"], window[2])
            for event in entries[index + 1:]:
                apply_order_event(state, window, event)
            return state
    return None


def apply_order_event(state, window, entry):
    from rules.naval_air_strike import NAVAL_AIR_STRIKE

    row = entry.get("payload")
    if not isinstance(row, dict):
        return
    if entry["kind"] == ARCTIC_TURNAROUND and row["window"] == window:
        state.turned_around.update((change["unit_id"], row["side"]) for change in row["counter_changes"])
    if entry["kind"] == ORDER and row["window"] == window:
        state.apply(row)
    if entry["kind"] == NAVAL_AIR_STRIKE and row["window"] == window:
        state.apply_naval_strike(row)
    if row.get("movement_mission") and row.get("window") == window:
        mission = state.require_resolution(row["movement_mission"])
        kind = entry["kind"]
        if kind == "infrastructure_strike":
            kind += ":" + row["target_kind"]
        if kind == "air_supply":
            kind += ":" + row["operation"]
        aircraft, target = sortie_details(kind, row)
        grounded = row.get("raid_grounded", {}) if kind == "airbase_strike" else {}
        if not isinstance(grounded, dict) or any(not isinstance(reason, str) or not reason for reason in grounded.values()):
            raise ValueError("A grounded raid aircraft needs a recorded reason.")
        if (kind != mission["kind"] or row["side"] != mission["side"]
                or set(aircraft).intersection(grounded) or set(aircraft).union(grounded) != set(mission["aircraft"])
                or list(target) != mission["target"]):
            raise ValueError("Recorded sortie does not match the declared mission.")
        if kind == "airbase_strike":
            from rules.foundations import to_fraction

            if any(to_fraction(load["sent"]) != to_fraction(mission["loads"][load["unit_id"]]) for load in row["loads"]):
                raise ValueError("Resolved raid factors differ from the sealed order.")
            plan = state.defenses[mission["mission"]]
            interceptors = plan["interceptions"]
            expected = {uid: fighter for uid, fighter in interceptors.items() if uid in aircraft}
            missed = row.get("raid_interceptors_lost", [])
            shots = {shot["target"]: shot["source"] for shot in row["defense"]["shots"] if shot["kind"] == "interception"}
            formation = plan.get("formation")
            if formation is not None:
                from rules.air_engagement import surviving_formation

                formation = surviving_formation(formation, set(grounded) | set(missed))
            if (shots != {uid: fighter for uid, fighter in expected.items() if fighter not in missed}
                    or row["defense"].get("formation", {}).get("plan") != formation):
                raise ValueError("Resolved raid defenses differ from the sealed assignments.")
        if entry["kind"] == "infrastructure_strike" and mission.get("night_region"):
            plan = ((row.get("defense") or {}).get("formation") or {}).get("plan") or {}
            if not plan.get("night") or plan.get("night_region") != mission["night_region"]:
                raise ValueError("Resolved bombing must use the night region in the sealed order.")
        state.resolve(mission["mission"])


def sortie_details(kind, row):
    if kind == "air_transfer":
        change = row["counter_change"]
        uid = change["unit_id"]
        return ([uid, row["tow"]["glider"]["unit_id"]] if row.get("tow") else [uid]), change["after"]["hex_key"]
    if kind == "air_transport":
        return ([*(load["unit_id"] for load in row["aircraft_loads"]), *(row.get("outbound_atac") or {}).get("escorts", ())],
                row.get("destination", row["counter_changes"][0]["after"]["hex_key"]))
    if kind.startswith("air_supply:"):
        ids = [load["unit_id"] for load in row["aircraft_loads"]]
        escort = (row.get("contact_route") or row.get("defense") or {}).get("escort")
        if escort:
            ids.append(escort)
        return ids, row["destination"]
    if kind == "airborne_drop":
        return [load["unit_id"] for load in row["ratings"]], row["site"]
    return [load["unit_id"] for load in row["loads"]], row["site"]


def validate_movement_history(entries):
    """Replay closed windows as well as the current one, including the redo branch."""
    from rules.naval_air_spotting import AIR_SPOTTING, require_attempt
    from rules.naval_air_strike import NAVAL_AIR_STRIKE

    movement_start = None
    pursuit_start = None
    spotting = []
    patrols = {}
    state = None
    window = None
    for entry in entries:
        if entry["kind"] == "turn_advance":
            transition = entry["payload"]
            after = transition["after_turn"]
            if (state is not None and _window(transition["before_turn"]) == window
                    and state.finished != set(SIDES)):
                raise ValueError("Movement advanced before both sides finished their orders.")
            window = _window(after)
            if transition.get("movement_orders") is True:
                movement_start = after
                spotting.clear()
                patrols.clear()
            if transition.get("pursuit_orders") is True:
                pursuit_start = after
            start = pursuit_start if window[2] == PURSUIT else movement_start
            state = (_order_state(start, window[2]) if start and window[2] in WINDOWS
                     and window[:2] == _window(start)[:2] else None)
        else:
            row = entry["payload"] if entry["kind"] == ORDER else entry.get("payload") or {}
            if entry["kind"] == ORDER and (state is None or row["window"] != window):
                raise ValueError("Movement order lies outside its declared window.")
            if (isinstance(row, dict) and row.get("movement_mission")
                    and (state is None or row.get("window") != window)):
                raise ValueError("A declared sortie was resolved outside its Movement window.")
            if entry["kind"] == ORDER and row["operation"] == "patrol":
                if any(attempt["aircraft"] == row["aircraft"] for attempt in spotting):
                    raise ValueError("The patrol must precede the aircraft's spotting attempts.")
                patrols[row["aircraft"]] = row
            if (state is not None and state.phase == PURSUIT and isinstance(row, dict) and row.get("window") == window
                    and entry["kind"] in NAVAL_GROUP_ACTIONS
                    and row.get("side") != state.current):
                raise ValueError("A Pursuit naval action lies outside its owner's segment.")
            if (state is not None and state.pending_naval_raid() and entry["kind"] in NAVAL_GROUP_ACTIONS
                    and row.get("window") == window):
                raise ValueError("Resolve the declared air attack before resuming naval operations.")
            if entry["kind"] == NAVAL_AIR_STRIKE:
                if (state is None or row["window"] != window or row["mover"] != state.current
                        or not (state.naval and state.current is not None if row.get("carrier")
                                else state.can_cooperate(row["side"]))):
                    raise ValueError("Naval bombing must belong to the recorded naval segment.")
            if (entry["kind"] == "infrastructure_strike" and row.get("target_kind") == "sea_bai"
                    and state is not None and (row["window"] != window or not state.can_cooperate(row["side"])
                                               or state.pending_naval_raid())):
                raise ValueError("Sea-zone interdiction must belong to an available Naval Cooperation segment.")
            if entry["kind"] == AIR_SPOTTING:
                if (state is None or window != row["window"] or state.current is None
                        or (row["side"] != state.current if state.phase == SPOTTING else not state.can_cooperate(row["side"]))):
                    raise ValueError("The spotting attempt is outside the side's Movement window.")
                patrol = row.get("patrol")
                station = patrols.get(row["aircraft"])
                if bool(patrol) != bool(station) or patrol and any(patrol[key] != station[key] for key in ("center", "zones")):
                    raise ValueError("The spotting attempt must use the recorded patrol.")
                require_attempt(spotting, row)
                spotting.append(row)
            if state is not None and isinstance(row, dict):
                apply_order_event(state, window, entry)
