"""Shared Axis-minor defection timing and Finnish armistice decisions."""

from rules.national_surrender import NATIONAL_SURRENDER, SURRENDER_RESULTS, finnish_armistice_evidence
from rules.romanian_defection import ROMANIAN_DEFECTION, ROMANIAN_NAMES


FINNISH_DECISION = "finnish_armistice_decision"
FINNISH_RETREAT = "finnish_defection_retreat"
FINNISH_NAMES = {"finland", "finnish"}
DEFECTION_NAMES = {ROMANIAN_DEFECTION: ROMANIAN_NAMES, FINNISH_DECISION: FINNISH_NAMES}
DEFECTION_ESCAPE = "defection_port_escape"


def finnish_rejection_result(row):
    if row.get("operation") != "peace" or row.get("turn_start") is not True:
        raise ValueError("Review the Finnish armistice at the start of the Game Turn.")
    finnish_armistice_evidence(row, row.get("date"))
    if row.get("roll") is not None:
        raise ValueError("The Finnish political decision follows the two players' choices.")
    if row.get("decision") == "soviet_reject":
        return "stays_axis"
    if row.get("decision") == "german_reject":
        return "defected"
    raise ValueError("Record the Soviet rejection or Germany's rejection after Soviet acceptance.")


def validate_finnish_decision_history(entries):
    rejection = None
    settled = False
    defection = None
    retreated = set()
    for entry in entries:
        row = entry.get("payload", {})
        if entry["kind"] == FINNISH_DECISION:
            if rejection or settled:
                raise ValueError("Finland's armistice decision has already been settled.")
            rejection = row
            if row["result"] == "defected":
                defection = entry["action_id"]
        elif entry["kind"] == FINNISH_RETREAT:
            uid = row["counter_changes"][0]["unit_id"]
            if (not defection or row["source_id"] != defection or uid in retreated
                    or rejection["pending_separation"].get(uid) != "retreat"
                    or row["path"][0] != rejection["separation_origins"][uid]
                    or row["window"][0] != rejection["window"][0]):
                raise ValueError("Resolve each Finnish defection retreat once in the defection Game Turn.")
            retreated.add(uid)
        elif entry["kind"] == NATIONAL_SURRENDER and row["nation"] == "finland" and row["operation"] in SURRENDER_RESULTS:
            if rejection and (rejection["result"] == "defected"
                              or (row.get("terms") or {}).get("policy") == "finnish_armistice"):
                raise ValueError("The recorded rejection determines Finland's status until surrender.")
            settled = True
    return rejection


def replacement_barred(defections, nation, side, turn):
    defected = defections.get(nation)
    return defected is not None and (side == "axis" or turn < defected + 7)


def defection_sides(entries):
    return {name: "axis" for entry in entries
            if entry["kind"] in DEFECTION_NAMES and entry["payload"].get("result") in ("defected", "surrendered")
            for name in DEFECTION_NAMES[entry["kind"]]}


def update_defection_sides(sides, entry):
    if entry["kind"] in DEFECTION_NAMES:
        result = entry["payload"].get("result")
        if result in ("defected", "surrendered"):
            sides.update(dict.fromkeys(DEFECTION_NAMES[entry["kind"]], "allied" if result == "defected" else "neutral"))
