"""HQ assignments and stack limits for R16a 15.K, 15.M and 15.N–P."""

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
