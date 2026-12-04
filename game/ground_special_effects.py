"""Reviewed active-face composition for R16a 10.L."""
from fractions import Fraction

from rules.armour_engineers import INFANTRY
from rules.artillery_effects import artillery_kind
from rules.foundations import to_fraction
from rules.turn_sequence import unit_stacking_points


COMMANDO = "Commando/Special Forces"
CAVALRY = {"Cavalry", "Cavalry/Mechanised"}
MG_OR_LIGHT_AA = {"Machine Gun", "Light Antiaircraft"}
INFANTRY_FOR_MG = INFANTRY | {"Mountain Infantry", "Motorized Infantry", "Airborne", "Air Landing"}
MOUNTAIN_TERRAIN = {"Mountain", "Desert Mountain"}
LIGHT_INFANTRY_TERRAIN = {"Hills", "Desert Hills", "Woods", "Jungle"}


def active_kind(definition, face):
    return definition.get("ground", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type")


def defending_political_police(view, attack, defenders, definitions):
    """R16a 10.L.6 applies once to a defending stack in combat involving the USSR."""
    from game.soviet_politics import soviet_ground

    participants = [view.units[uid] for uid in (*attack["attacker_ids"], *defenders) if uid in view.units]
    if not any(soviet_ground(view, definitions.get(unit["type_id"], {})) for unit in participants):
        return False
    for uid in defenders:
        unit = view.units[uid]
        definition = definitions.get(unit["type_id"], {})
        if (definition.get("review_status") == "Verified"
                and active_kind(definition, view.effective_unit_face(unit)) == "Political Police"):
            return True
    return False


def active_points(definition, face):
    finding = unit_stacking_points(definition, active_face=face)
    if finding["status"] != "allowed":
        return None
    value = finding["value"]
    return to_fraction(value["sp"] if isinstance(value, dict) else value)


def mountain_face(definition, face):
    descriptors = definition.get("faces", {}).get(face, {}).get("descriptors") or ()
    return active_kind(definition, face) == "Mountain Infantry" or "Mountain" in descriptors


def terrain_attack_modifiers(view, attacker_ids, definitions, terrain):
    """Formation bonuses require a strict majority of the relevant attacking SP."""
    eligible_light = bool(terrain & LIGHT_INFANTRY_TERRAIN)
    eligible_mountain = eligible_light or bool(terrain & MOUNTAIN_TERRAIN)
    if not eligible_mountain:
        return []
    mountain, light, total = Fraction(), Fraction(), Fraction()
    for uid in attacker_ids:
        unit = view.units.get(uid)
        definition = definitions.get(unit["type_id"], {}) if unit else {}
        if definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit":
            return None
        face = view.effective_unit_face(unit)
        kind = active_kind(definition, face)
        if not kind or kind == "Unknown":
            return None
        if kind == COMMANDO:
            continue
        points = active_points(definition, face)
        if points is None:
            return None
        total += points
        if mountain_face(definition, face):
            mountain += points
        if kind == "Light Infantry":
            light += points
    modifiers = []
    if 2 * mountain > total:
        modifiers.append(("Mountain troop majority", 2))
    if eligible_light and 2 * light > total:
        modifiers.append(("Light Infantry majority", 2))
    return modifiers


def cavalry_face(definition, face):
    descriptors = definition.get("faces", {}).get(face, {}).get("descriptors", ())
    return active_kind(definition, face) in CAVALRY and "Motorized" not in (descriptors or ())


def machine_gun_threshold(view, attacker_ids, definitions):
    """Return whether Infantry and Cavalry supply at least a quarter of attacking SP."""
    qualifying, total = Fraction(), Fraction()
    for uid in attacker_ids:
        unit = view.units.get(uid)
        definition = definitions.get(unit["type_id"], {}) if unit else {}
        if definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit":
            return None
        face = view.effective_unit_face(unit)
        kind = active_kind(definition, face)
        if not kind or kind == "Unknown":
            return None
        if kind == COMMANDO:
            continue
        sp = active_points(definition, face)
        if sp is None:
            return None
        total += sp
        if kind in INFANTRY_FOR_MG or cavalry_face(definition, face):
            qualifying += sp
    return total > 0 and 4 * qualifying >= total


def cavalry_attack_eligible(view, defenders, definitions):
    """Check whether the defending stack has an artillery or divisional unit."""
    unknown = False
    for uid in defenders:
        unit = view.units[uid]
        definition = definitions.get(unit["type_id"], {})
        if definition.get("counter_category") not in (None, "", "Unknown", "Ground unit"):
            continue
        if definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit":
            unknown = True
            continue
        face = view.effective_unit_face(unit)
        kind = active_kind(definition, face)
        info = definition.get("faces", {}).get(face, {})
        printed = str(info.get("printed_size_status") or "").strip(" []()")
        size = info.get("unit_size_override") or definition.get("unit_size")
        if artillery_kind(kind or "") or printed == "XX" or (
            printed not in ("XXX", "X", "III", "II", "I") and size == "Division"
        ):
            return False
        if not kind or kind == "Unknown" or (active_points(definition, face) is None and printed != "XXX"):
            unknown = True
    return None if unknown else bool(defenders)
