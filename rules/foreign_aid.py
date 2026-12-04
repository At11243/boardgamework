"""Replacement aid under R16a 17.B.12, printed p139 / PDF p141."""
from fractions import Fraction

from rules.foundations import to_fraction


FOREIGN_AID = "foreign_replacement_aid"
AID_PHASES = ("initial_administration", "initial_air_and_naval_coop")
AID_RATES = {"armour": Fraction(1, 2), "artillery": Fraction(1, 2), "arp": Fraction(1, 3), "fuel": Fraction(0)}


def aid_scope(row, role):
    return (row["side"], row[f"{role}_nation"], row[f"{role}_service"], row[f"{role}_theatre"])


def aid_air_scope(row, role):
    side, nation, _, theatre = aid_scope(row, role)
    return side, nation, row[f"{role}_air_service"], theatre, row["model"]


def aid_quantity(row):
    amount = to_fraction(row["amount"])
    return amount, amount * AID_RATES[row["branch"]]


def apply_aid(aid, references, entry):
    row = entry["payload"]
    if row["operation"] == "deliver":
        reference = row["donor_nation"], " ".join(row["manifest"].casefold().split())
        if reference in references:
            raise ValueError("This foreign aid manifest line was already delivered.")
        references.add(reference)
        record = {**row, "stage": "deliver", "stage_window": row["window"]}
        aid[entry["action_id"]] = record
        return record
    prior = aid.get(row["delivery_id"])
    expected = "deliver" if row["operation"] == "activate" else "activate"
    if (prior is None or prior["stage"] != expected or row["side"] != prior["side"]
            or row["window"][:2] < prior["stage_window"][:2]):
        raise ValueError("Select an outstanding delivery at the correct stage.")
    if row["operation"] == "release" and row["window"][0] <= prior["stage_window"][0]:
        raise ValueError("Foreign aid becomes spendable in the recipient Initial Phase after the activation Game Turn.")
    prior.update(stage=row["operation"], stage_window=row["window"])
    return prior


def aid_state(entries):
    """Project delivery, recipient activation and the later release from active history."""
    aid, references = {}, set()
    for entry in entries:
        if entry["kind"] == FOREIGN_AID:
            apply_aid(aid, references, entry)
    return aid
