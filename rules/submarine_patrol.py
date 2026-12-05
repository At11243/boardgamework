"""Sea-zone patrol and engagement rules, R16a 9.I.5–8, 13.K/O and C16 19–23."""

from collections import deque
from fractions import Fraction

from rules.foundations import ceil_whole, to_fraction
from rules.convoy_scatter import lose_lift_step
from rules.naval_combat import SEA_EFFECTS_DRM, naval_success, sea_torpedo_factors, torpedo_damage
from rules.dice import validate_roll
from rules.naval_cargo import embarked_points
from rules.naval_service import transit_counter_result
from rules.naval_task_groups import escort_asw, fuel_available, screened_escort_carriers, with_fuel


SUBMARINE_PATROL = "submarine_patrol"
PATROL_MODES = ("normal", "extended_supply", "extended_range", "forward")


def zone_distances(start, edges, limit):
    links = {}
    for edge, opened in edges.items():
        if opened and len(edge) == 2:
            a, b = edge
            links.setdefault(a, set()).add(b)
            links.setdefault(b, set()).add(a)
    distances, remaining = {start: 0}, deque([start])
    while remaining:
        zone = remaining.popleft()
        distance = distances[zone] + 1
        if distance <= limit:
            for neighbor in links.get(zone, set()) - distances.keys():
                distances[neighbor] = distance
                remaining.append(neighbor)
    return distances


def range_limit(printed, mode):
    if type(printed) is not int or printed < 1 or mode not in PATROL_MODES:
        raise ValueError("Review the printed submarine patrol range and deployment type.")
    return int(printed * {"normal": 1, "forward": 1, "extended_supply": Fraction(5, 4),
                          "extended_range": Fraction(3, 2)}[mode])


def refit_release(window, mode):
    if mode == "extended_range":
        year_turn, player_turn = divmod((window[0] - 1) * 2 + window[1] + 5, 2)
        return [year_turn + 1, player_turn]
    return [window[0] + 3, 0]


def recovered_escape_patrol(before, window, destination, zone):
    if before is None:
        return None
    release = refit_release(window, before["mode"]) if before["active"] else before["refit_release"]
    return {**before, "active": False, "site": list(destination), "zone": zone, "refit_release": release}


def coverage(patrol, edges):
    radius = min(8, patrol["range"] // 4) if patrol["mode"] == "forward" else int(not patrol["reduced"])
    return zone_distances(patrol["zone"], edges, radius).keys()


def patrol_members(row):
    return {row["uid"], row["partner"]["uid"]} if row.get("partner") else {row["uid"]}


def patrol_updates(row):
    yield row["uid"], row["before_patrol"], row["after_patrol"]
    if partner := row.get("partner"):
        yield partner["uid"], partner["before"], partner["after"]


def coordination_candidate(left, right):
    return (left and right and all(state["active"] and state["reduced"] for state in (left, right))
            and left["side"] == right["side"] and left["zone"] == right["zone"]
            and all(state["mode"] != "forward" for state in (left, right)))


def coordination_open(rows, members, window):
    """A decision belongs to the arrival or reduction that makes coordination possible."""
    for row in reversed(rows):
        if not members & patrol_members(row):
            continue
        if row["window"] != window:
            return False
        return row["operation"] == "deploy" or (row["operation"] in ("asw", "air_asw")
                and any(old and not old["reduced"] and new and new["reduced"]
                        for _, old, new in patrol_updates(row)))
    return False


def update_pair(pairs, states, row):
    """Apply an order and release a pair when either flotilla leaves its station or is lost."""
    uid = row["uid"]
    if row["operation"] == "coordinate":
        pairs[uid] = row["partner"]["uid"]
    for member, _, after in patrol_updates(row):
        states[member] = after
    for lead, partner in tuple(pairs.items()):
        if {lead, partner} & patrol_members(row) and not coordination_candidate(states.get(lead), states.get(partner)):
            del pairs[lead]


def patrol_group_leg(entries, group_id, patrol, edges):
    zones = coverage(patrol, edges)
    transit = ""
    for entry in reversed(entries):
        if entry["kind"] != "naval_task_group":
            continue
        row = entry["payload"]
        if row["group_id"] != group_id or row.get("hold"):
            continue
        transit = entry["action_id"]
        prior = row["before_group"]
        if not prior or prior["port"] or prior["zone"].upper() not in zones or any(zone.upper() not in zones for zone in row["zones"]):
            break
    return transit


def contact_legs(rows, uid, group_id, window, mover, leg):
    """Keep the original transit's contact when a paired casualty shrinks the patrol."""
    legs = {leg}
    for row in rows:
        if (row.get("group_id") == group_id and row["window"] == window and row.get("mover") == mover
                and row.get("survivor_leg") == leg and "survivor_leg" in row
                and uid in patrol_members(row) - {row["loss_uid"]}):
            legs.add(row["leg"])
    return legs


def survivor_patrol(row):
    if not row.get("partner") or not row.get("group_id") or not row.get("loss_uid"):
        return None
    survivor = row["partner"]["after"] if row["loss_uid"] == row["uid"] else row["after_patrol"]
    return survivor if survivor and survivor["zone"].upper() == row["zone"].upper() else None


def torpedo_factors(printed, mode):
    printed = to_fraction(printed)
    if printed < 0 or mode not in PATROL_MODES:
        raise ValueError("Review the submarine's printed torpedo rating.")
    if mode == "forward":
        return ceil_whole(printed / 4)
    return printed * {"normal": Fraction(2, 3), "extended_supply": 1, "extended_range": 2}[mode]


def torpedo_defect(date, nation, distance, printed):
    half_range = distance * 2 > printed
    if ((nation == "germany" and (1939, 9, "I") <= date <= (1941, 6, "II"))
            or (nation == "usa" and (1941, 12, "I") <= date <= (1942, 12, "II"))):
        return "third" if half_range else "half"
    if half_range and ((nation == "germany" and (1941, 7, "I") <= date <= (1942, 7, "II"))
                       or (nation == "usa" and (1943, 1, "I") <= date <= (1943, 10, "II"))):
        return "subtract"
    return None


def spotting_result(die, operation, drms):
    points = to_fraction(drms.get("asw", 0))
    modifier = drms["reviewed"] + SEA_EFFECTS_DRM[drms["sea"]]
    if operation == "spot":
        modifier += drms["yearly"] + 2 * drms["extended"]
    elif operation == "detect":
        modifier += max(0, (points - 4) // 4) - int(drms.get("winter_line", False))
    elif operation == "asw":
        modifier += drms["yearly"] + drms.get("escort_group", 0) + (max(0, (points - 4) // 8) if points >= 4 else points - 4)
    return naval_success(die, modifier)


def asw_rating(nation, code, year, *, flotilla=False, reduced=False):
    if code not in ("DD", "DE", "DEF", "TBF"):
        return Fraction(0)
    if year not in (1941, 1942, 1943):
        raise ValueError("The Barbarossa ASW Conversion Chart gives naval ratings for 1941–43.")
    index = year - 1941
    rating = {
        "british": (Fraction(3, 2), 2, 2), "commonwealth": (1, Fraction(3, 2), 2),
        "free_allied": (Fraction(1, 2), 1, 1), "germany": (1, 1, 1),
        "usa": (1, 1, 2), "soviet union": (Fraction(1, 2), 1, 1),
        "minor": (Fraction(1, 2),) * 3,
    }[nation][index]
    if code in ("DE", "DEF", "TBF") and nation == "british" and index == 0:
        rating = 2
    if code in ("DE", "DEF", "TBF") and nation == "commonwealth" and index == 1:
        rating = 2
    if code == "TBF":
        return 6 * Fraction(rating) * (Fraction(1, 4) if reduced else Fraction(1, 2))
    return Fraction(rating) * (3 if reduced else 6) if flotilla else Fraction(rating)


def shadow_contacts(rows, window, side):
    return {row["group_id"] for row in rows if row["operation"] == "shadow"
            and row["before_patrol"]["side"] == side and
            (row["result"] == "S" and row["window"][:2] == list(window[:2])
             or row["result"] == "F*" and row["window"] == list(window))}


def validate_submarine_cargo_loss(row, changes, hits, validate_srp_split):
    review, target = row["cargo_loss"], row["target"]
    lift = review["lift"]
    if (set(lift) - set(row["before_group"]["members"]) or lift.get(target) != row["victim"]["lift"]
            or any(type(points) is not int or points < 1 for points in lift.values())):
        raise ValueError("Review the convoy's lift before torpedo damage.")
    capacity = sum(lift.values())
    lost = min(hits, lift[target])
    remaining = dict(row["before_group"]["cargo"])
    rolls, losses = iter(review["rolls"]), iter(row["ground_losses"])
    recorded = {change["unit_id"]: change for change in changes}
    expected = {}

    def digit():
        die = validate_roll(next(rolls, None))
        if die["roll_type"] != "1D10":
            raise ValueError("Use D10 rolls for convoy cargo losses.")
        return die["faces"][0]

    def ground_loss(item):
        uid = item["unit_id"]
        loss, change = next(losses, None), recorded.get(uid)
        if not loss or not change or loss.get("unit_id") != uid:
            raise ValueError("Allocate the rolled cargo loss to the embarked unit.")
        prior = expected.get(uid, change["before"])
        after, cargo = loss["counter"], loss["cargo"]
        split = bool(cargo and cargo["kind"] == "srp")
        companion = cargo.get("companion_srp") if cargo else None
        if (not prior or prior.get("naval_cargo") != row["group_id"] or prior["hex_key"] is not None
                or (after is None) != (cargo is None or split) or lost == capacity and cargo is not None
                or to_fraction(loss["sp"]) != to_fraction(item["sp"]) - embarked_points(cargo)):
            raise ValueError("The cargo damage must match the embarked load and surviving transport.")
        if after and ({**item, "sp": cargo.get("sp")} != {key: value for key, value in cargo.items() if key != "companion_srp"}
                      or not 0 < to_fraction(cargo["sp"]) < to_fraction(item["sp"])
                      or after.get("active_face") == prior.get("active_face")
                      or any(prior.get(key) != after.get(key) for key in prior.keys() | after.keys()
                             if key not in ("active_face", "face_assignment", "image_path"))):
            raise ValueError("A surviving embarked unit must keep its identity on a reduced face.")
        if split or companion:
            validate_srp_split(item, cargo if split else companion, cargo["sp"] if companion else 0)
        expected[uid] = after
        return cargo

    for step in range(lost):
        lose_lift_step(remaining, capacity - step, digit, ground_loss)
    if (next(rolls, None) is not None or next(losses, None) is not None or remaining != review["remaining"]
            or expected != {uid: change["after"] for uid, change in recorded.items()}):
        raise ValueError("The cargo and casualty ledger must match the recorded transport losses.")
    return remaining


def validate_encounter_result(row, changes, validate_srp_split):
    from rules.initial_phase import convoy_protection_points

    operation = row["operation"]
    before, after = row["before_patrol"], row["after_patrol"]
    group, updated = row["before_group"], row["after_group"]
    remaining = list(group["members"])
    if "winter_line" in row:
        winter = row["winter_line"]
        if (type(winter) is not bool or operation not in ("spot", "detect", "attack")
                or operation == "detect" and row["drms"].get("winter_line") is not winter
                or operation == "spot" and "winter_line" in row["drms"]):
            raise ValueError("The W-line spotting penalty applies to detection of the SSF.")
    protection = row.get("convoy_air_asw")
    if protection is not None and (operation not in ("detect", "asw") or not isinstance(protection, dict)
                                   or not protection or "Convoy" not in group["kind"] or group["port"]):
        raise ValueError("Escort aircraft contribute ASW only to a convoy operating at sea.")
    if operation in ("detect", "asw"):
        review = row.get("escort_asw_points")
        if group.get("escort_groups") or protection:
            if (not isinstance(review, dict) or review.keys() - set(remaining)
                    or any(to_fraction(value) <= 0 for value in review.values())):
                raise ValueError("Record the active ship contributions for Escort/Support Group ASW.")
            air = {}
            for uid, profile in (protection or {}).items():
                if (not isinstance(uid, str) or not uid or not isinstance(profile, dict) or profile.get("ship") not in review):
                    raise ValueError("Record each assigned convoy aircraft and its carrier's ASW contribution.")
                ship = profile["ship"]
                air[ship] = air.get(ship, 0) + convoy_protection_points(profile)
            if any(points != to_fraction(review[ship]) for ship, points in air.items()):
                raise ValueError("Use the convoy aircraft strength to calculate the escort carrier contribution.")
            totals = escort_asw(group, {uid: to_fraction(value) for uid, value in review.items()})
            if (to_fraction(row["drms"]["asw"]) != to_fraction(totals["points"])
                    or row["drms"].get("escort_group", 0) != (totals["bonus"] if operation == "asw" else 0)):
                raise ValueError("Use the recorded Escort/Support Group ASW factors and attack modifier.")
        elif review is not None or "escort_group" in row["drms"]:
            raise ValueError("The Escort/Support Group modifier requires an active reviewed group.")
    updated_cargo = None
    if operation in ("spot", "detect", "asw", "shadow"):
        die = validate_roll(row.get("roll"))
        if die["roll_type"] != "1D10":
            raise ValueError("A submarine contact requires a D10.")
        if operation == "shadow":
            result = "S" if die["value"] >= 9 else "F*" if die["value"] >= 6 else "F"
        else:
            result = spotting_result(die["value"], operation, row["drms"])
        if row.get("result") != result:
            raise ValueError("The submarine contact result does not match the recorded die and modifiers.")
    expected_patrol = before
    partner = row.get("partner")
    expected_peer = partner["before"] if partner else None
    if "loss_uid" in row and (not partner or operation != "asw" or row["result"] == "F"
                               or row["loss_uid"] not in patrol_members(row)):
        raise ValueError("Record the owner's loss choice only for a paired submarine casualty.")
    if operation == "attack":
        torpedoes, victim, order = (row[field] for field in ("torpedoes", "victim", "order"))
        if "winter_line" in row:
            environment = row.get("torpedo_environment")
            if (not isinstance(environment, dict) or type(environment.get("reviewed")) is not int
                    or environment.get("sea") not in SEA_EFFECTS_DRM
                    or order["modifier"] != environment["reviewed"] + SEA_EFFECTS_DRM[environment["sea"]] - int(row["winter_line"])):
                raise ValueError("The SSF torpedo modifier must include the reviewed sea and W-line conditions.")
        multiplier = to_fraction(row.get("air_asw_multiplier", 1))
        if multiplier not in (1, Fraction(1, 2)):
            raise ValueError("An SSF forced under by Air ASW can fire only at its allowed strength.")
        factors = torpedo_factors(row["printed_torpedo"], before["mode"])
        defect = torpedo_defect(tuple(row["date"]), row["nation"], row["distance"], before["range"])
        if partner:
            evidence = row["partner_torpedo"]
            if torpedo_defect(tuple(row["date"]), evidence["nation"], evidence["distance"], expected_peer["range"]) != defect:
                raise ValueError("Both paired flotillas must use the same applicable torpedo defect.")
            factors += torpedo_factors(evidence["printed"], expected_peer["mode"])
            expected_peer = {**expected_peer, "attacks": expected_peer["attacks"] + 1}
        if "winter_line" in row:
            factors = sea_torpedo_factors(factors, environment["sea"])
        factors *= multiplier
        if (to_fraction(row["factors"]) != factors or row["defect"] != defect
                or type(order.get("attacks")) is not int or not 1 <= order["attacks"] <= factors):
            raise ValueError("The SSF torpedo plan must use its deployment rating and defect period.")
        rolls = {key: iter(torpedoes[key]) for key in ("strikes", "damage_rolls", "critical")}

        def replay(purpose):
            key = {"Naval torpedo strike": "strikes", "Naval torpedo damage": "damage_rolls",
                   "Naval torpedo critical hit": "critical"}[purpose]
            die = validate_roll(next(rolls[key], None))
            if die["roll_type"] != "1D10":
                raise ValueError("Resolve torpedoes with D10 rolls.")
            return die

        if torpedo_damage(order, victim["protection"], victim["code"], defect, replay) != torpedoes:
            raise ValueError("Recorded submarine damage does not match the torpedo rolls.")
        hits, target = torpedoes["hits"], row["target"]
        cargo_loss = victim["code"] == "NSP" and hits and group.get("cargo")
        if (target not in remaining or target in screened_escort_carriers(group) or (not changes if hits else bool(changes))
                or ("cargo_loss" in row) != bool(cargo_loss) or not cargo_loss and len(changes) > 1):
            raise ValueError("Record the torpedo target and its corresponding damage.")
        if hits:
            change = changes[0]
            old = change["before"]
            if victim["code"] == "NSP":
                damage = {**old, "nsp_losses": old.get("nsp_losses", 0) + hits} if hits < victim["lift"] else None
            else:
                damage = transit_counter_result(old, victim, hits)
            if change["unit_id"] != target or change["after"] != damage:
                raise ValueError("The torpedo target's snapshot does not match the damage.")
            if damage is None:
                remaining.remove(target)
            if cargo_loss:
                updated_cargo = validate_submarine_cargo_loss(row, changes[1:], hits, validate_srp_split)
        expected_patrol = {**before, "attacks": before["attacks"] + 1}
    elif operation == "asw":
        loss_uid = row.get("loss_uid", row["uid"])
        submarine = next((change for change in changes if change["unit_id"] == loss_uid), None)
        escorts = [change for change in changes if change is not submarine]
        if review is not None and set(review) != {change["unit_id"] for change in escorts}:
            raise ValueError("Only escorts contributing to the attack expend ASW ammunition.")
        if not escorts or any(change["unit_id"] not in remaining or change["after"] != {
                **change["before"], "naval_asw_spent": change["before"].get("naval_asw_spent", 0) + 1}
                for change in escorts):
            raise ValueError("Naval ASW must expend its escorts' recorded ammunition.")
        if bool(submarine) != (row["result"] != "F"):
            raise ValueError("The submarine loss must match the naval ASW result.")
        if submarine and partner:
            casualty = before if loss_uid == row["uid"] else expected_peer
            if "loss_uid" not in row or submarine["after"] is not None or submarine["before"]["hex_key"] != tuple(casualty["site"]):
                raise ValueError("Remove the owner's chosen reduced flotilla from its station.")
            if loss_uid == row["uid"]:
                expected_patrol = None
            else:
                expected_peer = None
        elif submarine:
            if bool(submarine["after"]) != (not before["reduced"]) or bool(after) != bool(submarine["after"]):
                raise ValueError("Reduce the full-strength flotilla or eliminate the reduced flotilla.")
            expected_patrol = {**before, "reduced": True, "site": after["site"], "zone": after["zone"]} if after else None
            if expected_patrol and (tuple(after["site"]) != submarine["after"]["hex_key"]
                                    or submarine["before"]["active_face"] == submarine["after"]["active_face"]):
                raise ValueError("A surviving submarine needs its reduced face at the recorded patrol anchor.")
    elif changes:
        raise ValueError("A spotting or contact decision cannot change counter snapshots.")
    expected_group = {**group, "members": remaining}
    if updated_cargo is not None:
        expected_group["cargo"] = updated_cargo
    cost = int(operation == "asw" or operation == "detect" and row.get("spend_sma") is True)
    if cost:
        if fuel_available(group) < cost:
            raise ValueError("This ASW operation requires available SMA.")
        expected_group = with_fuel(expected_group, fuel_available(group) - cost)
    if after != expected_patrol or updated != expected_group or partner and partner["after"] != expected_peer:
        raise ValueError("The result must match the submarine patrol and the surface task-group state.")
