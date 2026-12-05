"""R16a 13.D and 13.M.5, printed pp87 and 91 / PDF pp89 and 93."""
from fractions import Fraction
from math import ceil, lcm

from rules.dice import validate_roll
from rules.foundations import to_fraction
from rules.naval_cargo import convoy_load, embarked_points
from rules.naval_combat import damage_adjusted_gunnery, fall_of_shot_fuel, naval_success, transit_weather_effects
from rules.naval_night import night_check
from rules.naval_task_groups import surface_tactical_speed


def scatter_losses(gunnery, rounds, evaded, night, radar):
    gunnery = to_fraction(gunnery)
    if (gunnery < 0 or type(rounds) is not int or not 0 <= rounds <= 4
            or any(type(flag) is not bool for flag in (evaded, night, radar)) or (evaded and rounds)):
        raise ValueError("Review the attacking gunnery, screening rounds and escort outcome.")
    losses = gunnery * Fraction(50 if evaded else 20 - 5 * rounds, 100)
    return ceil(losses / (2 if night and not radar else 1))


def scatter_gunnery(profiles):
    """R16a 13.D.1.a, 13.M.1 and 13.N.2. Total effective fleet gunnery."""
    if not isinstance(profiles, dict) or any(not isinstance(profile, dict) for profile in profiles.values()):
        raise ValueError("Record the attacking ships' gunnery evidence.")
    return {uid: damage_adjusted_gunnery(profile, profile.get("protection"))
            * (Fraction(1, 5) if profile["ngs_spent"] else 1) for uid, profile in profiles.items()}


def scattering_light(order, month, zone, roll):
    if (not isinstance(order, dict) or order.get("mode") not in ("default", "attempt", "reviewed")
            or any(type(order.get(key)) is not bool for key in ("night", "radar", "nnct"))
            or type(order.get("polar_modifier")) is not int or type(month) is not int or not 1 <= month <= 12):
        raise ValueError("Review the convoy's light conditions, radar, and night training.")
    if order["mode"] == "reviewed":
        die, active = None, order["night"]
    else:
        die, active = night_check(order["mode"] == "attempt", month, zone, order["polar_modifier"], roll)
    return {"order": order, "month": month, "zone": zone, "roll": die, "active": active,
            "exempt": order["radar"] or order["nnct"]}


def escort_evasion(speeds, source, convoy, lift, sea, modifier, die, *, individual_fuel=False):
    """R16a 13.C and 13.D.1.d use the slowest escort, ignoring the transported NSPs."""
    if type(modifier) is not int or not isinstance(speeds, list) or len(speeds) != 2:
        raise ValueError("Record reviewed evasion modifiers and the escort and attacker speeds.")
    expected = [set(source["members"]), set(convoy["members"]) - set(lift)]
    limits = []
    for manifest, members, group in zip(speeds, expected, (source, convoy)):
        if not members or not isinstance(manifest, dict) or set(manifest) != members:
            raise ValueError("Escort evasion needs the attacker's ships and at least one reviewed escort.")
        ratings = {uid: {"speed": to_fraction(value), "fuel_speed_by_ship": individual_fuel}
                   for uid, value in manifest.items()}
        if any(rating["speed"] < 0 for rating in ratings.values()):
            raise ValueError("Record nonnegative damage-adjusted naval speeds.")
        limits.append(surface_tactical_speed(group, ratings, members))
    difference = limits[1] - limits[0]
    _, weather_bonus = transit_weather_effects(None, sea)
    return {"speed_drm": str(difference), "result": naval_success(die, modifier + difference + weather_bonus)}


def scattered_group_fuel(source, target, remaining, cargo, combat_cost, *, individual_fuel=False):
    after_source = {**source, "fuel": source["fuel"] - combat_cost}
    after_convoy = {**target, "cargo": cargo, "members": [uid for uid in target["members"] if remaining.get(uid, 1)]}
    if individual_fuel:
        if combat_cost:
            after_source = fall_of_shot_fuel(source, after_source, combat_cost, ())
        if after_convoy["members"] != target["members"]:
            after_convoy = fall_of_shot_fuel(target, after_convoy, 0, ())
    return [after_source, after_convoy]


def weighted_draw(weights, digit):
    """Draw in sorted order so campaign JSON key ordering cannot change the result."""
    denominator = lcm(*(weight.denominator for weight in weights.values()))
    slots = [(key, int(weight * denominator)) for key, weight in sorted(weights.items()) if weight > 0]
    size = sum(count for _, count in slots)
    if size == 1:
        return slots[0][0]
    digits = len(str(size - 1))
    limit = 10 ** digits
    value = limit
    while value >= limit - limit % size:
        value = 0
        for _ in range(digits):
            value = value * 10 + digit()
    value %= size
    for key, count in slots:
        if value < count:
            return key
        value -= count


def scatter_manifest(lift, cargo, count, digit, ground_loss):
    remaining = dict(lift)
    cargo = dict(cargo)
    capacity = sum(lift.values())
    for _ in range(min(count, capacity)):
        ship = weighted_draw({uid: Fraction(points) for uid, points in remaining.items()}, digit)
        remaining[ship] -= 1
        lose_lift_step(cargo, capacity, digit, ground_loss)
        capacity -= 1
    return remaining, cargo


def lose_lift_step(cargo, capacity, digit, ground_loss):
    weights = {ref: convoy_load(item)[0] for ref, item in cargo.items()}
    spare = capacity - sum(weights.values())
    if spare < 0 or capacity < 1:
        raise ValueError("The manifest exceeds its recorded lift before the loss.")
    if spare:
        weights[""] = spare
    if selected := weighted_draw(weights, digit):
        lose_cargo(cargo, selected, ground_loss)
    while sum(convoy_load(item)[0] for item in cargo.values()) > capacity - 1:
        selected = weighted_draw({ref: convoy_load(item)[0] for ref, item in cargo.items()}, digit)
        lose_cargo(cargo, selected, ground_loss)


def lose_cargo(cargo, key, ground_loss):
    item = cargo[key]
    if item["kind"] == "unit":
        result = ground_loss(item)
        if result and (companion := result.get("companion_srp")):
            cargo[f"{key}:srp"] = companion
            result = {field: value for field, value in result.items() if field != "companion_srp"}
    elif item["kind"] == "srp":
        points = to_fraction(item["sp"]) - 1
        result = {**item, "sp": str(points)} if points > 0 else None
    elif item["kind"] in ("fuel", "base_stores"):
        field, loss = ("fuel_points", 30) if item["kind"] == "fuel" else ("nsp", 1)
        amount = to_fraction(item[field]) - loss
        result = {**item, field: str(amount) if field == "fuel_points" else int(amount)} if amount > 0 else None
    else:
        gsp, thirds = to_fraction(item["gsp"]), item["lp_thirds"]
        if gsp:
            gsp = max(0, gsp - 4)
        else:
            thirds -= 1
        result = {**item, "gsp": str(gsp), "lp_thirds": thirds} if gsp or thirds else None
    if result is None:
        del cargo[key]
    else:
        cargo[key] = result


def validate_convoy_lift_losses(group_id, cargo_manifest, capacity, lost, cargo_rolls, ground_losses,
                                changes, recorded_cargo, validate_srp_split):
    """Replay randomized cargo losses under R16a 13.M.5."""
    remaining = dict(cargo_manifest)
    rolls, losses = iter(cargo_rolls), iter(ground_losses)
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
        if (not prior or prior.get("naval_cargo") != group_id or prior["hex_key"] is not None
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
    if (next(rolls, None) is not None or next(losses, None) is not None or remaining != recorded_cargo
            or expected != {uid: change["after"] for uid, change in recorded.items()}):
        raise ValueError("The cargo and casualty ledger must match the recorded transport losses.")
    return remaining
