"""Air-to-air formations under R16a 11.B–C and C16 pp5, 12 and 26."""
from fractions import Fraction

from rules.air_defense import FIGHTER_CODES, air_to_air_result
from rules.air_operations import u3_atac_modifier
from rules.dice import validate_roll
from rules.foundations import ceil_whole, floor_whole, to_fraction
from rules.sides import nationality_key


ROLES = ("escorts", "superiority", "destroyers")
CHOICES = ("escort_bypass", "destroyer_bypass", "jettison", "gci", "withheld", "drop_tanks")
RETURNS = {"R", "R*"}
NIGHT_RANGES = {
    "Europe": (45, 41, 36, 31, 27, 25, 27, 31, 36, 41, 45, 47),
    "Black Sea": (39, 38, 36, 34, 32, 31, 32, 34, 36, 38, 39, 41),
    "Arctic and Sub-Arctic": (66, 41, 36, 28, 18, 0, 18, 28, 36, 41, 66, 90),
    "High Arctic": (None, 49, 36, 24, 10, 0, 0, 24, 36, 45, 90, None),
}
NIGHT_BOMBING = {
    "british commonwealth": (10, 15, 30, 35, 40, 50, 55), "united states": (None, None, 30, 30, 35, 45, 55),
    "germany": (60, 60, 60, 50, 40, 30, 20), "france": (10, 15, 15, 15, None, None, None),
    "free allied": (None, 15, 30, 35, 40, 50, 55), "japan": (10, 15, 30, 30, 20, 10, 10),
    "italy": (None, 15, 30, 30, 20, None, None), "soviet union": (10,) * 7,
}


def night_bombing_accuracy(nationality, service, kind, year, *, cas=False):
    nation = nationality_key(nationality)
    if cas and nation == "germany" and kind == "NA" and service.strip().casefold() == "luftwaffe":
        return Fraction(1)
    if nation in ("united kingdom", "great britain", "britain", "canada", "australia", "new zealand", "south africa", "india", "british india"):
        nation = "british commonwealth"
    elif nation in ("united states of america", "usa", "u.s.a."):
        nation = "united states"
    elif nation in ("ussr", "soviet"):
        nation = "soviet union"
    elif nation == "vichy france":
        nation = "france"
    elif nation in ("free france", "free allied"):
        nation = "free allied"
    if not 1939 <= year <= 1945:
        raise ValueError("Review the night bombing year against C16 p. 27.")
    # Finland is expressly not an Axis ally in Barbarossa (17.C.4.j.iii).
    major_allies = {"romania", "hungary", "bulgaria", "slovakia", "croatia"}
    effect = NIGHT_BOMBING.get(nation, (10 if nation in major_allies else 5,) * 7)[year - 1939]
    if effect is None:
        raise ValueError("C16 has no night bombing accuracy for this nationality and year.")
    return Fraction(effect, 100)


def night_cas_accuracy(nationality, service, kind, year):
    return night_bombing_accuracy(nationality, service, kind, year, cas=True)


def validate_formation(plan, mission_ids):
    if not isinstance(plan, dict):
        raise ValueError("Record the air-combat formation.")
    for name in (*ROLES, *CHOICES):
        values = plan.get(name, [])
        if (not isinstance(values, list) or any(not isinstance(uid, str) or not uid for uid in values)
                or len(set(values)) != len(values)):
            raise ValueError("Each formation order must list distinct aircraft.")
    groups = {name: set(plan.get(name, [])) for name in (*ROLES, *CHOICES)}
    participants = set(mission_ids)
    for name in ROLES:
        if participants & groups[name]:
            raise ValueError("An aircraft can have only one role in an air combat formation.")
        participants.update(groups[name])
    if (groups["escort_bypass"] - (groups["escorts"] | groups["jettison"])
            or groups["destroyer_bypass"] - groups["destroyers"] or groups["jettison"] - set(mission_ids)
            or groups["gci"] - (groups["superiority"] | groups["destroyers"])
            or groups["drop_tanks"] - participants
            or groups["withheld"] - groups["escorts"]
            or any(type(plan.get(key, False)) is not bool for key in ("night", "ordered", "cancelled", "include_hf", "single_pairs"))):
        raise ValueError("The bypass, reserve, jettison and GCI orders must match the selected roles.")
    if plan.get("night") and (groups["escorts"] or groups["jettison"]):
        raise ValueError("Night missions do not fly with escorts.")
    if "night_region" in plan and plan["night_region"] not in NIGHT_RANGES:
        raise ValueError("Select the applicable C16 night operation region.")
    for field in ("acev", "drms"):
        values = plan.get(field, {})
        if (not isinstance(values, dict) or set(values) - participants
                or any(type(value) is not int for value in values.values())):
            raise ValueError("Use whole-number reviewed modifiers for participating aircraft.")
    replies = plan.get("replies", {})
    if (not isinstance(replies, dict) or set(replies) - participants
            or any(not isinstance(uid, str) or uid not in participants or uid == source for source, uid in replies.items())):
        raise ValueError("Select a participating opponent for each preferred reply.")
    if "mission_order" in plan and (not isinstance(plan["mission_order"], list)
                                   or any(not isinstance(uid, str) for uid in plan["mission_order"])
                                   or len(plan["mission_order"]) != len(mission_ids)
                                   or set(plan["mission_order"]) != set(mission_ids)):
        raise ValueError("The pairing order must contain every committed mission aircraft once.")
    return groups


def surviving_formation(plan, removed):
    updated = {key: [uid for uid in plan[key] if uid not in removed]
               for key in (*ROLES, *CHOICES, "mission_order") if key in plan}
    for field in ("acev", "drms", "replies"):
        if field in plan:
            updated[field] = {uid: value for uid, value in plan[field].items()
                              if uid not in removed and (field != "replies" or value not in removed)}
    return {**plan, **updated}


class AirEngagement:
    def __init__(self, mission, plan, profiles, roll, *, return_fire=False, attack_drm=0, reply_drm=0):
        self.groups = validate_formation(plan, mission)
        self.plan, self.profiles, self.roll = plan, profiles, roll
        self.bombers = [uid for uid in plan.get("mission_order", mission) if uid not in self.groups["jettison"]]
        self.escorts = [*plan.get("escorts", []), *(uid for uid in mission if uid in self.groups["jettison"])]
        self.attackers = [*plan.get("superiority", []), *plan.get("destroyers", [])]
        self.defenders = [*mission, *plan.get("escorts", [])]
        self.night, self.return_fire = plan.get("night", False), return_fire
        self.attack_drm, self.reply_drm = attack_drm, reply_drm
        if set(profiles) != set(self.attackers + self.defenders) or not self.defenders:
            raise ValueError("Record the reviewed ratings of each aircraft in the formation.")
        if type(return_fire) is not bool or type(attack_drm) is not int or type(reply_drm) is not int:
            raise ValueError("Record valid formation fire settings.")
        self.steps = {uid: profile["steps"] for uid, profile in profiles.items()}
        self.returned = {}
        self.engagements, self.dice = [], []
        for uid, profile in profiles.items():
            current = self.rating(uid)
            if (type(profile["steps"]) is not int or profile["steps"] not in (1, 2)
                    or not isinstance(current["kind"], str) or not current["kind"]
                    or not isinstance(current["code"], str) or type(profile["distance"]) is not int
                    or type(profile["acev"]) is not int or type(profile.get("bombs", False)) is not bool
                    or type(profile.get("u3", False)) is not bool
                    or type(profile.get("fatigued", False)) is not bool
                    or profile.get("fatigued") and uid not in self.escorts
                    or not 0 <= profile["distance"] <= 2 * to_fraction(profile["range"])):
                raise ValueError("Review each participating face, squadron count and range.")
            if uid in self.attackers + self.escorts and current["kind"] not in FIGHTER_CODES:
                raise ValueError("Only fighters can escort or initiate interception.")
            if self.night and (not current["kind"].startswith("N") or uid in self.attackers and current["kind"] not in ("NF", "NHF")):
                raise ValueError("A night contact needs night mission aircraft and NF or NHF interceptors.")
            if uid in self.groups["gci"] and profile["distance"] * 4 > to_fraction(profile["range"]):
                raise ValueError("Ground-controlled interception doubles attack only at Short Range.")
            if uid in self.groups["drop_tanks"] and (current["kind"] not in FIGHTER_CODES or "D" not in current["code"]
                    or not to_fraction(profile["range"]) < profile["distance"] <= to_fraction(profile["range"]) * Fraction(3, 2)):
                raise ValueError("Use drop tanks with a Code D fighter at Extended Range.")
        fighters = lambda uid: self.rating(uid)["kind"] in FIGHTER_CODES and "HF" not in self.rating(uid)["kind"]
        allow_heavy = plan.get("include_hf") and not any(fighters(uid) for uid in self.defenders)
        count = sum(self.steps[uid] for uid in self.attackers if fighters(uid) or allow_heavy)
        self.ratio = min(2, max(0, count // sum(self.steps[uid] for uid in self.defenders) - 1))

    def rating(self, uid):
        profile = self.profiles[uid]
        face = profile["face"] if self.steps[uid] == profile["steps"] else profile.get("reduced")
        if face is None:
            raise ValueError("Review both faces before a reduced aircraft fights again.")
        return face

    def die(self, kind, purpose):
        die = validate_roll(self.roll(kind, purpose))
        if die["roll_type"] != kind or die["purpose"] != purpose:
            raise ValueError("Replay the recorded air combat rolls in order.")
        self.dice.append(die)
        return die["value"]

    def draw(self, pool, purpose):
        if len(pool) == 1:
            return pool[0]
        span = 100 if len(pool) <= 100 else 10000
        if len(pool) > span:
            raise ValueError("Review a formation larger than 10,000 counters manually.")
        while True:
            value = self.die("percentile", purpose) - 1
            if span > 100:
                value = value * 100 + self.die("percentile", purpose) - 1
            if value < span - span % len(pool):
                return pool[value % len(pool)]

    def order(self, group):
        if self.plan.get("ordered"):
            return list(group)
        pool, ordered = list(group), []
        while pool:
            item = self.draw(pool, "ATAC pairing")
            ordered.append(item)
            pool.remove(item)
        return ordered

    def shot(self, source, target, modifier):
        profile, rating, foe = self.profiles[source], self.rating(source), self.rating(target)
        attack, defense = to_fraction(rating["attack"]), to_fraction(foe["defense"])
        interceptor = source in self.attackers
        extended = lambda item: (to_fraction(item["range"]) < item["distance"] <= to_fraction(item["range"]) * Fraction(3, 2)
                                 and item.get("extended", True))
        enemy_profile = self.profiles[target]
        if "B" in rating["code"] and extended(profile):
            attack = floor_whole(attack / 2)
        if "B" in foe["code"] and extended(enemy_profile):
            defense = floor_whole(defense / 2)
        if rating["kind"] in FIGHTER_CODES:
            distance, reach = profile["distance"], to_fraction(profile["range"])
            if source in self.groups["gci"]:
                attack *= 2
            elif extended(profile) and source not in self.groups["drop_tanks"]:
                attack = max(1, ceil_whole(attack * Fraction(3, 4)))
            elif distance > reach and not extended(profile) and source in self.escorts:
                attack = max(1, floor_whole(attack / 2))
            if source in self.bombers and profile.get("bombs") and not self.plan.get("cancelled"):
                attack = ceil_whole(attack / 2)
        if self.night and "B" not in rating["code"] and (not interceptor or "R" not in rating["code"]):
            attack = ceil_whole(attack / 2)
        if profile.get("fatigued"):
            attack = floor_whole(attack / 2)
        if enemy_profile.get("fatigued"):
            defense = floor_whole(defense / 2)
        delta = self.plan.get("acev", {})
        source_default = profile["acev"] + int(bool(profile.get("versus_soviet") and enemy_profile.get("soviet")))
        target_default = enemy_profile["acev"] + int(bool(enemy_profile.get("versus_soviet") and profile.get("soviet")))
        attacker_acev, target_acev = delta.get(source, source_default), delta.get(target, target_default)
        modifier += attacker_acev - target_acev
        modifier += u3_atac_modifier(attacker_acev if profile.get("u3") else None,
                                      target_acev if self.profiles[target].get("u3") else None)
        modifier += self.plan.get("drms", {}).get(source, 0)
        modifier += (self.attack_drm + self.ratio) if interceptor else self.reply_drm
        modifier += 2 * rating["kind"].startswith("J") - rating["kind"].startswith("RF") - foe["kind"].startswith("RF")
        modifier -= int(source in self.groups["drop_tanks"])
        if "H" in foe["code"] and (foe["code"] == "H" or enemy_profile.get("recon")) and "H" not in rating["code"]:
            modifier -= 2
        strength = floor_whole(attack - defense)
        face = self.die("1D10", "ATAC fire")
        return {"source": source, "target": target, "strength": strength, "modifier": modifier,
                "die": face, "result": air_to_air_result(strength, face, modifier)["result"]}

    def active(self, group):
        return [uid for uid in group if self.steps[uid] and uid not in self.returned]

    def engage(self, stage, left, right, bypass=()):
        if not left or not right:
            return set()
        left, right = self.order(left), self.order(right)
        if stage == 3 and len(right) > len(left):
            right, reserves = right[:len(left)], right[len(left):]
        else:
            reserves = []
        count = min(len(left), len(right)) if self.plan.get("single_pairs") and stage < 3 else max(len(left), len(right))
        pairs = [(left[i % len(left)], right[i % len(right)]) for i in range(count)]
        foes = {uid: [] for uid in [*(a for a, _ in pairs), *(b for _, b in pairs)]}
        for a, b in pairs:
            foes[a].append(b)
            foes[b].append(a)
        cover = {}
        if not self.night:
            for uid in reserves:
                if self.rating(uid)["kind"] in ("B", "HB"):
                    possible = [a for a, b in pairs if self.rating(b)["kind"] in ("B", "HB")]
                    if possible:
                        cover.setdefault(min(possible, key=lambda key: len(cover.get(key, []))), []).append(uid)
        shots = []
        for uid, opponents in foes.items():
            if uid in bypass:
                continue
            if stage == 3 and uid in right and not (self.return_fire or self.rating(uid)["kind"] in FIGHTER_CODES):
                continue
            preferred = self.plan.get("replies", {}).get(uid)
            target = preferred if preferred in opponents else opponents[0]
            bomber = target if uid in left else uid
            fighter = uid if uid in left else target
            outnumbered = (stage == 3 and self.rating(bomber)["kind"].lstrip("N") in ("B", "HB")
                           and sum(self.steps[b] for b in [bomber, *cover.get(fighter, [])]) >= 2 * self.steps[fighter])
            modifier = 3 if target in bypass else 0
            modifier += (1 if uid in right else -1) if outnumbered else 0
            shots.append(self.shot(uid, target, modifier))
        # Both sides fire with their opening ratings. Apply losses and returns together.
        losses, secondary = {}, []
        for shot in shots:
            uid, outcome = shot["target"], shot["result"]
            if outcome[0].isdigit():
                losses[uid] = losses.get(uid, 0) + int(outcome[0])
            elif outcome in RETURNS and self.returned.get(uid) != "R":
                self.returned[uid] = outcome
        for uid, loss in losses.items():
            self.steps[uid] = max(0, self.steps[uid] - loss)
        for shot in shots:
            uid, opponent = shot["target"], shot["source"]
            if shot["result"] != "2R" or uid in secondary:
                continue
            secondary.append(uid)
            own_force = self.attackers if uid in self.attackers else self.defenders
            kind = self.profiles[uid]["face"]["kind"]
            pool = [other for other in self.active(own_force) if self.rating(other)["kind"] == kind]
            paired = [other for other in pool if other in foes[opponent]]
            if pool:
                self.returned[self.draw(paired or pool, "ATAC secondary return")] = "R"
        self.engagements.append({"stage": stage, "pairs": [list(pair) for pair in pairs], "cover": cover, "shots": shots})
        return set(foes)

    def resolve(self):
        superiority, destroyers = (self.plan.get(role, []) for role in ("superiority", "destroyers"))
        escorts = [uid for uid in self.escorts if uid not in self.groups["withheld"]]
        first = self.engage(1, superiority, escorts, self.groups["escort_bypass"])
        pursuing = [uid for uid in self.active(escorts) if uid not in first or uid in self.groups["escort_bypass"]]
        second = self.engage(2, self.active(destroyers), pursuing, self.groups["destroyer_bypass"])
        incoming = [uid for uid in self.active(destroyers) if uid not in second or uid in self.groups["destroyer_bypass"]]
        self.engage(3, incoming, self.active(self.bombers))
        outcomes = {uid: {"steps": steps, "return": self.returned.get(uid) if steps else None,
                          "delivery": bool(steps and uid in self.bombers and not self.plan.get("cancelled"))}
                    for uid, steps in self.steps.items()}
        return {"ratio": self.ratio, "engagements": self.engagements, "dice": self.dice, "outcomes": outcomes}


def replay_engagement(record, mission):
    rolls = iter(record["result"]["dice"])

    def replay(_kind, _purpose):
        return next(rolls, None)

    result = AirEngagement(mission, record["plan"], record["profiles"], replay, **record["fire"]).resolve()
    if result != record["result"] or next(rolls, None) is not None:
        raise ValueError("The saved formation outcome must match the combat orders and dice.")
    return result["outcomes"]


def formation_loss_disposition(row, uid):
    formation = (row.get("defense") or {}).get("formation")
    if not formation or not formation.get("territory"):
        return None
    side = formation.get("sides", {}).get(uid)
    if side:
        return "EFT" if side == formation["territory"] else "EHT"
    return None


def night_formation(defense, *, resolved=False):
    formation = (defense or {}).get("formation") or {}
    return bool((formation.get("plan", {}) if resolved else formation).get("night"))
