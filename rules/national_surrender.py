"""National government and surrender rules, R16a 19.B, p173 / PDF p175."""

from rules.dice import validate_roll
from rules.barbarossa_victory import victory_date
from rules.foundations import to_fraction


NATIONAL_SURRENDER = "national_surrender"
GOVERNMENT_SETTLEMENTS = {"Great City", "Major City", "Small City", "Large Town", "Town", "Small Town"}
SURRENDER_RESULTS = {"exile", "unconditional", "armistice", "national_terms"}
COUNTRY_TERMS = {
    "finland": {"finnish_surrender", "finnish_armistice"},
    "hungary": {"hungary_soviet", "hungary_western"},
    "romania": {"romania_cities", "romania_western"},
    "rumania": {"romania_cities", "romania_western"},
    "slovakia": {"slovakia_entry"},
}
POOL_CLOSURES = {"finnish_armistice", "slovakia_entry"}


def national_terms(nation, evidence, date):
    policy = evidence.get("policy")
    if policy not in COUNTRY_TERMS.get(nation, ()):
        raise ValueError("Choose a printed surrender provision for the selected nation.")
    if policy.startswith("romania_") and victory_date(date) > (1942, 12, 2):
        raise ValueError("The Romanian early-surrender provision ends after December II 1942.")
    if policy == "finnish_armistice" and victory_date(date) < (1943, 1, 1):
        raise ValueError("The Finnish armistice is available from January I 1943.")
    sites = evidence.get("sites")
    if not isinstance(sites, list):
        raise ValueError("Record the reviewed map evidence for this provision.")
    if policy in ("romania_cities", "romania_western", "hungary_soviet", "hungary_western", "finnish_armistice") and evidence.get("complete") is not True:
        raise ValueError("Confirm the complete printed territorial and city roster, including off-map evidence.")
    if policy in ("finnish_surrender", "finnish_armistice", "romania_western") and evidence.get("supplied") is not True:
        raise ValueError("Confirm all required General Supply traces before applying the provision.")
    if policy == "finnish_surrender" and (len(sites) != 3 or to_fraction(evidence.get("replacement_sp")) < 25):
        raise ValueError("Finland requires Helsinki, Turku and Tampere and at least 25 Finnish SP in the replacement pool.")
    if policy == "finnish_armistice" and (len(sites) < 4 or evidence.get("both_accept") is not True):
        raise ValueError("The mutual Finnish armistice requires four qualifying supplied objectives and both approvals.")
    if policy in ("romania_cities", "hungary_soviet") and len(sites) < (3 if policy == "romania_cities" else 1):
        raise ValueError("Enter the reviewed city locations for the applicable surrender condition.")
    strength = to_fraction(evidence.get("strength", 0))
    if policy == "slovakia_entry" and len(sites) != 1:
        raise ValueError("The Slovak surrender threshold must be met in one reviewed entry hex.")
    if ((policy == "hungary_western" and strength <= 50)
            or (policy in ("romania_western", "slovakia_entry") and strength < 70)):
        raise ValueError("The reviewed forces do not meet the printed surrender threshold.")
    return policy


def closed_replacement_nation(row):
    if row.get("operation") == "national_terms" and row["terms"]["policy"] in POOL_CLOSURES:
        return row["nation_name"].casefold()
    return None


def exiled_sponsor(entries, unit_id):
    for entry in reversed(entries):
        if entry["kind"] == NATIONAL_SURRENDER:
            sponsor = entry["payload"].get("sponsor")
            if sponsor and unit_id in sponsor["units"]:
                return sponsor["name"]
    return None


def naval_disposition(roll, friendly_neutral):
    roll = validate_roll(roll)
    if roll["roll_type"] != "1D10" or type(friendly_neutral) is not bool:
        raise ValueError("Roll one D10 for each naval unit and review friendly neutral access.")
    if roll["value"] != 10:
        return "capture"
    return "extended_to_friendly_neutral" if friendly_neutral else "scuttle_at_nearest_neutral"


def pending_naval_orders(entries):
    pending = {}
    for entry in entries:
        if entry["kind"] != NATIONAL_SURRENDER:
            continue
        row = entry["payload"]
        if row["operation"] == "unconditional":
            for uid, order in row["naval_orders"].items():
                pending[uid] = (order["result"], row["side"] if order["result"] == "capture" else "neutral")
        elif row["operation"] == "fleet_arrival":
            pending.pop(row["fleet_unit"], None)
    return pending


def validate_government_history(entries):
    seats, outcomes, used, arrivals = {}, {}, set(), set()
    precedents = {}
    for entry in entries:
        if entry["kind"] != NATIONAL_SURRENDER:
            precedents[entry["action_id"]] = entry
            continue
        row = entry["payload"]
        nation, operation = row["nation"], row["operation"]
        if operation == "fleet_arrival":
            outcome = outcomes.get(nation)
            uid = row["fleet_unit"]
            order = outcome["payload"]["naval_orders"].get(uid) if outcome else None
            stamp = nation, uid
            if (not order or row["cause"] != outcome["action_id"] or stamp in arrivals
                    or row.get("fleet_result") != order["result"] or row["side"] != outcome["payload"]["side"]):
                raise ValueError("Resolve each naval surrender order once after reaching the required port.")
            arrivals.add(stamp)
            continue
        if operation == "transfer":
            if (nation not in outcomes or row["cause"] != outcomes[nation]["action_id"]
                    or row["window"][0] <= outcomes[nation]["payload"]["window"][0]
                    or row["side"] != outcomes[nation]["payload"]["side"]):
                raise ValueError("Territory transfers start on the Game Turn after surrender or armistice.")
            continue
        if nation in outcomes or row["origin"] != seats.get(nation):
            raise ValueError("The government record is out of sequence or its nation has already surrendered.")
        if source := row.get("cause"):
            trigger = precedents.get(source)
            if (source, nation) in used or not trigger or trigger["kind"] not in (
                    "ground_overrun", "combat_decisive", "combat_stavka", "combat_retreat", "combat_advance", "airborne_assault_result"):
                raise ValueError("Use the recorded opposing attack or overrun once for this government.")
            used.add((source, nation))
        if operation == "seat" and nation in seats:
            raise ValueError("This government already has a recorded seat.")
        if operation in SURRENDER_RESULTS:
            outcomes[nation] = entry
        else:
            seats[nation] = row["destination"]
    return seats, outcomes
