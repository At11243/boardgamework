"""Named Soviet counter capabilities, R16a 17.C.10.l.vi (printed p162)."""

import re

from rules.sides import nationality_key


DOVATOR_COUNTER_ID = "vassal:133:240151"
SOVIET_SPECIAL_ACTION = "soviet_special_action"
SPECIAL_FORCES_STRANDED = "special_forces_stranded"
SOVIET_SKI_CONVERSION = "soviet_ski_conversion"
# Soviet OB v1.7, printed p47 / PDF p48.
SAPPER_ARMIES = frozenset(("vassal:133:241627", "vassal:133:241628"))
# The two imported representations of the same reviewed no. 1 reversible formation.
SKI_CONVERSION_PAIRS = {"vassal:133:241011": "1", "vassal:133:241182": "1"}
SKI_CONVERSION_CITIES = ("Major City", "Great City")
SOVIET_NAMES = ("soviet union", "ussr", "soviet", "the soviet union")


def verified_soviet_ground(definition):
    return (definition.get("review_status") == "Verified" and definition.get("counter_category") == "Ground unit"
            and nationality_key(definition.get("nationality") or "") in SOVIET_NAMES)


def is_dovator(definition):
    return (verified_soviet_ground(definition) and definition.get("unit_type") == "Cavalry"
            and (definition.get("designation") or "").strip().casefold() in ("dovator", "cavalry division dovator"))


def is_omsbon(definition):
    return (verified_soviet_ground(definition) and definition.get("unit_type") == "Commando/Special Forces"
            and re.fullmatch(r"OMSBON[ -]?[1-6]", (definition.get("designation") or "").strip(), re.IGNORECASE) is not None)
