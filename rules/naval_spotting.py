"""Surface spotting thresholds and modifiers from R16a 9.I.1 and C16 pp19–20."""

from rules.naval_combat import SEA_EFFECTS_DRM, naval_success
from rules.weather import ARCTIC_ZONES

MULTI_SHIP_CODES = {"DEF", "FAS", "GBF", "MLF", "MSF", "NSP", "RF", "RSP", "SSF", "TBF"}
WATCHER_YEAR_DRMS = (0, 1, 1, 1, 2, 2, 1)


def floatplane_leg(ships, entered, previous_entries):
    if (not isinstance(ships, list) or not ships or any(not isinstance(uid, str) or not uid for uid in ships)
            or len(set(ships)) != len(ships) or type(entered) is not int or entered < 1
            or type(previous_entries) is not int or previous_entries < 0):
        raise ValueError("Floatplane scouting requires reviewed Code F ships and a leg entering a sea zone.")
    total = entered + previous_entries
    fuel = 2 * ((total + 3) // 4 - (previous_entries + 3) // 4)
    return {"ships": ships, "previous_entries": previous_entries, "fuel": fuel}


def floatplane_coverage(rows, group, window, zone, members):
    return sorted({uid for row in rows if row["group_id"] == group and row["window"] == window
                   and row.get("floatplane_search")
                   and zone in [name.strip().upper() for name in row["zones"][int(not row["before_group"]["port"]):]]
                   for uid in row["floatplane_search"]["ships"] if uid in members})


def floatplane_drm(ships):
    return 2 if len(ships) >= 3 else int(bool(ships))


def coastal_watcher_result(year, month, zone, sea, german, modifier, value):
    """R16a 9.I.9 and C16 pp19–20."""
    if (type(year) is not int or not 1939 <= year <= 1945 or type(month) is not int or not 1 <= month <= 12
            or not isinstance(zone, (str, type(None))) or sea not in ("Calm", "Rough", "Stormy")
            or type(german) is not bool or type(modifier) is not int or type(value) is not int or not 1 <= value <= 10):
        raise ValueError("Review the watchers' nationality, weather, other DRM and D10 roll.")
    seasonal = 0
    if zone in ARCTIC_ZONES:
        seasonal = int(month in (5, 6, 7)) - int(month in (11, 12, 1))
    chart = {"watcher": -1 if german and year == 1945 else WATCHER_YEAR_DRMS[year - 1939],
             "sea": SEA_EFFECTS_DRM[sea], "season": seasonal}
    total = modifier + sum(chart.values())
    outcome = naval_success(value, total)
    return {"adjusted": value + total, "result": outcome, "spotted": outcome in ("F*", "S"), "chart_drm": chart}


class CoastalWatchContacts:
    """A watcher contact persists in its sea zone independently of turn-long spotting."""

    def __init__(self, entries=()):
        self.legs = {}
        self.contacts = {}
        self.attempts = set()
        for entry in entries:
            self.apply(entry)

    def eligible_leg(self, group, window):
        leg = self.legs.get(group)
        if leg and leg["payload"]["window"] == window and leg["action_id"] not in self.attempts:
            return leg
        return None

    def spotted(self, side, group):
        return (side, group) in self.contacts

    def apply(self, entry):
        kind = entry["kind"]
        if kind == "naval_task_group":
            row = entry["payload"]
            group = row["group_id"]
            self.legs.pop(group, None)
            if row["before_group"] and not row.get("hold"):
                zones = [zone.strip().upper() for zone in row["zones"]]
                self.contacts = {key: zone for key, zone in self.contacts.items()
                                 if key[1] != group or all(visited == zone for visited in zones)}
                if row["cost"] > 0:
                    self.legs[group] = entry
        elif kind in ("naval_reorganize", "naval_division_split", "naval_ras"):
            row = entry["payload"]
            prior = row["before_groups"]
            for group in prior:
                self.legs.pop(group, None)
            if kind in ("naval_reorganize", "naval_division_split"):
                inherited = {side: zone for (side, group), zone in self.contacts.items() if group in prior}
                self.contacts = {key: zone for key, zone in self.contacts.items() if key[1] not in prior}
                for group in row["after_groups"]:
                    self.contacts.update({(side, group): zone for side, zone in inherited.items()})
        elif kind == "naval_gunfire":
            self.legs.pop(entry["payload"]["group_id"], None)
        elif kind in ("naval_transit", "convoy_engagement"):
            for group in entry["payload"]["groups"]:
                self.legs.pop(group, None)
        elif kind == "coastal_watch":
            row = entry["payload"]
            leg = self.eligible_leg(row["group_id"], row["window"])
            if (not leg or leg["action_id"] != row["leg_id"] or leg["payload"]["side"] == row["side"]
                    or leg["payload"]["zones"][-1].strip().upper() != row["zone"]):
                raise ValueError("Watchers may try once after an opposing group's recorded entry into their sea zone.")
            self.attempts.add(row["leg_id"])
            if row["spotted"]:
                self.contacts[row["side"], row["group_id"]] = row["zone"]


def spotting_chart_modifiers(year, sea, ships, radar):
    if (type(year) is not int or not 1939 <= year <= 1945 or sea not in tuple(SEA_EFFECTS_DRM)
            or not isinstance(ships, dict) or not ships
            or any(not isinstance(uid, str) or not uid or not isinstance(code, str) or not code.strip()
                   for uid, code in ships.items())
            or type(radar) is not bool):
        raise ValueError("Review the year, sea conditions, spotting ships and radar equipment.")
    codes = set(ships.values())
    return {"sea": SEA_EFFECTS_DRM[sea], "task_group": -1 if year < 1942 else int(year > 1942),
            "single_ship": -int(len(ships) == 1 and not MULTI_SHIP_CODES.intersection(codes)),
            "lookouts": int(bool(codes.intersection(("BB", "BC")))),
            "radar": int(radar and year >= 1941)}


def surface_spotting(group_kind, value, modifier, *, reciprocal=False, failed_transit=False):
    if not isinstance(group_kind, str) or not any(label in group_kind for label in ("Task Force", "Battle Group")):
        raise ValueError("Only a Naval Task Force or Carrier Battle Group can make this surface spotting attempt.")
    if type(value) is not int or not 1 <= value <= 10 or type(modifier) is not int:
        raise ValueError("Spotting needs one 1D10 roll and a whole-number DRM.")
    adjusted = value + modifier
    result = naval_success(value, modifier)
    succeeds = result == "S" or result == "F*" and (
        reciprocal and not failed_transit or not reciprocal and "Battle Group" in group_kind
    )
    return {"adjusted": adjusted, "result": result, "spotted": succeeds}
