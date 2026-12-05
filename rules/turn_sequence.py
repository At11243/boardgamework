"""TSWW Turn Sequence, Calendar, Pursuit Allowances, and Stacking Limits.

Anchors:
- R16a Rule 6 (Order of Play), printed pp34-35 / PDF pp36-37
- R16a Rule 2.E (Initiative), printed p8 / PDF p10
- R16a Rule 5.A.6-8 (Stacking Points & Restrictions), printed pp25-26 / PDF pp27-28
- C16 p1 (Order of Play Chart), p4 (Stacking Point & Pursuit Charts), p9 (Stacking Limit Chart)
"""
from copy import deepcopy
from fractions import Fraction
import re

from maps.mapping_fields import terrain_component_verified

from .artillery_effects import ARTILLERY_HQ_TYPES, artillery_hq_count, artillery_kind, ground_face_type
from .movement import GROUND_TRANSPORT_TYPES
from .positional_aa import is_positional_aa, positional_aa_points
from .foundations import (
     decision_result,
    default_rules_profile,
    floor_whole,
    format_fraction,
    source_locator,
    to_fraction,
    validate_rules_profile,
)

from .weather import default_weather_state, validate_weather_state

MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
HALVES = ("I", "II")
GROUND_SUPPLY_STATES = ("Offensive", "General", "E1", "E2", "U1", "U2", "U3")

RULE_6_SOURCE = source_locator("R16a", "6.1-6.3", printed_page=34, pdf_page=36)
RULE_6_COMBAT_SOURCE = source_locator("R16a", "6.3.c", printed_page=35, pdf_page=37)
RULE_6_PURSUIT_SOURCE = source_locator("R16a", "6.3.e", printed_page=35, pdf_page=37)
INITIATIVE_SOURCE = source_locator("R16a", "2.E", printed_page=8, pdf_page=10)
CHART_1_SOURCE = source_locator("C16", "Order of Play Chart", printed_page=1, pdf_page=1)
CHART_4_SOURCE = source_locator("C16", "Stacking & Pursuit Charts", printed_page=4, pdf_page=4)

# Ordered substeps within each Player Turn, honoring SRC-04 (pre-movement airbase
# attacks and naval spotting first) and SRC-02 (all attacks declared before resolution).
PLAYER_TURN_SUBSTEPS = (
    {
        "substep_id": "initial_supply_and_events",
        "phase": "Initial Phase",
        "title": "6.3.a.i Special Events, General Supply & Isolation (Both Sides)",
        "acting": "both",
        "rule": "6.3.a.i",
        "printed_page": 34,
        "pdf_page": 36,
        "manual_reminders": [
            "Trigger any scenario special events for this player turn.",
            "Phasing player expends LPs/GSPs as necessary.",
            "Both players determine General Supply and Isolation (E/U) status (red marker in Axis Initial Phase, blue in Allied Initial Phase).",
        ],
    },
    {
        "substep_id": "initial_administration",
        "phase": "Initial Phase",
        "title": "6.3.a.ii Administration, Repairs, NIM Spotting & Offensive Supply",
        "acting": "phasing",
        "rule": "6.3.a.ii",
        "printed_page": 34,
        "pdf_page": 36,
        "manual_reminders": [
            "Conduct production, facility repairs, naval repair, and NIM spotting.",
            "Review ground combat losses, post combat SRPs and rebuild eligible ground units.",
            "Distribute Offensive Supply to HQs or directly to units for air/amphibious operations.",
        ],
    },
    {
        "substep_id": "initial_air_and_naval_coop",
        "phase": "Initial Phase",
        "title": "6.3.a.iii Air Pool Balancing & Naval Co-operation Assignments (Both Sides)",
        "acting": "both",
        "rule": "6.3.a.iii",
        "printed_page": 34,
        "pdf_page": 36,
        "manual_reminders": [
            "Both players balance aircraft losses/replacements in theatre and national pools.",
            "Assign air units to Naval Co-operation, CAP, and Gunnery Spotting.",
        ],
    },
    {
        "substep_id": "movement_pre_airbase_attacks",
        "phase": "Movement Phase",
        "title": "6.3.b.iii.1.a-b Pre-Movement Airbase Attacks (Phasing then Non-Phasing)",
        "acting": "both",
        "rule": "6.3.b.iii.1",
        "printed_page": 34,
        "pdf_page": 36,
        "manual_reminders": [
            "PRIOR TO ANY OTHER MOVEMENT: Phasing player declares all airbase attacks; Non-Phasing allocates interceptions; resolve.",
            "Non-Phasing player declares all airbase attacks; Phasing allocates interceptions; resolve.",
        ],
    },
    {
        "substep_id": "movement_pre_naval_spotting",
        "phase": "Movement Phase",
        "title": "6.3.b.iii.1.c Pre-Movement Naval Spotting Missions",
        "acting": "both",
        "rule": "6.3.b.iii.1.c",
        "printed_page": 34,
        "pdf_page": 36,
        "manual_reminders": [
            "Fly Naval Spotting Missions — Phasing player first, then Non-Phasing player.",
        ],
    },
    {
        "substep_id": "movement_naval_segments",
        "phase": "Movement Phase",
        "title": "6.3.b.i & iii.2 Naval Task Group Movement & Naval Co-operation Air",
        "acting": "both",
        "rule": "6.3.b.i",
        "printed_page": 34,
        "pdf_page": 36,
        "manual_reminders": [
            "Phasing player moves NTGs (and conducts Amphibious Operations), then Non-Phasing player moves NTGs.",
            "The side not moving ships may interrupt for Naval Cooperation. Pause and resolve the sortie before continuing the naval move.",
        ],
    },
    {
        "substep_id": "movement_ground_and_air",
        "phase": "Movement Phase",
        "title": "6.3.b.ii & iii.3 Ground Movement & Non-CAS Air Missions",
        "acting": "both",
        "rule": "6.3.b.ii",
        "printed_page": 34,
        "pdf_page": 36,
        "manual_reminders": [
            "Phasing player moves ground units (Tactical, Operational, Administrative, Rail, Air/Naval Transport) and conducts Overruns.",
            "Phasing then Non-Phasing players fly bombing and other air missions (except CAS and Carpet Bombing).",
            "Verify phase-end hex stacking limits before advancing to Combat Phase.",
        ],
    },
    {
        "substep_id": "combat_declare_all_attacks",
        "phase": "Combat Phase",
        "title": "6.3.c.i Declare All Attacks & Distribute Offensive Supply",
        "acting": "phasing",
        "rule": "6.3.c.i",
        "printed_page": 35,
        "pdf_page": 37,
        "manual_reminders": [
            "Phasing player declares ALL ground attacks before any attack is resolved (SRC-02).",
            "HQs distribute Offensive Supply or adjacent GSPs are expended.",
        ],
    },
    {
        "substep_id": "combat_cas_and_carpet_bombing",
        "phase": "Combat Phase",
        "title": "6.3.c.ii Fly & Resolve CAS and Carpet-Bombing Missions",
        "acting": "both",
        "rule": "6.3.c.ii",
        "printed_page": 35,
        "pdf_page": 37,
        "manual_reminders": [
            "Phasing player allocates CAS/Carpet Bombing; Non-Phasing allocates interceptions.",
            "Non-Phasing player allocates defensive CAS/Carpet Bombing; Phasing allocates interceptions.",
            "Resolve all CAS and Carpet-Bombing missions in Phasing player's chosen order.",
        ],
    },
    {
        "substep_id": "combat_isolation_check",
        "phase": "Combat Phase",
        "title": "6.3.c.iii Determine Isolation Status for Combat Replacements",
        "acting": "both",
        "rule": "6.3.c.iii",
        "printed_page": 35,
        "pdf_page": 37,
        "manual_reminders": [
            "Both players check unit/hex isolation status (Full EZOI encirclement) for combat replacement eligibility.",
        ],
    },
    {
        "substep_id": "combat_resolution",
        "phase": "Combat Phase",
        "title": "6.3.c.iv-v Resolve NGS & Ground Combats (Losses, Retreats, Advance)",
        "acting": "phasing",
        "rule": "6.3.c.iv-v",
        "printed_page": 35,
        "pdf_page": 37,
        "manual_reminders": [
            "Resolve declared attacks one at a time in Phasing player's chosen hex order.",
            "Apply results in strict order: 1. Phasing losses -> 2. Non-Phasing losses -> 3. Non-Phasing retreats -> 4. Eliminate unable to retreat -> 5. Phasing advance after combat.",
        ],
    },
    {
        "substep_id": "reaction_movement",
        "phase": "Reaction Movement Phase",
        "title": "6.3.d Non-Phasing Reaction Movement (1/2 MA Rounded Down)",
        "acting": "non_phasing",
        "rule": "6.3.d",
        "printed_page": 35,
        "pdf_page": 37,
        "manual_reminders": [
            "Eligible un-isolated, in-supply Non-Phasing units (>=3 hexes from enemy, 3..7 hexes from lost/overrun hex) may move up to 1/2 MA rounded down (Tactical rate).",
        ],
    },
    {
        "substep_id": "pursuit_movement",
        "phase": "Pursuit Phase",
        "title": "6.3.e Naval & Ground Pursuit Movement (Tactical Rate, Round Down)",
        "acting": "both",
        "rule": "6.3.e",
        "printed_page": 35,
        "pdf_page": 37,
        "manual_reminders": [
            "Complete the phasing and non-phasing naval segments before ground movement. Both sides may fly Naval Cooperation during either segment.",
            "Phasing player moves ground units at Tactical rate using Pursuit Movement Allowance Chart (fractions rounded down).",
        ],
    },
    {
        "substep_id": "air_return",
        "phase": "Air Return Phase",
        "title": "6.3.f Return Air Units to Friendly Airbases",
        "acting": "both",
        "rule": "6.3.f",
        "printed_page": 35,
        "pdf_page": 37,
        "manual_reminders": [
            "Account for both sides’ outstanding aircraft in Air Return, including friendly landing, ship recovery and elimination when no landing is possible.",
        ],
    },
    {
        "substep_id": "end_player_turn",
        "phase": "End Player Turn Phase",
        "title": "6.3.g Turn Administration & Remove NIM Spotted Markers",
        "acting": "both",
        "rule": "6.3.g",
        "printed_page": 35,
        "pdf_page": 37,
        "manual_reminders": [
            "Review casualty accounting. The owning side posts combat SRPs in its next Initial Administration. Both sides balance ARPs in the next Initial Phase.",
            "The handoff removes the non-phasing side’s NIM markers.",
        ],
    },
)


def default_turn_state(*, year=1941, month=6, half="II", rules_profile=None):
    """Create initial Barbarossa campaign turn state (default June II 1941)."""
    state = {
        "version": 1,
        "game_turn": 1,
        "year": year,
        "month": month,
        "half": half,
        "side_order": ["axis", "allied"],
        "player_turn_index": 0,
        "at_game_turn_start": True,
        "weather_determined": False,
        "substep_index": 0,
        "declared_attacks": [],
        "resolved_attack_ids": [],
        "rules_profile": validate_rules_profile(rules_profile or default_rules_profile()),
        "weather_state" : default_weather_state()
    }
    return validate_turn_state(state)


def turn_label(state):
    month_name = MONTH_NAMES[state["month"] - 1]
    return f"{month_name} {state['half']} {state['year']} (GT {state['game_turn']})"


def phasing_side(state):
    return state["side_order"][state["player_turn_index"]]


def non_phasing_side(state):
    return state["side_order"][1 - state["player_turn_index"]]


INITIATIVE_LOCATIONS = {
    "2.E.1": ("Moscow", "Leningrad", "Rostov", "Tula", "Stalingrad", "Tobruk", "Alexandria",
              "A hex adjacent to the Suez Canal"),
    "2.E.2": ("Kharkov", "Rostov", "Tobruk", "Singapore", "Manila"),
    "2.E.3": ("Moscow", "Leningrad", "Tula", "Astrakhan", "Baku", "Tobruk", "Alexandria",
              "Suez", "Aqaba", "Singapore", "Rangoon", "Guadalcanal", "A Major City in the British Isles"),
}


def initiative_required(rule, evidence):
    """Evaluate the confirmed scope and ownership list for R16a 2.E, p8 / PDF p10."""
    if (rule not in INITIATIVE_LOCATIONS or not isinstance(evidence, list)
            or any(not isinstance(item, dict) for item in evidence)
            or tuple(item.get("location") for item in evidence) != INITIATIVE_LOCATIONS[rule]):
        raise ValueError("Initiative evidence must cover the applicable Rule 2.E location list.")
    status_values = [item.get("status") for item in evidence]
    if (any(status not in ("owned", "not_owned", "outside", "pending") for status in status_values)
            or any(not isinstance(item.get("detail"), str) or not item["detail"].strip() for item in evidence)):
        raise ValueError("Initiative evidence contains an invalid finding.")
    if "not_owned" in status_values:
        return True
    return None if "pending" in status_values else False


def initiative_rule(state):
    """Return the possible ownership check at a Game Turn boundary."""
    if not state["at_game_turn_start"]:
        return None
    date = (state["year"], state["month"], state["half"])
    first = state["side_order"][0]
    if first == "axis" and (1941, 10, "I") <= date < (1942, 5, "II"):
        return "2.E.1"
    if first == "allied" and (1942, 5, "II") <= date < (1942, 10, "II"):
        return "2.E.2"
    if first == "axis" and date >= (1942, 10, "I"):
        return "2.E.3"
    return None


def apply_initiative_check(state, percentile=None):
    """Apply a player-confirmed R16a 2.E check; city ownership stays manual."""
    state = validate_turn_state(state)
    rule = initiative_rule(state)
    if not rule or not state["weather_determined"] or "initiative_check" in state:
        raise ValueError("An initiative check is available once at an applicable Game Turn start, after weather.")
    if percentile is not None and (type(percentile) is not int or not 1 <= percentile <= 100):
        raise ValueError("Initiative requires a percentile result from 1 to 100.")
    if percentile is not None and percentile >= 46:
        state["side_order"].reverse()
    state["initiative_check"] = {"game_turn": state["game_turn"], "rule": rule, "percentile": percentile}
    return state


def current_substep(state):
    if state.get("at_game_turn_start"):
        return {
            "substep_id": "game_turn_start_weather_and_initiative",
            "phase": "Game Turn Start",
            "title": "6.1 Weather Determination & Initiative Check (Once per Game Turn)",
            "acting": "both",
            "rule": "6.1",
            "printed_page": 34,
            "pdf_page": 36,
            "manual_reminders": [
                "Roll for Game Turn Weather (Rule 3.A).",
                "From October I 1941 onward, check whether an Initiative roll (Rule 2.E) applies before Player Turn 1 begins.",
            ],
        }
    return deepcopy(PLAYER_TURN_SUBSTEPS[state["substep_index"]])


def can_choose_fog(state):
    """Rule 2.K sets the level of concealment at the start of play."""
    return (state["game_turn"] == 1 and state["player_turn_index"] == 0
            and (state["at_game_turn_start"] or state["substep_index"] == 0))


def validate_turn_state(state):
    if not isinstance(state, dict) or state.get("version") != 1:
        raise ValueError("Invalid campaign turn state.")
    if type(state.get("game_turn")) is not int or state["game_turn"] < 1:
        raise ValueError("Game turn must be a positive integer.")
    if type(state.get("year")) is not int or not 1939 <= state["year"] <= 1946:
        raise ValueError("Year must be an integer between 1939 and 1946.")
    if type(state.get("month")) is not int or not 1 <= state["month"] <= 12:
        raise ValueError("Month must be an integer from 1 to 12.")
    if state.get("half") not in HALVES:
        raise ValueError("Turn half must be 'I' or 'II'.")
    order = state.get("side_order")
    if not isinstance(order, list) or sorted(order) != ["allied", "axis"]:
        raise ValueError("side_order must contain 'axis' and 'allied'.")
    if state.get("player_turn_index") not in (0, 1):
        raise ValueError("player_turn_index must be 0 or 1.")
    if type(state.get("at_game_turn_start")) is not bool or type(state.get("weather_determined")) is not bool:
        raise ValueError("Invalid game-turn boundary flags.")
    if type(state.get("substep_index")) is not int or not 0 <= state["substep_index"] < len(PLAYER_TURN_SUBSTEPS):
        raise ValueError("Invalid player-turn substep index.")
    if "initiative_check" in state:
        check = state["initiative_check"]
        value = check.get("percentile") if isinstance(check, dict) else None
        if (not isinstance(check, dict) or type(check.get("game_turn")) is not int
                or check["game_turn"] != state["game_turn"] or check.get("rule") not in ("2.E.1", "2.E.2", "2.E.3")
                or "percentile" not in check or (value is not None and (type(value) is not int or not 1 <= value <= 100))):
            raise ValueError("Invalid initiative check.")
    if not isinstance(state.get("declared_attacks"), list) or not isinstance(state.get("resolved_attack_ids"), list):
        raise ValueError("Declared and resolved attack lists must be lists.")
    overruns = state.get("cleared_overruns", [])
    if (not isinstance(overruns, list) or any(
        not isinstance(key, list) or len(key) != 4 or any(not isinstance(v, str) for v in key[:2])
        or any(type(v) is not int for v in key[2:]) for key in overruns
    ) or len({tuple(key) for key in overruns}) != len(overruns)):
        raise ValueError("Invalid cleared overrun list.")
    attack_ids, targets, attackers = set(), set(), set()
    for attack in state["declared_attacks"]:
        if not isinstance(attack, dict):
            raise ValueError("Invalid combat declaration.")
        attack_id, target, unit_ids = (attack.get(k) for k in ("attack_id", "target_hex", "attacker_ids"))
        if (not isinstance(attack_id, str) or not attack_id or attack_id in attack_ids
                or not isinstance(target, (list, tuple)) or len(target) != 4
                or not all(isinstance(part, str) and part for part in target[:2])
                or any(type(part) is not int for part in target[2:])
                or tuple(target) in targets or not isinstance(unit_ids, list) or not unit_ids
                or any(not isinstance(uid, str) or not uid for uid in unit_ids)
                or len(set(unit_ids)) != len(unit_ids) or attackers.intersection(unit_ids)):
            raise ValueError("Invalid or duplicate combat declaration.")
        attack_ids.add(attack_id)
        targets.add(tuple(target))
        attackers.update(unit_ids)
    resolved = state["resolved_attack_ids"]
    if (any(not isinstance(value, str) or value not in attack_ids for value in resolved)
            or len(set(resolved)) != len(resolved)):
        raise ValueError("Invalid resolved combat IDs.")
    checked = deepcopy(state)
    checked["rules_profile"] = validate_rules_profile(
        state.get("rules_profile", default_rules_profile())
    )
    checked["weather_state"] = validate_weather_state(
        state.get("weather_state", default_weather_state())
    )
    return checked


def declare_ground_attack(state, target, unit_id, attack_id):
    """Add an attacker to a declared target during R16a 6.3.c.i (p35 / PDF p37)."""
    state = validate_turn_state(state)
    if current_substep(state)["substep_id"] != "combat_declare_all_attacks":
        raise ValueError("Ground attacks may be declared only during Declare All Attacks (R16a 6.3.c.i).")
    for attack in state["declared_attacks"]:
        if unit_id in attack["attacker_ids"]:
            raise ValueError("This counter already has a declared attack.")
    existing = next((a for a in state["declared_attacks"] if tuple(a["target_hex"]) == tuple(target)), None)
    if existing is None:
        state["declared_attacks"].append(dict(attack_id=attack_id, target_hex=list(target), attacker_ids=[unit_id]))
    else:
        existing["attacker_ids"].append(unit_id)
    return validate_turn_state(state)


def record_ground_combat_complete(state, attack_id):
    """Record that the players resolved one declared target under R16a 6.3.c.iv-v."""
    state = validate_turn_state(state)
    if current_substep(state)["substep_id"] != "combat_resolution":
        raise ValueError("Record results during Ground Combat Resolution (R16a 6.3.c.iv-v).")
    if attack_id not in {attack["attack_id"] for attack in state["declared_attacks"]}:
        raise ValueError("This target has no declared attack.")
    if attack_id in state["resolved_attack_ids"]:
        raise ValueError("This attack already has a recorded result.")
    state["resolved_attack_ids"].append(attack_id)
    return state


def pending_ground_attacks(state):
    resolved = set(state["resolved_attack_ids"])
    return [attack for attack in state["declared_attacks"] if attack["attack_id"] not in resolved]


def record_cleared_overrun(state, key):
    """Remember a player-adjudicated Movement overrun for R16a 7.C.2.h.ii."""
    state = validate_turn_state(state)
    if current_substep(state)["substep_id"] != "movement_ground_and_air":
        raise ValueError("Record a cleared overrun during ground movement.")
    targets = state.setdefault("cleared_overruns", [])
    if list(key) in targets:
        raise ValueError("This cleared overrun has already been recorded for the Player Turn.")
    targets.append(list(key))
    return validate_turn_state(state)


def advance_turn_state(state):
    """Advance to the next substep, player turn, or half-month game turn.

    Returns a new immutable state dict without mutating the input.
    """
    state = validate_turn_state(state)
    nxt = deepcopy(state)

    if nxt["at_game_turn_start"]:
        nxt.pop("cleared_overruns", None)
        nxt["at_game_turn_start"] = False
        nxt["weather_determined"] = True
        nxt["player_turn_index"] = 0
        nxt["substep_index"] = 0
        nxt["declared_attacks"] = []
        nxt["resolved_attack_ids"] = []
        return nxt

    if nxt["substep_index"] + 1 < len(PLAYER_TURN_SUBSTEPS):
        nxt["substep_index"] += 1
        return nxt

    # End of Player Turn 1 -> start Player Turn 2 (same Game Turn, no second weather roll!)
    nxt.pop("cleared_overruns", None)
    if nxt["player_turn_index"] == 0:
        nxt["player_turn_index"] = 1
        nxt["substep_index"] = 0
        nxt["declared_attacks"] = []
        nxt["resolved_attack_ids"] = []
        return nxt

    # End of Player Turn 2 -> advance calendar to next Half-Month Game Turn
    nxt["game_turn"] += 1
    nxt["player_turn_index"] = 0
    nxt["substep_index"] = 0
    nxt["at_game_turn_start"] = True
    nxt["weather_determined"] = False
    nxt.pop("initiative_check", None)
    nxt["declared_attacks"] = []
    nxt["resolved_attack_ids"] = []

    if nxt["half"] == "I":
        nxt["half"] = "II"
    else:
        nxt["half"] = "I"
        if nxt["month"] == 12:
            nxt["month"] = 1
            nxt["year"] += 1
        else:
            nxt["month"] += 1

    return nxt


def pursuit_movement_allowance(
    printed_movement,
    supply_status,
    *,
    is_cavalry_or_motorised=False,
    is_special_semi_mot_arm_mech=False,
    along_road_or_track_for_semi_mot=False,
    is_bicycle_on_road_in_good_weather=False,
    advance_overrun=False,
):
    """Calculate exact Pursuit Phase movement allowance per R16a 6.3.e, 7.C.2.b, 5.A.3.b, 7.G.5 and C16 p4.

    Rule 6.3.e explicitly rounds down any fractions for ground pursuit allowance.
    """
    sources = [
        RULE_6_PURSUIT_SOURCE,
        source_locator("R16a", "7.C.2.b", printed_page=38, pdf_page=40),
        CHART_4_SOURCE,
    ]
    if printed_movement in (None, "", "Unknown"):
        return decision_result(
            "insufficient_information",
            "Printed movement rating is unknown.",
            inputs={"printed_movement": printed_movement, "supply_status": supply_status},
            sources=sources,
        )
    if supply_status not in GROUND_SUPPLY_STATES:
        return decision_result(
            "insufficient_information",
            "Unit supply status must be known (Offensive, General, E1, E2, or U1-U3) to determine Pursuit allowance.",
            inputs={"printed_movement": printed_movement, "supply_status": supply_status},
            sources=sources,
        )

    ma = to_fraction(printed_movement)
    if ma <= 0:
        return decision_result(
            "prohibited",
            "Units with a zero movement rating cannot move (R16a 7.C.2.f).",
            value=0,
            inputs={"printed_movement": format_fraction(ma), "supply_status": supply_status},
            sources=sources + [source_locator("R16a", "7.C.2.f", printed_page=38, pdf_page=40)],
        )

    if supply_status in ("E2", "U1", "U2", "U3"):
        return decision_result(
            "prohibited",
            f"Units at supply status {supply_status} cannot move in the Pursuit Phase (R16a 7.C.2.b.iii, C16 p4).",
            value=0,
            inputs={"printed_movement": format_fraction(ma), "supply_status": supply_status},
            sources=sources,
        )

    # Rule 5.A.3.b.i & 7.C.2.b.iv: Axis & Soviet Semi-Motorised Armour, Light Armour & Mechanised
    if is_special_semi_mot_arm_mech:
        sources.append(source_locator("R16a", "5.A.3.b.i & 7.C.2.b.iv", printed_page=25, pdf_page=27))
        if supply_status in ("Offensive", "General"):
            return decision_result(
                "allowed",
                "Axis and Soviet Semi-Motorised Armour, Light Armour, and Mechanised units in supply may move 1 hex only (and cannot Overrun) in the Pursuit Phase.",
                value={"movement_points": 0, "one_hex_only": True, "can_overrun": False},
                inputs={"printed_movement": format_fraction(ma), "supply_status": supply_status},
                sources=sources,
            )
        return decision_result(
            "prohibited",
            "Axis and Soviet Semi-Motorised Armour, Light Armour, and Mechanised units out of supply (E1) cannot move at all in the Pursuit Phase.",
            value=0,
            inputs={"printed_movement": format_fraction(ma), "supply_status": supply_status},
            sources=sources,
        )

    effective_cav_mot = (
        is_cavalry_or_motorised
        or along_road_or_track_for_semi_mot
        or is_bicycle_on_road_in_good_weather
    )

    if supply_status == "Offensive":
        multiplier = Fraction(1, 1) if effective_cav_mot else Fraction(1, 2)
    elif supply_status == "General":
        multiplier = Fraction(1, 2) if effective_cav_mot else Fraction(1, 4)
    else:  # E1
        if not effective_cav_mot:
            return decision_result(
                "allowed",
                "Non-motorised / non-cavalry units at E1 supply may move 1 hex (and cannot Overrun) in the Pursuit Phase (R16a 6.3.e.iii).",
                value={"movement_points": 0, "one_hex_only": True, "can_overrun": False},
                inputs={"printed_movement": format_fraction(ma), "supply_status": supply_status},
                sources=sources,
            )
        multiplier = Fraction(1, 4)

    raw_mp = ma * multiplier
    rounded_mp = floor_whole(raw_mp)
    explanation = (f"Pursuit allowance: {format_fraction(ma)} × {format_fraction(multiplier)} = "
                   f"{format_fraction(raw_mp)}, rounded down to {rounded_mp} MP (R16a 6.3.e).")
    modifiers = [{"name": f"Pursuit ({supply_status})", "multiplier": format_fraction(multiplier)}]
    if advance_overrun:
        rounded_mp //= 2
        explanation += f" Combat-advance overrun halves the allotment to {rounded_mp} MP (R16a 7.E.4)."
        modifiers.append({"name": "Combat-advance overrun", "multiplier": "1/2"})
        sources.append(source_locator("R16a", "7.E.4", printed_page=40, pdf_page=42))
    return decision_result(
        "allowed",
        explanation,
        value={"movement_points": rounded_mp, "exact_before_floor": format_fraction(raw_mp), "one_hex_only": False},
        inputs={
            "printed_movement": format_fraction(ma),
            "supply_status": supply_status,
            "cavalry_or_motorised_row": effective_cav_mot,
        },
        modifiers=modifiers,
        sources=sources,
    )


def unit_stacking_points(definition, *, active_face="front", for_transport=False, unit=None):
    """Determine exact Stacking Points (SP) for a unit face per R16a 5.A.6 & C16 p4.

    - XXX (Corps) = 4 SP
    - XX (Division) = 4 SP
    - X (Brigade) = 2 SP
    - III (Regiment) = 1 SP
    - II (Battalion) = 1/2 SP
    - I (Company) = 1/4 SP
    - Reduced strength units are half their full-strength SP size (R16a 5.A.5.e / 5.A.6).
    - HQs, Air, Naval, Commanders, and Markers have 0 ground SP unless specified.
    """
    sources = [
        source_locator("R16a", "5.A.5-6", printed_page=25, pdf_page=27),
        CHART_4_SOURCE,
    ]
    if not isinstance(definition, dict) or definition.get("review_status") != "Verified":
        return decision_result(
            "insufficient_information",
            "Unit definition is not Verified.",
            sources=sources,
        )

    cat = definition.get("counter_category")
    if cat != "Ground unit":
        return decision_result(
            "allowed",
            f"{cat} does not count against ground hex stacking limits.",
            value=Fraction(0),
            sources=sources,
        )

    if is_positional_aa(definition, active_face):
        source = [source_locator("R16a", "5.A.3.g", printed_page=25, pdf_page=27)]
        if not for_transport:
            return decision_result("allowed", "Positional AA does not count against hex stacking.",
                                   value=Fraction(), sources=source)
        points = positional_aa_points(definition, active_face, unit)
        if points is None:
            return decision_result("insufficient_information", "Verify the number of positional AA points.",
                                   sources=source)
        return decision_result("allowed", "Positional AA uses ¼ SP per AA point for transport.",
                               value=Fraction(points, 4), sources=source)

    unit_type = (
        definition.get("ground", {}).get(active_face, {}).get("unit_type_override")
        or definition.get("unit_type", "")
    )
    from .terminal_supply import MOTORISED_QM_TYPES, motorised_qm_rating, motorised_qm_size

    if unit_type in MOTORISED_QM_TYPES:
        if not for_transport:
            return decision_result("allowed", "Motorised Quartermasters use no ground stacking SP.",
                                   value=Fraction(), sources=[source_locator("R16a", "15.L.1.c", printed_page=121, pdf_page=123)])
        source = [source_locator("R16a", "15.L.2.f", printed_page=122, pdf_page=124)]
        try:
            points = motorised_qm_size(motorised_qm_rating(definition.get("ground") or {}))
        except ValueError as error:
            return decision_result("insufficient_information", str(error), sources=source)
        return decision_result("allowed", "Rail and naval transport treble this motorised transport size.",
                               value=points, sources=source)
    if unit_type in GROUND_TRANSPORT_TYPES or for_transport and unit_type in ARTILLERY_HQ_TYPES:
        points = (1 if unit_type in ARTILLERY_HQ_TYPES else 2) if for_transport else 0
        note = f"{unit_type} uses {points} SP of transport capacity." if for_transport else "Ground transports use no ground stacking SP."
        return decision_result("allowed", note,
                               value=Fraction(points), sources=[
                                   source_locator("R16a", "14.D.1.a / 14.E.1", printed_page=102, pdf_page=104),
                               ])
    if unit_type == "Fortified Region (UR)":
        return decision_result("allowed", "Soviet fortified region: 1 SP (R16a 4.A.5).",
                               value={"sp": "1", "is_artillery": False},
                               sources=[source_locator("R16a", "4.A.5", printed_page=20, pdf_page=22)])
    if "HQ" in unit_type or unit_type in (
        "Air Quarter Master", "River Quarter Master",
        "Supply Terminal", "Air Group HQ", "Coastal Defense",
    ):
        return decision_result(
            "allowed",
            f"{unit_type} has 0 Stacking Points (C16 p4).",
            value=Fraction(0),
            inputs={"unit_type": unit_type},
            sources=sources,
        )

    face_details = definition.get("faces", {}).get(active_face, {})
    size_name = face_details.get("unit_size_override") or definition.get("unit_size", "Unknown")
    printed_symbol = face_details.get("printed_size_status", "").strip()
    status = face_details.get("status", "Unknown")

    symbol_clean = re.sub(r"[\[\]()]", "", printed_symbol).strip()
    sp_by_symbol = {
        "XXX": Fraction(4),
        "XX": Fraction(4),
        "X": Fraction(2),
        "III": Fraction(1),
        "II": Fraction(1, 2),
        "I": Fraction(1, 4),
    }
    sp_by_name = {
        "Corps": Fraction(4),
        "Division": Fraction(4),
        "Brigade": Fraction(2),
        "Regiment": Fraction(1),
        "Battalion": Fraction(1, 2),
        "Company": Fraction(1, 4),
    }

    base_sp = sp_by_symbol.get(symbol_clean) or sp_by_name.get(size_name)
    if base_sp is None:
        return decision_result(
            "insufficient_information",
            f"Cannot determine Stacking Points for unit size '{size_name}' / printed '{printed_symbol}'.",
            inputs={"unit_size": size_name, "printed_size_status": printed_symbol},
            sources=sources,
        )

    # If the face is Reduced and printed_size_status says "Reduced" (using shared full size),
    # halve the shared size per R16a 5.A.6.
    modifiers = []
    final_sp = base_sp
    if status == "Reduced" and symbol_clean not in sp_by_symbol:
        final_sp = base_sp * Fraction(1, 2)
        modifiers.append({"name": "Reduced strength (R16a 5.A.6)", "multiplier": "1/2"})

    is_artillery = artillery_kind(unit_type) in ("field", "heavy", "siege") or unit_type in (
        "Artillery", "Mortar", "Rocket Artillery", "Siege Artillery", "Railway Siege Artillery",
    )

    return decision_result(
        "allowed",
        f"{unit_type} ({size_name}): {format_fraction(final_sp)} SP ({'Artillery' if is_artillery else 'Normal'}).",
        value={"sp": format_fraction(final_sp), "is_artillery": is_artillery},
        inputs={"unit_type": unit_type, "unit_size": size_name, "status": status},
        modifiers=modifiers,
        sources=sources,
    )


def evaluate_hex_stacking(hex_properties, unit_entries, *, national_limit=None, national_source=None):
    """Evaluate phase-end hex stacking limits per R16a 5.A.7-8 and C16 p9.

    - Limited Land Mass (<1/4 hex island/peninsula or Salt Marsh): 4 SP any + 2 SP Artillery (max 6 SP total).
    - Mountain hex: 11 SP any + 4 SP Artillery (max 15 SP total).
    - All Other land hexes: 44 SP Normal + 12 SP Artillery (max 56 SP total).
    Note: Artillery can use unused Normal SP allowance ("4 SP of any unit type plus 2 SP of Artillery,
    including 6 SP of Artillery" - R16a 5.A.8.a).
    """
    sources = [
        source_locator("R16a", "5.A.7-8", printed_page=26, pdf_page=28),
        source_locator("C16", "Stacking Limit Chart", printed_page=9, pdf_page=9),
    ]
    if not isinstance(hex_properties, dict) or not terrain_component_verified(hex_properties):
        return decision_result(
            "insufficient_information",
            "Hex terrain is not yet Verified; cannot certify stacking limit.",
            sources=sources,
        )

    terrain = set(hex_properties.get("terrain") or [])
    limited_land = (
        "Salt Marsh" in terrain
        or hex_properties.get("limited_land_mass") is True
        or "Limited Land Mass" in str(hex_properties.get("map_review", ""))
    )

    if limited_land:
        regime = "Limited Land Mass"
        normal_cap, art_bonus_cap = Fraction(4), Fraction(2)
    elif "Mountain" in terrain or "Desert Mountain" in terrain:
        regime = "Mountain"
        normal_cap, art_bonus_cap = Fraction(11), Fraction(4)
    else:
        regime = "All Other"
        normal_cap, art_bonus_cap = Fraction(44), Fraction(12)
    total_cap = normal_cap + art_bonus_cap
    if national_limit is not None:
        national_normal, national_artillery = national_limit
        normal_cap = min(normal_cap, national_normal)
        total_cap = min(total_cap, national_normal + national_artillery)
        art_bonus_cap = total_cap - normal_cap
        regime += " · Soviet opening"
        sources.append(national_source)

    normal_sp = Fraction(0)
    artillery_sp = Fraction(0)
    unresolved = []
    formations = []
    for item in unit_entries:
        if item.get("problem"):
            unresolved.append(item["problem"])
            continue
        definition, face = item["definition"], item.get("active_face", "front")
        sp_res = unit_stacking_points(definition, active_face=face)
        if sp_res["status"] != "allowed":
            name = item.get("name", "Counter")
            unresolved.append(f"{name}: {sp_res['explanation']}")
            continue
        val = sp_res["value"]
        kind = ground_face_type(definition, face)
        if definition.get("counter_category") == "Ground unit":
            formations.append((definition, face, val))
        if kind in ("Commando/Special Forces", "Transport", "Heavy Transport"):
            continue
        if isinstance(val, dict):
            sp = to_fraction(val["sp"])
            if val["is_artillery"]:
                artillery_sp += sp
            else:
                normal_sp += sp

    hqs, qualifying_hqs = artillery_hq_qualification(formations)
    if hqs:
        sources.append(source_locator("R16a", "14.D.1", printed_page=102, pdf_page=104))
        if qualifying_hqs:
            art_bonus_cap *= 2
            total_cap = normal_cap + art_bonus_cap
            regime += " · Artillery HQ"
        if hqs > 2:
            return decision_result("prohibited", "At most two Artillery HQs may be in a qualifying stack.",
                                   sources=sources)
        if not qualifying_hqs:
            status = "insufficient_information" if unresolved else "prohibited"
            return decision_result(status, "An Artillery HQ requires 8 divisional SP, 2 other non-support "
                                   "SP and 3 artillery SP. " + " ".join(unresolved), sources=sources)

    total_sp = normal_sp + artillery_sp
    # Normal units cannot exceed normal_cap; total units (normal + artillery) cannot exceed total_cap.
    allowed = (normal_sp <= normal_cap) and (total_sp <= total_cap)
    if allowed and unresolved:
        return decision_result(
            "insufficient_information", " ".join(unresolved), sources=sources,
        )

    return decision_result(
        "allowed" if allowed else "prohibited",
        f"{regime} stacking: {format_fraction(normal_sp)}/{format_fraction(normal_cap)} SP normal, "
        f"{format_fraction(artillery_sp)} SP artillery (total {format_fraction(total_sp)}/{format_fraction(total_cap)} SP).",
        value={
            "regime": regime,
            "normal_sp": format_fraction(normal_sp),
            "artillery_sp": format_fraction(artillery_sp),
            "total_sp": format_fraction(total_sp),
            "normal_limit": format_fraction(normal_cap),
            "artillery_bonus_limit": format_fraction(art_bonus_cap),
            "total_limit": format_fraction(total_cap),
        },
        inputs={"terrain": sorted(terrain), "unit_count": len(unit_entries)},
        sources=sources,
    )


def artillery_hq_qualification(formations):
    """Count HQs and separate the three non-overlapping qualifying groups."""
    from .movement import ground_unit_is_support

    divisions = other = guns = Fraction(0)
    headquarters = 0
    for definition, face, size in formations:
        kind = ground_face_type(definition, face)
        if kind in ARTILLERY_HQ_TYPES:
            headquarters += 1
        elif isinstance(size, dict) and kind not in ("Commando/Special Forces", "Transport", "Heavy Transport"):
            points = to_fraction(size["sp"])
            details = definition.get("faces", {}).get(face, {})
            symbol = re.sub(r"[\[\]()]", "", details.get("printed_size_status", "")).strip()
            unit_size = details.get("unit_size_override") or definition.get("unit_size")
            if symbol == "XX" or not symbol and unit_size == "Division":
                divisions += points
            elif role := artillery_kind(kind, details.get("descriptors") or ()):
                if role != "coastal" and "Artillery" in kind and not kind.startswith("Rocket"):
                    guns += points
            elif not ground_unit_is_support(kind):
                other += points
    return headquarters, artillery_hq_count(divisions, other, guns, headquarters)

PHASE_END_STACKING_SUBSTEPS = (
    "movement_ground_and_air",
    "combat_resolution",
    "reaction_movement",
    "pursuit_movement",
)


class StackingReviewRequired(ValueError):
    def __init__(self, findings):
        super().__init__("Review the occupied hexes with incomplete stacking evidence before advancing.")
        self.findings = findings


def check_turn_advance_legality(state, *, overstacked_refs=(), require_weather=False):
    """Enforce R16a 6.1 (weather roll) and 5.A.7 (phase-end stacking) before advancing."""
    state = validate_turn_state(state)
    sub = current_substep(state)
    if sub["substep_id"] == "combat_resolution" and pending_ground_attacks(state):
        return decision_result(
            "prohibited", "Record the outcome of each declared ground attack before leaving Combat Resolution.",
            inputs={"substep_id": sub["substep_id"]}, sources=[RULE_6_COMBAT_SOURCE],
        )
    if require_weather and state.get("at_game_turn_start") and not state.get("weather_determined"):
        return decision_result(
            "prohibited",
            "Determine Game Turn Weather (R16a 6.1 / 3.A.4) before starting Player Turn 1.",
            value={"blocked_substep": sub["substep_id"], "reason": "weather_not_determined"},
            inputs={"substep_id": sub["substep_id"], "weather_determined": False},
            sources=[
                RULE_6_SOURCE,
                source_locator("R16a", "3.A.4", printed_page=13, pdf_page=15),
            ],
        )
    if require_weather and initiative_rule(state) and "initiative_check" not in state:
        return decision_result(
            "prohibited", "Check Rule 2.E initiative before starting Player Turn 1. Record a roll or confirm that no roll applies.",
            inputs={"substep_id": sub["substep_id"]}, sources=[INITIATIVE_SOURCE, RULE_6_SOURCE],
        )
    refs = [str(r) for r in overstacked_refs if str(r).strip()]
    if sub["substep_id"] in PHASE_END_STACKING_SUBSTEPS and refs:
        return decision_result(
            "prohibited",
            f"Cannot end {sub['phase']} while hex(es) exceed R16a 5.A.7 stacking limits: {', '.join(refs)}.",
            value={"blocked_substep": sub["substep_id"], "overstacked_hexes": refs},
            inputs={"substep_id": sub["substep_id"], "overstacked_count": len(refs)},
            sources=[
                source_locator("R16a", "5.A.7", printed_page=26, pdf_page=28),
                source_locator("C16", "Stacking Limit Chart", printed_page=9, pdf_page=9),
            ],
        )
    return decision_result(
        "allowed",
        f"May advance from {sub['title']}.",
        inputs={"substep_id": sub["substep_id"]},
        sources=[RULE_6_SOURCE],
    )
