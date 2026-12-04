"""Naval National Intelligence Means, R16a 9.I.11 and C16 p20."""
from rules.naval_combat import naval_success
from rules.submarine_patrol import patrol_updates
from rules.turn_sequence import current_substep, phasing_side

NIM_PHASE = "initial_administration"
NIM_AGENCIES = {
    "western_allies": ("Western Allies vs. European Axis", "allied", (2, 1, 2, 3)),
    "ussr": ("USSR vs. European Axis", "allied", (-3, 3, 3, 3)),
    "germany": ("Germany vs. Allies", "axis", (2, 2, 2, 1)),
}
NIM_KINDS = {"task_force": "Task force", "convoy": "Convoy", "submarine": "Submarine flotilla"}
NIM_SUBMARINE_ALLOWANCES = {"western_allies": (1, 1, 2), "ussr": (0, 0, 1), "germany": (0, 0, 0)}
NIM_ALLOWANCES = {
    "western_allies": ((1, 0), (1, 1), (2, "all")),
    "ussr": ((0, 0), (0, 0), (1, 0)),
    "germany": ((1, 1), (1, 1), (1, 1)),
}


def nim_result(agency, side, year, month, value):
    if (not isinstance(agency, str) or agency not in NIM_AGENCIES or NIM_AGENCIES[agency][1] != side
            or type(year) is not int or not 1941 <= year <= 1943 or type(month) is not int or not 1 <= month <= 12
            or type(value) is not int or not 1 <= value <= 10):
        raise ValueError("Choose an eligible national intelligence row for this side and date.")
    allowance = dict(zip(("task_force", "convoy"), NIM_ALLOWANCES[agency][year - 1941]))
    if not any(allowance.values()):
        raise ValueError("This chart row has no surface contacts on the current date.")
    column = 0 if year == 1941 else 3 if year == 1943 else 1 + int(month > 6)
    drm = NIM_AGENCIES[agency][2][column]
    result = naval_success(value, drm)
    return {"drm": drm, "result": result, "allowance": allowance if result == "S" else dict.fromkeys(allowance, 0)}


def nim_submarine_allowance(agency, year, result):
    """C16 p20, National Intelligence Means Spotting Table."""
    return NIM_SUBMARINE_ALLOWANCES[agency][year - 1941] if result == "S" else 0


def nim_quota(search, category):
    return search.get("submarine_allowance", 0) if category == "submarine" else search["allowance"][category]


def nim_kind(group):
    if "Convoy" in group["kind"]:
        return "convoy"
    if "Task Force" in group["kind"] or "Battle Group" in group["kind"]:
        return "task_force"
    return None


def _turn_number(window):
    return window[0] * 2 + window[1]


class NavalIntelligenceContacts:
    """Replays chart results, assignments and port-watch decisions."""

    def __init__(self, entries=()):
        self.searches, self.contacts, self.watches, self.departures = {}, {}, {}, {}
        self.attempts, self.used, self.expired = set(), {}, set()
        self.submarine_contacts = {}
        for entry in entries:
            self.apply(entry)

    def active(self, search_id, window):
        search = self.searches.get(search_id)
        return (search is not None and search_id not in self.expired
                and 0 <= _turn_number(window) - _turn_number(search["window"]) <= 1)

    def spotted(self, window, side, group):
        return self.active(self.contacts.get((side, group)), window)

    def submarine_contact(self, window, side, members):
        """Return active intelligence against any member of the current patrol."""
        search_ids = {self.submarine_contacts.get((side, uid)) for uid in members}
        return min((uid for uid in search_ids if self.active(uid, window)), default=None)

    def watches_for(self, group, window):
        leg = self.departures.get(group)
        if not leg or leg["window"] != window:
            return {}
        return {uid: watch for uid, watch in self.watches.items()
                if self.active(watch["search_id"], window) and watch["side"] != leg["side"]
                and watch["site"] == leg["before_group"]["site"] and watch["category"] == nim_kind(leg["after_group"])}

    def apply(self, entry):
        kind, row = entry["kind"], entry.get("payload")
        if kind == "naval_nim":
            key = tuple(row["window"]), row["agency"]
            if key in self.attempts:
                raise ValueError("That intelligence service has already rolled this Initial Phase.")
            self.attempts.add(key)
            self.searches[entry["action_id"]] = row
        elif kind == "nim_contact":
            self.assign(entry["action_id"], row)
        elif kind in ("submarine_patrol", "air_asw"):
            for uid, _, after in patrol_updates(row):
                if not after or not after["active"] or row["operation"] == "deploy":
                    for side in ("axis", "allied"):
                        self.submarine_contacts.pop((side, uid), None)
        elif kind == "naval_task_group":
            group, before = row["group_id"], row["before_group"]
            self.departures.pop(group, None)
            if before and before["port"] and not row["after_group"]["port"]:
                self.departures[group] = row
        elif kind in ("naval_reorganize", "naval_division_split"):
            prior = row["before_groups"]
            inherited = sorted(((side, search) for (side, group), search in self.contacts.items()
                                if group in prior and self.active(search, row["window"])),
                               key=lambda pair: _turn_number(self.searches[pair[1]]["window"]))
            self.contacts = {key: value for key, value in self.contacts.items() if key[1] not in prior}
            for group in prior:
                self.departures.pop(group, None)
            for group in row["after_groups"]:
                self.contacts.update({(side, group): search for side, search in inherited})
        elif kind in ("naval_transit", "convoy_engagement"):
            for group in row["groups"]:
                self.departures.pop(group, None)
        elif kind == "naval_gunfire":
            self.departures.pop(row["group_id"], None)
        elif kind == "turn_advance":
            before, after = row["before_turn"], row["after_turn"]
            if current_substep(before)["substep_id"] == "end_player_turn":
                side = phasing_side(before)
                self.expired.update(uid for uid, search in self.searches.items() if search["side"] != side)
            if not after["at_game_turn_start"] and current_substep(after)["substep_id"] == "initial_supply_and_events":
                side = phasing_side(after)
                self.expired.update(uid for uid, search in self.searches.items() if search["side"] == side)

    def assign(self, action_id, row):
        search_id, window, category = row["search_id"], row["window"], row["category"]
        search = self.searches.get(search_id)
        if not self.active(search_id, window) or row["side"] != search["side"]:
            raise ValueError("An intelligence assignment requires an active search by the observing side.")
        group, operation = row.get("group_id"), row["operation"]
        if group is not None and self.spotted(window, row["side"], group):
            raise ValueError("Naval intelligence has already spotted this group.")
        if operation == "submarine" and self.submarine_contact(window, row["side"], row["patrol"]):
            raise ValueError("Naval intelligence has already spotted this submarine patrol.")
        if operation == "departing":
            watch_id = row["watch_id"]
            watch = self.watches_for(group, window).get(watch_id)
            if not watch or (watch["search_id"], watch["category"], watch["site"]) != (search_id, category, row["site"]):
                raise ValueError("Choose a newly departing group that matches this active port watch.")
            self.watches.pop(watch_id)
        else:
            quota = nim_quota(search, category)
            key = search_id, category
            used = self.used.get(key, 0)
            if search["window"] != window or quota != "all" and used >= quota:
                raise ValueError("The Initial Phase allowance for this type of intelligence contact is exhausted.")
            if operation == "port":
                if any(watch["search_id"] == search_id and watch["category"] == category
                       and (quota == "all" or watch["site"] == row["site"]) for watch in self.watches.values()):
                    raise ValueError("This search already has a port watch for that allowance.")
                self.watches[action_id] = row
            self.used[key] = used + 1
        if group is not None:
            self.contacts[row["side"], group] = search_id
        elif operation == "submarine":
            for uid in row["patrol"]:
                self.submarine_contacts[row["side"], uid] = search_id
