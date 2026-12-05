"""R16a Rule 12 and the C16 antiaircraft charts, pp6, 22 and 25."""
from fractions import Fraction

from rules.air_defense import FIGHTER_CODES
from rules.foundations import ceil_whole, floor_whole, to_fraction
from rules.sides import nationality_key


HEAVY_AA_MODE = "heavy_aa_mode"
ORGANIC_AA_DESTROYED = "organic_aa_destroyed"
AA_CHARGES = 4
AA_MISSIONS = {"cas", "carpet", "operational", "strategic", "naval_bombing", "naval_torpedo", "bai", "sea_bai", "bridge"}
ORGANIC_NATIONS = ("western", "soviet", "minor_axis", "italy", "germany", "neutral")
# Facility rows are cumulative with settlements and ports. Dockyard values
# are the parenthetical entries in the Naval Base (Dockyard) chart row.
ORGANIC_AA = {
    "Great City": ((5, 1, 1, 1, 5, 1), (5, 3, 1, 1, 5, 1), (5, 4, 1, 1, 6, 2)),
    "Major City": ((2, 0, 1, 0, 3, 1), (3, 2, 1, 1, 3, 1), (4, 3, 1, 0, 5, 1)),
    "Small City": ((1, 0, 0, 0, 2, 0), (2, 1, 1, 0, 3, 0), (3, 2, 0, 0, 4, 1)),
    "Large Town": ((1, 0, 0, 0, 1, 0), (2, 0, 0, 0, 2, 0), (2, 1, 0, 0, 3, 0)),
    "Naval Base": ((2, 2, 1, 1, 1, 1), (2, 2, 1, 1, 2, 1), (2, 2, 1, 1, 1, 1)),
    "Dockyard": ((2, 1, 1, 1, 1, 1), (4, 1, 1, 2, 2, 1), (4, 2, 1, 1, 2, 1)),
    "Shipyard": ((1, 0, 1, 1, 1, 0), (2, 0, 1, 1, 1, 0), (2, 1, 1, 1, 2, 1)),
    "Factory": ((1, 0, 1, 0, 1, 0), (2, 1, 1, 1, 2, 0), (2, 2, 1, 0, 3, 1)),
    "Great Port": ((2, 1, 1, 1, 2, 1), (5, 1, 1, 1, 3, 1), (5, 1, 1, 1, 2, 1)),
    "Large Port": ((1, 0, 0, 1, 1, 0), (3, 0, 1, 1, 2, 1), (3, 1, 0, 1, 1, 0)),
    "General Port": ((1, 0, 0, 0, 1, 0), (1, 0, 0, 1, 1, 0), (2, 0, 0, 0, 1, 0)),
    "Small Port": ((1, 0, 0, 0, 0, 0), (1, 0, 0, 0, 0, 0), (1, 0, 0, 0, 1, 0)),
    "Oil Facility": ((1, 5, 5, 0, 3, 1), (1, 5, 7, 2, 3, 1), (1, 8, 5, 0, 8, 1)),
}
WESTERN = {"united kingdom", "great britain", "britain", "british commonwealth", "canada", "australia", "new zealand",
           "south africa", "british india", "united states", "united states of america", "usa", "u.s.a."}
MINOR_AXIS = {"finland", "finnish", "romania", "rumania", "hungary", "bulgaria", "slovakia", "croatia"}


def aa_nation(nation):
    nation = nationality_key(nation or "")
    if nation in WESTERN:
        return "western"
    if nation in MINOR_AXIS:
        return "minor_axis"
    if nation in ("soviet union", "ussr", "soviet", "russia"):
        return "soviet"
    if nation in ("free allied", "free france", "free polish"):
        return "free_allied"
    return nation if nation in ORGANIC_NATIONS else None


def organic_aa(feature, nation, calendar):
    year, month, half = calendar
    day = year, month, 2 if half == "II" else 1
    boundaries = ((1940, 9, 2), (1941, 9, 2), (1942, 9, 2))
    if feature not in ORGANIC_AA or nation not in ORGANIC_NATIONS or not boundaries[0] <= day < (1943, 9, 2):
        return None
    period = sum(day >= boundary for boundary in boundaries) - 1
    return ORGANIC_AA[feature][period][ORGANIC_NATIONS.index(nation)]


def organic_ground_strength(evidence):
    """Organic AA has half its current AA points in local ground defence (5.A.3.h)."""
    if not evidence:
        return Fraction()
    rated = sum(evidence["assets"].values())
    limit = evidence["recovery_limit"]
    return Fraction(min(rated, limit) if limit is not None else rated, 2)


def naval_heavy_aa(code, flotilla=False):
    if code in ("BB", "BBV", "BC", "BD", "CV", "CVL", "CVE", "CVS", "CVF", "CAV") or code.startswith(("CA", "CL")):
        return Fraction(3, 5)
    if code in ("DD", "DE") and flotilla:
        return Fraction(9, 10)
    if code == "NSP":
        return Fraction(1, 2)
    return Fraction(0) if code == "SSF" else Fraction(3, 4)


def naval_aa_points(printed, spent, port):
    points = to_fraction(printed)
    if points < 0 or type(spent) is not int or not 0 <= spent <= AA_CHARGES:
        raise ValueError("Review the ship's AA rating and magazine charges.")
    if port or spent < AA_CHARGES or not points:
        return points
    # Campaign ruling: 12.E.2.b governs the post-depletion AA rating at sea.
    return floor_whole(points / 5)


def escort_aa_weights(record):
    """Apply the average times half the current escort count, rounded down (R16a 9.A.4.d)."""
    return {uid: Fraction(len(escorts) // 2, len(escorts))
            for escorts in record.get("escort_groups", {}).values() for uid in escorts}


def naval_aa_expenditure(record):
    if not record or record.get("port") or not any(plane["strength"] for plane in record["aircraft"].values()):
        return set()
    use_heavy = all(plane["type"].endswith("B") for plane in record["aircraft"].values()) and record["mission"] == "naval_bombing"
    field = "heavy" if use_heavy else "points"
    weights = escort_aa_weights(record)
    return {source["id"] for source in record["sources"] if source["class"] == "ship"
            and source["spent"] < AA_CHARGES and to_fraction(source[field]) * weights.get(source["id"], 1) > 0}


def expend_naval_aa(unit):
    return {**unit, "naval_aa_spent": unit.get("naval_aa_spent", 0) + 1}


def replenish_naval_aa(unit):
    if not unit.get("naval_aa_spent"):
        raise ValueError("AA replenishment requires recorded expenditure.")
    return {key: value for key, value in unit.items() if key != "naval_aa_spent"}


def technical_means(nation, year, *, static, german_radar_area=False):
    if nation == "western":
        return 2, year >= 1942 and (static or year >= 1944)
    if nation == "germany":
        return (1 if year < 1943 else 2), year >= 1942 and static and german_radar_area
    if nation == "italy":
        return int(year >= 1942), False
    if nation in ("minor_axis", "free_allied", "soviet", "neutral"):
        return {"minor_axis": 1, "free_allied": 2}.get(nation, 0), False
    raise ValueError("Review the AA technical means for the firing nationality.")


def target_aa(record, plane):
    """Calculate one target AA strength and DRM from saved evidence."""
    sources = record["sources"]
    kind, codes = plane["type"], plane["codes"]
    category = ("HF" if "HF" in kind and kind in FIGHTER_CODES else "F" if kind in FIGHTER_CODES
                else next((candidate for candidate in ("HB", "A", "D", "B") if kind.endswith(candidate)), "other"))
    mission, year = record["mission"], record["year"]
    weights = escort_aa_weights(record)
    included = []
    for source in sources:
        naval = source["class"] == "ship"
        heavy_only = mission == "strategic" or naval and mission != "naval_torpedo" and category in ("B", "HB")
        points = to_fraction(source["heavy" if heavy_only else "points"]) * weights.get(source["id"], 1)
        if points:
            included.append((source, points))
    average = sum(points for _, points in included) / record["divisor"]
    base = ceil_whole(average) if mission in ("bai", "sea_bai") else floor_whole(average)
    if not base:
        return {"base": 0, "strength": 0, "modifier": 0, "automatic_loss": False}
    determined = record["determined"]
    strength = base * (2 if "L" in codes else 1) * (2 if determined else 1)
    automatic_loss = determined and base >= 10
    means = {(record["nem"], record["naval_radar"]) if source["class"] == "ship" else
             technical_means(source["nation"], year, static=source.get("static", record["static"]) or source["class"] == "positional",
                             german_radar_area=source.get("german_radar_area", record["german_radar_area"]))
             for source, _ in included}
    if len({modifier for modifier, _ in means}) != 1 or len(means) > 1 and any(
            source["class"] == "ship" for source, _ in included):
        raise ValueError("The contributing AA uses different efficiency or radar modifiers. Review the combined AA manually.")
    modifier = next(iter(means))[0]
    radar = any(radar for _, radar in means)
    if mission in ("strategic", "carpet"):
        modifier += ({"F": 2, "HF": 2, "A": 2, "D": 2, "B": 1, "HB": 1}.get(category, 3)
                     + int(mission == "carpet" and category == "HB" and year >= 1943))
    else:
        modifier += {"F": 1, "HF": 1, "A": 0, "D": int((year, record["month"]) > (1942, 1)), "B": 1, "HB": 2}.get(category, 2)
    modifier += int(radar) - int(record["night"] and not radar) + 3 * automatic_loss
    modifier -= 2 * int(codes == "H" or plane.get("high_altitude_recon", False))
    modifier += record["extra_drm"]
    return {"base": base, "strength": strength, "modifier": modifier, "automatic_loss": automatic_loss}


def validate_aa_fire(record, mission_ids, *, fired=True):
    if (not isinstance(record, dict) or record.get("mission") not in AA_MISSIONS
            or record.get("side") not in ("axis", "allied") or type(record.get("year")) is not int
            or type(record.get("month")) is not int or not 1 <= record["month"] <= 12
            or type(record.get("divisor")) is not int or record["divisor"] < 1 or type(record.get("extra_drm")) is not int
            or any(type(record.get(field)) is not bool for field in ("night", "static", "german_radar_area", "determined"))
            or not isinstance(record.get("aircraft"), dict) or set(record["aircraft"]) - mission_ids
            or not isinstance(record.get("sources"), list) or not isinstance(record.get("unconfirmed_organic"), list)):
        raise ValueError("Record the reviewed AA sources, conditions and participating aircraft.")
    if record["mission"].startswith("naval_") and (type(record.get("nem")) is not int or type(record.get("naval_radar")) is not bool):
        raise ValueError("Record the task group's NEM and radar review.")
    if record["mission"] == "bai" and (record["divisor"] != 7 or record["determined"]):
        raise ValueError("Land interdiction averages AA over the seven-hex zone.")
    if record["mission"] == "sea_bai" and record["determined"]:
        raise ValueError("Use ordinary area AA against sea-zone interdiction.")
    ids = set()
    for source in record["sources"]:
        if (not isinstance(source, dict) or not isinstance(source.get("id"), str) or source["id"] in ids
                or source.get("class") not in ("organic", "positional", "heavy_mobile", "light", "ship")
                or not 0 <= to_fraction(source.get("heavy")) <= to_fraction(source.get("points"))):
            raise ValueError("Record one reviewed AA rating per source.")
        ids.add(source["id"])
        for field in ("static", "german_radar_area"):
            if field in source and (record["mission"] not in ("bai", "sea_bai", "bridge") or type(source[field]) is not bool):
                raise ValueError("Record local radar evidence only for missions with multiple firing sites.")
        if source["class"] == "ship":
            if record["mission"] == "sea_bai":
                raise ValueError("Only land batteries count against sea-zone interdiction.")
            if (not isinstance(source.get("code"), str) or type(source.get("flotilla")) is not bool
                    or type(record.get("nem")) is not int or type(record.get("naval_radar")) is not bool
                    or type(record.get("port")) is not bool):
                raise ValueError("Record the reviewed ship type and whether it fires from port.")
            points = naval_aa_points(source.get("printed"), source.get("spent"), record["port"])
            if (points != to_fraction(source["points"])
                    or points * naval_heavy_aa(source["code"], source["flotilla"]) != to_fraction(source["heavy"])):
                raise ValueError("Use the ship's current AA ammunition and the Naval Gunnery Split Chart.")
    if "escort_groups" in record:
        groups = record["escort_groups"]
        eligible = {source["id"] for source in record["sources"]
                    if source["class"] == "ship" and source["code"] != "CVE"}
        if (not record["mission"].startswith("naval_") or not isinstance(groups, dict) or not groups
                or any(not isinstance(key, str) or not key or not isinstance(members, list) or not members
                       or any(not isinstance(uid, str) or uid not in eligible for uid in members) for key, members in groups.items())):
            raise ValueError("Record the contributing Escort/Support Group's individual escorts.")
        all_escorts = [uid for members in groups.values() for uid in members]
        if len(all_escorts) != len(set(all_escorts)):
            raise ValueError("Each escort can contribute to only one Escort/Support Group.")
    for plane in record["aircraft"].values():
        if (not isinstance(plane, dict) or not isinstance(plane.get("type"), str) or not isinstance(plane.get("codes"), str)
                or type(plane.get("steps")) is not int or plane["steps"] not in (1, 2)
                or type(plane.get("auto_eliminated", False)) is not bool
                or any(plane.get(field) != expected for field, expected in target_aa(record, plane).items())):
            raise ValueError("AA strength, modifiers and mandatory hits must match the saved firing evidence.")
    expected_heavy = ([source["id"] for source in record["sources"] if source["class"] == "heavy_mobile"]
                      if fired and any(plane["strength"] for plane in record["aircraft"].values()) else [])
    if record.get("firing_heavy") != expected_heavy:
        raise ValueError("A Heavy AA unit locks its deployment only when it fires.")
    return record["aircraft"]


def bombing_aa_payload(payload, air_result, aa_result, *, extra_return=False, determined=False, naval=False):
    """Return targeted and dispersed payload under 11.C.3, 12.D and 8.B.7."""
    if air_result in ("2", "2R"):
        return Fraction(), Fraction()
    already_returning = air_result in ("R", "R*")
    payload = to_fraction(payload) * {"R": Fraction(1, 4), "R*": Fraction(1, 2)}.get(air_result, 1)
    if extra_return:
        aa_result = "R"
    if aa_result == "2" and not already_returning:
        return Fraction(), Fraction()
    if aa_result == "R":
        dropped, dispersed = payload * Fraction(3, 4), payload * Fraction(3, 4)
    elif aa_result in ("1", "1R", "R*"):
        dropped = payload / 2 if aa_result != "R*" and not already_returning else payload
        dispersed = min(dropped, ceil_whole(payload / 4))
    else:
        dropped, dispersed = payload, Fraction()
    if determined:
        dispersed = dispersed / 4 if naval else Fraction()
    return dropped - dispersed, dispersed
