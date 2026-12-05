"""Recorded coastal and port fort state under R16a 4.A.3–4."""

from collections import defaultdict

from rules.foundations import floor_whole, to_fraction
from rules.naval_gunfire import recorded_bombardments


FORT_STATUS = "fortification_status"
CD_BOMBING = {
    "operational": (8, "R16a 8.G.2.m · printed p52 / PDF p54"),
    "strategic": (16, "R16a 8.H.6.g · printed p54 / PDF p56"),
}


def player_turn_number(window):
    return 2 * (window[0] - 1) + window[1]


def bombing_hits(mission, delivered):
    delivered = to_fraction(delivered)
    if not isinstance(mission, str) or mission not in CD_BOMBING or delivered < 0:
        raise ValueError("Choose an operational or strategic mission and enter nonnegative delivered bombing points.")
    return floor_whole(delivered / CD_BOMBING[mission][0])


def legacy_bombing_suppression(mission, delivered, basis):
    """Preserve the outcome of each sortie recorded before the mission ruling."""
    hits = bombing_hits(mission, delivered)
    if basis == "missions":
        return hits // 2, 0
    if basis == "fortifications":
        return hits, 1
    raise ValueError("Unknown saved coastal-defense suppression basis.")


class FortificationLedger:
    def __init__(self, entries, *, simultaneous_mission=None):
        self.hits = defaultdict(int)
        self.repairs = defaultdict(list)
        self.suppression = defaultdict(list)
        self.bombing_hits = defaultdict(int)
        self.ports = {}
        self.destroyed = set()
        for entry in entries:
            if entry["kind"] == "infrastructure_strike" and (strike := entry["payload"].get("battery_strike")):
                row = entry["payload"]
                uid = strike["unit_id"]
                if uid in self.destroyed:
                    raise ValueError("A destroyed fortification cannot be bombed again.")
                self.bombing_hits[uid, player_turn_number(row["window"])] += row["hits"]
            if entry["kind"] == "naval_gunfire":
                if simultaneous_mission is None or entry["action_id"] != simultaneous_mission:
                    for attack in recorded_bombardments(entry["payload"]):
                        if attack["target"] == "coastal_battery":
                            if attack["battery_id"] in self.destroyed:
                                raise ValueError("A destroyed fortification cannot be bombarded again.")
                            self.hits[attack["battery_id"]] += attack["hits"]
            if entry["kind"] != FORT_STATUS:
                continue
            row = entry["payload"]
            uid, operation = row["battery_id"], row["operation"]
            window = tuple(row["window"][:2])
            if uid in self.destroyed:
                raise ValueError("A destroyed fortification cannot receive further condition changes.")
            if operation == "naval_hits":
                self.hits[uid] += row["hits"]
            elif operation == "bombing":
                turn = player_turn_number(window)
                if "bombing_hits" in row:
                    self.bombing_hits[uid, turn] += row["bombing_hits"]
                else:
                    self.suppression[uid].append((turn, row["duration"], row["levels"]))
            elif operation == "repair":
                if any(start == window for start, _ in self.repairs[uid]) or self.damage(uid, window) < 1:
                    raise ValueError("Repair at most one existing battery hit per owning Player Turn.")
                self.repairs[uid].append((window, row["side"]))
            elif operation == "port_supply":
                previous = self.ports.get(uid)
                if previous and previous["window"][0] >= window[0]:
                    raise ValueError("Review the port fort once per Game Turn.")
                prior_start = previous.get("isolated_since") if previous else None
                start = prior_start or window[0] if row["isolated"] else None
                if row.get("isolated_since") != start:
                    raise ValueError("Port fort isolation must retain its recorded start until relief.")
                self.ports[uid] = row
                if row.get("surrender"):
                    self.destroyed.add(uid)
            elif operation == "capture":
                self.destroyed.add(uid)

    def damage(self, uid, window, *, owner=None, active_starts=None):
        if active_starts is None:
            ready = sum(start < tuple(window[:2]) for start, side in self.repairs[uid] if owner in (None, side))
        else:
            ready = sum(active_starts.get(side, (0, 0)) > start for start, side in self.repairs[uid])
        return self.hits[uid] - ready

    def naval_profile(self, uid, window, level, long, *, active_starts):
        step = player_turn_number(window)
        suppressed = self.bombing_hits[uid, step] // 2
        suppressed += sum(levels for start, duration, levels in self.suppression[uid] if start <= step <= start + duration)
        naval = max(0, level - self.damage(uid, window, active_starts=active_starts) // 2 - suppressed)
        torpedoes = uid not in self.destroyed and level - suppressed > 0
        return naval, long if naval else 0, torpedoes
