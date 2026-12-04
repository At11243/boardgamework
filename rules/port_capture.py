"""R16a 4.C.7 port access and repair during restoration after capture."""

from fractions import Fraction
from math import ceil

from rules.naval_combat import HIT_POINTS
from rules.naval_task_groups import surface_group_type
from rules.resources import ownership_changes


PORT_RESTORATION = "port_restoration"
PORT_SHIPPING = "port_shipping"
TRANSPORT_TYPES = ("NSP", "LC")


def released_shipping(prize, site, order):
    return {**prize, "hex_key": site, "stack_order": order}


def shipping_outcomes(row):
    """R16a 4.C.7.c–e. Resolve the port roster and retain prizes outside play."""
    shipping = dict(row["transport_rolls"])
    fleet = row["fleet"]
    remaining = {code: sum(ship["capacity"] for ship in fleet if ship["code"] == code) * die["value"] // 10
                 for code, die in shipping.items()}
    before_groups, after_groups, prizes, changes, results = row["before_groups"], {}, {}, [], {}
    departing = {ship["unit"]["unit_id"] for ship in fleet}
    for gid, group in before_groups.items():
        members = [uid for uid in group["members"] if uid not in departing]
        if members:
            after_groups[gid] = {**group, "members": members}
    for ship in fleet:
        before, code = ship["unit"], ship["code"]
        uid = before["unit_id"]
        after = dict(before)
        group = before_groups.get(after.pop("naval_task_group", None))
        for key in ("naval_start_location", "naval_port_work", "naval_readiness"):
            after.pop(key, None)
        if code in TRANSPORT_TYPES:
            seized = min(remaining[code], ship["capacity"])
            remaining[code] -= seized
            result = "escape" if seized < ship["capacity"] else "prize"
            if seized:
                prize_id = ship["prize_id"]
                prize = {**after, "unit_id": prize_id, "naval_owner": row["side"]}
                if code == "NSP":
                    losses = before.get("nsp_losses", 0) + ship["capacity"] - seized
                    if losses:
                        prize["nsp_losses"] = losses
                    if result == "escape":
                        after["nsp_losses"] = before.get("nsp_losses", 0) + seized
                prizes[prize_id] = prize
            results[uid] = {"outcome": result, "captured": seized}
        else:
            die = ship["roll"]["value"]
            result = "escape" if die <= 5 else "captured" if die == 6 else "scuttled"
            results[uid] = {"outcome": result}
        if result == "captured":
            hull = HIT_POINTS[ship["protection"] - 1]
            damage = Fraction(hull, 2) + before.get("naval_hits", 0)
            if damage >= hull:
                results[uid]["outcome"] = "sunk"
                after = None
            else:
                after.update(naval_owner=row["side"], naval_hits=int(damage) if damage % 1 == 0 else float(damage))
                after.pop("naval_seaworthy_hits", None)
        elif result in ("scuttled", "prize"):
            after = None
        else:
            if not row["anchor"] or not row["zone"]:
                raise ValueError("Escaping shipping needs a reviewed water anchor in the port's sea zone.")
            after["hex_key"] = tuple(row["anchor"])
            after["stack_order"] = row["escape_order"] + len(changes)
            if ship.get("escape_group"):
                gid = ship["escape_group"]
                kind, allowance = surface_group_type([(code, Fraction(ship["speed"]))])
                after["naval_task_group"] = gid
                start = (row["window"][0] - 1) * 4 + row["window"][1] * 2 + int(row["window"][2] == "pursuit_movement")
                after_groups[gid] = {"name": before["name"], "members": [uid], "kind": kind, "allowance": allowance,
                                     "fuel": group["fuel"] if group else row["escape_fuel"], "site": row["anchor"],
                                     "zone": row["zone"], "port": False, "at_sea_since": start, "segment": None, "spent": 0}
        changes.append({"unit_id": uid, "before": before, "after": after})
    return changes, after_groups, prizes, results


def demolition_result(die, national_drm, approach_drm, damage_die=None):
    """C16 p15 and the interim 20 + D10 treatment of Destroyed."""
    if (type(die) is not int or not 1 <= die <= 10 or national_drm not in (0, 1, 2, 4)
            or approach_drm not in (-1, 0, 1)):
        raise ValueError("Review the demolition D10 and the applicable printed modifiers.")
    modified = die + national_drm + approach_drm
    if modified == 8:
        if damage_die is not None:
            raise ValueError("An intact port needs no second die.")
        return "intact", 0
    if modified >= 9 and damage_die is None:
        return "destroyed", None  # Replay a Destroyed result recorded before the interim ruling.
    if type(damage_die) is not int or not 1 <= damage_die <= 10:
        raise ValueError("Roll the number of demolition hits after the first result.")
    if modified >= 9:
        return "destroyed", 20 + damage_die
    return "hits", damage_die * (1 if modified <= 3 else 2)


def port_capture(entries, site):
    for entry in reversed(entries):
        if entry["kind"] == "hex_ownership":
            continue  # The setup/editing tool is not an in-play capture.
        for change in ownership_changes(entry):
            if tuple(change["key"]) != site:
                continue
            row = entry.get("payload") or {}
            window = row.get("window") or row.get("player_turn")
            if not window and (turn := row.get("before_turn")):
                window = turn["game_turn"], turn["player_turn_index"]
            if not window and entry["kind"] == "move":
                window = ((entry.get("after") or {}).get("ground_movement") or {}).get("window")
            if (not window or change["before"] not in ("axis", "allied") or change["after"] not in ("axis", "allied")
                    or len(window) < 2 or window[1] not in (0, 1)):
                return None
            return entry["action_id"], change["after"], tuple(window[:2])
    return None


def port_repair_ceiling(entries, site, side, turn, capacity):
    capture = port_capture(entries, site)
    if not capture or capture[1] != side:
        return capacity
    action, _, (captured_turn, _) = capture
    elapsed = turn - captured_turn - 1
    ruling = next((entry["payload"] for entry in reversed(entries) if entry["kind"] == PORT_RESTORATION
                   and entry["payload"]["capture_id"] == action and tuple(entry["payload"]["site"]) == site
                   and entry["payload"]["operation"] == "repair_roll"), None)
    if elapsed <= 0 or ruling is None:
        return 0
    return min(capacity, ceil(Fraction(capacity) * elapsed / ruling["roll"]["value"]))
