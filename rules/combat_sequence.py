"""Combat Phase orders under R16a 6.3.c, 8.B.1 and 15.H.1.b."""
from dataclasses import dataclass, field

from rules.dice import validate_roll
from rules.foundations import floor_whole, to_fraction
from rules.movement_sequence import SIDES, opposite
from rules.strategic_strike import WEATHER_FACTOR
from rules.turn_sequence import current_substep, pending_ground_attacks, phasing_side

DECLARE = "combat_declare_all_attacks"
SUPPORT = "combat_cas_and_carpet_bombing"
ISOLATION = "combat_isolation_check"
RESOLVE = "combat_resolution"
COMBAT_STEPS = (DECLARE, SUPPORT, ISOLATION, RESOLVE)
COMBAT_ORDER = "combat_order"
CARPET = "combat_carpet_bombing"
CARPET_REVIEW = "combat_carpet_review"



def validate_carpet_review(row):
    if not isinstance(row, dict):
        raise ValueError("Invalid carpet bombing policy review.")
    window, sources = row.get("window"), row.get("incidents")
    if (not isinstance(window, list) or len(window) != 3 or window[2] != "initial_air_and_naval_coop"
            or any(type(value) is not int or value < 0 for value in window[:2]) or row.get("side") != "allied"
            or not isinstance(sources, dict) or not sources or any(not isinstance(key, str) or value not in (2, 5)
                                                                   for key, value in sources.items())
            or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()):
        raise ValueError("Review each Allied short bombing incident and its national contingent modifier.")
    roll = validate_roll(row.get("roll"))
    if roll["roll_type"] != "percentile":
        raise ValueError("The carpet bombing policy check uses a percentile roll.")
    return {**row, "roll": roll, "suspended": roll["value"] + sum(sources.values()) >= 96}


def carpet_incidents(entries):
    pending = {}
    suspended = False
    for entry in entries:
        if entry["kind"] == CARPET and entry["payload"]["short"].get("loss"):
            pending[entry["action_id"]] = entry["payload"]
        elif entry["kind"] == CARPET_REVIEW:
            row = entry["payload"]
            if suspended or set(row["incidents"]) != set(pending) or any(
                    source["window"][:2] >= row["window"][:2] for source in pending.values()):
                raise ValueError("Review exactly the unresolved short bombing incidents in the next Allied Initial Phase.")
            suspended = row["suspended"]
            pending.clear()
    return pending, suspended

def window_for(turn):
    return [turn["game_turn"], turn["player_turn_index"], current_substep(turn)["substep_id"]]


def validate_combat_order(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict):
        raise ValueError("Invalid Combat order.")
    op, window, side = (row.get(key) for key in ("operation", "window", "side"))
    phases = {"supply": DECLARE, "declare": SUPPORT, "seal": SUPPORT, "coin": SUPPORT, "launch": SUPPORT,
              "grounded": SUPPORT, "short_roll": SUPPORT, "isolation": ISOLATION, "ngs": RESOLVE}
    if (not isinstance(op, str) or op not in phases or not isinstance(window, list) or len(window) != 3
            or window[2] != phases[op] or any(type(n) is not int or n < 0 for n in window[:2]) or side not in SIDES):
        raise ValueError("The Combat order is outside its designated phase or side.")
    if op not in ("seal", "coin", "launch", "short_roll") and (not isinstance(row.get("ruling"), str) or not row["ruling"].strip()):
        raise ValueError("Record the evidence for this Combat order.")
    if op in ("supply", "declare", "isolation", "ngs") and (not isinstance(row.get("attack_id"), str) or not row["attack_id"]):
        raise ValueError("Select the declared ground attack.")
    if op in ("declare", "launch", "grounded", "short_roll") and (not isinstance(row.get("mission"), str) or not row["mission"]):
        raise ValueError("Select the declared air mission.")
    if op == "declare":
        from rules.movement_sequence import validate_interception_plan

        loads = row.get("loads")
        if (row.get("mission_kind") not in ("cas", "carpet") or not isinstance(loads, dict) or not loads
                or any(not isinstance(uid, str) or not uid or to_fraction(value) <= 0 for uid, value in loads.items())
                or to_fraction(row.get("terrain_multiplier")) < 0):
            raise ValueError("Record eligible aircraft and their committed factors.")
        validate_interception_plan(row.get("defense"))
        if not set(row["defense"]["interceptions"]) <= set(loads):
            raise ValueError("Assign interceptors to aircraft in this mission.")
        if (formation := row["defense"].get("formation")) is not None:
            from rules.air_engagement import validate_formation

            validate_formation(formation, loads)
            if row["defense"]["interceptions"]:
                raise ValueError("Choose one interception procedure for this mission.")
    if op == "coin" and (row.get("call") not in ("heads", "tails") or row.get("face") not in ("heads", "tails")):
        raise ValueError("Name the called side and actual face of the coin.")
    if op == "short_roll":
        trigger = validate_roll(row.get("trigger"))
        loss = validate_roll(row["loss"]) if row.get("loss") is not None else None
        if (trigger["roll_type"] != "1D10" or (trigger["value"] >= 9) != bool(loss)
                or loss and loss["roll_type"] != "1D10"):
            raise ValueError("Short bombing checks require a loss die on 9 or 10.")
    if op in ("supply", "isolation", "ngs"):
        findings = row.get("findings")
        allowed = {"supply": ("Offensive", "General", "E1", "E2", "U1", "U2", "U3", "Unknown"),
                   "isolation": ("LOS", "Isolated", "Air LOS", "Unknown"), "ngs": ("Apply", "Withhold")}
        if (not isinstance(findings, dict) or any(not isinstance(key, str) or not key or value not in allowed[op]
                                                 for key, value in findings.items())):
            raise ValueError("Enter the applicable reviewed findings.")
    if "los_paths" in row:
        paths = row["los_paths"]
        if (op != "isolation" or not isinstance(paths, dict) or any(
                not isinstance(key, str) or not key.startswith("unit:") or findings.get(key) != "LOS"
                or not isinstance(path, list) or not path
                or any(not isinstance(site, (list, tuple)) or len(site) != 4
                       or not all(isinstance(part, str) for part in site[:2])
                       or not all(type(part) is int for part in site[2:]) for site in path)
                for key, path in paths.items())):
            raise ValueError("A verified replacement route must support a participating counter's LOS finding.")
        canonical = {key: [canonical_key(site) for site in path] for key, path in paths.items()}
        if any(len(set(path)) != len(path) or (hexes is not None and any(site not in hexes for site in path))
               for path in canonical.values()):
            raise ValueError("A verified replacement route contains a repeated or missing hex.")
        row = {**row, "los_paths": {key: [list(site) for site in path] for key, path in canonical.items()}}
    return row


@dataclass
class CombatOrders:
    phasing: str
    random: bool = False
    supply: dict = field(default_factory=dict)
    missions: dict = field(default_factory=dict)
    sealed: set = field(default_factory=set)
    launched: set = field(default_factory=set)
    finished: set = field(default_factory=set)
    isolation: dict = field(default_factory=dict)
    ngs: dict = field(default_factory=dict)
    short_bombing: dict = field(default_factory=dict)
    winner: str = ""
    last: str = ""

    @property
    def sides(self):
        return self.phasing, opposite(self.phasing)

    @property
    def declaring(self):
        return next((side for side in self.sides if side not in self.sealed), None)

    @property
    def next_flyer(self):
        if len(self.sealed) != 2 or self.random and not self.winner:
            return None
        start = (opposite(self.last) if self.last else self.winner) if self.random else self.phasing
        pending = {row["side"] for mid, row in self.missions.items() if mid not in self.launched}
        return next((side for side in (start, opposite(start)) if side in pending), None)

    def apply(self, row):
        op, side = row["operation"], row["side"]
        aid, mid = row.get("attack_id"), row.get("mission")
        if op in ("supply", "ngs"):
            if side != self.phasing:
                raise ValueError("Only the phasing player finalizes this attack review.")
            (self.supply if op == "supply" else self.ngs)[aid] = row
        elif op == "isolation":
            self.isolation[aid, side] = row
        elif op in ("declare", "seal"):
            if side != self.declaring:
                raise ValueError("Complete the phasing side's air declarations first.")
            if op == "seal":
                self.sealed.add(side)
                return
            from rules.air_engagement import night_formation

            aircraft = set(mission_reservations(row))
            for order in self.missions.values():
                used = set(mission_reservations(order))
                if aircraft & used or (order["attack_id"], order["side"], order["mission_kind"], night_formation(order["defense"])) == (
                        aid, side, row["mission_kind"], night_formation(row["defense"])):
                    raise ValueError("Pool each mission type once per side and target. An aircraft can only fly one mission.")
            if mid in self.missions:
                raise ValueError("Duplicate air mission ID.")
            self.missions[mid] = row
        elif op == "coin":
            if not self.random or self.winner or len(self.sealed) != 2 or side != self.phasing:
                raise ValueError("Toss once after both sides have completed their declarations.")
            self.winner = side if row["face"] == row["call"] else opposite(side)
        elif op == "launch":
            mission = self.missions.get(mid)
            if not mission or mid in self.launched or side != self.next_flyer or side != mission["side"]:
                raise ValueError("Launch the next eligible side's declared air mission.")
            self.launched.add(mid)
            self.last = side
        elif op == "short_roll":
            mission = self.require_resolution(mid, side)
            if mission["mission_kind"] != "carpet" or mid in self.short_bombing:
                raise ValueError("Check short bombing only once for the declared carpet mission.")
            self.short_bombing[mid] = row
        elif op == "grounded":
            self.require_resolution(mid, side)
            self.finished.add(mid)

    def require_resolution(self, mid, side):
        if (mid not in self.launched or len(self.launched) != len(self.missions) or mid in self.finished
                or side != self.phasing):
            raise ValueError("Finish the air launches, then have the phasing player resolve each mission in chosen order.")
        return self.missions[mid]

    def event(self, entry):
        row = entry.get("payload")
        if not isinstance(row, dict):
            return
        if entry["kind"] == COMBAT_ORDER:
            self.apply(row)
        elif entry["kind"] in ("close_air_support", CARPET) and row.get("combat_mission"):
            mid = row["combat_mission"]
            mission = self.require_resolution(mid, self.phasing)
            if (mission["attack_id"] != row["attack_id"] or mission["side"] != row["side"]
                    or mission["mission_kind"] != ("cas" if entry["kind"] == "close_air_support" else "carpet")
                    or set(mission["loads"]) != {load["unit_id"] for load in row["loads"]}):
                raise ValueError("Air outcome does not match its declared Combat mission.")
            if any(to_fraction(load.get("sent", load["delivered"])) != to_fraction(mission["loads"][load["unit_id"]])
                   for load in row["loads"]):
                raise ValueError("Air outcome must use the original committed factors.")
            assigned = mission["defense"]["interceptions"]
            recorded = row.get("defense") or {}
            actual = {shot["target"]: shot["source"] for shot in recorded.get("shots", ()) if shot["kind"] == "interception"}
            formation = recorded.get("formation", {}).get("plan")
            if assigned != actual or mission["defense"].get("formation") != formation:
                raise ValueError("Air outcome must use the committed target interception assignments.")
            if entry["kind"] == CARPET and row.get("short") != self.short_bombing.get(mid):
                raise ValueError("Record the carpet mission's short-bombing check first.")
            self.finished.add(mid)


def mission_reservations(order):
    plan, side = order["defense"], order["side"]
    formation = plan.get("formation") or {}
    interceptors = [*plan["interceptions"].values(), *formation.get("superiority", []), *formation.get("destroyers", [])]
    return {**dict.fromkeys(order["loads"], side), **dict.fromkeys(formation.get("escorts", []), side),
            **dict.fromkeys(interceptors, opposite(side))}


def carpet_strength(loads, weather):
    """R16a 3.A.5.b.i and 8.H.1.a, 8.H.7.e.ii. Only the target's weather applies."""
    if weather is not None and (not isinstance(weather, str) or weather not in WEATHER_FACTOR):
        raise ValueError("Record Good, Poor, or Severe weather at the carpet bombing target.")
    scale = WEATHER_FACTOR[weather] if weather is not None else 1
    delivered = sum(to_fraction(load["delivered"]) for load in loads)
    return to_fraction(delivered) * scale / 4


def carpet_factors(loads, value=None, *, weather=None):
    strength = carpet_strength(loads, weather)
    whole = floor_whole(strength)
    if strength == whole:
        if value is not None:
            raise ValueError("Whole carpet bombing factors do not require a rounding die.")
        return whole
    if type(value) is not int or not 1 <= value <= 10:
        raise ValueError("Roll 1D10 to round fractional carpet bombing factors.")
    return whole + int(value <= (strength - whole) * 10)


def isolation_findings(state, attack_id):
    return {key.removeprefix("unit:"): result for side in state.sides
            for key, result in state.isolation.get((attack_id, side), {}).get("findings", {}).items()
            if key.startswith("unit:")}


def validate_combat_history(entries):
    """Validate Combat orders and intermediate transitions, including events on the redo branch."""
    state, window = None, None
    for entry in entries:
        kind, row = entry["kind"], entry.get("payload")
        if not isinstance(row, dict):
            continue
        if kind == "turn_advance":
            before, after = row["before_turn"], row["after_turn"]
            following = window_for(after)
            if state is not None and window_for(before) == window:
                pending = {attack["attack_id"] for attack in pending_ground_attacks(before)}
                complete = {DECLARE: pending <= state.supply.keys(),
                            SUPPORT: len(state.sealed) == 2 and state.finished == set(state.missions),
                            ISOLATION: all((uid, side) in state.isolation for uid in pending for side in state.sides)}
                if pending and not complete.get(window[2], True):
                    raise ValueError("Combat advanced with outstanding reviews or air missions.")
            if row.get("combat_orders") is not None:
                state = CombatOrders(phasing_side(after), row["combat_orders"])
            elif not window or following[:2] != window[:2] or following[2] not in COMBAT_STEPS:
                state = None
            window = following
        elif state is not None and window[2] == SUPPORT and kind in ("close_air_support", CARPET) and not row.get("combat_mission"):
            raise ValueError("Resolve guided Combat air support through its recorded mission.")
        elif kind == COMBAT_ORDER or row.get("combat_mission") is not None:
            if state is None or row["window"] != window:
                raise ValueError("The Combat event does not belong to the current guided substep.")
            state.event(entry)
        if state is not None and "replacement_isolation" in row:
            if row["replacement_isolation"] != isolation_findings(state, row.get("attack_id")):
                raise ValueError("The casualty's replacement isolation must match its earlier Combat review.")
        chart = row.get("chart")
        if isinstance(chart, dict) and (ammunition := chart.get("coastal_ammunition")):
            remaining = {attack["attack_id"] for attack in pending_ground_attacks(row["after_turn"])}
            completed = [attack["attack_id"] for attack in pending_ground_attacks(row["before_turn"])
                         if attack["attack_id"] not in remaining]
            if state is None or len(completed) != 1:
                raise ValueError("Ground combat expenditure needs one resolved attack with a guided isolation review.")
            defending = opposite(state.phasing)
            findings = state.isolation.get((completed[0], defending), {}).get("findings", {})
            if any(findings.get(f"unit:{uid}") != "Isolated" for uid in ammunition):
                raise ValueError("Ground combat expenditure requires recorded isolation of each defending battery.")


def combat_orders(entries, turn):
    window = window_for(turn)
    if window[2] not in COMBAT_STEPS:
        return None
    for index in range(len(entries) - 1, -1, -1):
        entry = entries[index]
        if entry["kind"] != "turn_advance":
            continue
        row = entry["payload"]
        if window_for(row["after_turn"])[:2] != window[:2]:
            break
        if row.get("combat_orders") is not None:
            state = CombatOrders(phasing_side(turn), row["combat_orders"])
            for event in entries[index + 1:]:
                state.event(event)
            return state
    return None
