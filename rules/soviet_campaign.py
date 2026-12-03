"""Soviet campaign effects in R16a 17.C.10.i.ii, k.i and l.v (printed pp160–162)."""

from fractions import Fraction

from rules.foundations import to_fraction
from rules.soviet_politics import SOVIET_POCKET_SURRENDER


SOVIET_CAMPAIGN_REVIEW = "soviet_campaign_review"
CAPITAL_DEADLINE = (1942, 6, 2)


def calendar_key(date):
    return date[0], date[1], 1 if date[2] == "I" else 2


def shock_penalty(elapsed):
    if 1 <= elapsed <= 5:
        return Fraction(1, 4)
    if 6 <= elapsed <= 7:
        return Fraction(1, 4) - Fraction(elapsed - 5, 10)
    return Fraction(0)


class SovietCampaignLedger:
    def __init__(self):
        self.capital = None
        self.loss_turns = {}
        self.don_held = False
        self.deliveries = {}

    def apply(self, row):
        operation = row["operation"]
        if operation in ("capture", "relocate"):
            if self.capital is not None:
                raise ValueError("The Moscow capital displacement is already recorded.")
            self.capital = row
        elif operation == "losses":
            turn = row["loss_turn"]
            if turn in self.loss_turns:
                raise ValueError("This Game Turn already has a reviewed Soviet loss total.")
            self.loss_turns[turn] = to_fraction(row["srp"])
        elif operation == "don_control":
            self.don_held = row["axis_held"]
        else:
            month = tuple(row["date"][:2])
            receipts = self.deliveries.setdefault(month, {})
            ref = row["receipt"].strip().casefold()
            if ref in receipts:
                raise ValueError("This month's delivery reference is already recorded.")
            receipts[ref] = to_fraction(row["external_sp"]), to_fraction(row["lend_lease_nsp"])

    def loss_penalty(self, game_turn):
        return max((shock_penalty(game_turn - turn) for turn, srp in self.loss_turns.items() if srp >= 300),
                   default=Fraction(0))

    def delivery_totals(self, date):
        receipts = self.deliveries.get(tuple(date[:2]), {})
        return (sum(sp for sp, _ in receipts.values()), sum(nsp for _, nsp in receipts.values()))

    def don_shortfall(self, date):
        return self.don_held and self.delivery_totals(date)[1] < 20


def campaign_ledger(entries):
    ledger = SovietCampaignLedger()
    for entry in entries:
        if entry["kind"] == SOVIET_CAMPAIGN_REVIEW:
            ledger.apply(entry["payload"])
        elif entry["kind"] == SOVIET_POCKET_SURRENDER:
            row = entry["payload"]
            if row.get("trigger") == "governmental_chaos" and (
                ledger.capital is None or ledger.capital["window"][0] != row["window"][0]
            ):
                raise ValueError("Governmental Chaos surrender requires a capital displacement this Game Turn.")
    return ledger
