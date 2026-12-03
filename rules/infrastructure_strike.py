"""Operational bombing of ports and rail, R16a 8.G.1 and 8.G.2.a–c."""
from fractions import Fraction
from math import floor

from rules.foundations import to_fraction

INFRASTRUCTURE_TARGETS = {"port": 4, "rail": 10, "yard": 4}
INFRASTRUCTURE_PHASES = {"port": ("movement_ground_and_air", "movement_naval_segments"),
                         "rail": ("movement_ground_and_air",), "yard": ("movement_ground_and_air",)}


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
    base = {"Construction Engineer": 8, "Port Engineer": 4}.get(engineer)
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
        return outstanding, self.work.get((site, *window), Fraction())

    def repair(self, site, window, progress):
        outstanding, previous = self.repair_quote(site, window)
        total = previous + progress
        if not outstanding or not 0 < progress or total > 1:
            raise ValueError("Fund at most one unrepaired port hit at a time.")
        self.work[(site, *window)] = Fraction() if total == 1 else total
        if total == 1:
            scheduled = self.scheduled.setdefault(site, {})
            turn = window[0] + 1
            scheduled[turn] = scheduled.get(turn, 0) + 1


def port_damage_history(entries):
    ledger = PortDamage()
    for entry in entries:
        row = entry.get("payload", {})
        if entry["kind"] == "port_repair":
            ledger.repair(tuple(row["site"]), row["window"], Fraction(row["mp"]) / row["rate"])
        elif entry["kind"] == "infrastructure_strike" and row["target_kind"] == "port":
            ledger.strike(tuple(row["site"]), row["window"][0], row["after_hits"])
    return ledger


def port_hits(entries, site, game_turn=None):
    if game_turn is None:
        game_turn = max((entry["payload"]["window"][0] for entry in entries
                         if entry["kind"] in ("port_repair", "infrastructure_strike")), default=0)
    return port_damage_history(entries).hits(site, game_turn)


def port_capacity(capacity, hits):
    return max(0, capacity - 2 * hits)
