"""Military rail network capacities (R16a 7.F.2.d–f, C16 p9)."""

from collections import defaultdict
from fractions import Fraction

from rules.foundations import to_fraction


# Label, native roster ID, gauge, and SP per Game Turn.
CHART_NETWORKS = {
    "germany": ("Germany", "germany", "standard", 100),
    "finland": ("Finland", "finland", "broad", 10),
    "romania": ("Romania", "romania", "standard", 15),
    "hungary": ("Hungary", "hungary", "standard", 10),
    "bulgaria": ("Bulgaria", "bulgaria", "standard", 6),
    "slovakia": ("Slovakia", "slovakia", "standard", 5),
    "ussr_on_map": ("USSR on map", "ussr", "broad", 65),
    "ussr_off_map": ("USSR off map", "ussr", "broad", 14),
    "ussr_poland": ("USSR in Poland", "ussr", "standard", 10),
}
CAPACITY_EVENT = "rail_capacity_ruling"


def network_label(network):
    return CHART_NETWORKS[network][0] if network in CHART_NETWORKS else network.removeprefix("reviewed:")


def valid_network(network):
    return isinstance(network, str) and (network in CHART_NETWORKS or
                                         network.startswith("reviewed:") and bool(network[9:].strip()))


def compact_networks(networks):
    return [key for index, key in enumerate(networks) if not index or networks[index - 1] != key]


def charged_networks(journey):
    """Charge the origin and any transit network once on one uninterrupted train."""
    return list(dict.fromkeys(journey[:-1] if len(journey) > 1 else journey))


def extend_journey(previous, leg):
    journey = compact_networks([*previous, *leg])
    charged = charged_networks(previous)
    return journey, [network for network in charged_networks(journey) if network not in charged]


def capacity_load(points, *, exempt=False, cavalry=False, semi_motorised=False, motorised=False):
    if exempt:
        return Fraction(0)
    multiplier = 2 if cavalry or semi_motorised else 3 if motorised else 1
    return to_fraction(points) * multiplier


class CapacityLedger:
    """Replay exact network spending, adjudicated limits, and assignments."""

    def __init__(self, entries=()):
        self.assignments = {}
        self.limits, self.carry_in, self.access = {}, {}, set()
        self.used = defaultdict(Fraction)
        self.legacy = set()
        self.identity = {}
        for entry in entries:
            if entry["kind"] == CAPACITY_EVENT:
                self.record_ruling(entry["payload"])
            elif entry["kind"] in ("rail_move", "water_move", "water_cargo"):
                payload = entry["payload"]
                if "capacity_networks" in payload:
                    self.book(payload)
                elif entry["kind"] == "rail_move" and to_fraction(payload["capacity_sp"]):
                    self.legacy.add((payload["window"][0], payload["side"]))

    def limit(self, turn, network):
        if network in CHART_NETWORKS:
            return self.limits.get((turn, network), Fraction(CHART_NETWORKS[network][3]))
        return self.limits.get((turn, network))

    def spent(self, turn, network):
        key = turn, network
        return self.used.get(key, 0) + self.carry_in.get(key, 0)

    def record_ruling(self, row):
        turn = row["window"][0]
        network = row["network"]
        key = turn, network
        identity = (row["gauge"], row["side"])
        if network not in CHART_NETWORKS:
            if self.identity.setdefault(network, identity) != identity:
                raise ValueError("Use a distinct network name for a different gauge or controlling side.")
        if row.get("limit") is not None:
            self.limits[key] = to_fraction(row["limit"])
        if row.get("carry_in") is not None:
            self.carry_in[key] = to_fraction(row["carry_in"])
        limit = self.limit(turn, network)
        if limit is None or self.spent(turn, network) > limit:
            raise ValueError(f"{network_label(network)} needs a reviewed capacity covering all SP already spent this Game Turn.")
        if nation := row.get("access"):
            self.access.add((turn, network, row["side"], nation))
        for site in row["sites"]:
            self.assignments[(tuple(site), row["gauge"])] = network, row["side"]

    def reason(self, turn, side, network, spend):
        limit = self.limit(turn, network)
        if limit is None:
            return f"{network_label(network)} needs a capacity ruling for this Game Turn."
        if spend and (turn, side) in self.legacy and (turn, network) not in self.carry_in:
            return f"{network_label(network)} needs a prior-spending ruling for earlier rail moves."
        left = limit - self.spent(turn, network)
        if spend > left:
            return f"{network_label(network)} has {left} SP left and needs {spend} SP for this move."
        return ""

    def permits(self, turn, side, network, nation):
        native = CHART_NETWORKS.get(network)
        return (native is not None and native[1] == nation) or (turn, network, side, nation) in self.access

    def book(self, row):
        turn, side = row["window"][0], row["side"]
        amount = to_fraction(row["capacity_sp"])
        if row.get("legacy_networks"):
            if amount and (turn, side) not in self.legacy:
                raise ValueError("The capacity reconciliation has no earlier rail move to cover.")
            for network in charged_networks(row["legacy_networks"]):
                if amount and self.carry_in.get((turn, network), 0) < amount:
                    raise ValueError(f"Include the earlier train's charge in {network_label(network)} prior spending.")
        for network in dict.fromkeys(row["capacity_networks"]):
            if network not in CHART_NETWORKS and self.identity.get(network) != (row["gauge"], side):
                raise ValueError("The reviewed rail network does not match the journey's gauge or side.")
            if not self.permits(turn, side, network, row["capacity_nation"]):
                raise ValueError(f"{network_label(network)} requires a network access ruling for this nation.")
            spend = amount if network in row["capacity_charges"] else Fraction(0)
            if reason := self.reason(turn, side, network, spend):
                raise ValueError(reason)
        for network in row["capacity_charges"]:
            self.used[(turn, network)] += amount
