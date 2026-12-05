"""HQ assignments and stack limits for R16a 15.K, 15.M and 15.N–P."""

from rules.air_transport import AIR_QM_RANGE_BANDS
from rules.foundations import floor_whole, to_fraction

EXTENDED_CONTINENTAL_NATIONS = frozenset(("finland", "germany", "hungary", "italy", "romania", "slovakia"))
COMBAT_LOSS_EVENTS = ("combat_losses", "combat_retreat", "combat_decisive", "combat_stavka", "ground_overrun")


def front_command_state(entries, window):
    """Replay front Army Group assignments and combat losses (15.N.2)."""
    command, lost = {}, {}
    now = window[0] * 2 + window[1]
    for entry in entries:
        kind, row = entry["kind"], entry.get("payload", {})
        if kind == "supply_logistics" and row.get("army_group_role") == "front" and not row.get("front_hq_lost"):
            command[row["army_group_id"]] = (row["terminal_id"], tuple(row["player_turn"]))
        chain = row.get("distribution")
        if kind == "supply_system_use" and chain and chain.get("army_group_id") and not chain["source"].startswith("site:"):
            command[chain["army_group_id"]] = (chain["source"], tuple(row["window"][:2]))
        if kind in COMBAT_LOSS_EVENTS and (turn := row.get("before_turn")):
            stamp = turn["game_turn"] * 2 + turn["player_turn_index"]
            if not 0 <= now - stamp < 2:
                continue
            for change in row.get("counter_changes", ()):
                group = change["unit_id"]
                if group in command and change.get("before") and change.get("after") is None:
                    terminal, _ = command.pop(group)
                    lost[terminal] = group
    active = {terminal: group for group, (terminal, when) in command.items() if when[0] == window[0]}
    return active, lost


def front_command_effect(route, active, lost):
    """Identify the applicable 0.2 CEV penalty under 15.N.2.a–b."""
    if route:
        terminal = route["terminal_id"]
        if terminal in lost:
            return "15.N.2.b", "loss of the terminal's front Army Group HQ"
        if terminal in active and route.get("army_group_id") != active[terminal]:
            return "15.N.2.a", "bypassing the terminal's front Army Group HQ"
    return None


def profiled_quartermaster_allocations(limits, pools, current, amount, air_legs, standard_used):
    """Charge longer ASRs in normal lift equivalents under R16a 15.L.4.d, printed p124 / PDF p126."""
    short = {uid for uid, leg in air_legs.items() if 2 * leg["distance"] < to_fraction(leg["range"])}
    effective = {uid: to_fraction(limit) * (2 if uid in short and uid not in standard_used else 1) if limit is not None else None
                 for uid, limit in limits.items()}
    remaining = {}
    factors = {}
    for uid, limit in effective.items():
        _, factor = AIR_QM_RANGE_BANDS[air_legs.get(uid, {}).get("band", "Normal")]
        factors[uid] = factor
        if limit is None:
            remaining[uid] = None
            continue
        unused = max(to_fraction(0), limit - current.get(uid, 0)) / factor
        usable = min(unused, floor_whole(limit / factor)) if factor > 1 else unused
        remaining[uid] = max(0, usable - to_fraction(air_legs.get(uid, {}).get("interdiction", 0)))
    delivered = quartermaster_allocations(remaining, pools, {}, amount)
    charged = {uid: used * factors[uid] for uid, used in delivered.items()}
    return charged, short, effective


class ProfiledQuartermasterLift:
    """Keep upstream Air QM reservations apart from ordinary lift already used."""

    def __init__(self, loads=None):
        self.loads = loads if loads is not None else {}
        self.reservations, self.reserved_used, self.outside_short = {}, {}, set()

    def reservation(self, stamp, marker):
        return self.reservations.get((tuple(stamp), marker))

    @staticmethod
    def feeder_links(row):
        return (*row.get("upstream", ()), row)

    @staticmethod
    def feeder_members(link, amount):
        return link.get("members", ({"feeder": link["feeder"], "feeder_limit": link["feeder_limit"], "sp": amount},))

    def ordinary_limit(self, stamp, feeder, limit):
        if limit is None:
            return None
        reserved = sum(to_fraction(member["sp"]) for (turn, _), row in self.reservations.items() if turn == tuple(stamp)
                       for link in self.feeder_links(row) for member in self.feeder_members(link, row["sp"])
                       if member["feeder"] == feeder)
        return max(0, to_fraction(limit) - reserved)

    def reservation_capacity(self, stamp, feeder, limit):
        ordinary = self.ordinary_limit(stamp, feeder, limit)
        used = max(self.loads.get((tuple(stamp), feeder, offensive), 0) for offensive in (False, True))
        return None if ordinary is None else max(0, ordinary - used)

    def reserve(self, row):
        stamp = tuple(row["window"][:2])
        marker = row["marker"]
        if self.reservation(stamp, marker):
            raise ValueError("This Air Quartermaster already has priority lift for the Player Turn.")
        for link in self.feeder_links(row):
            for member in self.feeder_members(link, row["sp"]):
                free = self.reservation_capacity(stamp, member["feeder"], member["feeder_limit"])
                if free is not None and to_fraction(member["sp"]) > free:
                    raise ValueError("Reserve Air Quartermaster lift before other allocations use the upstream capacity.")
        self.reservations[stamp, marker] = row

    def plan(self, stamp, attacking, limits, pools, amount, air_legs):
        stamp = tuple(stamp)
        dedicated = {}
        shares = {}
        route_pools = {frozenset(pool) for pool in pools}
        for marker, leg in air_legs.items():
            if feeder := leg.get("feeder"):
                reservation = self.reservation(stamp, marker)
                if not reservation or feeder != reservation["feeder"]:
                    raise ValueError("Use the Air Quartermaster's current dedicated upstream lift.")
                for link in self.feeder_links(reservation):
                    members = self.feeder_members(link, reservation["sp"])
                    group = frozenset(member["feeder"] for member in members)
                    if (not group <= limits.keys() or group & dedicated.keys()
                            or len(group) > 1 and group not in route_pools
                            or any(group & pool and group != pool for pool in route_pools)):
                        raise ValueError("Use the Air Quartermaster's current dedicated upstream lift.")
                    dedicated.update(dict.fromkeys(group, marker))
                    shares.update({member["feeder"]: to_fraction(member["sp"]) for member in members})
        effective = {uid: self.ordinary_limit(stamp, uid, limit) for uid, limit in limits.items()}
        current = {uid: self.loads.get((stamp, uid, attacking), 0) for uid in limits}
        for uid, marker in dedicated.items():
            reserved = shares[uid]
            limit = limits[uid]
            effective[uid] = min(reserved, limit) if limit is not None else reserved
            current[uid] = self.reserved_used.get((stamp, marker, uid, attacking), 0)
        standard_used = {uid for uid in limits if (stamp, uid, attacking) in self.outside_short}
        allocations, short, ceilings = profiled_quartermaster_allocations(effective, pools, current, amount, air_legs, standard_used)
        return allocations, short, ceilings, dedicated

    def note_use(self, stamp, attacking, uid, used, short, dedicated):
        stamp = tuple(stamp)
        if uid in dedicated:
            key = stamp, dedicated[uid], uid, attacking
            self.reserved_used[key] = self.reserved_used.get(key, 0) + used
        if used and uid not in short:
            self.outside_short.add((stamp, uid, attacking))


def quartermaster_allocations(limits, pools, current, amount):
    """Debit a single upstream link in full, or split it among co-located motorised QMs."""
    pooled = {qm for pool in pools for qm in pool}
    allocations = {}
    for pool in (*pools, *((uid,) for uid in limits if uid not in pooled)):
        needed = amount
        for qm in pool:
            limit = limits[qm]
            available = needed if limit is None else max(0, limit - current.get(qm, 0))
            take = min(needed, available)
            allocations[qm] = take
            needed -= take
        if needed:
            raise ValueError("The quartermaster lacks remaining stacking-point capacity.")
    return allocations


class DistributionLedger:
    def __init__(self):
        self.armies = {}
        self.corps = {}
        self.stacks = {}
        self.groups = {}
        self.group_sources = {}
        self.source_corps = {}
        self.offensive_armies = {}
        self.offensive_corps = {}
        self.qm_load = {}
        self.qm_recipients = set()

    def assign(self, window, source, *, army=None, corps=None, group=None, army_limit=3,
               offensive_army_limit=None, offensive_corps_limit=4, offensive=False, recipient=None):
        """Check a terminal and its entire chain within the owning Player Turn."""
        source_key = window, source
        armies = self.armies.setdefault(source_key, set())
        if group:
            if self.groups.setdefault(source_key, group) != group:
                raise ValueError("A terminal can support only one Army Group HQ this Player Turn.")
            if self.group_sources.setdefault((window, group), source) != source:
                raise ValueError("An Army Group HQ can extend only one terminal's supply chain this Player Turn.")
        if army:
            armies.add(army)
        if self.groups.get(source_key) in armies:
            raise ValueError("The Army Group HQ already has a different role in this supply chain.")
        if len(armies) > army_limit:
            count = {1: "one", 3: "three", 4: "four"}.get(army_limit, str(army_limit))
            raise ValueError(f"This terminal can support at most {count} Army HQs this Player Turn.")
        if offensive and army:
            paid = self.offensive_armies.setdefault(source_key, set())
            paid.add(army)
            if len(paid) > (army_limit if offensive_army_limit is None else offensive_army_limit):
                raise ValueError("This terminal has reached its current Offensive Supply Army HQ limit.")
        if not corps:
            return
        corps_key = window, corps
        assignment = ("army", army) if army else ("source", source)
        attached = self.source_corps.setdefault(source_key, set())
        attached.add(corps)
        if len(attached) > 4 * army_limit:
            raise ValueError("The source has reached its total Corps HQ capacity.")
        corps_assignments = self.corps.setdefault((window, offensive), {})
        if corps_assignments.setdefault(corps, assignment) != assignment:
            raise ValueError("This Corps HQ is already drawing supply through another chain this Player Turn.")
        if army and sum(chain == assignment for chain in corps_assignments.values()) > 4:
            raise ValueError("An Army HQ can supply at most four Corps HQs.")
        if not offensive:
            return
        supplied = self.offensive_corps.setdefault((source_key, army), set())
        supplied.add(corps)
        if len(supplied) > offensive_corps_limit:
            raise ValueError("This terminal has reached its current Offensive Supply Corps HQ limit.")
        if recipient is not None:
            stacks = self.stacks.setdefault(corps_key, set())
            stacks.add(tuple(recipient))
            if len(stacks) > 4:
                raise ValueError("A Corps HQ can provide Offensive Supply to at most four hexes.")

    def quartermaster(self, window, qm, uid, amount, limit, *, offensive):
        """General points can be reused for Offensive Supply, but each total is bounded."""
        key = window, qm, offensive
        recipient = key, uid
        if recipient not in self.qm_recipients:
            load = self.qm_load.get(key, 0) + amount
            if limit is not None and load > limit:
                raise ValueError("The quartermaster lacks remaining stacking-point capacity.")
            self.qm_load[key] = load
            self.qm_recipients.add(recipient)
