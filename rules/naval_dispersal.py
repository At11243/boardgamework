"""Opening dispositions for Extended Search forces, R16a 13.F.1.a."""

from rules.foundations import to_fraction
from rules.naval_combat import naval_success
from rules.naval_service import MAGAZINE_CHARGES, ordnance_ships


NAVAL_DISPERSAL = "naval_dispersal"


def choose_excluded(members, count, roll):
    if (type(count) is not int or not 4 <= len(members) <= 100
            or count not in (len(members) // 4, (len(members) + 3) // 4)):
        raise ValueError("Review the whole-ship 25% allocation for this dispersed task force.")
    pool, selected, rolls = sorted(members), [], []
    while len(selected) < count:
        die = roll()
        rolls.append(die)
        index = die["value"] - 1
        if index < 100 - 100 % len(pool):
            selected.append(pool.pop(index % len(pool)))
    return selected, rolls


def speed(group, ratings, members):
    return min(to_fraction(ratings[uid]["speed"]) for uid in members) / (4 if group["fuel"] == 0 else 1)


def reserve_evasion(group, opposing, ratings, opponent_ratings, reserve, opponent, order, modifiers, roll):
    if type(order) is not int:
        raise ValueError("Review the reserve division's whole-number evasion modifier.")
    difference = speed(group, ratings, reserve) - speed(opposing, opponent_ratings, opponent)
    die = roll()
    value = die["value"]
    result = "S" if modifiers["winter"] and value == 10 else naval_success(
        value, order + difference + modifiers["weather"] + modifiers["efficiency"] + modifiers["night"]
        + 2 - 2 * modifiers["winter"])
    return {"modifier": order, "speed_drm": str(difference), "roll": die, "result": result}


def combat_manifests(groups, ordnance, unavailable):
    active = [{**group, "members": [uid for uid in group["members"] if uid not in excluded]}
              for group, excluded in zip(groups, unavailable)]
    return active, [{uid: manifest[uid] for uid in group["members"]} for group, manifest in zip(active, ordnance)]


def dispersed_arms(ratings, prior):
    armed = prior.get("armed") if prior else None
    if prior and prior.get("dispersal"):
        armed = [[uid for uid in old if uid in manifest] + [uid for uid in held if uid in manifest
                   and manifest[uid]["ammo"] < MAGAZINE_CHARGES]
                 for old, held, manifest in zip(armed, prior["dispersal"]["excluded"], ratings)]
    return ordnance_ships(ratings, armed)
