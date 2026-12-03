"""Ground combat SRP accounting (R16a 16.A.2–3, pp131–132 / PDF pp133–134)."""

from collections import defaultdict
from fractions import Fraction

from rules.foundations import to_fraction
from rules.ground_reconnaissance import GROUND_RECCE
from rules.partisans import PARTISAN_ALLOCATION
from rules.soviet_fuel import baku_fuel_active


BRANCHES = ("infantry", "armour", "artillery", "heavy_armour")
LOSS_ACTIONS = ("combat_losses", "combat_retreat", "combat_decisive", "combat_stavka", "ground_overrun", GROUND_RECCE)
FACTORY_SRP_PRODUCTION = "soviet_factory_srp"
REPLACEMENT_ACTIONS = ("replacement_post", "replacement_rebuild", "replacement_donation", "motor_restore", FACTORY_SRP_PRODUCTION)
CARRIED_REDUCED = "carried-reduced"
SOVIET_SRP_FACTORIES = {"Armour Factory": "armour", "Artillery Arsenal": "artillery"}


def cargo_replacement_losses(entry):
    if entry["kind"] == "convoy_engagement":
        losses = defaultdict(Fraction)
        for loss in entry["payload"].get("ground_losses", ()):
            if "sp" in loss:
                losses[loss["unit_id"]] += to_fraction(loss["sp"])
        return losses
    if entry["kind"] != PARTISAN_ALLOCATION:
        return {}
    losses = defaultdict(Fraction)
    for convoy in entry["payload"].get("cargo_results", {}).values():
        for loss in convoy["ground"]:
            losses[loss["unit_id"]] += to_fraction(loss["sp"])
    return losses


def casualty_window(entry):
    payload = entry["payload"]
    if entry["kind"] in (PARTISAN_ALLOCATION, "convoy_engagement", "amphibious_evacuation"):
        return payload["window"][:2]
    turn = payload["before_turn"]
    return [turn["game_turn"], turn["player_turn_index"]]


def soviet_factory_credit(basis, player_turn, date, *, baku_capture=None, don_shortfall=False):
    gross = to_fraction(basis)
    if gross <= 0:
        raise ValueError("Enter the factory's positive, reviewed Armour or Artillery SRP capacity.")
    factor = Fraction(3, 4) if player_turn[0] == 1 and date == [1941, 6, "II"] else Fraction(1)
    if baku_fuel_active(baku_capture, player_turn[0]):
        factor /= 2
    if don_shortfall:
        factor /= 2
    return gross * factor


def donation_amounts(payload):
    values = amounts(payload.get("basis"))
    if values["infantry"] or values["heavy_armour"] or not (values["armour"] or values["artillery"]):
        raise ValueError("Donate a positive quantity of ordinary Armour or Artillery SRPs.")
    return values


def amounts(values):
    if not isinstance(values, dict) or set(values) != set(BRANCHES):
        raise ValueError("Enter a quantity for each SRP branch.")
    parsed = {branch: to_fraction(values[branch]) for branch in BRANCHES}
    if any(value < 0 for value in parsed.values()):
        raise ValueError("SRP quantities must be non-negative.")
    return parsed


def serialized(values):
    return {branch: str(values[branch]) for branch in BRANCHES}


def loss_disposition(entry, unit_id):
    payload = entry["payload"]
    if entry["kind"] in ("combat_decisive", "combat_retreat"):
        if entry["kind"] == "combat_decisive" and payload["result"] == "DA":
            return "annihilated"
        row = next((row for row in payload["counter_changes"] if row["unit_id"] == unit_id), None)
        if row:
            effects = set(row.get("effects", ()))
            if effects in ({"stacking reduction", "retreat"}, {"stacking reduction"}):
                return "retreat_stacking"
            if "stacking reduction" in effects or "no legal retreat" in effects:
                return "mixed_retreat"
    if entry["kind"] == "combat_decisive":
        row = next((row for row in payload["replacement_losses"] if row["unit_id"] == unit_id), None)
        if row:
            return row["disposition"]
    elif entry["kind"] == "ground_overrun":
        if unit_id in payload["defenders"]:
            if not payload["retreat_first"]:
                return "annihilated"
            if any(row["unit_id"] in payload["attackers"] and row["after"] is not None
                   for row in payload["counter_changes"]):
                return "attacker_advanced"
        elif payload["annihilate_attackers"]:
            return "annihilated"
    elif entry["kind"] == "combat_retreat":
        if row and payload.get("advances") and not payload.get("hold") and "combat loss elimination" not in effects:
            return "attacker_advanced"
    return "review_required"


def combat_credit(values, mode, divisor, share, disposition):
    """Quantities are branch SP actually lost, including any chart-specific equivalents."""
    points = amounts(values)
    divisor, share = to_fraction(divisor), to_fraction(share)
    if divisor <= 0 or not 0 < share <= 1:
        raise ValueError("Enter a positive divisor and an eligibility share greater than zero and at most one.")
    permitted = {
        "annihilated": {"excluded"},
        "attacker_advanced": {"excluded", "quarter"},
        "retreat_stacking": {"direct"},
        "mixed_retreat": {"reviewed_split"},
        "review_required": {"standard", "excluded"},
    }
    if mode not in permitted.get(disposition, ()):
        raise ValueError("This credit method does not match the recorded casualty.")
    if mode == "excluded":
        return dict.fromkeys(BRANCHES, Fraction(0))
    if not sum(points.values()) and mode != "reviewed_split":
        raise ValueError("Enter the reviewed branch quantities lost, including any C16 equivalents.")
    if mode == "quarter":
        credit = dict.fromkeys(BRANCHES, Fraction(0))
        credit["infantry"] = sum(points.values()) * share / divisor / 4
        return credit
    factor = 1 if mode in ("direct", "reviewed_split") else share / divisor
    return {branch: quantity * factor for branch, quantity in points.items()}


def rebuild_cost(values, step, heavy, heavy_class, nation):
    price = amounts(values)
    heavy = to_fraction(heavy)
    if step not in ("dead_to_full", "dead_to_reduced", "reduced_to_full") or price["heavy_armour"]:
        raise ValueError("Enter a valid rebuild step and the full C16 cost in ordinary branches.")
    if not sum(price.values()):
        raise ValueError("Enter the full-strength C16 replacement cost.")
    factor = 1 if step == "dead_to_full" else Fraction(1, 2)
    price = {branch: quantity * factor for branch, quantity in price.items()}
    if (heavy < 0 or heavy > price["armour"]
            or (heavy and (nation != "germany" or heavy_class not in ("battalion", "panzer16")))
            or (heavy_class == "panzer16" and heavy > Fraction(1, 4))):
        raise ValueError("German Heavy Armour can only fund eligible battalions or up to ¼ SRP per MA 16 Panzer division.")
    price["armour"] -= heavy
    price["heavy_armour"] = heavy
    return price


def chart_cost(definition, full_face, full_sp):
    """Prefill chart rows identifiable from reviewed ratings. Other rows need a player ruling."""
    kind = definition.get("unit_type")
    nation = definition.get("nationality")
    size = definition.get("unit_size")
    face = definition.get("ground", {}).get(full_face, {})
    face_review = definition.get("faces", {}).get(full_face, {})
    kind = face.get("unit_type_override") or kind
    size = face.get("unit_size_override") or size
    descriptors = set(face_review.get("descriptors") or [])
    semi = "Semi Motorized" in descriptors
    motor = "Motorized" in descriptors
    mountain = "Mountain" in descriptors
    if nation == "Croatia" or kind in ("Penal", "Penal Security") or "Heavy" in descriptors:
        return None
    if size == "Division":
        if "infantry" in (kind or "").casefold() and kind != "Light Infantry" and kind != "Infantry":
            return None
        if kind == "Infantry":
            strength = face.get("combat_strength") or face.get("attack")
            if mountain:
                row = (2 if nation in ("Germany", "Italy") else 3, 0, 1)
            elif semi:
                row = (2, 1, 1) if nation == "Soviet Union" else ("5/2", "1/2", 1)
            elif motor:
                row = (2, 1, 1)
            elif nation == "Soviet Union" and strength in (None, "", "Unknown", "N/A"):
                return None
            else:
                row = (3, "1/2", 2) if nation == "Soviet Union" and to_fraction(strength) >= 14 else (3, 0, 1)
        elif kind == "Cavalry":
            cavalry_corps = "KC" in (definition.get("designation") or "") and face_review.get("printed_size_status") == "[XX]"
            row = (2 if nation in ("Soviet Union", "Germany", "Italy") and not cavalry_corps else 3, 0, 1)
        elif kind in ("Armour", "Light Armour"):
            row = ("3/2", "3/2", 1) if semi else (1, 2, 1)
        elif kind in ("Training", "Reserve", "Fortress", "Security"):
            if kind == "Security" and nation == "Soviet Union":
                row = (3, 0, 1)
            else:
                defence = face.get("defense") or face.get("combat_strength")
                if defence in (None, "", "Unknown", "N/A"):
                    return None
                row = (3, 0, int(to_fraction(defence) >= 5))
        else:
            mech = ("5/2", "1/2", 1) if semi else (2, 1, 1)
            if kind == "Mechanised" and nation == "Italy" and "celere" in (definition.get("designation") or "").casefold():
                mech = (1, 1, 1)
            row = {"Light Infantry": (3, 0, 1), "Airborne": (2, 0, 1), "Mechanised": mech}.get(kind)
        multiplier = 1
    else:
        infantry = ("3/4", "1/4", 0) if semi else ("1/2", "1/2", 0) if motor else (1, 0, 0)
        split = (0, "1/2", "1/2") if motor else ("1/2", 0, "1/2")
        engineer = ("1/2", "1/2", 0) if motor else (1, 0, 0)
        row = {
            **dict.fromkeys(("Infantry", "Light Infantry", "Border", "Bicycle Infantry", "Security", "Airborne"), infantry),
            **dict.fromkeys(("Cavalry", "Fortress"), (1, 0, 0)),
            **dict.fromkeys(("Armour", "Light Armour", "Assault Gun", "Tank Destroyer", "Engineer Tanks"), (0, 1, 0)),
            **dict.fromkeys(("Artillery", "Siege Artillery", "Mortar", "Railway Siege Artillery"), (0, 0, 1)),
            **dict.fromkeys(("Rocket Artillery", "Anti Tank", "Light Antiaircraft"), split),
            **dict.fromkeys(("Combat Engineer", "Assault Engineer", "Construction Engineer", "Airbase Engineer",
                             "Port Engineer"), engineer),
            "Railway Engineer": (0, 1, 0) if str(face.get("movement")).upper().startswith("R") else engineer,
            "Mechanised": ("1/2", "1/4", "1/4"),
            "Motorcycle": ("1/2", "1/2", 0),
            "Coastal Defense": ("1/4", 0, "3/4"),
        }.get(kind)
        if size not in ("Brigade", "Regiment", "Battalion", "Company") or not full_sp:
            return None
        multiplier = full_sp
    return ({branch: Fraction(value) * multiplier for branch, value in zip(BRANCHES, (*row, 0))}
            if row else None)
