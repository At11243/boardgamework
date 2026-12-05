"""Rail work and travel, R16a 7.F.2, 7.F.5, 14.B.6 and C16 p9."""

from dataclasses import dataclass
from fractions import Fraction
from rules.partisans import PARTISAN_ACTION
from heapq import heappop, heappush
from math import ceil

from rules.foundations import to_fraction
from rules.engineering import (BRIDGE_OPERATIONS, BRIDGE_SABOTAGE, ENGINEERING_EVENT, IMMEDIATE_BRIDGE_OPERATIONS,
                               bridge_bombing_record)
from rules.infrastructure_strike import is_yard_strike
from rules.naval_gunfire import recorded_bombardments
from rules.rail_capacity import CAPACITY_EVENT, INVADED_RAIL_NETWORK, INVADED_RAIL_YARD, SOVIET_FACTORY_EVACUATION, SOVIET_RAIL_CAPTURE, SOVIET_RAIL_TRANSFER


RAIL_TYPES = {
    "High Capacity Railway": (0, "standard"), "Low Capacity Railway": (1, "standard"),
    "Broad Gauge High Cap RR": (0, "broad"), "Broad Gauge Low Cap RR": (1, "broad"),
}
GAUGES = ("standard", "broad", "narrow", "meter", "cape")
RAIL_EVENTS = ("rail_work", "rail_move", CAPACITY_EVENT, INVADED_RAIL_NETWORK, INVADED_RAIL_YARD, SOVIET_RAIL_CAPTURE, SOVIET_RAIL_TRANSFER, SOVIET_FACTORY_EVACUATION)
BRIDGE_RULINGS = {
    "intact": "Roadbed and rail crossing confirmed operational",
    "partial": "Major bridge partly damaged (rail movement uses low-capacity cost)",
    "destroyed": "Destroyed bridge. Continental rail LOC still allowed under 7.F.5.f",
    "soviet_major": "Destroyed Soviet major-river bridge. Rail movement and LOC blocked",
    "special": "Engineer-assisted or exceptional crossing requires a separate ruling",
}
RAIL_POINTS = (400, 200, 133, 100, 80, 67, 57, 50, 44, 40, 36, 33, 31, 29, 27, 25, 24, 22, 21, 20)
NATIONAL_GAUGES = dict.fromkeys(
    ("germany", "german", "romania", "rumania", "hungary", "bulgaria", "slovakia", "sweden", "swedish"), "standard")
NATIONAL_GAUGES.update(dict.fromkeys(("soviet union", "soviet", "ussr", "the soviet union", "finland", "finnish"), "broad"))


def rail_segment(a, b, kind):
    return (*sorted((a, b)), kind)


def rail_points_per_mp(rating, rail_only=False):
    if rail_only:
        return RAIL_POINTS[0]
    rating = to_fraction(rating)
    if rating.denominator != 1 or not 1 <= rating <= len(RAIL_POINTS):
        raise ValueError("The printed movement rating needs an applicable C16 Rail & River Movement Chart row.")
    return RAIL_POINTS[int(rating) - 1]


def rail_trip_cost(points, rate, bank, rail_only):
    if rail_only:
        return Fraction(points * 6, rate), 0
    purchased = max(0, ceil(Fraction(points - bank, rate)))
    return Fraction(purchased), bank + purchased * rate - points


def rail_paths(origin, edges, budget, *, destination=None):
    """Cheapest rail-point path per hex on a single gauge."""
    queue = [(0, origin)]
    costs = {origin: 0}
    previous = {}
    while queue:
        cost, vertex = heappop(queue)
        if cost != costs[vertex]:
            continue
        if vertex == destination:
            break
        for neighbor, kind, points in edges(vertex):
            total = cost + points
            if total <= budget and (neighbor not in costs or total < costs[neighbor]):
                costs[neighbor] = total
                previous[neighbor] = vertex, kind, points
                heappush(queue, (total, neighbor))
    results = {}
    destinations = previous if destination is None else (destination,) if destination in previous else ()
    for target in destinations:
        path, links, points = [target], [], []
        while path[-1] != origin:
            start, kind, price = previous[path[-1]]
            path.append(start)
            links.append(kind)
            points.append(price)
        results[target] = (tuple(reversed(path)), tuple(reversed(links)), tuple(reversed(points)))
    return results


def player_window(turn):
    return turn["game_turn"], turn["player_turn_index"]


@dataclass(frozen=True)
class RailUse:
    stage: int
    gauge: str
    movement: str = ""
    supply: str = ""
    pending: bool = False
    movement_cost: int = 1


class RailState:
    """Derive the rail overlay from applied history, including deferred availability."""

    def __init__(self, entries, turn):
        self.breaks, self.gauges, self.bridges, self.turn_starts = {}, {}, {}, {}
        self.bridge_works = {}
        self.yard_breaks = set()
        for entry in entries:
            kind, payload = entry["kind"], entry.get("payload", {})
            if kind == "turn_advance":
                self.note_turn(payload["after_turn"])
            if kind == "infrastructure_strike" and payload["target_kind"] == "rail" and payload["hits"]:
                self.breaks[tuple(payload["site"])] = {"operation": "break"}
            if kind == "naval_gunfire":
                for attack in recorded_bombardments(payload):
                    if attack["target"] == "rail" and attack["hits"]:
                        self.breaks[tuple(attack["site"])] = {"operation": "break"}
            if kind == PARTISAN_ACTION and payload.get("outcome") == "rail_hit":
                self.breaks[tuple(payload["site"])] = {"operation": "break"}
            if is_yard_strike(entry) and payload["yard_break"] and tuple(payload["window"][:2]) == player_window(turn):
                self.yard_breaks.add(tuple(payload["site"]))
            if kind == "yard_repair" and tuple(payload["window"][:2]) == player_window(turn):
                self.yard_breaks.discard(tuple(payload["site"]))
            bridge = bridge_bombing_record(kind, payload)
            if (kind == ENGINEERING_EVENT and payload["operation"] in BRIDGE_OPERATIONS
                    and (payload["operation"] != BRIDGE_SABOTAGE or payload["success"])):
                bridge = payload
            if bridge:
                site, end = tuple(bridge["site"]), tuple(bridge["end"])
                self.bridge_works[frozenset((site, end))] = bridge
                for line in bridge["rail_lines"]:
                    self.bridges[rail_segment(site, end, line)] = bridge
            if kind != "rail_work":
                continue
            operation = payload["operation"]
            if operation in ("break", "repair"):
                self.breaks[tuple(payload["hex"])] = payload
            else:
                key = rail_segment(*(tuple(part) for part in payload["segment"][:2]), payload["segment"][2])
                (self.gauges if operation == "regauge" else self.bridges)[key] = payload
        self.note_turn(turn)

    def note_turn(self, turn):
        if not turn.get("at_game_turn_start"):
            side = turn["side_order"][turn["player_turn_index"]]
            self.turn_starts[side] = player_window(turn)

    def ready(self, record):
        return self.turn_starts.get(record["side"], (0, 0)) > tuple(record["window"][:2])

    def bridge_condition(self, row, *, railway=False):
        if row is None:
            return None
        if "bridge_class" not in row:
            return row.get("bridge")
        pending = row["operation"] not in IMMEDIATE_BRIDGE_OPERATIONS and not self.ready(row)
        hits = row.get("available_hits", row["prior_hits"]) if pending else row["hits"]
        connected = row.get("available_connected", row["prior_connected"]) if pending else row["connected"]
        if row["bridge_class"] == "minor" and hits or hits == 3:
            return "soviet_major" if row["bridge_class"] == "soviet_major" else "destroyed"
        if railway and not connected:
            return "disconnected"
        return "partial" if hits else "intact"

    def hex_break(self, key):
        if key in self.yard_breaks:
            return "Rail break from this Player Turn's marshalling-yard strike."
        row = self.breaks.get(key)
        if not row:
            return ""
        if row["operation"] == "break":
            return "Rail break in this hex."
        if not self.ready(row):
            return "Rail repair unavailable until the next owning Player Turn."
        return ""

    def use(self, a, b, kind, *, crossing, printed_bridge=None, printed_gauge=None):
        stage, gauge = RAIL_TYPES[kind]
        gauge = printed_gauge or gauge
        key = rail_segment(a, b, kind)
        price = 4 if stage else 1
        regauge = self.gauges.get(key)
        if regauge and not self.ready(regauge):
            reason = f"Regauging to {regauge['gauge']} unavailable until the next owning Player Turn."
            return RailUse(stage, gauge, reason, reason, movement_cost=price)
        if regauge:
            gauge = regauge["gauge"]
        reason = self.hex_break(a) or self.hex_break(b)
        if reason:
            return RailUse(stage, gauge, reason, reason, movement_cost=price)
        bridge = self.bridge_condition(self.bridges.get(key), railway=True) or printed_bridge
        if bridge == "disconnected":
            reason = "The railway has not been reconnected to the bridge."
            return RailUse(stage, gauge, reason, reason, movement_cost=price)
        if crossing == "prohibited":
            reason = "High Mountain hexside blocks the supported rail crossing."
            return RailUse(stage, gauge, reason, reason, movement_cost=price)
        if crossing != "clear":
            if bridge == "partial":
                return RailUse(stage, gauge, movement_cost=4)
            if bridge in ("destroyed", "soviet_major"):
                reason = "Bridge destroyed. Rail movement is blocked."
                return RailUse(stage, gauge, reason, "Destroyed Soviet major bridge blocks the rail LOC."
                               if bridge == "soviet_major" else "", movement_cost=price)
            if crossing != "river" or bridge != "intact":
                reason = "Rail crossing, bridge condition or special engineer support requires a ruling."
                return RailUse(stage, gauge, reason, reason, True, price)
        return RailUse(stage, gauge, movement_cost=price)
