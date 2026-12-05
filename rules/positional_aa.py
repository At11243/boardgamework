"""Face identification and point values under R16a 5.A.3.g."""

from .foundations import to_fraction

POSITIONAL_AA_TRANSFER = "positional_aa_transfer"


def is_positional_aa(definition, face):
    ground = definition.get("ground", {}).get(face, {})
    details = definition.get("faces", {}).get(face, {})
    kind = (ground.get("unit_type_override") or definition.get("unit_type") or "").casefold()
    descriptions = ground.get("descriptors") or details.get("descriptors") or ()
    positioned = kind.startswith(("positional", "static")) or any(label in descriptions for label in ("Positional", "Static"))
    return positioned and ("antiaircraft" in kind or " aa" in kind or ground.get("antiaircraft") not in (None, "", "N/A"))


def positional_aa_points(definition, face, unit=None):
    if unit is not None and "positional_aa_points" in unit:
        return unit["positional_aa_points"]
    try:
        points = to_fraction(definition.get("ground", {}).get(face, {}).get("antiaircraft"))
    except ValueError:
        return None
    return int(points) if points >= 0 and points.denominator == 1 else None


def positional_aa_transfer_compatible(unit, recipient):
    identity = {"unit_id", "stack_order", "name", "opening_entry_id", "positional_aa_points"}
    fields = (unit.keys() | recipient.keys()) - identity
    return all(unit.get(field) == recipient.get(field) for field in fields)
