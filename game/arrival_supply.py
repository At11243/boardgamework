"""Supply and immediate collapse on an on-map arrival (R16a 15.I.5)."""

from counters.counter_faces import face_pixmap
from rules.supply import assess_supply_marker, pending_collapse
from rules.soviet_special_units import DOVATOR_COUNTER_ID, is_dovator
from rules.turn_sequence import GROUND_SUPPLY_STATES


ARRIVAL_STATES = GROUND_SUPPLY_STATES[1:]
ARRIVAL_WINDOWS = ("initial_supply_and_events", "initial_administration", "initial_air_and_naval_coop")
DOVATOR_ARRIVAL_SUPPLY = "Dovator is always in Offensive Supply (R16a 17.C.10.l.vi.3.d, printed p162 / PDF p164)."


def dovator_arrival(view, type_id):
    return (type_id == DOVATOR_COUNTER_ID
            and is_dovator(view.load_unit_definitions_lookup().get(type_id, {})))


def local_arrival_supply(view, site, side, category):
    from game.air_readiness import AirReadiness
    from game.resource_logistics import ResourceLogistics

    definitions = view.load_unit_definitions_lookup()
    grades = set()
    for unit in view.units.values():
        definition = definitions.get(unit["type_id"], {})
        if (unit["hex_key"] == site and definition.get("review_status") == "Verified"
                and definition.get("counter_category") == category and view.campaign_unit_side(definition) == side):
            if unit["type_id"] == DOVATOR_COUNTER_ID and is_dovator(definition):
                continue
            grade = view.ground_supply_status(unit)
            if grade:
                grades.add("General" if grade == "Offensive" else grade)
    if len(grades) == 1:
        return grades.pop()
    if not grades and category == "Air unit":
        readiness = AirReadiness(view, site)
        review = readiness.saved(side) or {}
        if review.get("supply_status") == "in_supply":
            try:
                live = readiness.launch_supply(review)
            except ValueError:
                return None
            if live.get("supply_status") == "in_supply":
                return "General"
    if not grades and category == "Naval unit":
        logistics = ResourceLogistics(view)
        review = logistics.stock().naval_reviews.get((side, site))
        if review and review["supplied"]:
            try:
                logistics.check_naval_route_supply(site, review)
            except ValueError:
                return None
            return "General"
    return None


def stage_arrival(view, unit, side, category, *, status=None, ruling, collapse=None):
    site = unit["hex_key"]
    dovator = category == "Ground unit" and dovator_arrival(view, unit["type_id"])
    inferred = "Offensive" if dovator else local_arrival_supply(view, site, side, category)
    status = status or inferred
    allowed = ("Offensive",) if dovator else ARRIVAL_STATES
    if status not in allowed or not ruling.strip():
        raise ValueError("Review supply at the arrival hex and record its grade and source.")
    if inferred and status != inferred:
        raise ValueError("The arriving unit must use the recorded supply grade at its destination.")
    incoming = {key: value for key, value in unit.items() if key not in ("ground_supply", "supply_marker", "collapse_check")}
    window = view.movement_window()[:2]
    aircraft = category == "Air unit"
    incoming["ground_supply"] = {"player_turn": window, "status": status}
    if aircraft:
        incoming["ground_supply"]["aircraft"] = True
    if status not in ("General", "Offensive"):
        finding = "Overextended" if status.startswith("E") else "Isolated"
        incoming["supply_marker"] = assess_supply_marker(None, finding, view.turn_state, legacy_status=status)
    review = {"grade": status, "category": category, "ruling": ruling.strip(), "prepared": incoming}
    if category != "Naval unit" and pending_collapse(incoming, window):
        context = view.supply_collapse_context(incoming)
        if collapse is None:
            if context.city is None or context.freezing is None and context.city != "since_sep_1939":
                raise ValueError("Confirm city protection and weather for the immediate arrival collapse check.")
            collapse = {"city": context.city, "freezing": context.freezing}
        check, pixmap, note = view.stage_supply_collapse(incoming, context, **collapse)
        after = check["counter_changes"][0]["after"]
        review["collapse"] = {key: value for key, value in check.items() if key != "counter_changes"}
        return review, after, pixmap, note
    return review, incoming, face_pixmap(incoming, view.counter_project_dir), f"{incoming['name']} arrived in {status} supply"
