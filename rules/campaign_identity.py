"""Campaign identity and access under R16a 2.D, 2.F–H (printed pp8–9 / PDF pp10–11)."""

from copy import deepcopy
from dataclasses import dataclass

from rules.national_surrender import NATIONAL_SURRENDER
from rules.national_defection import FINNISH_DECISION
from rules.romanian_defection import ROMANIAN_DEFECTION
from rules.sides import ALLEGIANCES, SIDES, nationality_key, validate_roster


IDENTITY_REVIEW = "campaign_identity_review"
ACCESS_MODES = ("ground", "retreat", "air")


def validate_identity_review(row):
    if not isinstance(row, dict):
        raise ValueError("Invalid campaign identity ruling.")

    def has_text(value):
        return isinstance(value, str) and bool(value.strip())

    operation = row.get("operation")
    required = {"allegiance": ("nation",), "contingent": ("unit_id", "nation"),
                "access": ("nation",)}
    if not isinstance(operation, str) or operation not in required or any(not has_text(row.get(field))
                                        for field in (*required[operation], "source", "ruling")):
        raise ValueError("Identify the nation or counter and enter the governing source and ruling.")
    window = row.get("window")
    if (not isinstance(window, list) or len(window) != 2 or type(window[0]) is not int or window[0] < 1
            or type(window[1]) is not int or window[1] not in (-1, 0, 1)):
        raise ValueError("A campaign identity ruling requires its Game Turn and Player Turn.")
    if operation == "allegiance" and (row.get("side") not in ALLEGIANCES
            or (row.get("player_id") is not None and (row["side"] == "neutral" or not has_text(row["player_id"])))):
        raise ValueError("Choose Axis, Allied or neutral and an eligible controller if needed.")
    if operation == "access":
        key = row.get("key")
        if (row.get("mode") not in ACCESS_MODES or type(row.get("allowed")) is not bool
                or not isinstance(key, list) or len(key) != 4 or not all(has_text(x) for x in key[:2])
                or any(type(x) is not int for x in key[2:])):
            raise ValueError("Choose a playable hex, access mode and permission.")
    return deepcopy(row)


def identity_window(turn):
    return (turn["game_turn"], -1 if turn["at_game_turn_start"] else turn["player_turn_index"])


def relation(side, other):
    if side not in SIDES or other not in ALLEGIANCES:
        return "unknown"
    if other == "neutral":
        return "neutral"
    return "friendly" if side == other else "enemy"


@dataclass(frozen=True)
class ForceIdentity:
    nation: str | None
    side: str | None
    player_id: str | None
    contingent: str | None
    category: str | None = None
    unit_type: str | None = None
    size: str | None = None
    service: str | None = None


class CampaignIdentity:
    def __init__(self, setup, entries, window):
        self.window = window
        self.labels = validate_roster(setup["nations"])
        self.nations = {row["nation_id"]: row for row in setup["nations"]}
        self.players = {side: tuple(row["player_id"] for row in setup["players"][side]) for side in SIDES}
        self.assignments = setup["assignments"]
        self.allegiance = {uid: (row["allegiance"], None) for uid, row in self.nations.items()}
        self.former_side = {}
        self.contingents, self.access = {}, {}
        self.ceded_territory = {}
        self.finnish_withdrawal = {}
        for entry in entries:
            kind = entry["kind"]
            if kind not in (IDENTITY_REVIEW, NATIONAL_SURRENDER, ROMANIAN_DEFECTION, FINNISH_DECISION):
                continue
            row = entry["payload"]
            when = tuple(row["window"][:2])
            if kind == NATIONAL_SURRENDER and ((row.get("terms") or {}).get("policy") == "finnish_armistice"
                                              or row.get("at_game_turn_start") is True):
                when = when[0], -1
            if kind == FINNISH_DECISION:
                if (when[0], -1) <= window and row["result"] == "defected":
                    self.set_allegiance(self.nation_id("Finland") or "finland", "allied")
            elif kind == ROMANIAN_DEFECTION and row["operation"] == "peace":
                when = when[0], -1
                if when <= window:
                    nation = self.nation_id("Romania") or "romania"
                    self.set_allegiance(nation, {"defected": "allied", "surrendered": "neutral",
                                                 "stays_axis": "axis"}[row["result"]])
            elif when <= window and kind == NATIONAL_SURRENDER:
                if row.get("operation") == "petsamo":
                    self.ceded_territory.update(dict.fromkeys(
                        map(tuple, row["territory"]), "Soviet Union"))
                if (row.get("terms") or {}).get("policy") == "finnish_armistice":
                    nation = self.nation_id(row.get("nation_name")) or row["nation"]
                    # The accepted Finnish terms protect the homeland. Romania's
                    # surrender instead leaves reviewed Axis-held corridors in place.
                    self.set_allegiance(nation, "neutral", protect_homeland=True)
                    self.finnish_withdrawal.update(dict.fromkeys(map(tuple, row["terms"].get("withdrawal_sites", ())), when[0]))
                if sponsor := row.get("sponsor"):
                    if nation := self.nation_id(sponsor["name"]):
                        self.contingents.update(dict.fromkeys(sponsor["units"], nation))
            elif when <= window and kind == IDENTITY_REVIEW:
                nation = row["nation"]
                if row["operation"] == "allegiance":
                    self.set_allegiance(nation, row["side"], row.get("player_id"))
                elif row["operation"] == "contingent":
                    self.contingents[row["unit_id"]] = nation
                elif when[0] == window[0]:
                    self.access[nation, tuple(row["key"]), row["mode"]] = row["allowed"]

    def nation_id(self, name):
        if not isinstance(name, str):
            return None
        label = nationality_key(name)
        if label in self.labels:
            return self.labels[label]
        if label in ("romania", "romanian", "rumania", "rumanian") and "romania" in self.allegiance:
            return "romania"
        return None

    def side(self, nation):
        return self.allegiance.get(nation, (None, None))[0]

    def nations_on(self, side):
        return [row for uid, row in self.nations.items() if self.side(uid) == side]

    def set_allegiance(self, nation, side, player=None, *, protect_homeland=False):
        prior = self.side(nation)
        if protect_homeland and side == "neutral" and prior in SIDES:
            self.former_side[nation] = prior
        elif side in SIDES:
            self.former_side.pop(nation, None)
        self.allegiance[nation] = side, player

    def controller(self, nation):
        side, player = self.allegiance.get(nation, (None, None))
        if side not in SIDES:
            return None
        assigned = player or self.assignments.get(nation)
        team = self.players[side]
        if assigned in team:
            return assigned
        return team[0] if len(team) == 1 else None

    def control_issue(self, nation):
        side = self.side(nation)
        if side == "neutral":
            return "Neither side controls neutral forces (R16a 2.D.1.a)."
        if side in SIDES and self.controller(nation) is None:
            return "Assign a controller on the receiving team in Campaign Identity and Access."
        return ""

    def force(self, definition, unit_id=None, *, face="front"):
        definition = definition or {}
        name = definition.get("nationality")
        nation = self.nation_id(name)
        side, player = self.side(nation), self.controller(nation)
        if definition.get("review_status") != "Verified":
            return ForceIdentity(nation, side, player, None)
        contingent = self.contingents.get(unit_id)
        if contingent is None and isinstance(name, str) and nationality_key(name) == "free polish":
            contingent = self.nation_id("United Kingdom")
        if contingent is None and self.nations.get(nation, {}).get("kind", "nation") == "nation":
            contingent = nation
        category = definition.get("counter_category")
        active = (definition.get("ground") or {}).get(face, {}) if category == "Ground unit" else {}
        active = active or {}
        face_details = (definition.get("faces") or {}).get(face) or {}
        return ForceIdentity(nation, side, player, contingent, category,
                             active.get("unit_type_override") or definition.get("unit_type"),
                             face_details.get("unit_size_override") or definition.get("unit_size"),
                             definition.get("service"))

    def neutral_access(self, nation, key, territory, owner, mode):
        """Known neutral control or a reviewed neutral homeland needs express permission."""
        turn = self.finnish_withdrawal.get(key)
        if turn is not None and nation:
            if nation == self.nation_id("Germany"):
                return "open" if self.window[0] == turn else "blocked"
            if nation == self.nation_id("Soviet Union") and key not in self.ceded_territory and self.window[0] < turn + 6:
                return "open"
        territory = self.ceded_territory.get(key, territory)
        if self.neutral_territory(territory, owner):
            return "open" if self.access.get((nation, key, mode)) is True else "blocked"
        return "unknown" if owner is None and self.side(self.nation_id(territory)) is None else "open"

    def neutral_territory(self, territory, owner):
        territory_id = self.nation_id(territory)
        return owner == "neutral" or (self.side(territory_id) == "neutral"
                                     and owner in (None, self.former_side.get(territory_id)))
