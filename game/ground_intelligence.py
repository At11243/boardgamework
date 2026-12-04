"""Initial Phase searches and transient Rule 2.K.6 stack disclosures."""

from fractions import Fraction

from game.action_history import append_event
from game.ground_special_effects import active_kind
from game.stack_reveal import ground_stack, stack_signature, visible_stack_markers
from rules.combat_odds import printed_ground_strength
from rules.foundations import effective_option, to_fraction
from rules.ground_intelligence import GROUND_NIM, GROUND_NIM_CONTACT, GROUND_NIM_ROWS, NIM_PHASE, ground_nim_allowance, ground_nim_row
from rules.movement import classify_campaign_movement
from rules.sides import nationality_key
from rules.turn_sequence import non_phasing_side, phasing_side


def ground_nim_entries(view):
    history = view.action_history
    return [entry for entry in history["entries"][:history["cursor"]] if entry["kind"] in (GROUND_NIM, GROUND_NIM_CONTACT)]


def check_nim(view, ruling):
    window = view.movement_window()
    if (window[2] != NIM_PHASE or view.history_blocked() or not view.board_records or not ruling.strip()
            or effective_option(view.turn_state["rules_profile"]["options"], "fog_of_war") not in ("foggy", "pea_souper")):
        raise ValueError("Ground NIM requires a recorded ruling in Initial Administration with stacking markers enabled.")
    return window


def search_ground_nim(view, agency, *, ruling, manual_faces=None, rounding_faces=None):
    window = check_nim(view, ruling)
    side, year = phasing_side(view.turn_state), view.turn_state["year"]
    spec = ground_nim_row(agency, side, year)
    if any(entry["kind"] == GROUND_NIM and entry["payload"]["agency"] == agency
           and entry["payload"]["window"] == window for entry in ground_nim_entries(view)):
        raise ValueError("This Ground NIM row was already used this Initial Phase.")
    count, divisor = spec if isinstance(spec, tuple) else (0, 1)
    if manual_faces is not None and len(manual_faces) != count:
        raise ValueError("Enter the printed number of Ground NIM die faces.")
    rolls = [view.dice_service.roll("1D10", purpose="Ground NIM", manual_faces=None if manual_faces is None else [manual_faces[index]])
             for index in range(count)]
    values = [record["value"] for record in rolls]
    rounding = view.dice_service.roll("percentile", purpose="Ground NIM allowance rounding", manual_faces=rounding_faces) if sum(values) % divisor else None
    allowance = ground_nim_allowance(agency, side, year, values, rounding["value"] if rounding else None)
    row = {"window": window, "agency": agency, "side": side, "year": year, "rolls": rolls, "rounding": rounding,
           "allowance": allowance, "ruling": ruling.strip()}
    append_event(view.action_history, GROUND_NIM, row, f"Ground NIM · {GROUND_NIM_ROWS[agency][0]} · {allowance} stack(s)")
    view.history_changed.emit()
    return row


def available_searches(view):
    events = ground_nim_entries(view)
    current = view.movement_window()
    result = {}
    for event in events:
        row = event["payload"]
        if event["kind"] == GROUND_NIM and row["window"] == current:
            search = event["action_id"]
            remaining = row["allowance"] - sum(entry["kind"] == GROUND_NIM_CONTACT and entry["payload"]["search_id"] == search
                                              for entry in events)
            if remaining:
                result[search] = (row, remaining)
    return result


def contact_ground_nim(view, search_id, site, *, estimate, ruling):
    window = check_nim(view, ruling)
    search = available_searches(view).get(search_id)
    marker = visible_stack_markers(view).get(site)
    if not search or not marker or marker[0] != "H":
        raise ValueError("Choose an unused Ground NIM allowance and an opposing H marker.")
    definitions = view.load_unit_definitions_lookup()
    owner = non_phasing_side(view.turn_state)
    units = ground_stack(view, site, owner, definitions)
    target = GROUND_NIM_ROWS[search[0]["agency"]][2]
    names = {nationality_key(definitions.get(unit["type_id"], {}).get("nationality") or "") for unit in units}
    if (target == "other_axis" and not names.difference({"germany", "italy", "", "unknown"})) or (
            target != "other_axis" and target not in names):
        raise ValueError("The selected stack must contain units of the opposing chart row.")
    ranked, strengths = [], []
    for unit in units:
        definition = definitions[unit["type_id"]]
        face = view.effective_unit_face(unit)
        strength = printed_ground_strength(definition, face, attacking=True)
        if strength is None:
            raise ValueError("Review all opposing printed ground strengths before disclosing this contact.")
        strengths.append(strength)
        kind = active_kind(definition, face) or ""
        movement = classify_campaign_movement(definition, unit, active_face=face).get("value") or {}
        motorised = movement.get("is_motorised") or movement.get("is_semi_motorised")
        artillery = any(label in kind.casefold() for label in ("artillery", "mortar", "rocket"))
        infantry = "infantry" in kind.casefold()
        support = movement.get("is_support_unit") or artillery or "engineer" in kind.casefold()
        ranked.append((0 if motorised and not support else 1 if infantry else 2 if artillery else 3, unit["unit_id"], strength))
    total, estimate = sum(strengths), to_fraction(estimate)
    if not total * Fraction(1, 2) <= estimate <= total * Fraction(3, 2):
        raise ValueError("The owning player's estimate must be within 50% of the printed stack total.")
    row = {"window": window, "search_id": search_id, "marker_site": list(site), "marker_face": "R",
           "owner": owner, "signature": stack_signature(units), "ruling": ruling.strip(), "report": None}
    append_event(view.action_history, GROUND_NIM_CONTACT, row, f"Ground NIM reviewed an opposing stack at {view.mapped_hex_reference(site)}")
    view.history_changed.emit()
    view.stack_changed.emit()
    view.viewport().update()
    return {"count": len(units), "one_strength": str(min(ranked)[2]), "estimate": str(estimate)}
