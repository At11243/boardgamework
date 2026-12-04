"""Independent surface divisions, R16a 9.G and 13.E–K."""

from fractions import Fraction

from rules.foundations import to_fraction
from rules.naval_combat import (
    GUNNERY_CAPITALS, RANGE_BANDS, SURFACE_ESCORTS, critical_hits, gunnery_columns,
    fall_of_shot_orders, fall_of_shot_drm, fall_of_shot_fuel, gunnery_critical_required, gunnery_result,
    maneuver_efficiency_drm, naval_success, sea_gunnery_factors, surface_salvo,
    surface_gunnery_drms, torpedo_allocation, torpedo_damage, torpedo_ship_orders, transit_weather_effects,
)
from rules.naval_dispersal import speed
from rules.naval_night import contingent_day_torpedoes, night_effects
from rules.naval_service import MAGAZINE_CHARGES, transit_counter_result
from rules.naval_task_groups import ship_fuel, with_ship_fuel


DIVISION_ROUND = "naval_division_round"
DIVISION_SPLIT = "naval_division_split"


def damaged_split_ships(prior, source):
    """R16a 13.F.1.g, printed p88 / PDF p90."""
    if not prior or prior["status"] != "engaged" or source not in prior["active"] or source not in prior["fighting"]:
        return []
    members = prior["after_groups"][source]["members"]
    screen = prior["screens"].get(source)
    if len(members) < 2 or screen and (
            screen["cover"] and set(screen["targets"]) & set(prior["active"])
            or screen["torpedo"] and screen["phases"] < 2):
        return []
    damaged = {change["unit_id"] for change in prior["counter_changes"]
               if change["after"] and change["after"].get("naval_hits", 0) > change["before"].get("naval_hits", 0)}
    return [uid for uid in members if uid in damaged]


def after_division_split(prior, row):
    """Carry the previous round's tactical state through a disjoint manifest split."""
    source, new = row["primary"], row["division"]
    if (not prior or prior["engagement"] != row["engagement"] or prior["round"] != row["round"]
            or prior["window"] != row["window"] or source not in prior["active"] or new in prior["participants"]
            or prior["after_groups"][source] != row["before_groups"][source]):
        raise ValueError("Split off ships from the current division between rounds of its active battle.")
    eligible = damaged_split_ships(prior, source)
    members = row["after_groups"][new]["members"]
    if not members or set(members) - set(eligible):
        raise ValueError("Only ships damaged in the last round can split off while their division remains in the battle.")
    owner = next(index for index, lineup in enumerate(prior["lineup"]) if source in lineup)
    if row["side"] != prior["sides"][owner]:
        raise ValueError("The damaged division must stay on its own side.")
    lineup = [list(side) for side in prior["lineup"]]
    lineup[owner].insert(lineup[owner].index(source) + 1, new)
    active = list(prior["active"])
    active.insert(active.index(source) + 1, new)
    screens = {uid: {**screen, "targets": [*screen["targets"], new]} if source in screen["targets"] else screen
               for uid, screen in prior["screens"].items()}
    original = row["before_groups"][source]["members"]
    codes = {uid: row["ratings"][uid]["code"] for uid in original}
    capitals = {uid for uid in original if codes[uid] in GUNNERY_CAPITALS}
    escorts = {uid for uid in original if codes[uid] in SURFACE_ESCORTS}
    links = {uid: set(capital_ids) for uid, capital_ids in prior.get("escort_links", {}).items()}
    if capitals and escorts:
        for uid in escorts:
            links.setdefault(uid, set()).update(capitals)
    updated = {**prior, "lineup": lineup, "active": active, "participants": [*prior["participants"], new],
               "after_groups": {**prior["after_groups"], **row["after_groups"]},
               "next_bands": {**prior["next_bands"], new: prior["next_bands"][source]}, "screens": screens}
    if links:
        updated["escort_links"] = {uid: sorted(capital_ids) for uid, capital_ids in sorted(links.items())}
    return updated


def convoy_screens(entries, window=None):
    pending = {}
    for entry in entries:
        kind = entry["kind"]
        if kind not in (DIVISION_ROUND, "convoy_engagement"):
            continue
        row = entry["payload"]
        if window is not None and row.get("window") != window:
            continue
        if kind == DIVISION_ROUND and row.get("scattering"):
            pending[row["engagement"]] = row
        elif kind == "convoy_engagement" and row.get("screen_engagement"):
            pending.pop(row["screen_engagement"], None)
    return pending


def move_band(band, direction):
    position = RANGE_BANDS.index(band) + direction
    if not 0 <= position < len(RANGE_BANDS):
        raise ValueError("A division can only move one band and cannot cross the opposing line.")
    return RANGE_BANDS[position]


def divisions_for_round(before, lineup, anchors, round_number, prior, joins, opening, counterspot):
    if (not isinstance(lineup, list) or len(lineup) != 2 or any(not isinstance(side, list) or not side for side in lineup)
            or not isinstance(joins, list) or len(joins) != 2 or any(not isinstance(side, list) for side in joins)):
        raise ValueError("Review both sides' divisions and reinforcement orders.")
    ids = [uid for side in lineup for uid in side]
    if len(ids) != len(set(ids)) or set(ids) != before.keys() or any(
            not group["members"] or group["port"] or group["zone"].upper() != before[ids[0]]["zone"].upper()
            for group in before.values()):
        raise ValueError("Every division must be intact and in the same sea zone.")
    if prior:
        if round_number != prior["round"] + 1 or any(len(side) > 1 for side in joins):
            raise ValueError("Add at most one new task group per side from round two.")
        stayed = [[uid for uid in side if uid in prior["active"]] for side in prior["lineup"]]
        if any(uid in prior["participants"] for side in joins for uid in side):
            raise ValueError("A division that left this engagement cannot reinforce it.")
        if lineup != [stayed[i] + joins[i] for i in (0, 1)]:
            raise ValueError("Carry forward each active division and append approved reinforcements.")
        return {uid: prior["next_bands"].get(uid, "Long") for uid in ids}
    if (round_number != 1 or joins[0] or len(anchors) != 2 or lineup != [[anchors[0]], [anchors[1], *joins[1]]]
            or joins[1] and not counterspot):
        raise ValueError("Only defenders with an existing contact can reinforce the opening round.")
    return dict.fromkeys(ids, opening)


def screen_orders(orders, lineup, bands, old, round_number, ratings, withdrawals):
    screens = {}
    for index, friends in enumerate(lineup):
        for uid in friends:
            previous = old.get(uid)
            order = orders.get(uid, {})
            covering = order.get("cover", [])
            torpedo = order.get("torpedo_screen", False)
            if (not isinstance(covering, list) or len(covering) != len(set(covering)) or type(torpedo) is not bool
                    or set(covering) - (set(friends) - {uid}) or covering and torpedo):
                raise ValueError("Choose other friendly divisions for the screen to cover.")
            if covering or torpedo:
                if (round_number < 2 or previous or uid in withdrawals
                        or covering and not set(covering) <= withdrawals.keys()
                        or torpedo and not any(friend in withdrawals for friend in friends if friend != uid)):
                    raise ValueError("Start a screen when another friendly division declares disengagement after round one.")
                if torpedo and not any((ship["torpedo"] or 0) > 0 and ship["code"] not in GUNNERY_CAPITALS
                                       for ship in ratings[uid].values()):
                    raise ValueError("The torpedo screen needs a reviewed torpedo-carrying ship.")
                if covering and bands[uid] == "Torpedo":
                    raise ValueError("An ordinary covering division must be able to close one band.")
                targets = covering or [friend for friend in friends if friend in withdrawals]
                screens[uid] = {"targets": targets, "cover": bool(covering), "torpedo": torpedo, "phases": 0,
                                "started": round_number}
            elif previous:
                screens[uid] = previous
            else:
                continue
            current = screens[uid]
            supported = any(friend in friends for friend in current["targets"])
            locked = (current["cover"] and supported) or (current["torpedo"] and current["phases"] < 2)
            if locked and (uid in withdrawals or order.get("range") == "Open"):
                raise ValueError("A covering division must stay until its charges escape. A torpedo screen owes two gunnery phases.")
    return screens


def run_division_round(row, roll):
    """Resolve declared orders, gunnery snapshots, and the next tactical display."""
    before, lineup, ratings = (row[field] for field in ("before_groups", "lineup", "ratings"))
    bands, orders, number = dict(row["bands"]), row["orders"], row["round"]
    owner = {group: index for index, side in enumerate(lineup) for group in side}
    ships = {uid: group for group, manifest in ratings.items() for uid in manifest}
    if set(orders) - owner.keys():
        raise ValueError("Issue orders only to divisions on the tactical display.")
    if any(set(order) - {"retreat", "cover", "torpedo_screen", "range", "range_drm"} for order in orders.values()):
        raise ValueError("Use a supported division order.")
    efficiencies = row["efficiencies"]
    night = [night_effects(row["night"], index) for index in (0, 1)]
    _, sea_bonus = transit_weather_effects(None, row["sea"])
    withdrawals = {uid: order["retreat"] for uid in owner if (order := orders.get(uid, {})).get("retreat") is not None}
    if row.get("scattering") and number == 1 and withdrawals:
        raise ValueError("A convoy screen starts immediately. The escorts can disengage after the first round.")
    if any(type(value) is not int or bands[uid] == "Torpedo" for uid, value in withdrawals.items()):
        raise ValueError("Withdraw from Long or Short range with a reviewed whole-number modifier.")
    for escort, capitals in row.get("escort_links", {}).items():
        escort_division = ships.get(escort)
        if escort_division in withdrawals and any(capital in ships and ships[capital] != escort_division
                                                    for capital in capitals):
            raise ValueError("Disengage the associated capital ships before their escorts (R16a 13.F.1.d).")
    screens = screen_orders(orders, lineup, bands, row["prior_screens"], number, ratings, withdrawals)
    closed = set()
    for uid, screen in screens.items():
        if (screen["started"] == number or screen["torpedo"] and screen["phases"] < 2) and bands[uid] != "Torpedo":
            bands[uid] = move_band(bands[uid], 1)
            closed.add(uid)
    retreats, gone, parting = [], set(), set()
    speeds = {uid: speed(group, ratings[uid], group["members"]) for uid, group in before.items()}
    for uid, modifier in withdrawals.items():
        index = owner[uid]
        opposing = lineup[1 - index]
        stayed = [other for other in opposing if other not in withdrawals]
        if not stayed and set(lineup[index]) <= withdrawals.keys():
            result, die, adjustment, bonus = "S", None, Fraction(0), 0
        else:
            slowest = min(speeds[other] for other in (stayed or opposing))
            bonus = 0
            if number > 1:
                aids = {kind: False for kind in ("cover", "torpedo", "continues")}
                established = any(owner[screen_id] == index and screen["torpedo"] and screen["started"] < number
                                  and bands[screen_id] == "Torpedo" for screen_id, screen in screens.items())
                for screen_id, screen in screens.items():
                    if owner[screen_id] != index:
                        continue
                    if screen["started"] == number:
                        aids["cover"] |= screen["cover"] and uid in screen["targets"]
                        aids["torpedo"] |= screen["torpedo"] and uid in screen["targets"]
                    elif bands[screen_id] == "Torpedo" and (screen["torpedo"] or uid in screen["targets"]):
                        aids["continues"] = True
                torpedo_bonus = (2 if row.get("augmented_screen") and aids["torpedo"] else 1) if established else (
                    3 if aids["torpedo"] else int(aids["continues"]))
                bonus = 3 * aids["cover"] + torpedo_bonus
            adjustment = (speeds[uid] - slowest + sea_bonus + bonus + modifier
                          + (maneuver_efficiency_drm(efficiencies, index, relative=number > 1) or 0))
            if number == 1:
                adjustment += night[index]["evasion"]
            winter = uid in row["winter"]
            adjustment -= 2 if winter else 0
            die = roll("Division evasion" if number == 1 else "Division disengagement")
            result = "S" if winter and die["value"] == 10 else naval_success(die["value"], adjustment)
        retreats.append({"group": uid, "result": result, "roll": die, "modifier": str(adjustment), "screen": bonus})
        if result == "S" or number > 1 and result == "F*":
            gone.add(uid)
            if result == "F*":
                parting.add(uid)

    fighting = [uid for uid in owner if uid not in gone and any(other not in gone for other in lineup[1 - owner[uid]])]
    prior_spotters = row.get("prior_floatplanes", [])
    spotting = fall_of_shot_orders(row.get("floatplane_ships", []), prior_spotters, ratings.values(),
                                   bool(row["night"] and row["night"]["active"]))
    gun, damage, fired = division_gunnery(row, roll, ratings, owner, ships, bands, gone, parting, screens, night, spotting)
    launched = (spotting & fired) - set(prior_spotters)
    torpedo, torpedo_hits, expended = division_torpedoes(row, roll, ratings, owner, ships, bands, gone, damage, night)
    damage = {uid: damage.get(uid, 0) + torpedo_hits.get(uid, 0) for uid in damage.keys() | torpedo_hits.keys()}
    before_fired = set(row["prior_fired"])
    players = set(fighting) | {ships[shot["target"]] for shot in gun} | {ships[uid] for uid in fired}
    after, changes = {}, []
    for gid in owner:
        group = before[gid]
        surviving = list(group["members"])
        for uid in group["members"]:
            if uid not in damage and uid not in fired - before_fired and uid not in expended:
                continue
            old = row["counters"][uid]
            new = transit_counter_result(old, ratings[gid][uid], damage.get(uid, 0), uid in fired - before_fired)
            if new is None:
                surviving.remove(uid)
            elif uid in expended:
                new["naval_torpedo_spent"] = ratings[gid][uid]["torpedo_spent"] + expended[uid]
            if new != old:
                changes.append({"unit_id": uid, "before": old, "after": new})
        updated = {**group, "members": surviving}
        if launched.intersection(group["members"]):
            updated = fall_of_shot_fuel(group, updated, int(gid in players), launched.intersection(group["members"]))
        elif surviving and (gid in players or surviving != group["members"]):
            balances = {uid: max(0, ship_fuel(group, uid) - int(gid in players)) for uid in surviving}
            updated = with_ship_fuel(updated, balances)
        after[gid] = updated
    active = [uid for uid in owner if uid not in gone and after[uid]["members"]]
    if not all(set(active).intersection(side) for side in lineup):
        active = []
    next_bands, ranges = division_range_orders(row, roll, owner, active, bands, closed, after, damage, night)
    next_screens = {
        uid: {**screen, "phases": screen["phases"] + int(uid in fighting)}
        for uid, screen in screens.items() if uid in active
    }
    screened = (min(4, row["scattering"]["prior_rounds"] + bool(fighting)) if row.get("scattering") else None)
    result = {"retreats": retreats, "active": active, "gone": sorted(gone), "shots": gun, "torpedoes": torpedo,
            "status": "engaged" if active else "resolved", "next_bands": next_bands, "range_checks": ranges,
            "screens": next_screens, "fired": sorted(before_fired | fired), "after_groups": after,
              "counter_changes": changes, "fighting": fighting, "screened_rounds": screened}
    if row.get("floatplane_ships") or prior_spotters:
        result["floatplane_paid"] = sorted(set(prior_spotters) | launched)
    return result


def division_gunnery(row, roll, ratings, owner, ships, bands, gone, parting, screens, night, spotting):
    allocations, usage, targets_by_source = {}, {}, {}
    for order in row["gunnery"]:
        source, target = order.get("source"), order.get("target")
        gid, victim = ships.get(source), ships.get(target)
        if (gid is None or victim is None or owner[gid] == owner[victim]
                or type(order.get("modifier")) is not int or type(order.get("critical_drm")) is not int):
            raise ValueError("Review gunnery against an opposing ship and its applicable chart modifiers.")
        if gid in gone or victim in gone - parting:
            continue
        ship, enemy = ratings[gid][source], ratings[victim][target]
        if ship["ammo"] >= MAGAZINE_CHARGES and source not in row["prior_fired"]:
            continue
        share = to_fraction(order.get("share", 1))
        usage[source] = usage.get(source, 0) + share
        if usage[source] > 1 or not 0 < share <= 1 or target in targets_by_source.setdefault(source, set()):
            raise ValueError("Divide each ship's strength among distinct targets without exceeding its printed rating.")
        effective_range = "Long" if victim in parting or bands[gid] == bands[victim] == "Long" else "Short"
        calculation = surface_salvo(ship, enemy, effective_range, {**row["guns"][source], "share": share},
                                   full_secondary=row["full_secondary"])
        if calculation:
            targets_by_source[source].add(target)
            allocations.setdefault(target, []).append((source, order, calculation))

    shots, damage, fired = [], {}, set()
    for target, entries in allocations.items():
        victim = ships[target]
        enemy = ratings[victim][target]
        protection = enemy["protection"]
        sources = [source for source, _, _ in entries]
        firing = [ratings[ships[source]][source] for source in sources]
        controls = {(order["modifier"], order["critical_drm"]) for _, order, _ in entries}
        if len(controls) != 1:
            raise ValueError("Use the same reviewed gunnery and critical DRM for all fire against one target.")
        (modifier, critical_drm), = controls
        interference = len(sources) - 1
        if all(ship["code"] in SURFACE_ESCORTS for ship in firing):
            interference = min(1, interference)
        split = max((len(targets_by_source[source]) for source in sources), default=0)
        screen = screens.get(victim)
        covering = bool(screen and screen["cover"] and (set(screen["targets"]) & owner.keys()) - gone)
        # Opening the screen eases enemy fire even when the protected ships just got clear.
        covering |= bool(screen and screen["cover"] and screen["started"] == row["round"])
        effects = night[1 - owner[victim]]
        navy = (row["maneuver_navies"] or [None, None])[1 - owner[victim]]
        chart = surface_gunnery_drms(row["date"][0], row["sea"], {"navy": navy, "radar": False},
                                     soviet_famine=row["soviet_famine"])
        floatplane_drm = fall_of_shot_drm(sources, spotting)
        final_drm = (modifier + floatplane_drm + sum(chart.values()) + effects["gunnery"] + 2 * covering
                     + 4 * (row["before_groups"][victim]["fuel"] == 0)
                     - interference - (split if split > 1 else 0))
        effective = sea_gunnery_factors(sum(to_fraction(calculation["effective"]) for _, _, calculation in entries),
                                       row.get("gunnery_sea"))
        if not effective:
            continue
        for column in gunnery_columns(effective, protection):
            die = roll("Division gunnery")
            result, hits = gunnery_result(column, protection, die["value"], final_drm)
            critical = None
            if hits and (effects["critical"] or any(
                    gunnery_critical_required(result, hits, protection, ship["code"], enemy["code"]) for ship in firing)):
                critical = roll("Division gunnery critical")
                hits += critical_hits(critical["value"], critical_drm, protection)
            shots.append({"target": target, "sources": sources, "net": column, "drm": final_drm, "screen": 2 * covering,
                          "result": result, "roll": die, "hits": hits, "critical": critical})
            if floatplane_drm:
                shots[-1]["floatplane_drm"] = floatplane_drm
            damage[target] = damage.get(target, 0) + hits
        fired.update(sources)
    return shots, damage, fired


def division_torpedoes(row, roll, ratings, owner, ships, bands, gone, damage, night):
    hits, spent, resolved = {}, {}, []
    if contingent_day_torpedoes(row["night"], row["round"]):
        return resolved, hits, spent
    for order in torpedo_ship_orders(row["torpedo_orders"]):
        source, target = ships.get(order["source"]), ships.get(order.get("target"))
        if source is None or target is None or owner[source] == owner[target]:
            raise ValueError("Choose a division's torpedo ship and an opposing target.")
        if source in gone or target in gone:
            continue
        if bands[target] == "Long" and any(
                uid not in gone and bands[uid] == "Short" for uid in row["lineup"][owner[target]]):
            raise ValueError("A Short division screens its Long-range allies from torpedo fire.")
        if bands[source] != "Torpedo" and row["bands"][source] != "Torpedo":
            continue
        result = torpedo_allocation(order, 0, [bands[source], bands[target]], [ratings[source], ratings[target]],
                                    damage, tuple(row["date"]), sea=row.get("torpedo_sea"))
        if result is None:
            continue
        attack, victim, defect = result
        recorded = torpedo_damage(attack, victim["protection"], victim["code"], defect, roll, night=night[owner[source]])
        resolved.append({**attack, **recorded})
        spent[attack["source"]] = attack["attacks"]
        hits[attack["target"]] = hits.get(attack["target"], 0) + recorded["hits"]
    return resolved, hits, spent


def division_range_orders(row, roll, owner, active, bands, closed, after, damage, night):
    directions, target_bands = {}, {}
    for uid in active:
        order = row["orders"].get(uid, {})
        direction = order.get("range", "Hold")
        if direction not in ("Hold", "Close", "Open") or type(order.get("range_drm", 0)) is not int:
            raise ValueError("Choose a range order and its reviewed modifier.")
        if uid not in closed and direction != "Hold":
            directions[uid] = direction
            target_bands[uid] = move_band(bands[uid], 1 if direction == "Close" else -1)
    automatic = set()
    for direction in ("Close", "Open"):
        pair = [[uid for uid in active if owner[uid] == side and directions.get(uid) == direction] for side in (0, 1)]
        automatic.update(uid for peers in zip(*pair) for uid in peers)
    result, checks = dict(bands), []
    for uid, direction in directions.items():
        index = owner[uid]
        if uid in automatic:
            result[uid] = target_bands[uid]
            checks.append({"group": uid, "order": direction, "result": "S", "roll": None})
            continue
        def adjusted_speed(gid):
            group = after[gid]
            return min(max(0, to_fraction(row["ratings"][gid][ship]["speed"]) - damage.get(ship, 0))
                       for ship in group["members"]) / (4 if group["fuel"] == 0 else 1)

        difference = adjusted_speed(uid) - min(adjusted_speed(peer) for peer in active if owner[peer] != index)
        drm = (difference + row["orders"][uid].get("range_drm", 0) + night[index]["range"]
               + (maneuver_efficiency_drm(row["efficiencies"], index, relative=True) or 0))
        die = roll("Division range change")
        outcome = naval_success(die["value"], drm)
        checks.append({"group": uid, "order": direction, "result": outcome, "roll": die, "modifier": str(drm)})
        if outcome == "S":
            result[uid] = target_bands[uid]
    return result, checks
