"""Permitted ground spotting disclosures in R16a 2.K.2–4."""

STACK_REVEAL = "stack_reveal"


def fortification_disclosure(roll, works, structures):
    if not 1 <= roll <= 10:
        raise ValueError("Fortification disclosure uses one D10.")
    if roll <= 3:
        return None
    if roll <= 8:
        return {"field_works": works}
    return {"types": sorted(set(structures))}
