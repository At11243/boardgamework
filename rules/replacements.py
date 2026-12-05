"""Ground combat SRP accounting (R16a 16.A.2–3, pp131–132 / PDF pp133–134)."""

from collections import defaultdict
from fractions import Fraction

from rules.artillery_effects import ARTILLERY_HQ_TYPES, ground_face_type
from rules.combat_sequence import CARPET
from rules.commando_retreat import escort_disposition
from rules.foundations import to_fraction
from rules.ground_reconnaissance import GROUND_RECCE
from rules.movement import GROUND_TRANSPORT_TYPES
from rules.partisans import PARTISAN_ALLOCATION
from rules.soviet_fuel import baku_fuel_active
from rules.submarine_patrol import SUBMARINE_PATROL


BRANCHES = ("infantry", "armour", "artillery", "heavy_armour")
LOSS_ACTIONS = ("combat_losses", "combat_retreat", "combat_decisive", "combat_stavka", "ground_overrun", GROUND_RECCE, CARPET)
FACTORY_SRP_PRODUCTION = "soviet_factory_srp"
SCHEDULED_SRP_RECEIPT = "scheduled_srp_receipt"
FINNISH_EQUIPMENT_CAPTURE = "finnish_equipment_capture"
OB_CAVALRY_DISBAND = "ob_cavalry_disband"
OB_NOVEMBER_WITHDRAWAL = "ob_november_withdrawal"
OB_MECH_CONVERSION = "ob_mech_conversion"
OB_ENGINEER_CONVERSION = "ob_engineer_conversion"
SRP_SHIPMENT = "srp_shipment"
DEAD_PILE_TRANSFER = "dead_pile_transfer"
REPLACEMENT_GROUP = "replacement_group"
NATIONAL_SRP_POOL = "national pool"
REPLACEMENT_ACTIONS = ("replacement_post", "replacement_rebuild", "replacement_donation", "motor_restore",
                       FACTORY_SRP_PRODUCTION, SCHEDULED_SRP_RECEIPT, OB_CAVALRY_DISBAND, OB_MECH_CONVERSION,
                       OB_NOVEMBER_WITHDRAWAL, OB_ENGINEER_CONVERSION, SRP_SHIPMENT, DEAD_PILE_TRANSFER, REPLACEMENT_GROUP,
                       FINNISH_EQUIPMENT_CAPTURE)

# One capture credit per destroyed counter, R16a 17.C.3.xi, printed pp144–145.
FINNISH_EQUIPMENT = {
    "infantry division": (0, Fraction(1, 2)),
    "motorised infantry division": (Fraction(1, 2), Fraction(1, 2)),
    "tank brigade": (Fraction(1, 2), 0),
    "infantry regiment": (0, Fraction(3, 20)),
    "motorised infantry regiment": (Fraction(3, 20), Fraction(3, 20)),
    "artillery regiment": (0, Fraction(1, 4)),
}


def finnish_equipment_source(entry, casualty):
    """Find a destroyed, combat-time isolated defender and the recorded attacking force."""
    if not entry or entry["kind"] not in ("combat_losses", "combat_retreat", "combat_decisive", "combat_stavka"):
        return None
    payload = entry["payload"]
    if payload.get("replacement_isolation", {}).get(casualty) != "Isolated":
        return None
    attack = next((attack for attack in payload["before_turn"].get("declared_attacks", ())
                   if attack["attack_id"] == payload.get("attack_id")), {})
    attackers = attack.get("attacker_ids", ())
    if not attackers or casualty in attackers:
        return None
    destroyed = next((row["before"] for row in payload["counter_changes"]
                      if row["unit_id"] == casualty and row["after"] is None), None)
    return (destroyed, attackers) if destroyed else None
CARRIED_REDUCED = "carried-reduced"
SOVIET_SRP_FACTORIES = {"Armour Factory": "armour", "Artillery Arsenal": "artillery"}


def ground_factory_branch(factory_type, factory_mark=None):
    """R16a 4.F.2.a, printed p23 / PDF p25."""
    if not isinstance(factory_type, str) or factory_type not in SOVIET_SRP_FACTORIES:
        raise ValueError("Choose a reviewed ground factory.")
    if factory_mark is None:
        return SOVIET_SRP_FACTORIES[factory_type]
    if factory_type == "Armour Factory" and factory_mark in ("H", "M/H"):
        return "heavy_armour" if factory_mark == "H" else "armour"
    raise ValueError("A reviewed Heavy Armour (H) mark belongs to an Armour Factory.")


def ground_factory_credits(row):
    branch = ground_factory_branch(row.get("factory_type"), row.get("factory_mark"))
    credit = to_fraction(row["credit"])
    if row.get("factory_mark") != "M/H":
        if "heavy_basis" in row:
            raise ValueError("Separate Heavy Armour capacity requires a reviewed M/H factory.")
        return {branch: credit}
    heavy, total = to_fraction(row.get("heavy_basis")), to_fraction(row["basis"])
    if not 0 < heavy < total:
        raise ValueError("Enter both positive printed capacities for a reviewed M/H factory.")
    # A hit reduces the factory's shared output. Apportion the remaining credit by the printed ratings.
    heavy_credit = credit * heavy / total
    return {"armour": credit - heavy_credit, "heavy_armour": heavy_credit}


def combat_loss_posts(entry):
    if entry["kind"] == REPLACEMENT_GROUP:
        return entry["payload"]["posts"]
    if entry["kind"] == "replacement_post":
        return (entry["payload"],)
    return ()


def ob_retirement_type(row):
    return row.get("type_id") or row["counter_change"]["before"]["type_id"]


def ob_counter_type(unit):
    from rules.grand_campaign_arrivals import REVERSIBLE_ENGINEERS

    type_id = unit["type_id"]
    return REVERSIBLE_ENGINEERS.get(type_id, type_id) if unit.get("active_face") == "back" else type_id


def retired_ob_types(entries):
    return {ob_retirement_type(entry["payload"]) for entry in entries
            if entry["kind"] in (OB_CAVALRY_DISBAND, OB_NOVEMBER_WITHDRAWAL)} | {
        entry["payload"]["counter_change"]["before"]["type_id"] for entry in entries if entry["kind"] == OB_MECH_CONVERSION
    } | {
        entry["payload"]["battalion_type"] for entry in entries if entry["kind"] == OB_ENGINEER_CONVERSION
    }


def cargo_replacement_losses(entry):
    if entry["kind"] in ("convoy_engagement", SUBMARINE_PATROL, "naval_task_group"):
        evidence = entry["payload"]
        if entry["kind"] == "naval_task_group":
            evidence = evidence.get("strategic_approach", {}).get("cargo_loss", {})
        losses = defaultdict(Fraction)
        for loss in evidence.get("ground_losses", ()):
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
    if entry["kind"] in (PARTISAN_ALLOCATION, "convoy_engagement", "amphibious_evacuation", CARPET, SUBMARINE_PATROL):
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


def receipt_date(value):
    if (not isinstance(value, list) or len(value) != 3 or type(value[0]) is not int or value[0] < 1939
            or type(value[1]) is not int or not 1 <= value[1] <= 12 or value[2] not in ("I", "II")):
        raise ValueError("Enter the schedule date as year, month and half-month.")
    return tuple(value)


def reinforcement_date(mode, current, due):
    """R16a 16.A.1.c. Early placement advances the reduced face by two Game Turns."""
    def index(date):
        year, month, half = receipt_date(date)
        return (year * 12 + month - 1) * 2 + (half == "II")

    if mode not in ("scheduled", "early") or index(due) - index(current) != (2 if mode == "early" else 0):
        raise ValueError("Use the listed arrival date, or exactly two Game Turns earlier for a reviewed reduced face.")


def loss_disposition(entry, unit_id):
    payload = entry["payload"]
    escort = None
    if entry["kind"] in ("combat_decisive", "combat_retreat"):
        change = next((row for row in payload["counter_changes"] if row["unit_id"] == unit_id), None)
        escort = escort_disposition(change.get("effects", ())) if change else None
        if escort == "annihilated":
            return escort
    if payload.get("replacement_isolation", {}).get(unit_id) == "Isolated":
        loss = next((row for row in payload.get("counter_changes", ()) if row["unit_id"] == unit_id), {})
        supply = (loss.get("before") or {}).get("ground_supply", {})
        if (loss.get("before") and loss.get("after") is None and supply.get("profile_mode") == "asr"
                and supply.get("player_turn") == casualty_window(entry)):
            return "air_supply_isolated"
        return "isolated"
    if escort:
        return escort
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
        "interned": {"excluded"},
        "annihilated": {"excluded"},
        "isolated": {"excluded"},
        "air_supply_isolated": {"air_supply_half", "air_supply_base"},
        "attacker_advanced": {"excluded", "quarter"},
        "retreat_stacking": {"direct"},
        "mixed_retreat": {"reviewed_split"},
        "escort_partial": {"standard"},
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
    if mode in ("air_supply_half", "air_supply_base"):
        credit = dict.fromkeys(BRANCHES, Fraction(0))
        credit["infantry"] = points["infantry"] * share / divisor / (2 if mode == "air_supply_half" else 1)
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


def special_ground_rebuild_basis(kind):
    """Fixed full-counter costs in R16a 14.D.2 and 14.E.5, PDF pp104–105."""
    if kind in ARTILLERY_HQ_TYPES:
        return {"infantry": Fraction(0), "armour": Fraction(1, 2),
                "artillery": Fraction(1, 2), "heavy_armour": Fraction(0)}
    if kind in GROUND_TRANSPORT_TYPES:
        return {"infantry": Fraction(0), "armour": Fraction(2),
                "artillery": Fraction(0), "heavy_armour": Fraction(0)}
    return None


def chart_cost(definition, full_face, full_sp):
    """Prefill chart rows identifiable from reviewed ratings. Other rows need a player ruling."""
    kind = ground_face_type(definition, full_face)
    if price := special_ground_rebuild_basis(kind):
        return price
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
