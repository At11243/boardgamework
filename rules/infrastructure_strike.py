"""Operational bombing of ports and rail, R16a 8.G.1 and 8.G.2.a–c."""
from fractions import Fraction
from math import floor

from rules.foundations import to_fraction
from rules.engineering import ENGINEERING_EVENT
from rules.naval_gunfire import recorded_bombardments

INFRASTRUCTURE_TARGETS = {"port": 4, "rail": 10, "yard": 4, "bridge": 4, "river_craft": 12, "coastal_battery": 8,
                          "naval_facility": 4}
RIVER_BOMBING_WATERS = {"Inland river": 4, "Coastal sea zone": 1, "Full Lake": 1}
PORT_CARGO_CAPACITY = {"Great Port": 300, "Large Port": 100, "General Port": 50, "Small Port": 25}
INFRASTRUCTURE_PHASES = {"port": ("movement_ground_and_air", "movement_naval_segments", "pursuit_movement"),
                         "rail": ("movement_ground_and_air",), "yard": ("movement_ground_and_air",),
                         "bridge": ("movement_ground_and_air",),
                         "river_craft": ("movement_ground_and_air",),
                         "coastal_battery": ("movement_ground_and_air",),
                         "naval_facility": ("movement_ground_and_air", "movement_naval_segments", "pursuit_movement"),
                         "bai": ("movement_ground_and_air",),
                         "sea_bai": ("movement_naval_segments", "pursuit_movement")}


def is_yard_strike(entry):
    return entry["kind"] == "infrastructure_strike" and entry["payload"]["target_kind"] == "yard"


def infrastructure_hits(kind, factors, percentile=None):
    ratio = to_fraction(factors) / INFRASTRUCTURE_TARGETS[kind]
    if ratio <= 0 or ratio >= 1:
        if percentile is not None:
            raise ValueError("Roll only for positive bombing below one hit.")
        return floor(ratio)
    if type(percentile) is not int or not 1 <= percentile <= 100:
        raise ValueError("Sub-threshold bombing needs a percentile roll.")
    return int(percentile <= 100 * ratio)


def port_hit_total(capacity, previous, hits):
    return min(floor(Fraction(3, 2) * capacity), previous + hits)


def port_repair_rate(engineer, size, weather):
    """Whole-MP cost per hit under R16a 14.B.1, 14.B.3.f.ii and 14.B.5."""
    base = {"Construction Engineer": 8, "Combat Engineer": 8, "Port Engineer": 4}.get(engineer)
    scale = {"II": 2, "III": 1, "X": Fraction(1, 2)}.get(size)
    if base is None or scale is None:
        raise ValueError("Select a verified battalion, regiment or brigade of construction or port engineers.")
    if weather not in ("G", "P", "S"):
        raise ValueError("Review the port's weather before charging repair MPs.")
    return int(base * scale) * (2 if weather == "S" else 1)


class PortDamage:
    """Completed repairs mature in the following Game Turn."""

    def __init__(self):
        self.damage = {}
        self.scheduled = {}
        self.work = {}
        self.demolition = {}
        self.demolition_repairs = {}
        self.ordinary = {}
        self.ordinary_repairs = {}
        self.destroyed = set()
        self.destruction = {}
        self.destruction_repairs = {}

    def hits(self, site, game_turn):
        return self.damage.get(site, 0) - sum(
            count for turn, count in self.scheduled.get(site, {}).items() if turn <= game_turn
        )

    def strike(self, site, game_turn, hits):
        pending = self.scheduled.get(site, {})
        self.scheduled[site] = {turn: count for turn, count in pending.items() if turn > game_turn}
        self.damage[site] = hits

    def repair_quote(self, site, window):
        outstanding = self.damage.get(site, 0) - sum(self.scheduled.get(site, {}).values())
        outstanding += self.demolition.get(site, 0) - sum(self.demolition_repairs.get(site, {}).values())
        outstanding += self.ordinary.get(site, 0) - sum(self.ordinary_repairs.get(site, {}).values())
        outstanding += self.destruction.get(site, 0) - sum(self.destruction_repairs.get(site, {}).values())
        return outstanding, self.work.get((site, *window), Fraction())

    def demolished_hits(self, site, game_turn):
        return self.demolition.get(site, 0) - sum(
            count for turn, count in self.demolition_repairs.get(site, {}).items() if turn <= game_turn)

    def apply_demolition(self, site):
        self.demolition[site] = self.demolition.get(site, 0) + 1

    def apply_ordinary(self, site, hits):
        self.ordinary[site] = self.ordinary.get(site, 0) + hits

    def ordinary_hits(self, site, game_turn):
        return self.ordinary.get(site, 0) - sum(
            count for turn, count in self.ordinary_repairs.get(site, {}).items() if turn <= game_turn)

    def record_destruction(self, site, hits):
        if hits is None:
            self.destroyed.add(site)
        else:
            self.destroyed.discard(site)
            self.destruction[site] = self.destruction.get(site, 0) + hits

    def below_reopening(self, site, game_turn):
        repaired = sum(count for turn, count in self.destruction_repairs.get(site, {}).items() if turn <= game_turn)
        return site in self.destroyed or self.destruction.get(site, 0) > repaired

    def military_capacity(self, site, game_turn, printed):
        demolition = self.demolished_hits(site, game_turn)
        residual = Fraction(printed, 10)
        if self.below_reopening(site, game_turn):
            return residual
        return max(residual, port_capacity(printed, self.hits(site, game_turn)) - demolition - self.ordinary_hits(site, game_turn))

    def demolition_cargo_loss(self, site, game_turn):
        return 4 * self.demolished_hits(site, game_turn)

    def cargo_capacity(self, site, game_turn, port_type):
        from rules.opening_setup import PORT_BASING_CAPACITY
        printed = PORT_CARGO_CAPACITY[port_type]
        if self.below_reopening(site, game_turn):
            return Fraction(printed, 10)
        military = PORT_BASING_CAPACITY[port_type]
        remaining = max(0, port_capacity(military, self.hits(site, game_turn)) - self.ordinary_hits(site, game_turn))
        return max(Fraction(printed, 10), Fraction(printed * remaining, military) - self.demolition_cargo_loss(site, game_turn))

    def repair(self, site, window, progress):
        outstanding, previous = self.repair_quote(site, window)
        total = previous + progress
        if not outstanding or not 0 < progress or total > 1:
            raise ValueError("Fund at most one unrepaired port hit at a time.")
        self.work[(site, *window)] = Fraction() if total == 1 else total
        if total == 1:
            bombing = self.damage.get(site, 0) > sum(self.scheduled.get(site, {}).values())
            ordinary = self.ordinary.get(site, 0) > sum(self.ordinary_repairs.get(site, {}).values())
            if self.destruction.get(site, 0) > sum(self.destruction_repairs.get(site, {}).values()):
                ledger = self.destruction_repairs
            else:
                ledger = self.scheduled if bombing else self.ordinary_repairs if ordinary else self.demolition_repairs
            scheduled = ledger.setdefault(site, {})
            turn = window[0] + 1
            scheduled[turn] = scheduled.get(turn, 0) + 1


def port_damage_history(entries):
    ledger = PortDamage()
    for entry in entries:
        row = entry.get("payload", {})
        if entry["kind"] == "port_repair":
            ledger.repair(tuple(row["site"]), row["window"], to_fraction(row["mp"]) / to_fraction(row["rate"]))
        elif entry["kind"] == ENGINEERING_EVENT and row["operation"] == "demolish_port":
            ledger.apply_demolition(tuple(row["site"]))
        elif entry["kind"] == ENGINEERING_EVENT and row["operation"] == "record_port_hits":
            ledger.apply_ordinary(tuple(row["site"]), row["port_hits"])
        elif entry["kind"] == "infrastructure_strike" and row["target_kind"] == "port":
            ledger.strike(tuple(row["site"]), row["window"][0], row["after_hits"])
        elif entry["kind"] == "naval_gunfire":
            for attack in recorded_bombardments(row):
                if attack["target"] == "port" and attack["hits"]:
                    ledger.apply_ordinary(tuple(attack["site"]), attack["hits"])
        elif entry["kind"] == "port_restoration":
            site = tuple(row["site"])
            if row["operation"] == "demolition" and row["outcome"] == "destroyed":
                ledger.record_destruction(site, row.get("hits"))
            elif row["operation"] == "allocate_demolition":
                if row.get("reviewed_destroyed"):
                    ledger.destroyed.discard(site)
                ledger.apply_ordinary(site, row["allocations"].get("Port", 0))
    return ledger


def port_hits(entries, site, game_turn=None):
    if game_turn is None:
        game_turn = max((entry["payload"]["window"][0] for entry in entries
                         if entry["kind"] in ("port_repair", "infrastructure_strike")), default=0)
    return port_damage_history(entries).hits(site, game_turn)


def port_capacity(capacity, hits):
    return max(0, capacity - 2 * hits)
