"""Face identification and point values under R16a 5.A.3.g."""

from .foundations import to_fraction


def is_positional_aa(definition, face):
    ground = definition.get("ground", {}).get(face, {})
    details = definition.get("faces", {}).get(face, {})
    kind = (ground.get("unit_type_override") or definition.get("unit_type") or "").casefold()
    descriptions = ground.get("descriptors") or details.get("descriptors") or ()
    positioned = kind.startswith(("positional", "static")) or any(label in descriptions for label in ("Positional", "Static"))
    return positioned and ("antiaircraft" in kind or " aa" in kind or ground.get("antiaircraft") not in (None, "", "N/A"))


def positional_aa_points(definition, face):
    try:
        points = to_fraction(definition.get("ground", {}).get(face, {}).get("antiaircraft"))
    except ValueError:
        return None
    return int(points) if points >= 0 and points.denominator == 1 else None
