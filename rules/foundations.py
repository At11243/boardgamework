"""UI-independent TSWW rules foundations (F01, F02, F03, F06).

Governing edition: TSWW Production Rules v1.6a (R16a), copyright 2023.
Charts companion: TSWW General Charts v1.6 (C16), copyright 2019.
"""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
import math
import re

DECISION_STATUSES = (
    "allowed",
    "prohibited",
    "insufficient_information",
    "manual_check",
)

OPTIONAL_RULES_REGISTRY = {
    "fog_of_war": {
        "name": "Fog of War",
        "modes": ("off", "mist", "foggy", "pea_souper"),
        "default": "off",
        "source": {"document": "R16a", "rule": "2.K", "printed_page": 10, "pdf_page": 12},
    },
    "fog_of_war_combat_withholding": {
        "name": "Fog of War Combat Resolution (Withholding)",
        "default": False,
        "source": {"document": "R16a", "rule": "2.K.8", "printed_page": 12, "pdf_page": 14},
    },
    "five_day_variant": {
        "name": "The 5 Day Game Variant",
        "default": False,
        "source": {"document": "R16a", "rule": "2.L", "printed_page": 12, "pdf_page": 14},
    },
    "air_order_randomisation": {
        "name": "Randomisation of Air Movement Order",
        "default": False,
        "source": {"document": "R16a", "rule": "6.3.b.iii.1", "printed_page": 34, "pdf_page": 36},
    },
    "tactical_rebasing": {
        "name": "Tactical Rebasing",
        "default": False,
        "source": {"document": "R16a", "rule": "8.E", "printed_page": 49, "pdf_page": 51},
    },
    "mid_course_interception": {
        "name": "Mid-Course Interception",
        "default": False,
        "source": {"document": "R16a", "rule": "8.I", "printed_page": 56, "pdf_page": 58},
    },
    "mid_course_aa": {
        "name": "Mid-Course Antiaircraft Combat",
        "default": False,
        "source": {"document": "R16a", "rule": "8.J", "printed_page": 56, "pdf_page": 58},
    },
    "going": {
        "name": "Going",
        "default": False,
        "source": {"document": "R16a", "rule": "10.O", "printed_page": 80, "pdf_page": 82},
    },
    "naval_interception": {
        "name": "Naval Interception",
        "default": False,
        "source": {"document": "R16a", "rule": "13.S", "printed_page": 95, "pdf_page": 97},
    },
    "mines": {
        "name": "Naval Mines",
        "default": False,
        "source": {"document": "R16a", "rule": "14.I", "printed_page": 107, "pdf_page": 109},
    },
    "fast_attack_squadrons": {
        "name": "Fast Attack Squadrons",
        "default": False,
        "source": {"document": "R16a", "rule": "14.J", "printed_page": 108, "pdf_page": 110},
    },
    "wmd": {
        "name": "Weapons of Mass Destruction",
        "default": False,
        "source": {"document": "R16a", "rule": "14.L", "printed_page": 110, "pdf_page": 112},
    },
    "no_qm_overseas_supply": {
        "name": "Overseas Supply Without Quartermasters",
        "default": False,
        "source": {"document": "R16a", "rule": "15.E", "printed_page": 117, "pdf_page": 119},
    },
}


def source_locator(document, rule, *, printed_page=None, pdf_page=None, note=""):
    """Create a validated source citation (REFERENCE_SOURCES.md convention)."""
    if not isinstance(document, str) or not document.strip():
        raise ValueError("Source document identifier must be nonempty text.")
    if not isinstance(rule, str) or not rule.strip():
        raise ValueError("Rule or chart section must be nonempty text.")
    for name, page in (("printed_page", printed_page), ("pdf_page", pdf_page)):
        if page is not None and (type(page) is not int or page < 1):
            raise ValueError(f"Source {name} must be a positive integer.")
    if not isinstance(note, str):
        raise ValueError("Source note must be text.")
    record = {
        "document": document.strip(),
        "rule": rule.strip(),
        "printed_page": printed_page,
        "pdf_page": pdf_page,
    }
    if note.strip():
        record["note"] = note.strip()
    return record


def validate_source_locator(locator):
    if not isinstance(locator, dict):
        raise ValueError("Invalid source locator.")
    checked = source_locator(
        locator.get("document", ""),
        locator.get("rule", ""),
        printed_page=locator.get("printed_page"),
        pdf_page=locator.get("pdf_page"),
        note=locator.get("note", ""),
    )
    extra = {k: deepcopy(v) for k, v in locator.items() if k not in checked}
    return {**extra, **checked}


def default_rules_profile():
    """Return the governing v1.6a rules profile and default optional-rule state."""
    return {
        "version": 1,
        "governing_edition": "1.6a",
        "charts_edition": "1.6",
        "source_overrides": {
            "combat_declaration": "declare_all_before_resolution",
            "fraction_retention": "retain_unless_mechanic_specifies",
            "pre_movement_air_timing": "airbase_attacks_and_spotting_before_other_movement",
        },
        "options": {
            key: spec["default"] for key, spec in OPTIONAL_RULES_REGISTRY.items()
        },
    }


def validate_rules_profile(profile):
    if not isinstance(profile, dict) or profile.get("version") != 1:
        raise ValueError("Invalid campaign rules profile.")
    if profile.get("governing_edition") != "1.6a":
        raise ValueError("Governing rulebook edition must be '1.6a'.")
    if profile.get("charts_edition") != "1.6":
        raise ValueError("Charts edition must be '1.6'.")
    overrides = profile.get("source_overrides")
    if (
        not isinstance(overrides, dict)
        or overrides.get("combat_declaration") != "declare_all_before_resolution"
        or overrides.get("fraction_retention") != "retain_unless_mechanic_specifies"
    ):
        raise ValueError("Invalid governing source overrides in rules profile.")
    options = profile.get("options")
    if not isinstance(options, dict):
        raise ValueError("Rules profile options must be a dictionary.")
    result = deepcopy(profile)
    for key, spec in OPTIONAL_RULES_REGISTRY.items():
        val = options.get(key, spec["default"])
        if "modes" in spec:
            if val not in spec["modes"]:
                raise ValueError(f"Invalid mode for optional rule '{key}': {val}")
        else:
            if type(val) is not bool:
                raise ValueError(f"Optional rule '{key}' must be True or False.")
        result["options"][key] = val
    if result["options"].get("five_day_variant") is True:
        # Checklist P01: 5-day variant is a distinct mode not yet automated.
        pass
    return result


def to_fraction(value):
    """Convert int, Decimal, Fraction, or exact string into an exact Fraction.

    Rule 2.A (printed p8 / PDF p10): fractions are always retained unless stated
    otherwise; '*' denotes 1/2 and '#' denotes 1/4.
    """
    if isinstance(value, Fraction):
        return value
    if type(value) is int:
        return Fraction(value)
    if isinstance(value, Decimal):
        return Fraction(value)
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("Numeric value must be finite.")
        return Fraction(str(value))
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("Blank rating cannot be converted to a number.")
        if text == "*":
            return Fraction(1, 2)
        if text == "#":
            return Fraction(1, 4)
        m_star = re.fullmatch(r"([+-]?\d+)\s*\*", text)
        if m_star:
            whole = int(m_star.group(1))
            return Fraction(whole) + (Fraction(-1, 2) if whole < 0 else Fraction(1, 2))
        m_hash = re.fullmatch(r"([+-]?\d+)\s*#", text)
        if m_hash:
            whole = int(m_hash.group(1))
            return Fraction(whole) + (Fraction(-1, 4) if whole < 0 else Fraction(1, 4))
        m_mixed = re.fullmatch(r"([+-]?\d+)\s+(\d+/\d+)", text)
        if m_mixed:
            whole = int(m_mixed.group(1))
            part = Fraction(m_mixed.group(2))
            return Fraction(whole) + (-part if whole < 0 else part)
        try:
            return Fraction(text)
        except (ValueError, ZeroDivisionError) as error:
            raise ValueError(f"Cannot parse exact fraction from '{value}'.") from error
    raise ValueError(f"Unsupported numeric type: {type(value).__name__}")


def parse_printed_combat_rating(text, *, vs_partisan_or_special_forces=False):
    """Parse literal printed combat rating per R16a 5.A.2 (printed p25 / PDF p27).

    - '(1)' = 1/2 combat point normally, or 1 vs Partisans / Special Forces.
    - '(0)' = 0 combat points normally, or 1/2 vs Partisans / Special Forces.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Combat rating is missing or unknown.")
    clean = text.strip()
    if clean == "(1)":
        return Fraction(1) if vs_partisan_or_special_forces else Fraction(1, 2)
    if clean == "(0)":
        return Fraction(1, 2) if vs_partisan_or_special_forces else Fraction(0)
    return to_fraction(clean)


def format_fraction(value):
    """Format an exact Fraction for readable UI and JSON persistence."""
    frac = to_fraction(value)
    if frac.denominator == 1:
        return str(frac.numerator)
    # Check if terminating decimal with <= 3 decimal places
    denom = frac.denominator
    while denom % 2 == 0:
        denom //= 2
    while denom % 5 == 0:
        denom //= 5
    if denom == 1:
        return str(Decimal(frac.numerator) / Decimal(frac.denominator))
    return f"{frac.numerator}/{frac.denominator}"


def floor_whole(value):
    """Mechanic-specific rounding down (e.g. Pursuit 6.3.e, Reaction 7.C.2.h)."""
    return math.floor(to_fraction(value))


def ceil_whole(value):
    """Mechanic-specific rounding up (e.g. Overrun SP losses 7.E.3.b, FoW 2.K.8.b)."""
    return math.ceil(to_fraction(value))


def decision_result(
    status,
    explanation,
    *,
    value=None,
    inputs=None,
    modifiers=(),
    sources=(),
    manual_checks=(),
):
    """Build a standardized, UI-independent rule decision result (F02)."""
    if status not in DECISION_STATUSES:
        raise ValueError(f"Invalid decision status: {status}")
    if not isinstance(explanation, str) or not explanation.strip():
        raise ValueError("Decision explanation must be nonempty text.")
    if not isinstance(sources, (list, tuple)) or not sources:
        raise ValueError("Every rule decision must cite at least one governing source.")

    serialized_value = format_fraction(value) if isinstance(value, Fraction) else deepcopy(value)
    return {
        "version": 1,
        "status": status,
        "value": serialized_value,
        "explanation": explanation.strip(),
        "inputs": deepcopy(inputs or {}),
        "modifiers": [deepcopy(m) for m in modifiers],
        "sources": [validate_source_locator(s) for s in sources],
        "manual_checks": [str(c).strip() for c in manual_checks if str(c).strip()],
    }