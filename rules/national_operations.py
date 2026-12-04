"""Barbarossa national operations, economic allowances, and German movement exceptions."""

from fractions import Fraction

from rules.dice import validate_roll
from rules.sides import nationality_key


NATIONAL_OPERATION_RULES = {
    "withdrawal": "German voluntary withdrawal",
    "army_fuel": "German Army fuel release",
    "leningrad": "Finnish war aims after Leningrad",
}
ACTIVE_OPERATIONS_SRP = {
    "bulgaria": (1, Fraction(0)),
    "finland": (2, Fraction(1, 4)),
}
LENINGRAD_CORE = frozenset({
    ("Map 5", "FB-PG", 47, 73),  # PG:2225, city and port artwork
    ("Map 5", "FB-PG", 47, 74),  # PG:2325
    ("Map 5", "FB-PG", 48, 74),  # PG:2324
})
LENINGRAD_OUTCOME = "German limits lifted in the Finnish Region. Finnish SP limit lifted in Greater Finland"

# Reviewed designation variants for the named Wehrmacht formations in R16a
# 17.C.4.f and in the campaign catalog.
NAMED_PANZER_DIVISIONS = {
    "gd", "gross deutschland", "grossdeutschland", "großdeutschland",
    "fuhrer grenadier", "führer grenadier", "fuhrer begleit", "führer begleit",
    "lehr", "panzer lehr", "hermann goring", "hermann göring",
}


def active_operations_srp(nation, active):
    """AX-REP PDF pp1–2 conditional monthly replacement rows."""
    schedule = ACTIVE_OPERATIONS_SRP.get(nation)
    if schedule is None or active is not True:
        raise ValueError("This monthly allowance requires reviewed Bulgarian or Finnish active operations.")
    page, artillery = schedule
    return page, {"infantry": Fraction(1, 4), "armour": Fraction(0),
                  "artillery": artillery, "heavy_armour": Fraction(0)}


def german_ground(definition):
    return (definition.get("review_status") == "Verified"
            and definition.get("counter_category") == "Ground unit"
            and nationality_key(definition.get("nationality") or "") == "germany")


def german_motorised(definition, movement):
    """R16a 17.C.4.k.i–ii, printed p147 / PDF p149."""
    return german_ground(definition) and bool(movement.get("is_motorised"))


def political_rebuild_priority(definition):
    """Classify reviewed German divisions under R16a 17.C.4.f, printed p146."""
    if not german_ground(definition):
        return False
    full = next((face for face, row in (definition.get("faces") or {}).items()
                 if row.get("status") == "Full strength"), "front")
    details = (definition.get("faces") or {}).get(full) or {}
    ratings = (definition.get("ground") or {}).get(full) or {}
    size = details.get("unit_size_override") or definition.get("unit_size")
    if size != "Division":
        return False
    kind = ratings.get("unit_type_override") or definition.get("unit_type")
    service = nationality_key(definition.get("service") or "")
    panzer = kind in ("Armour", "Mechanised", "Panzer Grenadier")
    if service == "luftwaffe":
        return panzer or kind in ("Airborne", "Parachute Infantry", "Parachute")
    if service == "waffen ss":
        return panzer
    label = nationality_key(definition.get("designation") or "").replace("-", " ")
    _, marker, designation = label.partition("division ")
    return (service in ("german army", "heer", "oberkommando der wehrmacht")
            and panzer and (designation if marker else label) in NAMED_PANZER_DIVISIONS)


def withdrawal_outcome(year, month, die):
    if year == 1942:
        if die == 1:
            return "Withdrawal permitted"
        if die <= 3:
            return "Tactical adjustment of one hex in any direction"
        if die <= 8:
            return "Hold or move east only"
        return "May move to create a counterattack force"
    if year == 1943 and month <= 5:
        if die == 1:
            return "Withdrawal permitted"
        if die <= 4:
            return "Tactical adjustment of up to two hexes in any direction"
        if die <= 7:
            return "Hold position"
        return "May move to create a counterattack force"
    if die <= 2:
        return "Withdrawal permitted"
    if die <= 9:
        return "Voluntary withdrawal prohibited"
    return "Must launch a counterattack"


def army_fuel_outcome(die):
    if die is None:
        return "No qualifying breakthrough. Movement prohibited"
    if die == 1:
        return "Panzer reserve released without restriction"
    if die <= 7:
        return "Panzer reserve released for counterattack only"
    return "Panzer reserve not released. Movement prohibited"


def dkm_operation_interval(year, month, half):
    if (year, month, half) < (1941, 6, "II"):
        return None
    if (year, month) <= (1942, 6):
        return 6
    return 8 if year == 1942 else 10


def validate_dkm_departure(row, members):
    if not isinstance(row, dict):
        raise ValueError("Record the DKM departure details.")
    date = row.get("date")
    ships = row.get("ships")
    orders = row.get("orders")
    if (not isinstance(date, list) or len(date) != 3 or type(date[0]) is not int or type(date[1]) is not int
            or not 1 <= date[1] <= 12 or date[2] not in ("I", "II")
            or row.get("interval") != dkm_operation_interval(*date) or row.get("interval") not in (6, 8, 10)
            or not isinstance(ships, list) or not ships or any(uid not in members for uid in ships)
            or ships != sorted(set(ships)) or not isinstance(orders, str) or orders != orders.strip()):
        raise ValueError("The DKM operation review must identify its covered ships, interval, and any OB order.")


def check_dkm_departure(previous, row, game_turn):
    if not row or row["orders"]:
        return
    for uid in row["ships"]:
        if (last := previous.get(uid)) is not None and game_turn - last < row["interval"]:
            raise ValueError(f"A German capital ship or major combatant last operated in Game Turn {last}. "
                             f"Its next discretionary departure is Game Turn {last + row['interval']}.")


def record_dkm_departure(previous, row, game_turn):
    if row and not row["orders"]:
        previous.update(dict.fromkeys(row["ships"], game_turn))


def validate_national_operation(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or row.get("rule") not in NATIONAL_OPERATION_RULES:
        raise ValueError("Choose a national operations rule.")
    rule = row["rule"]
    year, month, half, gt, player = (row.get(key) for key in ("year", "month", "half", "game_turn", "player"))
    if (type(year) is not int or year < 1941 or type(month) is not int or not 1 <= month <= 12
            or half not in ("I", "II") or type(gt) is not int or gt < 1 or type(player) is not int or player not in (0, 1)
            or not isinstance(row.get("evidence"), str) or not row["evidence"].strip()):
        raise ValueError("Record the campaign turn and reviewed rule evidence.")
    sites = row.get("sites")
    if not isinstance(sites, list) or not sites:
        raise ValueError("Record the reviewed map hexes.")
    if any(not isinstance(site, (list, tuple)) or len(site) != 4
           or not all(isinstance(part, str) for part in site[:2]) or not all(type(part) is int for part in site[2:])
           for site in sites):
        raise ValueError("Invalid national operations hex.")
    try:
        sites = [canonical_key(site) for site in sites]
    except (ValueError, TypeError, KeyError, IndexError) as error:
        raise ValueError("Invalid national operations hex.") from error
    if len(set(sites)) != len(sites) or hexes is not None and any(site not in hexes for site in sites):
        raise ValueError("Use distinct playable hexes.")
    units = row.get("units")
    if (not isinstance(units, list) or any(not isinstance(uid, str) or not uid for uid in units)
            or units != sorted(set(units))):
        raise ValueError("Invalid national operations unit list.")
    roll = row.get("roll")
    if roll is not None:
        roll = validate_roll(roll)
        if roll["roll_type"] != "1D10":
            raise ValueError("This rule requires one D10.")
    die = roll["value"] if roll else None
    if rule == "leningrad":
        if not LENINGRAD_CORE.issubset(sites) or units or roll or row.get("phase") != "initial_supply_and_events":
            raise ValueError("Leningrad requires a complete city review at the start of the German Initial Phase.")
        outcome = LENINGRAD_OUTCOME
    else:
        if not units or row.get("phase") not in ("movement_ground_and_air", "pursuit_movement"):
            raise ValueError("Review a German stack during its ground movement.")
        if rule == "withdrawal":
            if len(sites) != 1 or not roll or not isinstance(row.get("zone"), str) or not row["zone"]:
                raise ValueError("Confirm first Freezing in the stack's zone and roll one D10.")
            outcome = withdrawal_outcome(year, month, die)
        else:
            breakthrough = row.get("breakthrough")
            if (year < 1942 or row.get("army_group") not in ("Nord", "Mitte") or type(breakthrough) is not bool
                    or breakthrough != bool(roll) or len(sites) != 1 + int(breakthrough)):
                raise ValueError("Review the motorised Nord or Mitte units and their qualifying breakthrough.")
            outcome = army_fuel_outcome(die)
    if row.get("outcome") != outcome:
        raise ValueError("The recorded national operations outcome disagrees with the rule.")
    return {**row, "sites": [list(site) for site in sites], "roll": roll}


def validate_national_operation_history(entries):
    checked = set()
    for entry in entries:
        if entry["kind"] != "national_operation":
            continue
        row = entry["payload"]
        rule = row["rule"]
        keys = ({(rule,)} if rule == "leningrad" else
                {(rule, row["game_turn"], row["player"], uid) for uid in row["units"]})
        if keys & checked:
            raise ValueError("A ruling already covers this event or one of the selected units this Player Turn.")
        checked.update(keys)
