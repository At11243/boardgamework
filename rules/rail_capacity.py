"""Military rail network capacities (R16a 7.F.2.d–f, C16 p9)."""

from collections import defaultdict
from fractions import Fraction

from rules.foundations import to_fraction
from rules.rail_marshalling import is_yard_work, yard_capacity_loss
from rules.resources import RESOURCE_EVENT
from rules.supply_profiles import SUPPLY_RAIL


CAPACITY_EVENT = "rail_capacity_ruling"
TERMINAL_TRANSIT = "terminal_relocation"
SOVIET_RAIL_CAPTURE = "soviet_rail_capture"
SOVIET_RAIL_TRANSFER = "soviet_rail_transfer"
STRATEGIC_RAIL_MOVE = "strategic_rail_move"
SOVIET_FACTORY_EVACUATION = "soviet_factory_evacuation"
SOVIET_FACTORY_CAPTURE = "soviet_factory_capture"
SOVIET_FACTORY_CAPACITY = 20
CAPTURED_SOVIET_RAIL = "germany_ussr_broad"
CAPTURED_YARD_SP = Fraction(3, 2)  # R16a 7.F.2.f.iv.3.a, printed p41 / PDF p43.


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
    CAPTURED_SOVIET_RAIL: ("German broad gauge in the USSR", "germany", "broad", 0),
}


def half_month_index(year, month, half):
    return (year * 12 + month - 1) * 2 + (half == "II")


def soviet_rail_recovery_through(calendar_turn):
    """Count scheduled Soviet recovery through this half-month, inclusive."""
    monthly = half_month_index(1941, 9, "I")
    every_turn = half_month_index(1942, 11, "I")
    monthly_credits = max(0, (min(calendar_turn, every_turn - 1) - monthly) // 2 + 1)
    return monthly_credits + max(0, calendar_turn - every_turn + 1)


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
        self.yard_strikes = []
        self.soviet_captures = {}
        self.soviet_capture_calendar = None
        self.factory_reservations = {}
        self.soviet_handoffs = set()
        self.supply_reservations = set()
        for entry in entries:
            if entry["kind"] == SUPPLY_RAIL:
                row = entry["payload"]
                turn, network = row["window"][0], row["network"]
                stamp = turn, network
                if (stamp in self.supply_reservations or self.spent(turn, network) or not self.limit(turn, network, window=row["window"])
                        or (turn, row["side"]) in self.legacy and stamp not in self.carry_in):
                    raise ValueError("An RSR needs a reviewed rail network with capacity and no other use this Game Turn.")
                self.supply_reservations.add(stamp)
            elif entry["kind"] == CAPACITY_EVENT:
                self.record_ruling(entry["payload"])
            elif entry["kind"] == SOVIET_RAIL_CAPTURE:
                row = entry["payload"]
                site = tuple(row["site"])
                if site in self.soviet_captures:
                    raise ValueError("This Soviet yard has already transferred broad-gauge capacity.")
                calendar = half_month_index(*row["date"]) - row["window"][0]
                if self.soviet_capture_calendar is not None and self.soviet_capture_calendar != calendar:
                    raise ValueError("Soviet rail captures must use the same campaign calendar.")
                self.soviet_capture_calendar = calendar
                self.soviet_captures[site] = row
            elif is_yard_work(entry):
                self.yard_strikes.append(entry["payload"])
            elif entry["kind"] == SOVIET_FACTORY_EVACUATION:
                self.record_factory_work(entry["payload"])
            elif entry["kind"] == SOVIET_FACTORY_CAPTURE:
                row = entry["payload"]
                change = row["counter_changes"][0]
                if (change["before"].get("soviet_factory_evacuation") or {}).get("stage") == "in_transit":
                    self.record_factory_work({**row, "counter_change": change, "operation": "cancel"})
            elif entry["kind"] in ("rail_move", "water_move", "water_cargo", SOVIET_RAIL_TRANSFER, STRATEGIC_RAIL_MOVE) or (
                    entry["kind"] == RESOURCE_EVENT and entry["payload"]["operation"] == "rail") or (
                    entry["kind"] == TERMINAL_TRANSIT and entry["payload"]["operation"] != "lost"):
                payload = entry["payload"]
                if entry["kind"] == SOVIET_RAIL_TRANSFER:
                    stamp = tuple(payload["window"]), payload["counter_change"]["unit_id"]
                    if stamp in self.soviet_handoffs:
                        raise ValueError("A unit can make only one Soviet strategic rail handoff this Movement Phase.")
                    self.soviet_handoffs.add(stamp)
                if "capacity_networks" in payload:
                    self.book(payload)
                elif entry["kind"] == "rail_move" and to_fraction(payload["capacity_sp"]):
                    self.legacy.add((payload["window"][0], payload["side"]))

    def limit(self, turn, network, *, window=None):
        if network in CHART_NETWORKS:
            limit = Fraction(CHART_NETWORKS[network][3])
            if network in ("ussr_on_map", CAPTURED_SOVIET_RAIL):
                limit += self.capture_adjustment(turn, network)
            limit = self.limits.get((turn, network), limit)
        else:
            limit = self.limits.get((turn, network))
        if window is not None and limit is not None and self.yard_strikes:
            return max(0, limit - yard_capacity_loss(self.yard_strikes, network, window))
        return limit

    def supply_cev_factor(self, networks, window):
        """R16a 8.G.2.b.iv, printed p50. Half capacity itself is sufficient."""
        for network in networks:
            nominal = self.limit(window[0], network)
            effective = self.limit(window[0], network, window=window)
            if nominal and effective < nominal / 2:
                return Fraction(9, 10)
        return Fraction(1)

    def capture_adjustment(self, turn, network):
        captures = defaultdict(Fraction)
        for row in self.soviet_captures.values():
            booked = row["window"][0]
            if booked <= turn:
                captures[booked] += CAPTURED_YARD_SP
        if not captures:
            return Fraction()
        if network == CAPTURED_SOVIET_RAIL:
            return sum(captures.values(), Fraction())
        missing = Fraction()
        prior_credits = 0
        for game_turn in sorted(captures):
            credits = soviet_rail_recovery_through(self.soviet_capture_calendar + game_turn)
            missing = max(Fraction(), missing - (credits - prior_credits))
            missing += captures[game_turn]
            prior_credits = credits
        credits = soviet_rail_recovery_through(self.soviet_capture_calendar + turn)
        missing = max(Fraction(), missing - (credits - prior_credits))
        return -min(Fraction(CHART_NETWORKS["ussr_on_map"][3]), missing)

    def spent(self, turn, network):
        key = turn, network
        reserved = (sum(SOVIET_FACTORY_CAPACITY for periods in self.factory_reservations.values()
                        for start, end in periods if start <= turn and (end is None or turn <= end))
                    if network == "ussr_on_map" else 0)
        return self.used.get(key, 0) + self.carry_in.get(key, 0) + reserved

    def record_factory_work(self, row):
        turn = row["window"][0]
        uid = row["counter_change"]["unit_id"]
        operation = row["operation"]
        periods = self.factory_reservations.setdefault(uid, [])
        active = bool(periods and periods[-1][1] is None)
        if operation == "entrain":
            if active or periods and periods[-1][1] >= turn:
                raise ValueError("This factory already used Soviet rail capacity this Game Turn.")
            if reason := self.reason(turn, "allied", "ussr_on_map", SOVIET_FACTORY_CAPACITY, window=row["window"]):
                raise ValueError(reason)
            periods.append([turn, None])
        else:
            if not active or turn < periods[-1][0]:
                raise ValueError("Factory rail work must follow a recorded entrainment.")
            if operation in ("arrive", "cancel"):
                periods[-1][1] = turn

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

    def reason(self, turn, side, network, spend, *, window=None):
        if (turn, network) in self.supply_reservations:
            return f"{network_label(network)} is committed exclusively to supply this Game Turn."
        limit = self.limit(turn, network, window=window)
        if limit is None:
            return f"{network_label(network)} needs a capacity ruling for this Game Turn."
        if spend and (turn, side) in self.legacy and (turn, network) not in self.carry_in:
            return f"{network_label(network)} needs a prior-spending ruling for earlier rail moves."
        left = limit - self.spent(turn, network)
        if spend and spend > left:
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
            if reason := self.reason(turn, side, network, spend, window=row["window"]):
                raise ValueError(reason)
        for network in row["capacity_charges"]:
            self.used[(turn, network)] += amount
