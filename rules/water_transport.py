"""Ferry shipping and route damage under R16a 7.F.6 and 9.J."""

from collections import defaultdict
from fractions import Fraction
from math import ceil

from rules.foundations import to_fraction
from rules.interdiction import BAI_KINDS, ferry_interdiction_cost


WATER_SERVICE = "water_service"
WATER_DAMAGE = "water_damage"
WATER_MOVE = "water_move"
WATER_CARGO = "water_cargo"
WATER_EVENTS = (WATER_SERVICE, WATER_DAMAGE, WATER_MOVE, WATER_CARGO)
WATER_KINDS = {
    "open_general": "Open-water general ferry",
    "open_rail": "Open-water rail ferry",
    "river_general": "River general ferry",
    "river_rail": "River rail ferry",
}
OPEN_WATER = ("open_general", "open_rail")
RAIL_FERRIES = ("open_rail", "river_rail")
WATERWAYS = ("Minor River", "Major River", "Canal")
PORTS = ("Small Port", "General Port", "Large Port", "Great Port")
RIVER_POINTS = (120, 60, 40, 30, 24, 20, 17, 15, 13, 12, 11, 10, 9, 9, 8, 7, 7, 7, 6, 6)


def river_mp(sides, rating):
    rating = to_fraction(rating)
    if rating.denominator != 1 or not 1 <= rating <= len(RIVER_POINTS):
        raise ValueError("Review the unit's printed MA against the C16 River Movement Chart.")
    return Fraction(ceil(Fraction(sides, RIVER_POINTS[int(rating) - 1])))


def ferry_load(stock):
    """C16 p13. Each whole LP is 5 SP, each remaining third is 2 SP."""
    thirds, gsp = stock.get("lp_thirds"), to_fraction(stock.get("gsp"))
    if type(thirds) is not int or thirds < 0 or gsp < 0 or not (thirds or gsp):
        raise ValueError("Enter a positive amount of LP or GSP to carry.")
    full, remaining = divmod(thirds, 3)
    return full * 5 + remaining * 2 + gsp / 4


def trip_steps(service):
    path = service["path"]
    if service["kind"] == "river_general":
        return {frozenset(tuple(key) for key in pair) for pair in path}
    return {frozenset((tuple(a), tuple(b))) for a, b in zip(path, path[1:])}


def ferry_hex_path(service, origin):
    path = tuple(map(tuple, service["path"]))
    return path if path[0] == origin else path[::-1]


class WaterLedger:
    def __init__(self, entries=()):
        self.services, self.damage, self.hits_used = {}, {}, set()
        self.repairs = {}
        self.used = defaultdict(Fraction)
        self.starts = {}
        self.interdiction = defaultdict(list)
        for entry in entries:
            kind, row = entry["kind"], entry.get("payload", {})
            if kind == "turn_advance":
                turn = row["after_turn"]
                if not turn["at_game_turn_start"]:
                    self.starts[turn["side_order"][turn["player_turn_index"]]] = turn["game_turn"]
            elif kind == WATER_SERVICE:
                self.register(row)
            elif kind == WATER_DAMAGE:
                self.record_damage(row)
            elif kind == "infrastructure_strike" and row.get("target_kind") in BAI_KINDS and row["bai_level"]:
                self.interdiction[tuple(row["window"][:2])].append(row)
            elif kind in (WATER_MOVE, WATER_CARGO):
                self.book(row)

    def register(self, row):
        previous = self.services.get(row["service"])
        identity = ("kind", "theatre", "group", "ends", "gauge")
        if previous and any(previous.get(field) != row.get(field) for field in identity):
            raise ValueError("Keep the registered route, gauge, capacity group and theatre when reviewing a service again.")
        route = trip_steps(row)
        for old in self.services.values():
            if old["service"] == row["service"] or not route.intersection(trip_steps(old)):
                continue
            if row["kind"] in OPEN_WATER and old["kind"] in OPEN_WATER and row["theatre"] != old["theatre"]:
                raise ValueError("Overlapping open-water ferry routes need the same theatre.")
            if row["kind"] in OPEN_WATER and old["kind"] in OPEN_WATER and old["ends"] == row["ends"]:
                raise ValueError("These ports already have a reviewed ferry of another type.")
            if (old["kind"] == row["kind"] and row["kind"] != "river_rail" and old["group"] != row["group"]):
                raise ValueError("Overlapping ferry routes need the same route or navigable-stretch group.")
            if (old["kind"] == row["kind"] == "river_rail" and old["service"] != row["service"]):
                raise ValueError("The river rail crossing already has a service record.")
        self.services[row["service"]] = row

    def damage_key(self, service):
        return service["kind"], service["group"]

    def hits(self, service):
        record = self.damage.get(self.damage_key(service))
        if not record or not record["hits"]:
            return 0
        if service["kind"] in RAIL_FERRIES:
            return record["hits"]
        elapsed = max(0, self.starts.get(service["side"], record["window"][0]) - record["window"][0])
        return max(1, record["hits"] - elapsed)

    def record_damage(self, row):
        service = self.services.get(row["service"])
        if service is None:
            raise ValueError("Review the ferry service before recording damage.")
        key = self.damage_key(service)
        current = self.hits(service)
        action = row["action"]
        if action == "hit":
            slot = key, tuple(row["window"][:2]), row["nms"]
            if service["kind"] not in RAIL_FERRIES:
                if slot in self.hits_used or row["hits"] != 1:
                    raise ValueError("A general ferry group can receive one hit per naval movement segment.")
                self.hits_used.add(slot)
            self.damage[key] = {**row, "hits": min(3, current + row["hits"])}
        elif action == "repair_last":
            if service["kind"] in RAIL_FERRIES or current != 1 or row["side"] != service["side"]:
                raise ValueError("A one-NRP repair removes the last hit on a friendly general ferry.")
            self.damage[key] = {**row, "hits": 0}
        elif action == "order_replacement":
            if service["kind"] != "open_rail" or current < 3 or row["side"] != service["side"]:
                raise ValueError("A two-NRP replacement order requires a sunk friendly open-water rail ferry.")
            self.repairs[key] = row
        elif action == "restore_service":
            if service["kind"] not in RAIL_FERRIES or not current or row["side"] != service["side"]:
                raise ValueError("Select a damaged friendly rail ferry and confirm its recovery.")
            if current == 3:
                ordered = self.repairs.get(key)
                if service["kind"] == "open_rail":
                    if not ordered or row["window"][0] < ordered["window"][0] + 12:
                        raise ValueError("An open-water rail ferry needs a paid replacement order and twelve Game Turns.")
                elif row["window"][0] < self.damage[key]["window"][0] + 6:
                    raise ValueError("A sunk river rail ferry needs six Game Turns with an end kept in General Supply.")
            self.repairs.pop(key, None)
            self.damage[key] = {**row, "hits": 0}

    def allowance(self, service, row):
        if service["kind"] in OPEN_WATER:
            key = row["window"][0], row["side"], "theatre", service["theatre"]
            return key, Fraction(5)
        if service["kind"] == "river_general":
            key = row["window"][0], row["side"], "stretch", service["group"]
            return key, Fraction(4 - self.hits(service))
        return None, None

    def transport_block(self, service):
        hit = self.hits(service)
        if service["kind"] == "open_general" and hit:
            return "A hit prevents transport on this general ferry."
        if service["kind"] in RAIL_FERRIES and hit == 3:
            return "The rail ferry is sunk."
        return ""

    def book(self, row):
        service = self.services.get(row["service"])
        if service is None or service["side"] != row["side"] or service["kind"] != row["kind"]:
            raise ValueError("The transport needs a reviewed ferry service of the phasing side.")
        if {tuple(row["origin"]), tuple(row["destination"])} != {tuple(end) for end in service["ends"]}:
            raise ValueError("The transport ports do not match the reviewed service.")
        if service["kind"] in OPEN_WATER and row.get("counter_change"):
            path = ferry_hex_path(service, tuple(row["origin"]))
            extra = ferry_interdiction_cost(self.interdiction[tuple(row["window"][:2])], path)
            recorded = row.get("bai_ferry_path")
            if (extra != to_fraction(row.get("bai_mp", 0))
                    or recorded is not None and tuple(map(tuple, recorded)) != path
                    or extra and recorded is None):
                raise ValueError("Open-water passenger costs must match the reviewed route and active sea interdiction.")
        if service["kind"] in RAIL_FERRIES and row.get("gauge") != service["gauge"]:
            raise ValueError("The freight or passenger train needs the service gauge.")
        if (service["kind"] == "river_general" and row.get("counter_change")
                and row.get("river_sides") != len(service["path"])):
            raise ValueError("Charge the number of hexsides on the reviewed river route.")
        if reason := self.transport_block(service):
            raise ValueError(reason)
        key, capacity = self.allowance(service, row)
        if key:
            load = to_fraction(row["ferry_sp"])
            if self.used[key] + load > capacity:
                raise ValueError(f"The ferry pool has {max(0, capacity - self.used[key])} SP left and needs {load} SP.")
            self.used[key] += load
