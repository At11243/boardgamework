"""Leningrad gun-lining access, R16a 17.C.10.l.iii (printed p162 / PDF p164)."""

from rules.naval_service import CAPITAL_SHIPS, MAJOR_COMBATANTS
from rules.naval_divisions import DIVISION_ROUND
from rules.foundations import to_fraction
from rules.port_capture import port_capture
from rules.rail_capacity import SOVIET_FACTORY_CAPTURE
from rules.resources import RESOURCE_EVENT, interrupted_port_turns
from rules.river_qm_interdiction import RIVER_QM_INTERDICTION, river_qm_fire_assignments


SOVIET_NAVAL_MAINTENANCE = "soviet_naval_maintenance"
FLEET_ROUTES = {"northern": "White Sea Canal", "black_sea": "high-capacity railway"}
REFIT_PORTS = {
    "northern": {"archangelsk": 6, "arkhangelsk": 6, "archangel": 6, "molotovsk": 6},
    "black_sea": {"odessa": 6, "odesa": 6, "sevastopol": 6, "sochi": 9, "poti": 9},
}
MAINTENANCE_ACTIVITY = ("naval_gunfire", "naval_transit", DIVISION_ROUND, "convoy_engagement", RIVER_QM_INTERDICTION)


def naval_wear_limit(code):
    if code in CAPITAL_SHIPS:
        return 6
    return 12 if code in MAJOR_COMBATANTS else None


def naval_refit_duration(fleet, code, port):
    duration = REFIT_PORTS.get(fleet, {}).get(port)
    if not duration or not naval_wear_limit(code) or duration == 9 and code in CAPITAL_SHIPS:
        raise ValueError("Choose a listed friendly refit port that can service this ship class.")
    return duration


def activity_ships(kind, row):
    if kind == RIVER_QM_INTERDICTION and row["shots"]:
        return {entry["profile"]["source"] for entry in river_qm_fire_assignments(row)}, True
    if kind == "naval_gunfire":
        firing_group = set(row["before_group"]["members"])
        return {change["unit_id"] for change in row["counter_changes"] if change["unit_id"] in firing_group}, True
    if kind == "naval_transit":
        if row.get("status") == "evaded":
            return set(), False
        return {uid for group in row["before_groups"] for uid in group["members"]}, row["round"] == 1
    if kind == DIVISION_ROUND:
        fresh = row["before_groups"].keys() if row["round"] == 1 else {uid for side in row["joins"] for uid in side}
        return {uid for gid in row["fighting"] if gid in fresh for uid in row["before_groups"][gid]["members"]}, True
    if kind == "convoy_engagement" and not row["evaded"] and not row.get("screen_engagement"):
        if row["rounds"]:
            return {uid for group in row["before_groups"] for uid in group["members"]}, True
        if to_fraction(row["gunnery"]) > 0:
            return set(row["armed"]), True
    return set(), False


class SovietNavalMaintenanceLedger:
    def __init__(self, entries=()):
        self.routes = {fleet: [] for fleet in FLEET_ROUTES}
        self.ships = {}
        self.port_supply = {}
        self.arsenal = None
        self.arsenal_ready = 0
        for entry in entries:
            kind = entry["kind"]
            if self.arsenal:
                self.observe_arsenal(entry)
            if kind == SOVIET_NAVAL_MAINTENANCE:
                self.review(entry["payload"])
            elif kind == RESOURCE_EVENT and (row := entry["payload"])["operation"] == "naval_supply_review" and row["side"] == "allied":
                self.port_supply.setdefault(tuple(row["site"]), []).append((row["window"][0], row["supplied"]))
            elif kind in MAINTENANCE_ACTIVITY:
                row = entry["payload"]
                ships, fresh = activity_ships(kind, row)
                self.activity(ships, row["window"][0], fresh)
            elif kind == "naval_task_group":
                row = entry["payload"]
                if row.get("zones") and row.get("before_group"):
                    self.check_sailing(row["before_group"]["members"], row["before_group"]["port"],
                                       row["after_group"]["port"])

    def observe_arsenal(self, entry):
        kind, row = entry["kind"], entry.get("payload")
        if kind == SOVIET_FACTORY_CAPTURE:
            change = row["counter_changes"][0]
            if change["unit_id"] == self.arsenal["unit_id"]:
                if row["side"] == "allied" and change["after"]:
                    self.arsenal_ready = change["after"]["soviet_factory_capture"]["ready"]
                else:
                    self.cut_arsenal_access(row["window"][0])
            return
        capture = port_capture((entry,), tuple(self.arsenal["site"]))
        if capture and capture[1] == "axis":
            self.cut_arsenal_access(capture[2][0])

    def cut_arsenal_access(self, turn):
        self.arsenal_ready = None
        for fleet, history in self.routes.items():
            if self.linked(fleet, turn) is True:
                history.append((turn, False))

    def linked(self, fleet, turn):
        return next((linked for stamp, linked in reversed(self.routes[fleet]) if stamp <= turn), None)

    def refit_elapsed(self, ship, turn):
        fleet = ship["fleet"]
        breaks = {date for date, linked in self.routes[fleet] if not linked}
        start = ship["refit"]["start"]
        site = tuple(ship["refit"]["site"])
        interrupted = interrupted_port_turns(self.port_supply.get(site, ()), start, turn)
        return sum(self.linked(fleet, date) is True and date not in breaks and date not in interrupted
                   for date in range(start, turn))

    def check_sailing(self, ids, at_port, arriving):
        for uid in ids:
            ship = self.ships.get(uid)
            if ship and (ship.get("refit") or (at_port and not arriving and ship["used"] >= ship["limit"])):
                raise ValueError("A Soviet ship in refit must stay in port. An exhausted ship may only leave port on a direct port transfer.")

    def activity(self, ids, turn, fresh):
        for uid in sorted(ids):
            ship = self.ships.get(uid)
            if not ship:
                continue
            if ship.get("refit"):
                raise ValueError("A Soviet ship undergoing gun-lining refit cannot fight.")
            if not fresh:
                continue
            linked = self.linked(ship["fleet"], turn)
            if linked is None:
                raise ValueError("Review this fleet's Leningrad access before committing its Soviet ships.")
            if ship["used"] >= ship["limit"]:
                raise ValueError("This Soviet ship exhausted its gunnery allowance and needs to lay up for refit.")
            if not linked:
                ship["used"] += 1

    def review(self, row):
        operation, fleet, turn = row["operation"], row["fleet"], row["window"][0]
        if operation == "access":
            route = self.routes[fleet]
            arsenal = row.get("arsenal")
            if arsenal and self.arsenal and arsenal != self.arsenal:
                raise ValueError("Keep the reviewed Leningrad naval-gun arsenal assignment.")
            if row["linked"] and self.arsenal and (self.arsenal_ready is None or turn < self.arsenal_ready):
                raise ValueError("Restore Soviet ownership and complete the naval-gun arsenal's capture recovery before reopening access.")
            newly_assigned = arsenal and not self.arsenal
            if route and (route[-1][0] > turn or route[-1][1] == row["linked"] and not newly_assigned):
                raise ValueError("Only a new access ruling can change the fleet's Leningrad route.")
            if newly_assigned:
                self.arsenal = arsenal
            route.append((turn, row["linked"]))
            return
        uid, code = row["unit_id"], row["code"]
        ship = self.ships.get(uid)
        if operation == "assign":
            if ship is not None:
                raise ValueError("This ship already has a campaign maintenance record.")
            self.ships[uid] = {"fleet": fleet, "code": code, "used": row["used"], "limit": naval_wear_limit(code)}
            return
        if not ship or ship["fleet"] != fleet or ship["code"] != code or self.linked(fleet, turn) is not True:
            raise ValueError("Refit requires this ship's assigned fleet to have a restored link to Leningrad.")
        duration = naval_refit_duration(fleet, code, row["port"])
        if operation == "start":
            if ship.get("refit") or ship["used"] < ship["limit"]:
                raise ValueError("Lay up an exhausted Soviet ship before recording its refit.")
            ship["refit"] = {"start": turn, "site": row["site"], "duration": duration}
        else:
            if (not ship.get("refit") or ship["refit"]["site"] != row["site"]
                    or ship["refit"]["duration"] != duration
                    or self.refit_elapsed(ship, turn) < duration):
                raise ValueError("The ship has not completed enough Game Turns with the link open at its refit port.")
            ship.pop("refit")
            ship["used"] = 0
