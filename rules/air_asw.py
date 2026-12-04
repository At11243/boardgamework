"""R16a 8.K.4.a–b and 13.O.8, printed pp57/93, and C16 p21."""

from fractions import Fraction

from rules.dice import validate_roll
from rules.foundations import ceil_whole, to_fraction
from rules.naval_combat import SEA_EFFECTS_DRM, naval_success


AIR_ASW = "air_asw"
AIR_ASW_ROWS = {
    1941: ("M", "M", "M", "M", "M", "S*", "S*", "S", "S", "H*"),
    1942: ("M", "M", "M", "M", "S*", "S*", "S", "S", "H*", "H*"),
    1943: ("M", "M", "S*", "S", "S", "S", "H*", "H", "H", "H"),
}
AIR_ASW_CONVERSION = {
    "campaign_british": (1, 1, Fraction(3, 2)),
    "commonwealth": (Fraction(1, 2), 1, Fraction(3, 2)),
    "germany": (Fraction(1, 2),) * 3,
    "free_allied": (Fraction(1, 2),) * 3,
    "usa": (Fraction(1, 2), Fraction(1, 2), Fraction(3, 2)),
}


def air_asw_inputs(row):
    band, wing, year = row.get("band"), to_fraction(row.get("wings")), row.get("year")
    reach, distance = to_fraction(row.get("reach")), row.get("distance")
    navy, sea, radar = row.get("navy"), row.get("sea"), row.get("radar")
    if (band not in ("normal", "extended") or type(row.get("multi_engine")) is not bool
            or band == "extended" and not row["multi_engine"]
            or wing not in (Fraction(1, 2), 1) or year not in AIR_ASW_ROWS
            or reach <= 0 or type(distance) is not int or not 0 <= distance or
            distance + 2 > reach * (Fraction(3, 2) if band == "extended" else 1)
            or navy not in AIR_ASW_CONVERSION or sea not in SEA_EFFECTS_DRM or type(radar) is not bool
            or type(row.get("attack_drm")) is not int or type(row.get("detection_drm")) is not int
            or type(row.get("winter_line", False)) is not bool):
        raise ValueError("Review the aircraft's ASW chart row, range and two-hex margin, strength and operating modifiers.")
    raw = row.get("bombing")
    bombing = Fraction(1, 2) if raw == "*" else to_fraction(raw)
    if row.get("supply") in ("E1", "U1"):
        bombing /= 2
    if bombing <= 0:
        raise ValueError("Air ASW requires a positive reviewed operational bombing factor.")
    index = year - 1941
    attempts = ceil_whole(bombing * AIR_ASW_CONVERSION[navy][index])
    western = navy != "germany"
    mods = {"reviewed": row["attack_drm"], "sea": SEA_EFFECTS_DRM[sea], "wing": int(wing == 1),
            "extended": -int(band == "extended"), "radar": ((1, 2, 2) if western else (0, 0, 1))[index] if radar else 0}
    if row.get("winter_line"):
        mods["winter_line"] = 2
    return attempts, mods


def apply_air_asw(reduced, results):
    reductions = results.count("H*")
    destroyed = "H" in results or reductions > int(not reduced)
    return {"destroyed": destroyed, "reduced": reduced or reductions > 0,
            "contact_lost": any(result != "M" for result in results),
            "torpedo_multiplier": "0" if destroyed or "S" in results else
            "1/2" if reductions or "S*" in results else "1"}


def air_asw_result(row, roll):
    attempts, attack_mods = air_asw_inputs(row)
    detection = roll("Air ASW detection")
    found = naval_success(detection["value"], row["detection_drm"] - int(row.get("winter_line", False))) == "S"
    shots, results = [], []
    if found:
        for _ in range(attempts):
            die = roll("Air ASW attack")
            shots.append(die)
            results.append(AIR_ASW_ROWS[row["year"]][min(10, max(1, die["value"] + sum(attack_mods.values()))) - 1])
    return {"detection": detection, "detected": found, "attack_modifiers": attack_mods, "shots": shots,
            "results": results, **apply_air_asw(row["before_patrol"]["reduced"] and not row.get("partner"), results)}


def validate_air_asw_dice(row):
    review = row.get("effect")
    if not isinstance(review, dict) or not isinstance(review.get("shots"), list):
        raise ValueError("Record the air ASW detection and attack dice.")
    dice = iter([review.get("detection"), *review["shots"]])

    def roll(_):
        die = validate_roll(next(dice, None))
        if die["roll_type"] != "1D10":
            raise ValueError("Air ASW uses D10s for detection and each attack.")
        return die

    if review != air_asw_result(row, roll) or next(dice, None) is not None:
        raise ValueError("The air ASW results must match its recorded rolls and chart inputs.")
    return review
