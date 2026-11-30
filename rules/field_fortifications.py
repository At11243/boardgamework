"""Field fortification construction and effects (R16a 4.A.1, 14.B.3.b, C16 pp8, 10)."""

from collections import defaultdict
from fractions import Fraction


FIELD_EVENT = "field_fortification"
FIELD_PHASE = "initial_administration"
FIELD_LEVELS = ("No field works", "Field Works", "Defensive Fortifications", "Fortified Network", "Deep Defences")

# Weather good, poor, severe. Classes motorised, cavalry, others.
FIELD_FACTORS = (
    ((100, 100, 100),) * 3,
    ((100, 75, 100), (100, 100, 100), (100, 100, 100)),
    ((100, 50, 100), (100, 75, 100), (100, 50, 100)),
    ((50, 50, 75), (50, 50, 75), (50, 35, 75)),
    ((25, 25, 50),) * 3,
)
FIELD_DRM = (0, -1, -1, -2, -3)
FIELD_ASE = ("full", "full", "half", "quarter", "none")


def field_factor(level, weather, unit_class):
    if weather not in ("G", "P", "S") or unit_class not in ("Motorised", "Cavalry", "Others"):
        return None
    return Fraction(FIELD_FACTORS[level][("G", "P", "S").index(weather)][
        ("Motorised", "Cavalry", "Others").index(unit_class)
    ], 100)


def field_contribution(level, other_equivalent):
    if type(other_equivalent) is not int or not 0 <= other_equivalent <= 4:
        raise ValueError("Review the effective level of the other fortifications from the attack directions.")
    return min(level, 4 - other_equivalent)


def construction_rate(base, *, severe=False, mud=False, optional_frozen=False):
    if base <= 0:
        raise ValueError("Enter a positive MP construction rate.")
    return base * (2 if severe else 1) * (2 if mud else 1) * (4 if optional_frozen else 1)


class FieldFortificationLedger:
    """Replay completed works and their destruction on permanent enemy ownership."""

    def __init__(self, entries, ownership_changes):
        self.works = {}
        self.founded = set()
        self.built = defaultdict(int)
        self.reviews = set()
        for entry in entries:
            for change in ownership_changes(entry):
                key = tuple(change["key"])
                work = self.works.get(key)
                if work and change["after"] in ("axis", "allied") and change["after"] != work["side"]:
                    del self.works[key]
            if entry["kind"] == FIELD_EVENT:
                self.record(entry["payload"])
            elif entry["kind"] == "turn_advance":
                self.decay(entry["payload"])

    def level(self, key):
        work = self.works.get(key)
        return work["level"] if work else 0

    def record(self, row):
        site, window = tuple(row["site"]), tuple(row["window"][:2])
        operation, side = row["operation"], row["side"]
        existing = self.works.get(site)
        if existing and existing["side"] != side:
            raise ValueError("The field works belong to the other side.")
        if operation == "build":
            start, count = row["from_level"], row["levels"]
            allowance = self.built[(window[0], site)] + count
            if start != self.level(site) or start + count > 4 or allowance > 2:
                raise ValueError("Build field fortifications in order to Level 4, at most two levels in a hex per Game Turn.")
            self.built[(window[0], site)] = allowance
            self.founded.add(site)
            self.works[site] = {"side": side, "level": start + count}
        elif operation == "record":
            if site in self.founded:
                raise ValueError("Opening or legacy field works can be recorded once for this hex.")
            self.founded.add(site)
            self.works[site] = {"side": side, "level": row["level"]}
        else:
            if not existing or self.level(site) != row["level"] or (window, site) in self.reviews:
                raise ValueError("The field works or Initial Phase review have changed.")
            self.reviews.add((window, site))
            if operation == "remove":
                del self.works[site]

    def decay(self, payload):
        for row in payload.get("field_decay", ()):
            site = tuple(row["site"])
            if self.works.get(site) != {"side": row["side"], "level": row["level"]}:
                raise ValueError("Initial Phase removal does not match the recorded field fortification.")
            del self.works[site]
