"""UI-independent TSWW rules foundations (F01, F02, F03, F06).

Governing edition: TSWW Production Rules v1.6a (R16a), copyright 2023.
Charts companion: TSWW General Charts v1.6 (C16), copyright 2019.
"""
from copy import deepcopy
from decimal import Context, Decimal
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
        "support": "partial",
        "coverage": "Ground reconnaissance and reviewed stack disclosures are supported. Players handle other concealment.",
        "source": {"document": "R16a", "rule": "2.K", "printed_page": 10, "pdf_page": 12},
    },
    "fog_of_war_combat_withholding": {
        "name": "Fog of War Combat Resolution (Withholding)",
        "default": False,
        "requires": {"fog_of_war": ("mist", "foggy", "pea_souper")},
        "coverage": "Withheld stacking points and follow-up attacks require a combat workflow.",
        "source": {"document": "R16a", "rule": "2.K.8", "printed_page": 12, "pdf_page": 14},
    },
    "five_day_variant": {
        "name": "The 5 Day Game Variant",
        "default": False,
        "coverage": "Requires the five-day calendar, adapted ground ratings and the variant phase sequence.",
        "source": {"document": "R16a", "rule": "2.L", "printed_page": 12, "pdf_page": 14},
    },
    "air_order_randomisation": {
        "name": "Randomisation of Air Movement Order",
        "default": False,
        "support": "supported",
        "coverage": "Coin toss and alternating eligible Movement and Combat air launches from the next entry to Movement. Naval Cooperation is excluded.",
        "source": {"document": "R16a", "rule": "6.3.b.iii.1", "printed_page": 34, "pdf_page": 36},
    },
    "tactical_rebasing": {
        "name": "Tactical Rebasing",
        "default": False,
        "support": "partial",
        "coverage": "Replaces ordinary Transfer (8.D) and requires Air Return to the departure airbase. Players handle tactical rebasing and its later mission restrictions.",
        "source": {"document": "R16a", "rule": "8.E", "printed_page": 48, "pdf_page": 50},
    },
    "mid_course_interception": {
        "name": "Mid-Course Interception",
        "default": False,
        "support": "partial",
        "coverage": "Enables outbound daylight fighter formations and departure-base escorts on ground-airlift routes, reviewed GSP-drop contacts, and reviewed interception casualties in Air Return. Players review front-line distance where applicable.",
        "source": {"document": "R16a", "rule": "8.I", "printed_page": 56, "pdf_page": 58},
    },
    "mid_course_aa": {
        "name": "Mid-Course Antiaircraft Combat",
        "default": False,
        "support": "partial",
        "coverage": "Calculates AA along entered ground-airlift outbound routes and supported bombing return routes. Reviewed GSP-drop contacts and overflight casualties remain available. Outbound bombing routes require player review.",
        "source": {"document": "R16a", "rule": "8.J", "printed_page": 56, "pdf_page": 58},
    },
    "heavy_aa_ground_penalty": {
        "name": "Heavy AA ground combat penalty after firing",
        "default": False,
        "support": "supported",
        "coverage": "A Heavy AA unit that fired during this Combat Phase has zero attack and half defence for the remainder of the phase.",
        "source": {"document": "R16a", "rule": "12.A.1.a.ii", "printed_page": 85, "pdf_page": 87},
    },
    "going": {
        "name": "Going",
        "default": False,
        "support": "supported",
        "coverage": "Applies the Going chart to attacker CEV using the unit's type, target terrain and recorded weather.",
        "source": {"document": "R16a", "rule": "10.O", "printed_page": 80, "pdf_page": 82},
    },
    "naval_interception": {
        "name": "Naval Interception",
        "default": False,
        "coverage": "Requires the optional spotted-target pursuit and interruption procedure under 13.S.",
        "source": {"document": "R16a", "rule": "13.S", "printed_page": 95, "pdf_page": 97},
    },
    "naval_long_sea_time": {
        "name": "Eight-segment naval sea time",
        "default": False,
        "support": "supported",
        "coverage": "Allows a reviewed departure to use up to eight consecutive naval movement segments, with fuel tracking and port recovery.",
        "source": {"document": "R16a", "rule": "9.E.4", "printed_page": 62, "pdf_page": 64},
    },
    "mines": {
        "name": "Naval Mines",
        "default": False,
        "coverage": "Requires the optional minelaying, clearance and minefield resolution workflow.",
        "source": {"document": "R16a", "rule": "14.I", "printed_page": 107, "pdf_page": 109},
    },
    "fast_attack_squadrons": {
        "name": "Fast Attack Squadrons",
        "default": False,
        "coverage": "Requires the optional squadron mission and combat procedure.",
        "source": {"document": "R16a", "rule": "14.J", "printed_page": 108, "pdf_page": 110},
    },
    "wmd": {
        "name": "Weapons of Mass Destruction",
        "default": False,
        "coverage": "Requires the optional scenario and resolution procedure under 14.L.",
        "source": {"document": "R16a", "rule": "14.L", "printed_page": 110, "pdf_page": 112},
    },
    "no_qm_overseas_supply": {
        "name": "Overseas Supply Without Quartermasters",
        "default": False,
        "support": "supported",
        "coverage": "Enables the alternative overseas routes, including exclusive rail capacity commitments and port or airbase supply.",
        "source": {"document": "R16a", "rule": "15.E", "printed_page": 117, "pdf_page": 119},
    },
    "corps_offensive_same_hex": {
        "name": "Offensive Supply Only in the Corps HQ Hex",
        "default": False,
        "support": "supported",
        "coverage": "Limits Offensive Supply from a Corps HQ to the units stacked in its hex.",
        "source": {"document": "R16a", "rule": "15.P.4", "printed_page": 126, "pdf_page": 128},
    },
}
OPTIONAL_RULES_CHANGE = "optional_rules_change"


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
    return result


def optional_rule_blocker(options, key):
    """Explain why a requested choice cannot take effect in the current profile."""
    spec = OPTIONAL_RULES_REGISTRY[key]
    for dependency, allowed in spec.get("requires", {}).items():
        if effective_option(options, dependency) not in allowed:
            return f"Requires {OPTIONAL_RULES_REGISTRY[dependency]['name']} to be on."
    if spec.get("support") not in ("partial", "supported"):
        return f"Unavailable in the companion. {spec['coverage']}"
    return ""


def effective_option(options, key):
    """Look up a registered gameplay option, keeping dormant preferences in the save."""
    spec = OPTIONAL_RULES_REGISTRY[key]
    requested = options.get(key, spec["default"])
    return spec["default"] if optional_rule_blocker(options, key) else requested


def optional_rule_notices(options):
    notices = []
    for key, spec in OPTIONAL_RULES_REGISTRY.items():
        if options.get(key, spec["default"]) == spec["default"]:
            continue
        if issue := optional_rule_blocker(options, key):
            notices.append(f"{spec['name']}: saved, inactive. {issue}")
        elif spec.get("support") == "partial":
            notices.append(f"{spec['name']}: partial support. {spec['coverage']}")
    unknown = sorted(str(key) for key in options if key not in OPTIONAL_RULES_REGISTRY)
    if unknown:
        notices.append(f"Unrecognized saved settings have no gameplay effect: {', '.join(unknown)}.")
    return notices


def change_optional_rules(profile, updates, *, can_choose_fog):
    """Validate a new player choice separately from normalization of stored profiles."""
    current = validate_rules_profile(profile)
    if not isinstance(updates, dict) or any(key not in OPTIONAL_RULES_REGISTRY for key in updates):
        raise ValueError("Choose a registered optional rule in the campaign profile.")
    changed = validate_rules_profile({**current, "options": {**current["options"], **updates}})
    for key, value in updates.items():
        if value == current["options"][key]:
            continue
        spec = OPTIONAL_RULES_REGISTRY[key]
        if key == "fog_of_war" and not can_choose_fog:
            raise ValueError("Choose the Fog of War level at the start of play (R16a 2.K).")
        if value != spec["default"] and (issue := optional_rule_blocker(changed["options"], key)):
            raise ValueError(f"{spec['name']}: {issue}")
    return changed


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
        if not value.is_finite():
            raise ValueError("Numeric value must be finite.")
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
            return whole + Fraction(-1 if text.startswith("-") else 1, 2)
        m_hash = re.fullmatch(r"([+-]?\d+)\s*#", text)
        if m_hash:
            whole = int(m_hash.group(1))
            return whole + Fraction(-1 if text.startswith("-") else 1, 4)
        m_mixed = re.fullmatch(r"([+-]?\d+)\s+(\d+/\d+)", text)
        if m_mixed:
            whole = int(m_mixed.group(1))
            try:
                part = Fraction(m_mixed.group(2))
            except ZeroDivisionError as error:
                raise ValueError(f"Cannot parse exact fraction from '{value}'.") from error
            return whole + (-part if text.startswith("-") else part)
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
    # Only denominators made of twos and fives terminate in base ten.
    denom = frac.denominator
    while denom % 2 == 0:
        denom //= 2
    while denom % 5 == 0:
        denom //= 5
    if denom == 1:
        # The bit lengths bound the numerator's digits and the decimal places
        # needed to absorb every factor of two or five in the denominator.
        context = Context(prec=frac.numerator.bit_length() + frac.denominator.bit_length())
        return str(context.divide(Decimal(frac.numerator), Decimal(frac.denominator)))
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
