"""Rail work and travel, R16a 7.F.2, 7.F.5, 14.B.6 and C16 p9."""

from dataclasses import dataclass
from fractions import Fraction
from heapq import heappop, heappush
from math import ceil

from rules.foundations import to_fraction
from rules.rail_capacity import CAPACITY_EVENT


RAIL_TYPES = {
    "High Capacity Railway": (0, "standard"), "Low Capacity Railway": (1, "standard"),
    "Broad Gauge High Cap RR": (0, "broad"), "Broad Gauge Low Cap RR": (1, "broad"),
}
GAUGES = ("standard", "broad", "narrow", "meter", "cape")
RAIL_EVENTS = ("rail_work", "rail_move", CAPACITY_EVENT)
BRIDGE_RULINGS = {
    "intact": "Roadbed and rail crossing confirmed operational",
    "partial": "Major bridge partly damaged (rail movement uses low-capacity cost)",
    "destroyed": "Destroyed bridge. Continental rail LOC still allowed under 7.F.5.f",
    "soviet_major": "Destroyed Soviet major-river bridge. Rail movement and LOC blocked",
    "special": "Engineer-assisted or exceptional crossing requires a separate ruling",
}
RAIL_POINTS = (400, 200, 133, 100, 80, 67, 57, 50, 44, 40, 36, 33, 31, 29, 27, 25, 24, 22, 21, 20)
NATIONAL_GAUGES = dict.fromkeys(("germany", "german", "romania", "rumania", "hungary", "bulgaria", "slovakia"), "standard")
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


def rail_paths(origin, edges, budget):
    """Cheapest rail-point path per hex on a single gauge."""
    queue = [(0, origin)]
    costs = {origin: 0}
    previous = {}
    while queue:
        cost, vertex = heappop(queue)
        if cost != costs[vertex]:
            continue
        for neighbor, kind, points in edges(vertex):
            total = cost + points
            if total <= budget and (neighbor not in costs or total < costs[neighbor]):
                costs[neighbor] = total
                previous[neighbor] = vertex, kind, points
                heappush(queue, (total, neighbor))
    results = {}
    for destination in previous:
        path, links, points = [destination], [], []
        while path[-1] != origin:
            start, kind, price = previous[path[-1]]
            path.append(start)
            links.append(kind)
            points.append(price)
        results[destination] = (tuple(reversed(path)), tuple(reversed(links)), tuple(reversed(points)))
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
        for entry in entries:
            kind, payload = entry["kind"], entry.get("payload", {})
            if kind == "turn_advance":
                self.note_turn(payload["after_turn"])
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

    def hex_break(self, key):
        row = self.breaks.get(key)
        if not row:
            return ""
        if row["operation"] == "break":
            return "Rail break in this hex."
        if not self.ready(row):
            return "Rail repair unavailable until the next owning Player Turn."
        return ""

    def use(self, a, b, kind, *, crossing):
        stage, gauge = RAIL_TYPES[kind]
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
        bridge = self.bridges.get(key, {}).get("bridge")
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
